#!/usr/bin/env python3
"""Build a bounded external production matrix from an admitted scan's exact plans.

Omit only registered, explicitly deferred OPTIONAL workers. Core workers remain
unchanged. No network, new reservation, or inference from a missing artifact.
"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.aml339_source_manifest import CORE,OPTIONAL,DYNAMIC_LIVE,validate_greenhouse_plan
from external_live_registry import matrix,MAX_ACTIVE_PRODUCTION_WORKERS,MAX_ACTIVE_MATRIX_JOBS
from scripts.aml339_workday_schedule import inventory as workday_inventory,DIRECT_WORKDAY_POLLING_ENABLED
from scripts.aml339_scan_cadence import validate_admission
from hourly_http_guard import load,workday_pause_until
from promoted_daily_schedule import validate as validate_daily,decide as decide_daily,SCHEMA as DAILY_SCHEMA

SCHEMA="aml339_admitted_external_matrix_v1"
UTC=dt.timezone.utc

def stamp(value):
    t=dt.datetime.fromisoformat(value)
    if t.tzinfo is None:raise ValueError("Timezone required")
    return t.astimezone(UTC)

def validate_workday(plan,prior,now):
    # This optimization is deliberately bound to the reviewed suspension.
    # A future Workday policy change requires an explicit new review.
    if DIRECT_WORKDAY_POLLING_ENABLED is not False:
        raise ValueError("Workday suspension changed; matrix review required")
    hosts=workday_inventory()
    created=stamp(plan["created_at"])
    family=workday_pause_until(prior,created)
    reason="workday_provider_cooldown" if family else "workday_scheduled_deferred"
    expected={"schema":"aml339_workday_plan_v1","created_at":plan["created_at"],
              "source_hosts":hosts,"allowed_hosts":[],"allowed_sources":{},
              "deferred_sources":{sid:reason for sid in hosts},
              "provider_pause_until":family.isoformat() if family else None,
              "direct_polling_enabled":False,"access_review_required":True,
              "max_hosts_per_90_minutes":4,"minimum_host_interval_hours":24}
    if created>now or plan!=expected:raise ValueError("Invalid suspended Workday partition")
    return expected["deferred_sources"]

def select_workers(rows,dynamic,gh_deferred,wd_deferred,daily_deferred,qualifications,selected):
    """Pure exact partition. The caller must validate original plans first."""
    dynamic=set(dynamic)
    if not set(qualifications)<={"nasdaq","noah-greenhouse-qualification"}:
        raise ValueError("Unknown qualification identity")
    selected=set(selected)
    if len(selected)>1:raise ValueError("Multiple Greenhouse reservations")
    qualified=selected&set(qualifications)
    synthetic=qualified-{"nasdaq"}
    keys=[row["source"] for row in rows]
    if len(keys)!=len(set(keys)) or set(keys)!=dynamic|synthetic:
        raise ValueError("Matrix does not match enrolled and synthetic identities")
    if set(gh_deferred)&set(wd_deferred)-set(qualifications):
        raise ValueError("Overlapping ordinary provider deferrals")
    if set(daily_deferred)&(set(gh_deferred)|set(wd_deferred)):
        raise ValueError("Overlapping daily deferrals")
    # Match the manifest's precedence for Nasdaq's suspended original route.
    blocked={**gh_deferred,**wd_deferred,**daily_deferred}
    active=[];omitted={};active_qualifications=[]
    for row in rows:
        sid=row["source"]
        if sid in qualified:
            if sid=="nasdaq" and (sid not in dynamic or sid not in wd_deferred or row["driver"]!="catalog"):
                raise ValueError("Unexpected Nasdaq qualification identity")
            if sid=="noah-greenhouse-qualification" and (sid in dynamic or row["driver"]!="qualification"):
                raise ValueError("Unexpected Noah qualification identity")
            active_qualifications.append(sid);active.append(row)
        elif sid in blocked:
            if sid not in dynamic:raise ValueError("Unexpected synthetic deferral")
            omitted[sid]=blocked[sid]
        elif sid in qualifications:
            # Nasdaq without an explicit selected alternate is never executable.
            raise ValueError("Unreserved qualification identity not deferred")
        else:
            if sid not in dynamic or row["driver"]=="qualification":
                raise ValueError("Unexpected synthetic worker")
            active.append(row)
    if set(active_qualifications)!=qualified:
        raise ValueError("Missing selected qualification worker")
    active_ids={r["source"] for r in active}
    if (active_ids&set(omitted) or (active_ids&dynamic)|set(omitted)!=dynamic
        or not active or len(active)>MAX_ACTIVE_MATRIX_JOBS
        or len(active)-len(active_qualifications)>MAX_ACTIVE_PRODUCTION_WORKERS):
        raise ValueError("Incomplete or oversized admitted matrix; no scan")
    return {"matrix":{"include":active},"omitted":dict(sorted(omitted.items())),
            "qualification_only_active":sorted(active_qualifications),
            "configured_external":len(dynamic),"active_matrix_jobs":len(active),
            "active_production_workers":len(active)-len(active_qualifications),
            "omitted_workers":len(omitted)}

def build(gh,wd,daily,prior,admission,state,gh_next,wd_next,daily_next,event,schedule,run_id,now):
    validate_admission(admission,state,event,schedule,run_id,admission["payabl_reserved"])
    admitted=stamp(admission["admitted_at"])
    if not all(admitted<=stamp(p["created_at"])<=now for p in (gh,wd,daily)):
        raise ValueError("Provider plan outside admitted interval")
    gh_deferred=validate_greenhouse_plan(gh,prior)
    if (gh.get("window_minutes")!=60 or gh.get("max_employers_per_window")!=1
        or gh.get("minimum_request_spacing_seconds")!=2
        or gh_next.get("schema")!="aml339_greenhouse_schedule_v1"
        or not isinstance(gh_next.get("last_reserved"),dict)
        or type(gh_next.get("next_slot")) is not int or not 0<=gh_next["next_slot"]<4):
        raise ValueError("Invalid shared Greenhouse reservation")
    gh_times=gh_next["last_reserved"]
    if any(stamp(t)>stamp(gh["created_at"]) for t in gh_times.values()):
        raise ValueError("Future Greenhouse reservation")
    if {sid for sid,t in gh_times.items() if stamp(t)==stamp(gh["created_at"])}!=set(gh["allowed_sources"]):
        raise ValueError("Greenhouse plan contradicts next ledger")
    wd_deferred=validate_workday(wd,prior,now)
    if (wd_next.get("schema")!="aml339_workday_schedule_v1"
        or any(not isinstance(wd_next.get(k),dict) for k in ("last_reserved","last_source_reserved"))
        or any(stamp(t)>=stamp(wd["created_at"]) for k in ("last_reserved","last_source_reserved") for t in wd_next[k].values())):
        raise ValueError("Suspended Workday ledger contradicts plan")
    daily_deferred=validate_daily(daily,prior,now,run_id)
    _,expected_daily=decide_daily({"schema":DAILY_SCHEMA,"last_reserved":daily["previous_reserved"]},
                                  prior,stamp(daily["created_at"]),run_id)
    if daily_next!=expected_daily:raise ValueError("Daily plan contradicts next ledger")
    if not (set(gh_deferred)|set(wd_deferred)|set(daily_deferred))<=set(CORE+OPTIONAL):
        raise ValueError("Unconfigured deferral")
    rows=matrix(qualification_plan=gh)["include"]
    report=select_workers(rows,DYNAMIC_LIVE,gh_deferred,wd_deferred,daily_deferred,
                          gh["qualification_only_sources"],gh["allowed_sources"])
    return {"schema":SCHEMA,"run_id":run_id,"admitted_at":admission["admitted_at"],**report}

def build_from_dir(path,event,schedule,run_id,now):
    read=lambda name:json.loads((path/name).read_text())
    prior=path/"prior.json"
    if not prior.is_file():raise ValueError("Missing prior cooldown ledger")
    return build(read("greenhouse_plan.json"),read("workday_plan.json"),read("promoted_plan.json"),
                 load(prior),read("scan_admission.json"),read("scan_cadence_next.json"),
                 read("greenhouse_next.json"),read("workday_next.json"),read("promoted_next.json"),
                 event,schedule,run_id,now)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--plan-dir",type=Path,required=True)
    p.add_argument("--verify-existing",action="store_true")
    a=p.parse_args()
    if os.environ.get("GITHUB_RUN_ATTEMPT")!="1":
        raise ValueError("No matrix on a replayed attempt")
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    report=build_from_dir(a.plan_dir,os.environ["GITHUB_EVENT_NAME"],event.get("schedule",""),
                          os.environ["GITHUB_RUN_ID"],dt.datetime.now(UTC))
    target=a.plan_dir/"external_matrix.json"
    if a.verify_existing:
        if json.loads(target.read_text())!=report:raise ValueError("External matrix artifact mismatch")
    else:
        if target.exists():raise ValueError("Unexpected existing matrix")
        target.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print("AML339_ADMITTED_MATRIX",json.dumps({k:v for k,v in report.items() if k not in ("matrix","omitted")}),file=sys.stderr,flush=True)
    print(json.dumps(report["matrix"],separators=(",",":")))

if __name__=="__main__":main()
