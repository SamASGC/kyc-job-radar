#!/usr/bin/env python3
"""Operation 300 planning, using published evidence only.

Does not change source caps, reservations, providers, workflows or access.
"""
import argparse
import datetime as dt
import json
from pathlib import Path
from scripts.aml339_rolling_coverage import report,read_history,stamp
from scripts.aml339_coverage_capacity import scenarios

def expansion_budget(capacity,configured_count,dynamic_count,dynamic_cap,configured_cap,actual,target):
    ints=(configured_count,dynamic_count,dynamic_cap,configured_cap,actual,target)
    if any(type(x) is not int or x<0 for x in ints) or not target or actual>configured_count:
        raise ValueError("Invalid capacity context")
    if not 0<=dynamic_count<=dynamic_cap or configured_count-dynamic_count<0 or configured_count>configured_cap:
        raise ValueError("Invalid registry capacity")
    if configured_count-dynamic_count+dynamic_cap!=configured_cap:
        raise ValueError("Configured and dynamic capacity disagree")
    if capacity["target"]!=target:raise ValueError("Scenario target mismatch")
    headroom=dynamic_cap-dynamic_count
    rows=[]
    for row in capacity["scenarios"]:
        baseline=row["optimistic_distinct_from_current_baseline"]
        if type(baseline) is not int or not 0<=baseline<=configured_count:
            raise ValueError("Invalid existing-route scenario")
        need=max(0,target-baseline)
        rows.append({"admitted_scans":row["admitted_scans"],
                     "ideal_existing_route_coverage":baseline,
                     "additional_verified_independent_sources_needed":need,
                     "optimistic_with_all_current_registry_headroom":baseline+headroom,
                     "remaining_gap_after_headroom":max(0,need-headroom)})
    return {"target":target,"actual_configured_verified_24h":actual,
            "actual_gap":max(0,target-actual),"configured":configured_count,
            "dynamic":dynamic_count,"dynamic_cap":dynamic_cap,
            "configured_cap":configured_cap,"unused_registry_slots":headroom,
            "gap_if_actual_coverage_unchanged_and_all_slots_verified":max(0,target-actual-headroom),
            "scenarios":rows}

def expiration_projection(window,configured,now,target):
    """No-future-publication scenario, not a forecast or polling instruction."""
    if now.tzinfo is None or stamp(window["anchor"])!=now:
        raise ValueError("Mismatched report anchor")
    if type(target) is not int or target<=0:raise ValueError("Invalid target")
    raw=window["last_verified"]
    if not isinstance(raw,dict) or set(raw)!=set(window["verified_ids"]):
        raise ValueError("Inconsistent historical last-verification map")
    dates={sid:stamp(t) for sid,t in raw.items()}
    if any(not now-dt.timedelta(hours=24)<t<=now for t in dates.values()):
        raise ValueError("Verification outside report window")
    expires={sid:t+dt.timedelta(hours=24) for sid,t in dates.items() if sid in configured}
    if len(expires)!=window["configured_verified_distinct"]:
        raise ValueError("Inconsistent configured coverage")
    return [{"hours_from_report":h,
             "retained_if_no_new_verification":sum(t>now+dt.timedelta(hours=h) for t in expires.values()),
             "gap_if_no_new_verification":max(0,target-sum(t>now+dt.timedelta(hours=h) for t in expires.values()))}
            for h in (0,1,2,4,8,12,24)]

def main():
    from scripts.aml339_source_manifest import CORE,OPTIONAL,DYNAMIC_LIVE,MAX_CONFIGURED_SOURCES
    from external_live_registry import MAX_DYNAMIC_SOURCES
    p=argparse.ArgumentParser()
    p.add_argument("--ref",default="HEAD")
    p.add_argument("--at")
    p.add_argument("--target",type=int,default=300)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    now=stamp(a.at) if a.at else dt.datetime.now(dt.timezone.utc)
    configured=set(CORE+OPTIONAL)
    history=read_history(a.ref,now)
    summary,desktop=history[0]
    if {r["id"] for r in desktop["sources"]}!=configured:
        raise ValueError("Current configured roster must equal latest published roster for capacity planning")
    rolling=report(history,configured,now,target=a.target)
    capacity=scenarios(summary,desktop,configured,now,target=a.target)
    actual=rolling["trailing_24h"]
    result={"schema":"aml339_expansion_roadmap_v1","checked_at":now.isoformat(),
            "latest_publication":rolling["latest_publication"],
            "observed_snapshots":actual["snapshots"],
            "budget":expansion_budget(capacity,len(configured),len(DYNAMIC_LIVE),MAX_DYNAMIC_SOURCES,
                                      MAX_CONFIGURED_SOURCES,actual["configured_verified_distinct"],a.target),
            "existing_route_capacity":capacity,
            "actual_gap_reasons":actual["gap_reason_counts"],
            "no_new_verification_scenario":expiration_projection(actual,configured,now,a.target),
            "network_requests":0,"admissions":0,
            "limitations":"Conditional arithmetic only. New independent sources must be distinct, permitted, qualified and actually verified. Every available slot is assumed to deliver one additional source in the optimistic scenario; no shared provider budget is assumed for those sources. No caps, scheduler or access changes. Expiry scenario assumes no later successful verification; it is not a forecast. Workday remains suspended. Roster cap is the current checked-out project design limit, not a historical snapshot field, provider limit or justification to circumvent access restrictions. The admitted-worker matrix has a separate bound. Filling registry headroom is not proof every possible matrix fits."}
    a.out.write_text(json.dumps(result,indent=2)+"\n")
    print("EXPANSION_ROADMAP",json.dumps(result),flush=True)

if __name__=="__main__":main()
