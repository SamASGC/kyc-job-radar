#!/usr/bin/env python3
"""One reserved, read-only qualification of Nasdaq's official Greenhouse board.

This is NOT a source migration, a production candidate receipt, or an alert.
Existing Workday polling stays suspended. No retries outside the reservation.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
from urllib.robotparser import RobotFileParser
from live_external50_wave02 import read_page
from live_external_generic import audit_greenhouse

SOURCE="nasdaq"
HOST="boards-api.greenhouse.io"
BOARD="https://job-boards.greenhouse.io/nasdaq"
ROUTE=["greenhouse",HOST,SOURCE]
API="https://"+HOST+"/v1/boards/nasdaq/jobs?content=false"

def check_plan(plan,workday):
    if (plan.get("schema")!="aml339_greenhouse_plan_v1"
        or plan.get("allowed_sources")!=[SOURCE]
        or plan.get("qualification_only_sources")!=[SOURCE]
        or plan.get("source_hosts",{}).get(SOURCE)!=HOST
        or SOURCE in plan.get("deferred_sources",{})
        or plan.get("provider_pause_until") is not None
        or plan.get("max_employers_per_window")!=1
        or plan.get("window_minutes")!=60
        or plan.get("minimum_request_spacing_seconds")!=2):
        raise ValueError("Exact shared Greenhouse qualification reservation required")
    if (workday.get("schema")!="aml339_workday_plan_v1"
        or workday.get("direct_polling_enabled") is not False
        or workday.get("allowed_hosts")!=[]
        or SOURCE not in workday.get("deferred_sources",{})):
        raise ValueError("Nasdaq Workday suspension must remain in force")
    stamp=dt.datetime.fromisoformat(plan["created_at"])
    now=dt.datetime.now(dt.timezone.utc)
    if stamp.tzinfo is None or not dt.timedelta(0)<=now-stamp<=dt.timedelta(minutes=30):
        raise ValueError("Expired or future qualification reservation")

def check_robots():
    ua="AML339-source-audit/1.0"
    for host,target in (("job-boards.greenhouse.io",BOARD),(HOST,API)):
        raw=read_page("https://"+host+"/robots.txt")
        if "user-agent:" not in raw.casefold():raise PermissionError("Unreadable robots policy")
        policy=RobotFileParser();policy.parse(raw.splitlines())
        if not policy.can_fetch(ua,target) or policy.crawl_delay(ua) or policy.request_rate(ua):
            raise PermissionError("Robots policy requires explicit review")

def qualify(old,plan,workday):
    check_plan(plan,workday)
    if old.get("id")!=SOURCE or old.get("route",[])[0]!="workday":
        raise ValueError("Existing Nasdaq catalog identity required")
    result=None;verified=False;error=None
    try:
        check_robots()
        result,verified=audit_greenhouse({"id":SOURCE,"name":old["name"],"careers_url":BOARD,"route":ROUTE})
    except Exception as exc:
        error=type(exc).__name__+": "+str(exc)[:220]
    return {"schema":"aml339_nasdaq_migration_canary_v1","checked_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
        "source_id":SOURCE,"reservation_created_at":plan["created_at"],
        "new_route":ROUTE,"old_route":old["route"],"board":BOARD,
        "board_audit_verified":bool(verified),"full_employer_scope_confirmed":False,
        "production_admitted":False,"error":error,"evidence":result}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",required=True,choices=[SOURCE])
    p.add_argument("--plan",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.out.name!="migration_nasdaq.json" or os.environ.get("AML339_WORKDAY_PLAN_REQUIRED")!="1" or os.environ.get("AML339_GREENHOUSE_PLAN_REQUIRED")!="1":
        raise ValueError("Migration-only guarded evidence output required")
    doc=json.loads(Path("fuentes.json").read_text())
    rows=[r for r in doc["sources"] if r["id"]==SOURCE]
    if len(doc["sources"])!=339 or len(rows)!=1:raise ValueError("Catalog identity mismatch")
    result=qualify(rows[0],json.loads(a.plan.read_text()),json.loads(a.plan.with_name("workday_plan.json").read_text()))
    a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print("NASDAQ_MIGRATION_CANARY",json.dumps({k:v for k,v in result.items() if k!="evidence"}),flush=True)
    if not result["board_audit_verified"]:raise SystemExit("Migration board not qualified")
if __name__=="__main__":main()
