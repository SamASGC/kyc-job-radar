#!/usr/bin/env python3
"""Full current HTTP refresh of one of 18 audit-source employers.

Every title-matched row is accounted for. Detail HTTP is skipped ONLY for a
geographically explicit out-of-scope listing; other rows are hydrated, their
application route is checked, and requirements are re-evaluated. No alert ever
sent by this script; no production state touched.
"""
from __future__ import annotations
import argparse,datetime as dt,json,time,re
from urllib.parse import urlsplit
from pathlib import Path
from amlradar.net import Client
from amlradar.sources import Board
from amlradar.model import clean,plain
from quality_audit import candidate,prioritize,role_geography,evaluate
from two_lane_alert_preview import listing_identity

OUTSIDE={"outside_scope","excluded_barcelona"}
SOURCES={
 "vinted","verifo-lithuania","demivolt-lithuania","lt-neo-finance","swedbank","luminor",
 "n26","wise","corpay","openpayd","transfergo","bvnk",
 "bnf-bank-malta","medirect-bank-malta","payabl","airwallex","mollie","truelayer"
}

def mangopay_detail_outside(source,listed_title,listed_url,job):
    """Only explicit same-job French location on the official Teamtailor detail.
    Never treat an uncertain or remote location as outside scope, or mark the
    application verified. No additional HTTP request.
    """
    if source.get("id")!="mangopay" or source.get("route",[])[:2]!=["teamtailor","career.mangopay.com"]:
        return False
    if role_geography(job.get("location"))!="outside_scope" or job.get("remote") is True:
        return False
    def identity(url):
        u=urlsplit(str(url or ""))
        m=re.fullmatch(r"/jobs/(\d+)(?:-[^/]+)?/?",u.path)
        return m[1] if u.scheme=="https" and u.netloc=="career.mangopay.com" and m else None
    expected=identity(listed_url)
    if not expected or identity(job.get("url"))!=expected or identity(job.get("_page",{}).get("final_url"))!=expected:
        return False
    detail_title=clean(job.get("title"))
    norm=lambda value:" ".join(str(value or "").split()).casefold()
    title=norm(detail_title)
    listing=norm(listed_title)
    # Teamtailor cards concatenate title, department, office and hybrid status.
    # Accept only the observed explicit Paris card suffix, not arbitrary prefixes.
    paris_suffix=" legal, risk and compliance · mangopay france - paris · hybrid"
    if not title or listing not in (title,title+paris_suffix):
        return False
    parser=job.get("_parser")
    if parser is None:return False
    posts=parser.posts()
    matches=[post for post in posts if norm(clean(post.get("title")))==title]
    if len(matches)!=1:return False
    post=matches[0]
    if post.get("applicantLocationRequirements") or post.get("jobLocationType"):
        return False
    locations=post.get("jobLocation")
    if isinstance(locations,dict):locations=[locations]
    if not isinstance(locations,list) or not locations:return False
    for place in locations:
        address=place.get("address") if isinstance(place,dict) else None
        if not isinstance(address,dict):return False
        country=address.get("addressCountry")
        if isinstance(country,dict):country=country.get("name")
        city=clean(address.get("addressLocality"))
        if clean(country).casefold() not in ("fr","fra","france") or not city:return False
        if role_geography(city+", France")!="outside_scope":return False
    return True

def recover_ganado_screening_location(source,job,listed_url):
    """Recover the observed role-specific Malta header, not company domicile.

    Only this exact reviewed requisition; same original and final HTTPS URL,
    unique matching H1, explicit adjacent country/title in visible detail.
    Never overwrite an existing location, guess remote eligibility, or fetch.
    """
    if source.get("id")!="external-ganado" or source.get("route",[])[:2]!=["site_jobs","ganado.com"]:
        return None
    if clean(job.get("location")) or job.get("remote") is True:return None
    expected="/vacancy/aml-screening-support-officer"
    for value in (listed_url,job.get("url"),job.get("_page",{}).get("final_url")):
        u=urlsplit(str(value or ""))
        if u.scheme!="https" or u.netloc!="ganado.com" or u.path.rstrip("/")!=expected or u.query or u.fragment:
            return None
    title="AML Screening Support Officer"
    norm=lambda x:" ".join(str(x or "").split()).casefold()
    parser=job.get("_parser")
    if parser is None or norm(job.get("title"))!=norm(title):return None
    headings=[norm(x) for x in parser.h1 if norm(x)]
    if headings!=[norm(title)]:return None
    visible=" ".join(parser.visible().split())
    # The official detail has position category Other, country Malta,
    # then its unique title. Reject a conflicting country-title block.
    matches=re.findall(r"\bOther\s+(Malta|Luxembourg)\s+AML Screening Support Officer\b",visible,re.I)
    if [m.casefold() for m in matches]!=["malta"]:return None
    return {"location":"Malta","kind":"same_role_explicit_country_header",
            "url":"https://ganado.com"+expected+"/","text":"Other / Malta / AML Screening Support Officer"}

