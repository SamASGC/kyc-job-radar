"""Offline shadow-only Greenhouse selection analysis.

The caller supplies an expanded listing and the original extractor's rows from
that same response. Never skip a real detail, grant coverage, or perform HTTP.
"""
import copy,re
from greenhouse_content_proof import index
from two_lane_alert_preview import PURPOSE,PRIMARY,SECONDARY,listing_identity,canonical_url

MAX_REVIEW_LEADS=10

LANGUAGE_CLAUSE=re.compile(r"^(?:[-•]\s*)?(?:fluent\s+(?:in\s+)?(?:Maltese|Lithuanian|Estonian|Latvian|German|Dutch|Italian|Polish|Portuguese|Russian|Swedish|Finnish|Danish)\s+(?:is\s+)?required|(?:Maltese|Lithuanian|Estonian|Latvian|German|Dutch|Italian|Polish|Portuguese|Russian|Swedish|Finnish|Danish)\s+fluency\s+(?:is\s+)?required)[.!]?$",re.I)

def exact_language_clauses(description,sections):
    """Complete standalone mandatory clauses, not a match of category alone."""
    return frozenset(" ".join(line.strip().lstrip("-• ").rstrip(".!").split()).casefold()
                     for mode,line in sections(description)
                     if mode=="requirements" and LANGUAGE_CLAUSE.fullmatch(line.strip()))

def shadow_screen(payload,board,original_jobs,*,candidate,evaluate,geography,sections,plain,flagged=None,clause_evidence=None,review_leads=None,source_id=None):
    raw=index(payload,board,require_content=True)
    real={str(k):v for k,v in raw.items() if v["internal_job_id"] is not None}
    ids=[str(j.get("id")) for j in original_jobs]
    if len(set(ids))!=len(ids) or set(ids)!=set(real):
        raise ValueError("Original parser and expanded real job-post inventory disagree")
    counts={"listing_rows":len(original_jobs),"baseline_selected":0,"baseline_selected_possible_geo":0,
            "expanded_only_candidates":0,"expanded_only_possible_geo":0,
            "exact_mandatory_language_shadow":0,"review_eligible":0,"review_retained":0}
    # These are narrow *shadow signals*, not a production decision or waiver of
    # another eligibility rule. An independent detail may disagree with them.
    pending=[]
    outside={"outside_scope","excluded_barcelona"}
    for j in original_jobs:
        entry=real[str(j["id"])]
        if " ".join(str(j.get("title","")).split()).casefold()!=" ".join(entry["title"].split()).casefold():
            raise ValueError("Listing title disagreement")
        baseline=bool(candidate(j))
        possible=geography(j.get("location")) not in outside
        counts["baseline_selected"]+=int(baseline)
        counts["baseline_selected_possible_geo"]+=int(baseline and possible)
        expanded=copy.deepcopy(j)
        expanded["description"]=plain(entry["content"])
        new=bool(candidate(expanded))
        counts["expanded_only_candidates"]+=int(new and not baseline)
        counts["expanded_only_possible_geo"]+=int(new and not baseline and possible)
        if new and not baseline and possible and review_leads is not None:
            ev=evaluate(expanded,False)
            duties=set(ev.get("explicit_duties") or [])&PURPOSE
            url=entry["absolute_url"]
            identity=listing_identity(source_id or board,j)
            if (duties and not ev.get("barriers") and ev.get("geography") in ("target","swiss_future")
                    and identity and canonical_url(j.get("url"))==canonical_url(url)):
                pending.append({"listing_key":identity,"title":entry["title"],
                    "url":url,"listing_location":entry["location"]["name"],
                    "listing_duty_signals":sorted(duties),
                    "status":"listing_only_pending_individual_verification",
                    "application_verified":False,"original_posting_date":None,
                    "publication_status":"unverified","new_vacancy_verified":False})
        if baseline and possible:
            ev=evaluate(expanded,False)
            clauses=exact_language_clauses(expanded["description"],sections)
            if clauses and "Idioma adicional obligatorio no acreditado" in ev.get("barriers",[]):
                counts["exact_mandatory_language_shadow"]+=1
                if flagged is not None:flagged.add(str(j["id"]))
                if clause_evidence is not None:clause_evidence[str(j["id"])]=clauses
    if review_leads is not None:
        pending.sort(key=lambda x:(-len(set(x["listing_duty_signals"])&PRIMARY),
            -len(set(x["listing_duty_signals"])&SECONDARY),x["listing_key"]))
        counts["review_eligible"]=len(pending)
        review_leads.extend(pending[:MAX_REVIEW_LEADS])
        counts["review_retained"]=min(len(pending),MAX_REVIEW_LEADS)
    return {"schema":"aml339_greenhouse_shadow_screen_v1",**counts,
            "baseline_minimum_distinct_requests":1+2*counts["baseline_selected_possible_geo"],
            "hypothetical_requests_avoided_if_independently_approved":2*counts["exact_mandatory_language_shadow"],
            "network_requests":0,"production_skips":0,"production_verified":False,
            "limitations":"Conditional estimate only; individual first publication, role identity, requirements and application evidence remain mandatory in production. Expanded-only leads can increase request demand."}
