#!/usr/bin/env python3
"""Read-only validation of the last successful snapshot, not a new scan."""
import datetime as dt
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.aml339_source_manifest import CORE, STRICT_CORE, QUARANTINABLE_CORE, OPTIONAL, MAX_CONFIGURED_SOURCES, validate_core_deferrals

def validate_snapshot(summary, desktop, state, now):
    def require(ok, message):
        if not ok:
            raise ValueError(message)
    checked=dt.datetime.fromisoformat(summary["checked_at_utc"].replace("Z","+00:00"))
    require(checked.tzinfo is not None and now.tzinfo is not None,"Timezone required")
    age=now-checked
    require(dt.timedelta(0)<=age<=dt.timedelta(hours=36),"Snapshot outside recovery age")
    expected=summary["sources_expected"]
    complete=summary["sources_complete"]
    require(type(expected) is int and type(complete) is int and
            0<=complete<=expected<=min(MAX_CONFIGURED_SOURCES,len(CORE+OPTIONAL)),
            "Invalid source counts")
    excluded=summary["missing_or_failed_core"]
    proof=summary.get("provider_deferred_core",{})
    # Apply the same proof gate used by production. A provider deferral is
    # not a verified source and does not permit an arbitrary core failure.
    require(proof==desktop.get("provider_deferred_core",{}),
            "Desktop and summary deferral proof mismatch")
    required_strict=validate_core_deferrals(excluded,proof)
    require(required_strict<=complete,"Insufficient verified sources")
    require(summary.get("greenhouse_schedule")==desktop.get("greenhouse_schedule"),
            "Desktop and summary Greenhouse plan mismatch")
    plan=summary.get("greenhouse_schedule") or {}
    for sid,record in proof.items():
        observed=dt.datetime.fromisoformat(record["checked_at_utc"])
        require(observed<=checked,"Core deferral proof postdates snapshot")
        if record.get("kind") in ("reservation","observed_http_limit"):
            require(plan.get("schema")=="aml339_greenhouse_plan_v1" and
                    record["plan_created_at"]==plan.get("created_at"),
                    "Core deferral proof lacks matching published plan")
            if record["kind"]=="reservation":
                require(plan.get("deferred_sources",{}).get(sid)==record["reason"] and
                        plan.get("source_hosts",{}).get(sid)==record["host"] and
                        record["until"]==plan.get("provider_pause_until") and
                        sid not in plan.get("allowed_sources",[]),
                        "Core reservation disagrees with published plan")
            else:
                require(sid in plan.get("allowed_sources",[]) and
                        sid not in plan.get("deferred_sources",{}),
                        "Observed HTTP limit lacks source reservation")
    require(summary["core_sources_expected"]==len(CORE) and
            summary["core_sources_complete"]==len(CORE)-len(excluded) and
            summary["strict_core_sources_expected"]==len(STRICT_CORE) and
            summary["strict_core_sources_complete"]==required_strict,
            "Core count mismatch")
    require(summary["novelty_guard_enabled"] is True and desktop["novelty_guard_enabled"] is True,
            "Novelty guard absent")
    require(desktop["schema"]=="aml339_desktop_v1" and all(desktop[k]==summary[k] for k in
            ("checked_at_utc","sources_expected","sources_complete","roles_evaluated","new_counts")),
            "Desktop and summary mismatch")
    rows=desktop["sources"]
    require(isinstance(rows,list) and len(rows)==expected,"Incomplete source roster")
    by_id={r["id"]:r for r in rows}
    require(len(by_id)==expected and set(CORE)<=set(by_id)<=set(CORE+OPTIONAL),
            "Duplicate, absent core or unknown source")
    require(all(r["status"] in ("verified","failed") for r in rows),"Unknown source status")
    verified={r["id"] for r in rows if r["status"]=="verified"}
    require(len(verified)==complete and verified.intersection(CORE)==set(CORE)-set(excluded),
            "Verified source counts disagree")
    require(all(by_id[s]["reason"]==reason for s,reason in excluded.items()),
            "Core exclusion reason mismatch")
    require(state.get("schema")==1 and isinstance(state.get("records"),dict) and
            len(state["records"])>=3,"Persistent history missing or invalid")
    return {"core":len(verified.intersection(CORE)),"strict_core":required_strict,"strict_core_expected":len(STRICT_CORE),"provider_deferred_core":len(proof),
            "sources":complete,"snapshot_configured":expected,"registry_configured":len(CORE+OPTIONAL),
            "records":len(state["records"]),"age_minutes":round(age.total_seconds()/60,1),"network_job_checks":0}

def main():
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))
    report=validate_snapshot(read("public/aml339/summary.json"),read("public/aml339/desktop.json"),
                             read("data/aml339_main18_state.json"),dt.datetime.now(dt.timezone.utc))
    for name in ("public/index.html","public/aml339/index.html","public/aml339/summary.json","public/aml339/desktop.json"):
        if not Path(name).is_file() or not Path(name).stat().st_size:
            raise ValueError("Missing published dashboard: "+name)
    for name in ("public/feed.xml","public/aml339/confirmed.xml","public/aml339/review.xml"):
        if ET.parse(name).getroot().tag!="rss":
            raise ValueError("Invalid existing RSS: "+name)
    print("AML339_PAGES_RECOVERY_PREFLIGHT_PASSED",json.dumps(report),flush=True)

if __name__=="__main__":
    main()
