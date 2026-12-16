#!/usr/bin/env python3
"""Read-only expansion backlog: 200 pinned regulatory records plus reviewed leads.

An exact queue match is discovery evidence, not an automatic duplicate merge,
a licence check, a live qualification, or permission to access a portal.
"""
import argparse,datetime as dt,json,re,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.aml339_research_preflight import DISCOVERY_QUEUES,build,discovery_rows,combined_pauses,active_pause,urlkey,routekey,identities,read

TARGET_COUNTRIES={"LT","EE","MT","ES"}
UTC=dt.timezone.utc
DISCOVERY_ORIGINS={f"experiments/aml339/{name}" for name in DISCOVERY_QUEUES}

def is_hold(decision):
    return bool(re.search(r"\bhold\b|access.review|robots|no.retry|suspend|failed.qualification",
                          str(decision or "").replace("_"," "),re.I))

def discovery_only(match):
    """Pinned discovery without a recorded decision is not a prior audit."""
    return (match["category"]=="research" and match["origin"] in DISCOVERY_ORIGINS
            and not match.get("decision"))

def previous_matches(row,origin,index):
    # Exclude only the candidate's own discovery/review entry, not active
    # identity evidence derived from it, or other reviews of the same employer.
    return [m for m in index.matches(row) if not
            (m["category"]=="research" and m["origin"]==origin and m["id"]==row["id"])]

def classify(row,origin,index,pauses,now):
    if not isinstance(row.get("id"),str) or not identities(row):
        raise ValueError("Missing discovery identity")
    hits=previous_matches(row,origin,index)
    discovery=[m for m in hits if discovery_only(m)]
    substantive=[m for m in hits if not discovery_only(m)]
    categories={m["category"] for m in substantive}
    hold=active_pause(row,pauses,now)
    earlier=[m for m in substantive if m["category"]=="research" and is_hold(m.get("decision"))]
    if "active" in categories:status="already_primary"
    elif "manual" in categories:status="already_complementary"
    elif hold:status="provider_or_host_hold"
    elif earlier:status="prior_hold_review_required"
    elif is_hold(row.get("decision")):status="current_review_hold"
    elif "original" in categories:status="original_catalog_review_required"
    elif "research" in categories:status="prior_research_review_required"
    elif urlkey(row.get("careers_url")) and routekey(row):status="review_board_and_identity"
    elif urlkey(row.get("careers_url")):status="review_official_board_route"
    else:status="locate_official_board"
    return {"id":row["id"],"name":row.get("name") or row.get("legal_name") or row["id"],
            "country":row.get("country"),"origin":origin,
            "target_country":row.get("country") in TARGET_COUNTRIES,"status":status,
            "careers_url":row.get("careers_url"),"provider_hold":hold,
            "historical_holds":earlier,"matches":hits,"discovery_matches":discovery,
            "prior_research_matches":[m for m in substantive if m["category"]=="research"],
            "current_review_decision":row.get("decision"),
            "network_authorised":False,"qualification_verified":False,"admitted":False}

def backlog(rows,index,pauses,now):
    if now.tzinfo is None:raise ValueError("Timezone required")
    keys=[(origin,row["id"]) for row,origin in rows]
    if len(keys)!=len(set(keys)):raise ValueError("Duplicate discovery row")
    out=[classify(row,origin,index,pauses,now) for row,origin in rows]
    counts=lambda r:dict(sorted(Counter(x["status"] for x in r).items()))
    # Rank only the next *research* work, never an actual provider request.
    rank={"review_board_and_identity":0,"review_official_board_route":1,
          "locate_official_board":2,"original_catalog_review_required":3,
          "prior_research_review_required":4,"prior_hold_review_required":5,"current_review_hold":5,
          "provider_or_host_hold":6,"already_complementary":7,"already_primary":8}
    out.sort(key=lambda r:(not r["target_country"],rank[r["status"]],r["name"].casefold(),r["origin"],r["id"]))
    return {"schema":"aml339_expansion_backlog_v1","checked_at":now.isoformat(),
            "records":len(out),"target_country_records":sum(r["target_country"] for r in out),
            "dispositions":counts(out),"target_dispositions":counts([r for r in out if r["target_country"]]),
            "network_requests":0,"admissions":0,"results":out,
            "limitations":"Records, not distinct legal entities. Exact matches are evidence to review; no fuzzy merger. Historical queue licence and careers flags may be stale. Historical holds remain visible even if a different match establishes active status. No candidate is cleared for network or production admission."}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--reviews",type=Path,action="append",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    idx,stats=build(ROOT)
    rows=list(discovery_rows(ROOT))
    reviewed=[]
    origins=set()
    for path in a.reviews:
        origin=str(path.resolve().relative_to(ROOT))
        if origin in origins:raise ValueError("Duplicate review file")
        origins.add(origin)
        reviews=read(path)["reviews"]
        if not isinstance(reviews,list) or not 1<=len(reviews)<=50 or len({r["id"] for r in reviews})!=len(reviews):
            raise ValueError("Invalid reviewed expansion batch")
        reviewed.extend((r,origin) for r in reviews)
    now=dt.datetime.now(UTC)
    result=backlog(rows+reviewed,idx,combined_pauses(ROOT),now)
    result["index"]=stats
    result["pinned_discovery_records"]=len(rows)
    result["reviewed_records"]=len(reviewed)
    result["review_files"]=sorted(origins)
    a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print("EXPANSION_BACKLOG",json.dumps({k:v for k,v in result.items() if k!="results"},ensure_ascii=False),flush=True)

if __name__=="__main__":main()
