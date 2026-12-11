"""Offline review of a verified archived ESMA research snapshot.
No regulator or employer requests. Exact identity matching, plus distinct group-review flags.
"""
import argparse, datetime as dt, json
from collections import Counter
from pathlib import Path
from scripts.aml339_research_preflight import ROOT, build, read, assess

SNAPSHOT_SHA = "b2c5bffdf15cfec867a2c2677fb8d1f6809afe4ea5ceba76eb2aaab6cdb1cb25"
BATCHES = ("wave21_regulatory_candidates.json", "wave22_estonia_candidates.json", "wave23_lithuania_candidates.json")
# Explicit identity mappings, not generic legal-suffix stripping.
ALIASES = {
    "Lightyear Europe AS": ["lightyear"],
    "AS LHV Pank": ["lhv-ee"],
    "Lightspark Payments Europe AS": ["Lightspark", "Striga", "Striga Technology"],
    "Zillion Bits Limited": ["ZBX", "Zillion Bits Ltd"],
    "PROSEGUR CUSTODIA DE ACTIVOS DIGITALES S.L.U.": ["Prosegur Custodia de Activos Digitales SL", "Prosegur Crypto"],
    "Nuvei Liquidity UAB": ["Nuvei", "Simplex"],
}
GROUP_REVIEW = {
    "UAB BLUE EMI LT": "checkout-com",
    "Calamatta Cuschieri Investment Services Limited": "Moneybase",
    "Socios Europe Services Limited": "Chiliz",
}
def validate_snapshot(doc):
    if (doc.get("schema")!="aml339_esma_research_snapshot_v1" or doc.get("sha256")!=SNAPSHOT_SHA
        or doc.get("rows")!=430 or doc.get("target_rows")!=54 or doc.get("target_groups")!=54):
        raise ValueError("Unexpected archived snapshot")
    rows=doc["results"]
    if len(rows)!=54 or len({r["candidate"]["id"] for r in rows})!=54:
        raise ValueError("Incomplete or duplicate archived identities")
    if Counter(r["candidate"]["country"] for r in rows)!=Counter({"MT":24,"ES":19,"LT":8,"EE":3}):
        raise ValueError("Unexpected country distribution")
    return rows

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--snapshot",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    doc=read(a.snapshot)
    rows=validate_snapshot(doc)
    index,stats=build(ROOT)
    for name in BATCHES:
        path=ROOT/"docs/aml339"/name
        for row in read(path)["candidates"]:
            index.add(row,"research",str(path.relative_to(ROOT)))
    pauses=read(ROOT/"data/aml339_http_cooldowns.json")["hosts"]
    stamp=dt.datetime.now(dt.timezone.utc)
    result=[]
    for old in rows:
        c=dict(old["candidate"])
        c["aliases"]=sorted(set(c.get("aliases",[])+ALIASES.get(c["name"],[])))
        item=assess(c,index,pauses,stamp)
        item["previous_status"]=old["status"]
        item["group_review"]=GROUP_REVIEW.get(c["name"])
        if item["group_review"]:
            item["qualification_hold"]="group_coverage_requires_evidence"
        elif c.get("state")!="no_end_reported" or c.get("identity_review_required"):
            item["qualification_hold"]="regulatory_identity_or_end_date_review"
        else:
            item["qualification_hold"]=None
        result.append(item)
    report={"schema":"aml339_esma_offline_reindex_v1","snapshot_sha256":SNAPSHOT_SHA,
            "indexed_regulatory_batches":list(BATCHES),"checked_at":stamp.isoformat(),
            "network_requests":0,"admissions":0,"target_groups":len(result),
            "dispositions":dict(Counter(r["status"] for r in result)),
            "changed_dispositions":sum(r["status"]!=r["previous_status"] for r in result),
            "explicit_holds":sum(bool(r["qualification_hold"]) for r in result),"results":result}
    a.out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    print("ESMA_REINDEX",json.dumps({k:v for k,v in report.items() if k!="results"}))
    for r in result:
        if r["status"]!=r["previous_status"] or r["qualification_hold"]:
            print("ESMA_REINDEX_CHANGE",json.dumps({"name":r["candidate"]["name"],"from":r["previous_status"],"to":r["status"],"hold":r["qualification_hold"]}))
if __name__=="__main__":main()
