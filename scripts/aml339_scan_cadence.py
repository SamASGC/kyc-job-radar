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
PAYABL_MINIMUM=dt.timedelta(hours=24)
PAYABL_DAILY="23 7 * * *"
ORDINARY_SCHEDULES={"23 0-6,8-23 * * *","53 * * * *"}

def timestamp(value,now):
    if not isinstance(value,str):raise ValueError("Invalid cadence timestamp")
    parsed=dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed>now:raise ValueError("Future or naive cadence timestamp")
    return parsed.astimezone(dt.timezone.utc)

def decide(state,desktop,greenhouse,workday,now,run_id,schedule=""):
    if now.tzinfo is None or not isinstance(run_id,str) or not re.fullmatch(r"[1-9][0-9]*",run_id):
        raise ValueError("Invalid admission context")
    if set(state)!={"schema","last_started_at","last_run_id","last_payabl_started_at"} or state["schema"]!=SCHEMA:
        raise ValueError("Invalid full-scan cadence ledger")
    if (state["last_started_at"] is None)!=(state["last_run_id"] is None):
        raise ValueError("Incomplete prior reservation")
    if state["last_run_id"] is not None and (not isinstance(state["last_run_id"],str) or not re.fullmatch(r"[1-9][0-9]*",state["last_run_id"])):
        raise ValueError("Invalid previous run ID")
    if desktop.get("schema")!="aml339_desktop_v1" or desktop.get("novelty_guard_enabled") is not True:
        raise ValueError("Invalid bootstrap publication")
    published=timestamp(desktop["checked_at_utc"],now)
    last_payabl=timestamp(state["last_payabl_started_at"],now)
    if schedule not in {"",PAYABL_DAILY}|ORDINARY_SCHEDULES:raise ValueError("Unrecognized schedule trigger")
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
    # Keep one scheduled daily Payabl attempt, with a backup during the
    # 07:00–08:59 UTC window; never on a manual dispatch or within 24h.
    payabl_window=schedule==PAYABL_DAILY or (schedule in ORDINARY_SCHEDULES and now.astimezone(dt.timezone.utc).hour in (7,8))
    payabl_due=due and payabl_window and now>=last_payabl+PAYABL_MINIMUM
    decision={"due":due,"payabl_due":payabl_due,"reason":reason,"checked_at":now.isoformat(),"next_allowed_at":next_allowed.isoformat(),
              "minimum_interval_minutes":60,"run_id":run_id}
    next_state={"schema":SCHEMA,"last_started_at":now.isoformat(),"last_run_id":run_id,
                "last_payabl_started_at":now.isoformat() if payabl_due else state["last_payabl_started_at"]} if due else None
    return decision,next_state

def validate_trigger(event,schedule):
    # A missing cron expression on a scheduled event is not a manual run.
    # Refuse unknown or contradictory activation evidence before reservation.
    if event=="schedule" and schedule in ({PAYABL_DAILY}|ORDINARY_SCHEDULES):
        return
    if event=="workflow_dispatch" and schedule=="":
        return
    raise ValueError("Invalid or contradictory scan trigger provenance")

def admission_receipt(event,schedule,decision,prior,next_state):
    validate_trigger(event,schedule)
    if decision.get("due") is not True or next_state is None:
        raise ValueError("Only an admitted scan can issue reservation evidence")
    now=dt.datetime.fromisoformat(decision["checked_at"])
    last=timestamp(prior["last_payabl_started_at"],now)
    eligible=now>=last+PAYABL_MINIMUM
    window=schedule==PAYABL_DAILY or (schedule in ORDINARY_SCHEDULES and now.astimezone(dt.timezone.utc).hour in (7,8))
    reason=("manual_dispatch" if event=="workflow_dispatch" else
            "minimum_24h_interval" if not eligible else
            "outside_daily_window" if not window else "reserved")
    receipt={"schema":"aml339_scan_admission_v1","event":event,"schedule":schedule,
             "run_id":decision["run_id"],"admitted_at":now.isoformat(),
             "next_allowed_at_before_admission":decision["next_allowed_at"],
             "last_payabl_reserved_before":prior["last_payabl_started_at"],
             "payabl_reserved":decision["payabl_due"],"payabl_reason":reason,
             "minimum_full_scan_minutes":60,"minimum_payabl_hours":24}
    validate_admission(receipt,next_state,event,schedule,decision["run_id"],decision["payabl_due"])
    return receipt