def recover_sipay_sdr_location(source,job,listed_url):
    """Narrow same-requisition detail recovery; no extra HTTP or domicile inference.

    A publicly indexed employer posting supplied the candidate phrase. Require
    the current official detail itself to reproduce it. This is not a replay of
    archived raw HTML, which was not retained in the qualification receipt.
    """
    host="sipay-plus-sl.factorial.es"
    path="/embed/job_posting/sdr-319980"
    if (source.get("id")!="external50b-es-uinku"
            or source.get("route",[])[:2]!=["site_jobs",host]
            or clean(job.get("location")) or job.get("remote") is True):
        return None
    for value in (listed_url,job.get("url"),job.get("_page",{}).get("final_url")):
        u=urlsplit(str(value or ""))
        if u.scheme!="https" or u.netloc!=host or u.path.rstrip("/")!=path or u.query or u.fragment:
            return None
    parser=job.get("_parser")
    norm=lambda x:" ".join(str(x or "").split()).casefold()
    if parser is None or norm(job.get("title"))!="sdr":return None
    if [norm(x) for x in parser.h1 if norm(x)]!=["sdr"]:return None
    # Match the role's own description, not navigation, footer, other jobs,
    # employer address or generic mentions of Madrid.
    body=plain(job.get("description"))
    pattern=r"(?im)^\s*Modelo híbrido con oficina en Madrid Norte\.\s*$"
    matches=list(re.finditer(pattern,body))
    if len(matches)!=1:return None
    # Refuse conflicting/ambiguous explicit location or remote arrangements.
    rest=body[:matches[0].start()]+body[matches[0].end():]
    if re.search(r"(?i)\b(?:Barcelona|remote|remoto|teletrabajo completo|100\s*%\s*(?:remoto|teletrabajo))\b|\b(?:ubicación|localización|location|sede|oficina|presencial)\s*[:–-]",rest):
        return None
    # Structured job-location data, when present, must not contradict recovery.
    posts=parser.posts()
    if not isinstance(posts,list):return None
    for post in posts:
        if not isinstance(post,dict) or norm(clean(post.get("title")))!="sdr":return None
        if post.get("jobLocation") or post.get("jobLocationType") or post.get("applicantLocationRequirements"):
            return None
    return {"location":"Madrid Norte, Spain","kind":"same_role_explicit_workplace_clause",
            "url":"https://"+host+path,"text":"Modelo híbrido con oficina en Madrid Norte."}

# Shadow selection audit: these title families are leads for offline review,
# not a second candidate selector and never a reason to fetch a detail.
# All original candidate decisions, including source-specific overrides,
# are evaluated once and retained.
TITLE_RECALL_FAMILIES={
    "client_lifecycle":re.compile(r"\bclient lifecycle\b",re.I),
    "financial_integrity":re.compile(r"\bfinancial integrity\b",re.I),
    "customer_risk":re.compile(r"\b(?:client|customer) risk\b",re.I),
    "client_acceptance":re.compile(r"\b(?:client|customer) acceptance\b",re.I),
    "investor_services":re.compile(r"\binvestor services?\b",re.I),
    "merchant_risk":re.compile(r"\bmerchant risk\b",re.I),
    "screening_helpdesk":re.compile(r"\bscreening helpdesk\b",re.I),
    "customer_due_diligence":re.compile(r"\b(?:customer|client) due diligence\b",re.I),
}
RECALL_SAMPLE_LIMIT=12

