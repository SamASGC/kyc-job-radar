#!/usr/bin/env python3
"""Conservative, rotating Workday production budget. Never re-use stale evidence."""
import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.aml339_source_manifest import CORE, OPTIONAL, STRICT_CORE
from hourly_http_guard import is_workday, workday_pause_until, load, parse_time

MAX_HOSTS_PER_WINDOW=4
WINDOW=dt.timedelta(minutes=90)
HOST_INTERVAL=dt.timedelta(hours=24)
SCHEMA="aml339_workday_schedule_v1"
# Repeated provider-wide 429 responses on consecutive days: no automatic
# reactivation of direct Workday polling until an authorized access route
# has been reviewed. Do not clear the provider ledger or use another origin.
DIRECT_WORKDAY_POLLING_ENABLED=False

def inventory():
    archive=ROOT/"experiments/aml339/full_original_339_sources.zip"
    if hashlib.sha256(archive.read_bytes()).hexdigest()!="e8a08263115c4bbbaf02d4a4ae59431a7e4b16a0a7c79e339ff2f53ef9aadc02":
        raise ValueError("Original source archive integrity mismatch")
    with ZipFile(archive) as z:
        original=json.loads(z.read("fuentes.json"))["sources"]
    external=json.loads((ROOT/"experiments/aml339/external_live_registry.json").read_text())["sources"]
    by_id={r["id"]:r for r in original}
    by_id.update({r["id"]:r for r in external if r["driver"]!="catalog"})
    configured=set(CORE+OPTIONAL)
    result={}
    for sid in sorted(configured):
        route=by_id.get(sid,{}).get("route",[])
        if route and route[0]=="workday":
            if len(route)!=3 or not is_workday(route[1]):
                raise ValueError("Unrecognized Workday route: "+sid)
            result[sid]=route[1].lower()
    if not result or set(result)&set(STRICT_CORE):
        raise ValueError("Workday schedule cannot defer strictly mandatory sources")
    return result

def make_plan(source_hosts,history,pauses,stamp,*,direct_polling_enabled=True):
    if stamp.tzinfo is None or history.get("schema")!=SCHEMA or not isinstance(history.get("last_reserved"),dict):
        raise ValueError("Invalid Workday schedule history")
    hosts=set(source_hosts.values())
    if not hosts or any(not is_workday(h) for h in hosts):
        raise ValueError("Invalid Workday host inventory")
    last=history["last_reserved"]
    times={h:parse_time(t) for h,t in last.items() if h in hosts}
    if any(t>stamp for t in times.values()):raise ValueError("Future Workday reservation")
    family=workday_pause_until(pauses,stamp)
    available=max(0,MAX_HOSTS_PER_WINDOW-sum(t>stamp-WINDOW for t in times.values()))
    earliest=dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    eligible=sorted((h for h in hosts if times.get(h,earliest)<=stamp-HOST_INTERVAL),
                    key=lambda h:(times.get(h,earliest),h))
    allowed=[] if family or not direct_polling_enabled else eligible[:available]
    updated=dict(last,**{h:stamp.isoformat() for h in allowed})
    last_sources=history.get("last_source_reserved",{})
    if not isinstance(last_sources,dict):raise ValueError("Invalid source reservation history")
    source_times={sid:parse_time(t) for sid,t in last_sources.items() if sid in source_hosts}
    if any(t>stamp for t in source_times.values()):raise ValueError("Future source reservation")
    # Some distinct career sites share a tenant. Reserve only one site per host.
    selected={min((sid for sid,h in source_hosts.items() if h==host),
                  key=lambda sid:(source_times.get(sid,earliest),sid)):host for host in allowed}
    updated_sources=dict(last_sources,**{sid:stamp.isoformat() for sid in selected})
    reasons={sid:("workday_provider_cooldown" if family else "workday_scheduled_deferred")
             for sid in source_hosts if sid not in selected}
    plan={"schema":"aml339_workday_plan_v1","created_at":stamp.isoformat(),
          "source_hosts":source_hosts,"allowed_hosts":allowed,"allowed_sources":selected,"deferred_sources":reasons,
          "provider_pause_until":family.isoformat() if family else None,
          "direct_polling_enabled":direct_polling_enabled,
          "access_review_required":not direct_polling_enabled,
          "max_hosts_per_90_minutes":MAX_HOSTS_PER_WINDOW,"minimum_host_interval_hours":24}
    return plan,{"schema":SCHEMA,"last_reserved":updated,"last_source_reserved":updated_sources}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--prior",type=Path,required=True)
    p.add_argument("--state",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    state=json.loads(a.state.read_text())
    plan,new=make_plan(inventory(),state,load(a.prior),dt.datetime.now(dt.timezone.utc),
                       direct_polling_enabled=DIRECT_WORKDAY_POLLING_ENABLED)
    a.out.mkdir(parents=True,exist_ok=True)
    for name,value in (("workday_plan.json",plan),("workday_next.json",new)):
        (a.out/name).write_text(json.dumps(value,indent=2,sort_keys=True)+"\n")
    print("AML339_WORKDAY_PLAN",json.dumps(plan),flush=True)

if __name__=="__main__":main()