def validate_admission(receipt,state,event,schedule,run_id,payabl_due):
    """Match the reservation artifact against the persisted current ledger.
    No employer requests; does not create, release or move a reservation.
    """
    validate_trigger(event,schedule)
    if (receipt.get("schema")!="aml339_scan_admission_v1"
        or receipt.get("event")!=event or receipt.get("schedule")!=schedule
        or receipt.get("run_id")!=run_id or not re.fullmatch(r"[1-9][0-9]*",run_id)
        or type(payabl_due) is not bool or receipt.get("payabl_reserved") is not payabl_due
        or receipt.get("minimum_full_scan_minutes")!=60 or receipt.get("minimum_payabl_hours")!=24
        or state.get("schema")!=SCHEMA or state.get("last_run_id")!=run_id
        or state.get("last_started_at")!=receipt.get("admitted_at")):
        raise ValueError("Admission receipt does not match durable reservation")
    now=dt.datetime.fromisoformat(receipt["admitted_at"])
    if now.tzinfo is None:raise ValueError("Naive admission timestamp")
    timestamp(receipt["next_allowed_at_before_admission"],now)
    last=timestamp(receipt["last_payabl_reserved_before"],now)
    window=schedule==PAYABL_DAILY or (schedule in ORDINARY_SCHEDULES and now.astimezone(dt.timezone.utc).hour in (7,8))
    eligible=now>=last+PAYABL_MINIMUM
    expected=event=="schedule" and window and eligible
    reason=("manual_dispatch" if event=="workflow_dispatch" else
            "minimum_24h_interval" if not eligible else
            "outside_daily_window" if not window else "reserved")
    if (payabl_due!=expected or receipt.get("payabl_reason")!=reason
        or state.get("last_payabl_started_at")!=(now.isoformat() if expected else receipt["last_payabl_reserved_before"])):
        raise ValueError("Payabl reservation evidence inconsistent")
    return receipt

def main():
    p=argparse.ArgumentParser()
    for name in ("state","desktop","greenhouse-state","workday-state","out"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--run-id",required=True)
    p.add_argument("--schedule",default="")
    p.add_argument("--event",choices=("schedule","workflow_dispatch"))
    a=p.parse_args()
    load=lambda path:json.loads(path.read_text(encoding="utf-8"))
    prior=load(a.state)
    if a.event is not None:validate_trigger(a.event,a.schedule)
    decision,state=decide(prior,load(a.desktop),load(a.greenhouse_state),load(a.workday_state),
                          dt.datetime.now(dt.timezone.utc),a.run_id,a.schedule)
    a.out.mkdir(parents=True,exist_ok=True)
    target=a.out/"scan_cadence_next.json"
    if target.exists():raise ValueError("Unexpected existing admission output")
    if state is not None:
        if a.event is not None:
            receipt=admission_receipt(a.event,a.schedule,decision,prior,state)
            (a.out/"scan_admission.json").write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
            print("AML339_ADMISSION_PROVENANCE",json.dumps(receipt),flush=True)
        target.write_text(json.dumps(state,indent=2,sort_keys=True)+"\n")
        (a.out/"payabl_due.txt").write_text("true\n" if decision["payabl_due"] else "false\n")
    print("AML339_SCAN_CADENCE",json.dumps(decision),flush=True)

if __name__=="__main__":main()
