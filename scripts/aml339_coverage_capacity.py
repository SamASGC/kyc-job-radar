#!/usr/bin/env python3
"""Scenario arithmetic from verified routes and published provider partitions.
Not a scheduler, forecast of actual success, or permission to access a provider.
"""
import argparse,json,datetime as dt
from pathlib import Path
from scripts.aml339_coverage_triage import audit
from scripts.aml339_source_manifest import CORE,OPTIONAL,GREENHOUSE_CORE

def scenarios(summary,desktop,configured,now,target=250):
    a=audit(summary,desktop,configured,now)
    if not a["daily_reservation_plan_published"]:raise ValueError("Daily reservation evidence required")
    gh=summary["greenhouse_schedule"]; wd=summary["workday_schedule"]; daily=summary["promoted_schedule"]
    gh_ids=set(gh["source_hosts"])-set(gh.get("qualification_only_sources",[]))
    wd_ids=set(wd["source_hosts"])
    daily_ids=set(daily["previous_reserved"])
    payabl={"payabl"}
    if not payabl<=configured or wd["direct_polling_enabled"] is not False:
        raise ValueError("Scenario requires current Payabl and Workday policy")
    groups=(gh_ids,wd_ids,daily_ids,payabl)
    if any(x&y for i,x in enumerate(groups) for y in groups[i+1:]):
        raise ValueError("Overlapping production coverage groups")
    if gh["window_minutes"]!=60 or gh["max_employers_per_window"]!=1:
        raise ValueError("Unexpected shared budget")
    verified={s["id"] for s in desktop["sources"] if s["status"]=="verified"}
    stable=verified-set().union(*groups)
    core=gh_ids&set(GREENHOUSE_CORE)
    other=gh_ids-core
    if not core or not other:raise ValueError("Missing rotation group")
    result=[]
    # 12/24 illustrative evenly spaced admitted full scans, no extra requests.
    for scans in (12,24):
        counts=[]
        for start in range(4):
            core_turns=sum((start+i)%4==0 for i in range(scans))
            counts.append(min(len(core),core_turns)+min(len(other),scans-core_turns))
        low,high=min(counts),max(counts)
        total=len(stable)+high+len(daily_ids)+len(payabl)
        result.append({"admitted_scans":scans,"greenhouse_distinct_max":high,
                       "greenhouse_distinct_min_of_ideal_rotations":low,
                       "baseline_routes_retained":len(stable),
                       "daily_plus_payabl_if_all_successful":len(daily_ids)+1,
                       "optimistic_distinct_from_current_baseline":total,
                       "gap_to_target_if_all_successful":max(0,target-total)})
    return {"schema":"aml339_capacity_scenarios_v1","snapshot":a["snapshot_checked_at"],
            "target":target,"baseline_verified_excluding_constrained_routes":len(stable),
            "greenhouse_core":len(core),"greenhouse_other":len(other),"workday_suspended":len(wd_ids),
            "daily_reserved_sources":len(daily_ids),"scenarios":result,"network_requests":0,
            "limitations":"Illustrative upper bounds using only current verified unconstrained routes, assuming every selected route succeeds, no qualification-only slot consumed, all daily routes and Payabl fit the window and stable routes stay verified. Actual scheduler delays, family holds, qualification-only slots and provider failures reduce coverage. Not a hard system ceiling, actual measurement, or authorization to change cadence."}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    def read(path):return json.loads(Path(path).read_text())
    r=scenarios(read("public/aml339/summary.json"),read("public/aml339/desktop.json"),set(CORE+OPTIONAL),dt.datetime.now(dt.timezone.utc))
    a.out.write_text(json.dumps(r,indent=2)+"\n")
    print("COVERAGE_CAPACITY",json.dumps(r),flush=True)

if __name__=="__main__":main()
