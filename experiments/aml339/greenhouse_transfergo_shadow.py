"""Core Greenhouse single-reservation shadow pilot.

Only replace the original list GET parameter. Do not fetch a second list,
broaden the employer scope, alter candidates, or skip current detail checks.
Aggregate logs only. Bounded listing-only review leads in source evidence,
never alerts or proof of application/date.
"""
from collections import Counter
from urllib.parse import urlsplit
from unittest.mock import patch
from greenhouse_content_proof import index
from greenhouse_shadow_screen import shadow_screen,exact_language_clauses

SOURCES=frozenset({"transfergo","n26","bvnk"})
LANGUAGE="Idioma adicional obligatorio no acreditado"

def listing(board,source,*,candidate,evaluate,geography,sections,plain):
    route=source.get("route",[])
    if (source.get("id") not in SOURCES or len(route)!=3 or route[0]!="greenhouse"
            or route[1] not in ("boards-api.greenhouse.io","boards-api.eu.greenhouse.io")
            or route[2].casefold()!=source["id"]):
        raise ValueError("Unreviewed core Greenhouse shadow route")
    endpoint=f"https://{route[1]}/v1/boards/{route[2]}/jobs"
    original=board.js
    captured=[]
    def single(url,payload=None):
        if url!=endpoint+"?content=false" or payload is not None or captured:
            raise ValueError("Unexpected original listing request shape")
        # Same exact approved host/token, one read instead of one read.
        data=original(endpoint+"?content=true")
        captured.append(data)
        return data
    with patch.object(board,"js",new=single):
        jobs=board.listing()
    if len(captured)!=1:raise ValueError("Original parser did not consume expanded listing")
    data=captured[0]
    # The original skips prospect records. Validate the full advertised total
    # and unique post IDs BEFORE treating this listing as complete.
    if not isinstance(data,dict) or not isinstance(data.get("jobs"),list) or not isinstance(data.get("meta"),dict):
        raise ValueError("Expanded listing lacks documented inventory")
    entries=data["jobs"]
    total=data["meta"].get("total")
    if type(total) is not int or total!=len(entries):
        raise ValueError("Expanded advertised count mismatch")
    ids=set();real=set()
    for entry in entries:
        if not isinstance(entry,dict) or type(entry.get("id")) is not int or entry["id"]<=0 or entry["id"] in ids:
            raise ValueError("Expanded listing contains invalid or duplicate job ID")
        ids.add(entry["id"])
        if "internal_job_id" not in entry:raise ValueError("Unknown job/prospect status")
        internal=entry["internal_job_id"]
        if internal is not None:
            if type(internal) is not int or internal<=0:raise ValueError("Invalid internal job identity")
            real.add(str(entry["id"]))
    parsed=[str(j.get("id")) for j in jobs]
    if len(set(parsed))!=len(parsed) or set(parsed)!=real:
        raise ValueError("Expanded listing and original parser identities disagree")
    flagged=set();clauses={};review=[]
    try:
        # Shadow validation is deliberately stricter than the legacy parser
        # (e.g. custom absolute URLs); failure yields NO shadow conclusions.
        report=shadow_screen(data,route[2].casefold(),jobs,candidate=candidate,
                             evaluate=evaluate,geography=geography,sections=sections,
                             plain=plain,flagged=flagged,clause_evidence=clauses,review_leads=review,source_id=source['id'])
        report["status"]="shadow_computed"
    except (ValueError,TypeError,KeyError,AttributeError):
        flagged.clear();clauses.clear();review.clear()
        report={"schema":"aml339_greenhouse_shadow_screen_v1","status":"shadow_contract_unproved",
                "production_skips":0,"production_verified":False}
    report.update(listing_request_replacements=1,additional_listing_requests=0,
                  basis="same expanded response; unchanged original listing selection")
    report['_review_leads']=review
    return jobs,report,clauses

def compare_detail(expected,job,verified,*,sections):
    """Compare only after ordinary same-job checks; never emit clause text."""
    if not verified:return "unresolved"
    actual=exact_language_clauses(job.get("description",""),sections)
    if not actual:return "exact_clause_absent"
    if actual!=expected:return "exact_clause_different"
    return "exact_clause_match"

def finish(report,flagged,audited,exact=None):
    counts=Counter()
    for sid in flagged:
        matches=[]
        for row in audited:
            path=urlsplit(str(row.get("url") or "")).path.rstrip("/")
            if path.rsplit("/",1)[-1]==sid:matches.append(row)
        if len(matches)!=1:
            counts["unresolved"]+=1;continue
        row=matches[0]
        ev=row.get("evaluation") or {}
        if ev.get("application_verified") is not True:
            counts["unresolved"]+=1
        elif LANGUAGE in ev.get("barriers",[]):
            counts["detail_language_barrier_present"]+=1
        else:counts["detail_language_barrier_absent"]+=1
    exact_counts=Counter((exact or {}).get(sid,"unresolved") for sid in flagged)
    return dict(report,detail_comparison=dict(sorted(counts.items())),
                exact_clause_comparison=dict(sorted(exact_counts.items())),
                limitations_detail="Exact clause matches establish agreement within this visit only, not permission to skip future details.")
