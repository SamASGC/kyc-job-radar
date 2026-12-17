"""Read-only Greenhouse recovery evidence: published slots versus theoretical capacity.

Never requests employer pages, changes a reservation, or approves increased traffic.
A published snapshot is not the same as a reserved or failed workflow execution.
"""
from collections import Counter
import datetime as dt
import json
import math
import re
from scripts.aml339_rolling_coverage import validate,report

TELEMETRY_SCHEMA="aml339_greenhouse_request_telemetry_v1"
CATEGORIES={"robots","api_listing_with_content","api_listing_without_content","api_job_detail","job_html","board_html","other"}

def telemetry_from_log(log,source):
    """Extract one source worker's aggregate event, not shell-echoed source code.

    Caller must independently match the log to an actual reserved worker and run.
    Absence of an event is unknown, never zero traffic.
    """
    prefix="AML339_GREENHOUSE_TRAFFIC "
    events=[]
    for line in log.splitlines():
        # Actions decoded logs prefix events with a UTC timestamp.
        line=re.sub(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ","",line)
        if line.startswith(prefix):
            events.append(json.loads(line[len(prefix):]))
    if not events:return None
    if len(events)!=1:raise ValueError("Multiple telemetry events in single worker log")
    e=events[0]
    if e.get("schema")!=TELEMETRY_SCHEMA or e.get("source_id")!=source:
        raise ValueError("Unexpected telemetry identity")
    n=e.get("opener_attempts");repeat=e.get("exact_repeat_attempts");distinct=e.get("distinct_method_urls")
    if any(type(x) is not int or x<0 for x in (n,repeat,distinct)) or repeat+distinct!=n:
        raise ValueError("Invalid request counts")
    for field in ("by_category","by_outcome"):
        values=e.get(field)
        if not isinstance(values,dict) or any(type(x) is not int or x<=0 for x in values.values()) or sum(values.values())!=n:
            raise ValueError("Incomplete telemetry count: "+field)
    if not set(e["by_category"])<=CATEGORIES or any(not re.fullmatch(r"returned|exception|http_[1-5]\d\d",k) for k in e["by_outcome"]):
        raise ValueError("Unknown telemetry dimension")
    return {k:e[k] for k in ("source_id","opener_attempts","exact_repeat_attempts","distinct_method_urls","by_category","by_outcome")}

def capacity(snapshots,configured,greenhouse,now,target=300):
    if not greenhouse<=configured:raise ValueError("Unconfigured Greenhouse identity")
    rolling=report(snapshots,configured,now,target)
    window=rolling["trailing_24h"]
    cutoff=now-dt.timedelta(hours=24)
    seen={}
    for s,d in snapshots:
        t,_,verified=validate(s,d)
        if cutoff<t<=now:
            gh=verified&greenhouse
            if len(gh)>1:raise ValueError("Historical snapshot violates existing single verified employer budget")
            seen[t]=gh
    unique_gh=set(window["verified_ids"])&greenhouse
    other=set(window["verified_ids"])&configured-greenhouse
    verified_slots=sum(bool(x) for x in seen.values())
    if len(unique_gh)>verified_slots:raise ValueError("Inconsistent observed Greenhouse coverage")
    required=max(0,target-len(other))
    needed=min(required,len(greenhouse))
    # These are arithmetic upper bounds, not proposed rates, authorizations,
    # or forecasts. No assumption that another source can actually be verified.
    scenarios=[]
    for k in (1,2,3,4,5):
        scenarios.append({"hypothetical_employers_per_published_scan":k,
                          "observed_scan_count_capacity":min(len(greenhouse),len(seen)*k),
                          "ideal_24_hour_capacity":min(len(greenhouse),24*k),
                          "maximum_total_if_observed_other_coverage_unchanged":len(other)+min(len(greenhouse),len(seen)*k)})
    return {"schema":"aml339_greenhouse_recovery_capacity_v1","report_at":now.isoformat(),
            "latest_publication":rolling["latest_publication"],"publication_age_minutes":rolling["publication_age_minutes"],
            "configured":len(configured),"greenhouse_configured":len(greenhouse),"target":target,
            "actual_24h":window["configured_verified_distinct"],"gap":window["gap_to_target"],
            "published_snapshots_24h":len(seen),"snapshots_with_verified_greenhouse":verified_slots,
            "greenhouse_verified_distinct":len(unique_gh),"other_verified_distinct":len(other),
            "greenhouse_required_for_target_if_other_unchanged":required,
            "target_possible_with_all_greenhouse_if_other_unchanged":required<=len(greenhouse),
            "hypothetical_minimum_employers_per_observed_scan":math.ceil(needed/len(seen)) if seen and needed else (0 if not needed else None),
            "scenarios":scenarios,"network_requests":0,"admissions":0,
            "limitations":"Published snapshots only, not all workflow attempts. Theoretical perfect success and distinct rotation; no rate safety, HTTP request volume or authorization inferred. Other coverage can change."}