def select_with_diagnostics(source_id,full,selector):
    """Account for the actual pre-detail selection, without any extra HTTP.

    Retain only bounded title/identity metadata of rejected interesting
    families in possible geography. Counts include every listing row and
    family counts can overlap. No detail, body, or application is inferred.
    """
    from collections import Counter
    from two_lane_alert_preview import canonical_url
    selected=[]
    rejected_geo=Counter()
    families=Counter()
    description_available=0
    sample=[]
    sample_candidates=0
    for job in full:
        if selector(job):
            selected.append(job)
            continue
        geo=role_geography(job.get("location"))
        rejected_geo[geo]+=1
        if str(job.get("description") or "").strip():
            description_available+=1
        if job.get("_general_interest_only"):continue
        title=clean(job.get("title"))
        matched=sorted(k for k,rx in TITLE_RECALL_FAMILIES.items() if rx.search(title))
        if not matched:continue
        families.update(matched)
        if geo in OUTSIDE:continue
        url=canonical_url(job.get("url"))
        u=urlsplit(url)
        if u.scheme!="https" or not u.hostname or u.username or u.password or len(url)>512:continue
        identity=listing_identity(source_id,job)
        if not identity:continue
        sample_candidates+=1
        sample.append({"listing_identity":identity,"title":title[:180],
                       "url":url,"geography":geo,"families":matched,
                       "listing_description_available":bool(str(job.get("description") or "").strip())})
    sample.sort(key=lambda row:(row["geography"] not in ("target","swiss_future"),
                                row["geography"],row["title"].casefold(),row["listing_identity"]))
    distinct=[]
    seen=set()
    for row in sample:
        if row["listing_identity"] in seen:continue
        seen.add(row["listing_identity"])
        if len(distinct)<RECALL_SAMPLE_LIMIT:distinct.append(row)
    return selected,{"schema":"aml339_selection_diagnostics_v1",
                     "listing_rows":len(full),"selected_rows":len(selected),
                     "rejected_rows":len(full)-len(selected),
                     "rejected_by_geography":dict(sorted(rejected_geo.items())),
                     "rejected_with_listing_description":description_available,
                     "rejected_title_family_rows":dict(sorted(families.items())),
                     "review_sample_candidate_rows":sample_candidates,
                     "review_sample_distinct_identities":len(seen),
                     "review_sample":distinct,
                     "sample_limit":RECALL_SAMPLE_LIMIT,
                     "note":"Diagnostic only; no role, duties, application or publication date verified."}

def audit_one(source,minutes=4,greenhouse_shadow=False):
    client=Client(timeout=12,deadline=time.monotonic()+minutes*60)
    board=Board(source,client,max_minutes=minutes)
    result={"source_id":source["id"],"employer":source["name"],"state":"listing_failed",
        "list_complete":False,"relevant_leads":None,"total_listed":None,
        "audited_offset":0,"audited":[],"warnings":[],"errors":[],
        "skipped_details_outside_geo":0,"attempted_in_scope_details":0,
        "skipped_application_after_detail_geo":0,
        "unverified_in_scope":0,"listing_role_keys":[],"listing_untrackable_count":0}
    shadow_report=None;shadow_flagged={};shadow_exact={}
    try:
        if greenhouse_shadow:
            from greenhouse_transfergo_shadow import listing as shadow_listing
            from quality_audit import sections
            full,shadow_report,shadow_flagged=shadow_listing(board,source,candidate=candidate,evaluate=evaluate,
                geography=role_geography,sections=sections,plain=plain)
        else:full=board.listing()
        # Observe ALL official listing identifiers, not just the jobs our current
        # title/skill parser selects. This stops a later parser improvement from
        # presenting an old vacancy as a genuinely new discovery.
        all_keys=[listing_identity(source["id"],job) for job in full]
        result["listing_role_keys"]=sorted({k for k in all_keys if k})
        result["listing_untrackable_count"]=sum(not bool(k) for k in all_keys)
        selected,result["selection_diagnostics"]=select_with_diagnostics(source["id"],full,candidate)
        selected.sort(key=prioritize)
        result.update(state="listing_extracted",list_complete=board.complete,
            total_listed=len(full),relevant_leads=len(selected))
        for i,job in enumerate(selected):
            loc=role_geography(job.get("location"))
            verified=False
            error=None
            excluded_after_detail=False
            listed_title=clean(job.get("title"))
            listed_url=job.get("url")
            if loc in OUTSIDE:
                result["skipped_details_outside_geo"]+=1
                error="LOCATION_OUTSIDE_SCOPE: detail not fetched; source listing location used"
            else:
                result["attempted_in_scope_details"]+=1
                try:
                    board.hydrate(job)
                    if "_page" not in job:board.read_post(job)
                    if mangopay_detail_outside(source,listed_title,listed_url,job):
                        excluded_after_detail=True
                        result["skipped_application_after_detail_geo"]+=1
                        error="LOCATION_OUTSIDE_SCOPE: same-job French detail; application not checked"
                    else:
                        location_evidence=(recover_ganado_screening_location(source,job,listed_url)
                                           or recover_sipay_sdr_location(source,job,listed_url))
                        board.verify(job)
                        verified=True
                        if location_evidence and not clean(job.get("location")):
                            job["location"]=location_evidence["location"]
                            job["_location_evidence"]=location_evidence
                except Exception as exc:
                    error=type(exc).__name__+": "+str(exc)[:190]
                    result["unverified_in_scope"]+=1
            if shadow_report is not None and str(job.get("id")) in shadow_flagged:
                from greenhouse_transfergo_shadow import compare_detail
                sid=str(job["id"])
                try:
                    shadow_exact[sid]=compare_detail(shadow_flagged[sid],job,verified and job.get("url")==listed_url,sections=sections)
                except (ValueError,TypeError,KeyError,AttributeError):
                    shadow_exact[sid]="unresolved"
            evaluation=evaluate(job,verified)
            result["audited"].append({"title":clean(job.get("title")),
                "url":job.get("url"),"apply_url":job.get("apply_url") if verified else None,
                "location":clean(job.get("location")),
                "location_evidence":job.get("_location_evidence") if verified else None,
                "hiring_organization":clean(job.get("hiring_organization")),
                "description_length":len(plain(job.get("description"))),
                "verification_error":error or "",
                "detail_skipped_outside_geo":loc in OUTSIDE,
                "application_skipped_after_detail_geo":excluded_after_detail,"evaluation":evaluation})
        result["warnings"]=board.warnings[:8]
        if not board.complete or len(result["audited"])!=result["relevant_leads"]:
            raise ValueError("Incomplete detail coverage")
    except Exception as exc:
        result.update(state="listing_failed",list_complete=False,
            errors=result["errors"]+[type(exc).__name__+": "+str(exc)[:220]])
    if shadow_report is not None:
        from greenhouse_transfergo_shadow import finish
        review=shadow_report.pop("_review_leads",[])
        # These are neither audited roles nor publication input. Keep only
        # records whose identity already belongs to the complete listing.
        if (result["state"]=="listing_extracted" and result["list_complete"]
                and result["unverified_in_scope"]==0 and not result["listing_untrackable_count"]):
            result["greenhouse_listing_only_review"]=[r for r in review if r["listing_key"] in result["listing_role_keys"]]
        else:
            result["greenhouse_listing_only_review"]=[]
        shadow_report["review_retained"]=len(result["greenhouse_listing_only_review"])
        result["greenhouse_shadow"]=finish(shadow_report,shadow_flagged,result["audited"],exact=shadow_exact)
        print("GH_CORE_SHADOW",json.dumps({"source_id":source["id"],**result["greenhouse_shadow"]},sort_keys=True),flush=True)
    print("LIVE_FULL_SOURCE",json.dumps({"source":source["id"],
        "state":result["state"],"listed":result["total_listed"],
        "matched":result["relevant_leads"],"covered":len(result["audited"]),
        "skipped_outside":result["skipped_details_outside_geo"],
        "details_attempted":result["attempted_in_scope_details"],
        "skipped_application_after_detail_geo":result["skipped_application_after_detail_geo"],
        "unverified_in_scope":result["unverified_in_scope"],
        "errors":result["errors"]},ensure_ascii=False),flush=True)
    return result

