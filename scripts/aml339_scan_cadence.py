#!/usr/bin/env python3
"""Offline full-scan admission gate; no provider requests.

The shared production concurrency group serializes admission. Persist the
attempt and provider reservations before launching any source worker.
A failed attempt consumes its slot; never reclaim it automatically.
"""
import argparse
import datetime as dt
import json
import re
from pathlib import Path

SCHEMA="aml339_scan_cadence_v1"
MINIMUM=dt.timedelta(minutes=60)

def timestamp(value,now):
    if not isinstance(value,str):raise ValueError("Invalid cadence timestamp")
    parsed=dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed>now:raise ValueError("Future or naive cadence timestamp")
    return parsed.astimezone(dt.timezone.utc)

def decide(state,desktop,greenhouse,workday,now,run_id):
    if now.tzinfo is None or not isinstance(run_id,str) or not re.fullmatch(r"[1-9][0-9]*",run_id):
        raise ValueError("Invalid admission context")
    if set(state)!={"schema","last_started_at","last_run_id"} or state["schema"]!=SCHEMA:
        raise ValueError("Invalid full-scan cadence ledger")
    if (state["last_started_at"] is None)!=(state["last_run_id"] is None):
        raise ValueError("Incomplete prior reservation")
    if state["last_run_id"] is not None and (not isinstance(state["last_run_id"],str) or not re.fullmatch(r"[1-9][0-9]*",state["last_run_id"])):
        raise ValueError("Invalid previous run ID")
    if desktop.get("schema")!="aml339_desktop_v1" or desktop.get("novelty_guard_enabled") is not True:
        raise ValueError("Invalid bootstrap publication")
    published=timestamp(desktop["checked_at_utc"],now)
    # Bootstrap conservatively from the last publication. Subsequently the
    # start ledger is authoritative even when a scan fails to publish.
    anchor=timestamp(state["last_started_at"],now) if state["last_started_at"] is not None else published
    anchors=[anchor]
    for ledger,schema,keys in ((greenhouse,"aml339_greenhouse_schedule_v1",("last_reserved",)),
                               (workday,"aml339_workday_schedule_v1",("last_reserved","last_source_reserved"))):
        if ledger.get("schema")!=schema:raise ValueError("Invalid provider reservation ledger")
        for key in keys:
            rows=ledger.get(key)
            if not isinstance(rows,dict):raise ValueError("Missing provider reservations")
            anchors.extend(timestamp(value,now) for value in rows.values())
    next_allowed=max(anchors)+MINIMUM
    repeated=state["last_run_id"]==run_id
    due=not repeated and now>=next_allowed
    reason="already_reserved_run" if repeated else "minimum_interval" if not due else "due"
    decision={"due":due,"reason":reason,"checked_at":now.isoformat(),"next_allowed_at":next_allowed.isoformat(),
              "minimum_interval_minutes":60,"run_id":run_id}
    next_state={"schema":SCHEMA,"last_started_at":now.isoformat(),"last_run_id":run_id} if due else None
    return decision,next_state

def main():
    p=argparse.ArgumentParser()
    for name in ("state","desktop","greenhouse-state","workday-state","out"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--run-id",required=True)
    a=p.parse_args()
    load=lambda path:json.loads(path.read_text(encoding="utf-8"))
    decision,state=decide(load(a.state),load(a.desktop),load(a.greenhouse_state),load(a.workday_state),
                          dt.datetime.now(dt.timezone.utc),a.run_id)
    a.out.mkdir(parents=True,exist_ok=True)
    target=a.out/"scan_cadence_next.json"
    if target.exists():raise ValueError("Unexpected existing admission output")
    if state is not None:target.write_text(json.dumps(state,indent=2,sort_keys=True)+"\n")
    print("AML339_SCAN_CADENCE",json.dumps(decision),flush=True)

if __name__=="__main__":main()
