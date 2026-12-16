#!/usr/bin/env python3
"""Read-only published coverage triage. Neither acceptance gate nor a live scan."""
import argparse
import datetime as dt
import json
from collections import Counter
from pathlib import Path

UTC=dt.timezone.utc
PROVIDERS={
    "greenhouse": {"greenhouse_provider_cooldown","greenhouse_scheduled_deferred"},
    "workday": {"workday_provider_cooldown","workday_scheduled_deferred"},
}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def stamp(s):
    t=dt.datetime.fromisoformat(s)
    require(t.tzinfo is not None,"Timezone required")
    return t.astimezone(UTC)

def partition(plan,provider,checked,known):
    require(isinstance(plan,dict) and plan.get("schema")==f"aml339_{provider}_plan_v1",
            "Missing or invalid published provider plan")
    created=stamp(plan["created_at"])
    require(created<=checked,"Provider plan postdates snapshot")
    hosts=plan["source_hosts"]
    deferred=plan["deferred_sources"]
    raw=plan["allowed_sources"]
    require(isinstance(hosts,dict) and isinstance(deferred,dict) and
            isinstance(raw,list if provider=="greenhouse" else dict),"Invalid provider plan shape")
    allowed=set(raw)
    require(len(allowed)==len(raw) and allowed.isdisjoint(deferred) and
            allowed|set(deferred)==set(hosts) and set(hosts)<=known,"Invalid provider partition")
    require(all(v in PROVIDERS[provider] for v in deferred.values()),"Unknown provider deferral")
    pause=plan.get("provider_pause_until")
    if pause is not None:
        require(stamp(pause)>created and not allowed and
                all(v==f"{provider}_provider_cooldown" for v in deferred.values()),
                "Provider pause conflicts with plan")
    else:
        require(all(v==f"{provider}_scheduled_deferred" for v in deferred.values()),
                "Provider cooldown without published pause")
    if provider=="greenhouse":
        require(len(allowed)<=1 and plan.get("window_minutes")==60 and
                plan.get("max_employers_per_window")==1,"Unexpected Greenhouse budget")
    else:
        require(type(plan.get("direct_polling_enabled")) is bool and
                type(plan.get("access_review_required")) is bool,"Invalid Workday policy")
        if not plan["direct_polling_enabled"]:
            require(not allowed and plan["access_review_required"],"Workday suspension contradicted")
        require(all(hosts[s]==host for s,host in raw.items()),"Workday selected host mismatch")
    return hosts,allowed,deferred

