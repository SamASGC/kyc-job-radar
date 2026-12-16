#!/usr/bin/env python3
"""Daily reservations for reviewed low-cadence primary sources.

The previous observer cadence is retained. A reservation is consumed before
network access, even if a worker fails or never starts. No retry or carry-over
of qualification evidence into live production.
"""
import argparse
import datetime as dt
import json
import re
from pathlib import Path

HOSTS={"external-vcfc":"vcfc.recruitee.com",
       "external-iute-group":"careers.iute.com",
       "external-nordplay":"careers.nordplay.com",
       "external-eeze":"careers.eeze.com",
       "external50b-es-uinku":"sipay-plus-sl.factorial.es"}
MINIMUM=dt.timedelta(hours=24)
SCHEMA="aml339_promoted_schedule_v1"
PLAN="aml339_promoted_plan_v1"

def stamp(v):
    t=dt.datetime.fromisoformat(v)
    if t.tzinfo is None:raise ValueError("Timezone required")
    return t.astimezone(dt.timezone.utc)

def decide(state,pauses,now,run_id):
    if now.tzinfo is None or not isinstance(run_id,str) or not re.fullmatch(r"[1-9][0-9]*",run_id):
        raise ValueError("Invalid reservation context")
    if set(state)!={"schema","last_reserved"} or state["schema"]!=SCHEMA or set(state["last_reserved"])!=set(HOSTS):
        raise ValueError("Missing or unexpected promoted reservation ledger")
    last=state["last_reserved"]
    if any(stamp(v)>now for v in last.values()):raise ValueError("Future reservation")
    allowed=[];deferred={};next_last=dict(last)
    for sid,host in sorted(HOSTS.items()):
        if host in pauses and stamp(pauses[host]["until"])>now:
            deferred[sid]="promoted_provider_cooldown"
        elif now<stamp(last[sid])+MINIMUM:
            deferred[sid]="promoted_scheduled_deferred"
        else:
            allowed.append(sid);next_last[sid]=now.isoformat()
    plan={"schema":PLAN,"created_at":now.isoformat(),"run_id":run_id,
          "previous_reserved":dict(last),"allowed_sources":allowed,"deferred_sources":deferred,
          "minimum_interval_hours":24}
    return plan,{"schema":SCHEMA,"last_reserved":next_last}

def validate(plan,pauses,now,run_id=None):
    if plan.get("schema")!=PLAN or stamp(plan["created_at"])>now or (run_id is not None and plan["run_id"]!=run_id):
        raise ValueError("Invalid promoted reservation plan")
    expected,_=decide({"schema":SCHEMA,"last_reserved":plan["previous_reserved"]},
                      pauses,stamp(plan["created_at"]),plan["run_id"])
    if plan!=expected:raise ValueError("Promoted reservation proof inconsistent")
    return plan["deferred_sources"]

def main():
    p=argparse.ArgumentParser()
    for k in ("state","prior","out"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--run-id",required=True)
    a=p.parse_args()
    from hourly_http_guard import load
    if not a.prior.is_file():raise ValueError("Missing prior cooldown ledger")
    plan,state=decide(json.loads(a.state.read_text()),load(a.prior),dt.datetime.now(dt.timezone.utc),a.run_id)
    for name,value in (("promoted_plan.json",plan),("promoted_next.json",state)):
        path=a.out/name
        if path.exists():raise ValueError("Unexpected existing promoted reservation")
        path.write_text(json.dumps(value,indent=2,sort_keys=True)+"\n")
    print("AML339_PROMOTED_RESERVATION",json.dumps(plan),flush=True)

if __name__=="__main__":main()