def self_tests():
    assert len(SOURCES)==18
    assert OUTSIDE=={"outside_scope","excluded_barcelona"}
    assert "unknown" not in OUTSIDE and "mixed_location_review" not in OUTSIDE
    print("LIVE_FULL_18_SOURCE_TESTS_PASSED",flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",required=True)
    p.add_argument("--out",required=True)
    p.add_argument("--minutes",type=int,default=4)
    a=p.parse_args()
    self_tests()
    if a.source not in SOURCES or not 1<=a.minutes<=5:
        raise SystemExit("Source/budget outside isolated pilot")
    path=Path("fuentes.json")
    original=path.read_bytes()
    sources=json.loads(original)["sources"]
    by={x["id"]:x for x in sources}
    assert len(sources)==len(by)==339
    import os
    shadow=(a.source in {"transfergo","n26","bvnk"} and os.environ.get("AML339_GREENHOUSE_SHADOW_TRANSFERGO")=="1"
            and os.environ.get("AML339_GREENHOUSE_PLAN_REQUIRED")=="1")
    result=audit_one(by[a.source],minutes=a.minutes,greenhouse_shadow=shadow)
    assert path.read_bytes()==original,"Source catalogue unexpectedly modified"
    out={"checked_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode":"READ_ONLY_ISOLATED_NO_PRODUCTION_DATA",
        "evidence_method":"FRESH_LIVE_HTTP_GET_WITH_INDIVIDUAL_DETAILS_WHEN_GEO_POSSIBLE",
        "total_configured_sources":len(by),"sources_requested":[a.source],
        "sources":[result]}
    Path(a.out).write_text(json.dumps(out,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    # Report captures errors; return nonzero for an incomplete listing/partial
    # detail scan so CI never publishes a new history state.
    if result["state"]!="listing_extracted" or not result["list_complete"]:
        raise SystemExit("Source failed: "+a.source)

if __name__=="__main__":main()