def audit(summary,desktop,configured,now):
    require(now.tzinfo is not None and desktop.get("schema")=="aml339_desktop_v1","Invalid snapshot")
    checked=stamp(summary["checked_at_utc"])
    require(checked<=now,"Future snapshot")
    for k in ("checked_at_utc","sources_expected","sources_complete","greenhouse_schedule","workday_schedule"):
        require(k in summary and summary[k]==desktop.get(k),"Summary/desktop mismatch: "+k)
    rows=desktop["sources"]
    require(isinstance(rows,list) and all(isinstance(r,dict) and isinstance(r.get("id"),str) for r in rows),"Invalid roster")
    by={r["id"]:r for r in rows}
    require(type(summary["sources_expected"]) is int and len(rows)==len(by)==summary["sources_expected"],"Roster count mismatch")
    known=set(by)
    require(known<=configured,"Published source absent from configured registry")
    verified={s for s,r in by.items() if r.get("status")=="verified"}
    require(type(summary["sources_complete"]) is int and len(verified)==summary["sources_complete"],"Verified count mismatch")
    # A qualification-only reservation is not a second production source.
    qualifications=summary["greenhouse_schedule"].get("qualification_only_sources",[])
    synthetic="noah-greenhouse-qualification"
    require(isinstance(qualifications,list) and len(qualifications)==len(set(qualifications))
            and set(qualifications)<= {"nasdaq",synthetic},"Unknown qualification-only migration")
    if synthetic in qualifications:
        require(synthetic not in configured and "external50b-lv-noah" in known
                and summary["greenhouse_schedule"]["source_hosts"].get(synthetic)=="boards-api.eu.greenhouse.io",
                "Invalid Noah qualification identity")
    gh=partition(summary["greenhouse_schedule"],"greenhouse",checked,known|(set(qualifications)-{"nasdaq"}))
    wd=partition(summary["workday_schedule"],"workday",checked,known)
    require(set(qualifications)<=set(gh[0]),"Missing qualification-only reservation")
    require((set(qualifications)&known)==set(gh[0])&set(wd[0]),"Overlapping provider plans")
    require((set(qualifications)&known)<=set(wd[2]),"Migration requires deferred original route")
    gh_production_deferred={k:v for k,v in gh[2].items() if k not in qualifications}
    # Older snapshots lack daily reservation proof. Report that separately,
    # never silently infer it from today's reservation ledger.
    promoted=summary.get("promoted_schedule")
    require(promoted==desktop.get("promoted_schedule"),"Summary/desktop mismatch: promoted_schedule")
    daily={}
    if promoted is not None:
        require(isinstance(promoted,dict) and promoted.get("schema")=="aml339_promoted_plan_v1"
                and promoted.get("minimum_interval_hours")==24,"Invalid daily reservation plan")
        created=stamp(promoted["created_at"])
        require(created<=checked,"Daily plan postdates snapshot")
        previous=promoted["previous_reserved"]
        allowed=promoted["allowed_sources"]
        daily=promoted["deferred_sources"]
        require(isinstance(previous,dict) and isinstance(allowed,list) and isinstance(daily,dict),
                "Invalid daily plan shape")
        require(len(allowed)==len(set(allowed)) and not set(allowed)&set(daily)
                and set(allowed)|set(daily)==set(previous) and set(previous)<=known
                and not set(previous)&(set(gh[0])|set(wd[0])),"Invalid daily reservation partition")
        for sid,old in previous.items():
            elapsed=created-stamp(old)
            require(elapsed>=dt.timedelta(0),"Future prior daily reservation")
            if sid in allowed:
                require(elapsed>=dt.timedelta(hours=24),"Premature daily reservation")
            else:
                reason=daily[sid]
                require(reason in ("promoted_scheduled_deferred","promoted_provider_cooldown"),
                        "Unknown daily deferral")
                if reason=="promoted_scheduled_deferred":
                    require(elapsed<dt.timedelta(hours=24),"Expired daily deferral")

    admission=summary.get("scan_admission")
    require(admission==desktop.get("scan_admission"),"Summary/desktop mismatch: scan_admission")
    if admission is not None:
        from scripts.aml339_scan_cadence import validate_admission, SCHEMA
        require(isinstance(admission,dict) and admission.get("schema")=="aml339_scan_admission_v1",
                "Invalid published scan admission")
        admitted=stamp(admission["admitted_at"])
        require(admitted<=checked and admitted<=stamp(summary["greenhouse_schedule"]["created_at"])
                and admitted<=stamp(summary["workday_schedule"]["created_at"]),
                "Admission does not precede provider plans")
        require(promoted is not None and admitted<=stamp(promoted["created_at"])
                and promoted["run_id"]==admission["run_id"],"Admission contradicts daily plan")
        reserved=admission["payabl_reserved"]
        state={"schema":SCHEMA,"last_run_id":admission["run_id"],"last_started_at":admission["admitted_at"],
               "last_payabl_started_at":admission["admitted_at"] if reserved else admission["last_payabl_reserved_before"]}
        # Reconstruct the state solely to check internal consistency of the
        # published receipt; this is not an independent durable-ledger audit.
        validate_admission(admission,state,admission["event"],admission["schedule"],admission["run_id"],reserved)
        require("payabl" in by and (not reserved)==(by["payabl"].get("status")=="failed"
                and by["payabl"].get("reason")=="payabl_scheduled_deferred"),
                "Payabl deferral contradicts published admission")

    access=summary.get("source_access_review",{})
    require(access==desktop.get("source_access_review",{}),"Summary/desktop mismatch: source_access_review")
    if access:
        from scripts.aml339_source_manifest import OPTIONAL
        from source_access_review import validate as validate_access_review
        validate_access_review(access,known&set(OPTIONAL),checked)
        require(not set(access)&(set(gh[0])|set(wd[0])|set(daily)|{"payabl"}),"Overlapping access-review policy")
    dispositions={}
    for s,r in sorted(by.items()):
        status=r["status"]
        reason=r.get("reason")
        require(status in ("verified","failed"),"Unknown source status")
        planned=gh_production_deferred.get(s) or wd[2].get(s) or daily.get(s) or (access.get(s) or {}).get("reason")
        if planned:
            require(status=="failed" and reason==planned,"Deferred source inconsistent with published plan: "+s)
            group=planned
        elif status=="verified":
            require(reason is None,"Verified source has failure reason: "+s)
            group="verified"
        elif s=="payabl" and reason=="payabl_scheduled_deferred":
            group="payabl_scheduled_deferred"
        elif promoted is None and reason in ("promoted_scheduled_deferred","promoted_provider_cooldown"):
            group="daily_deferral_without_published_plan"
        else:
            group="unresolved_unverified"
        dispositions[s]={"category":group,"published_reason":reason}
    jobs=desktop["jobs"]
    require(isinstance(jobs,list) and all(j["employer_id"] in verified for j in jobs),"Role from unverified or unknown source")
    counts=dict(sorted(Counter(v["category"] for v in dispositions.values()).items()))
    # These are historical snapshot dispositions; never use them as a live access permit.
    return {"schema":"aml339_coverage_triage_v1","snapshot_checked_at":checked.isoformat(),
            "report_checked_at":now.isoformat(),"snapshot_age_minutes":round((now-checked).total_seconds()/60,1),
            "configured_primary":len(configured),"published_primary":len(known),
            "not_in_snapshot":sorted(configured-known),"counts":counts,
            "verified_roles":len(jobs),"greenhouse_inventory":len(gh[0])-len(qualifications),
            "greenhouse_qualification_only":sorted(qualifications),
            "daily_reservation_plan_published":promoted is not None,
            "scan_admission_published":admission is not None,
            "source_access_review_ids":sorted(access),
            "payabl_reservation_reason":admission["payabl_reason"] if admission is not None else None,
            "greenhouse_selected":sorted(gh[1]),
            "greenhouse_pause_in_snapshot":summary["greenhouse_schedule"]["provider_pause_until"],
            "workday_inventory":len(wd[0]),
            "workday_direct_polling_in_snapshot":summary["workday_schedule"]["direct_polling_enabled"],
            "network_requests":0,"admissions":0,"sources":dispositions,
            "limitations":"Historical snapshot only; no independent provider access or freshness confirmation. Unresolved means not explained by a matching published reservation, not necessarily a parser defect. Payabl admission, if published, is checked for internal consistency against source status and provider plans; no independent durable-ledger or HTTP receipt verification. Historical labels without admission are reported only. Daily cooldown labels are checked against the published partition, not independently revalidated against HTTP receipts."}

def main():
    from scripts.aml339_source_manifest import CORE,OPTIONAL
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))
    report=audit(read("public/aml339/summary.json"),read("public/aml339/desktop.json"),set(CORE+OPTIONAL),dt.datetime.now(UTC))
    a.out.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("COVERAGE_TRIAGE",json.dumps({k:v for k,v in report.items() if k!="sources"}),flush=True)

if __name__=="__main__":
    main()
