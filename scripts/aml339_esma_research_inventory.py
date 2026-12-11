#!/usr/bin/env python3
"""Read-only ESMA CASP candidate inventory, not a licence determination or admission."""
import csv
import datetime as dt
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from urllib.request import Request, build_opener
from scripts.aml339_regulatory_payload_probe import SOURCES, allowed, OfficialRedirect, describe_csv
from scripts.aml339_research_preflight import ROOT, build, read, assess

TARGET = {"LT", "EE", "MT", "ES"}
FIELDS = {"ae_homeMemberState", "ae_lei_name", "ae_lei", "ae_commercial_name",
          "ae_website", "ac_authorisationNotificationDate", "ac_authorisationEndDate",
          "ac_legal_basis", "ac_lastupdate", "ae_competentAuthority"}
LEI = re.compile(r"[A-Z0-9]{20}")

def inventory(raw):
    shape = describe_csv(raw)
    if not FIELDS <= set(shape["columns"]):
        raise ValueError("Required ESMA fields missing")
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter=shape["delimiter"], strict=True)
    by_country = Counter()
    groups = defaultdict(list)
    target_rows = 0
    for i, row in enumerate(rows, 1):
        if not any((v or "").strip() for v in row.values()):
            continue
        country = row["ae_homeMemberState"].strip().upper()
        by_country[country] += 1
        if country not in TARGET:
            continue
        target_rows += 1
        name = row["ae_lei_name"].strip()
        lei = row["ae_lei"].strip().upper()
        if not name or not LEI.fullmatch(lei):
            # Keep each uncertain identity separate. No fuzzy merging.
            key = (country, "unresolved-row-" + str(i))
        else:
            key = (country, lei)
        groups[key].append({k: row[k].strip() for k in FIELDS})
    if sum(by_country.values()) != shape["rows"] or not target_rows:
        raise ValueError("Row count mismatch or no target country records")
    candidates = []
    for (country, key), records in sorted(groups.items()):
        names = sorted({r["ae_lei_name"] for r in records if r["ae_lei_name"]})
        brands = sorted({r["ae_commercial_name"] for r in records if r["ae_commercial_name"]})
        ends = sorted({r["ac_authorisationEndDate"] for r in records})
        state = ("no_end_reported" if ends == [""] else
                 "mixed_end_date_records_review" if "" in ends else "end_date_reported_review")
        candidates.append({"id":"esma-" + country.lower() + "-" + key.lower(),
                           "country":country, "lei":key if LEI.fullmatch(key) else None,
                           "name":names[0] if names else brands[0] if brands else key,
                           "aliases":sorted(set(names+brands)),
                           "websites":sorted({r["ae_website"] for r in records if r["ae_website"]}),
                           "authorisation_dates":sorted({r["ac_authorisationNotificationDate"] for r in records}),
                           "end_dates":ends,"legal_basis":sorted({r["ac_legal_basis"] for r in records}),
                           "authority":sorted({r["ae_competentAuthority"] for r in records}),
                           "state":state,"record_count":len(records),
                           "identity_review_required":not LEI.fullmatch(key) or len(names)!=1})
    return {"rows":shape["rows"],"country_rows":dict(sorted(by_country.items())),
            "target_rows":target_rows,"target_groups":len(candidates),"candidates":candidates}

def main():
    url, limit = SOURCES["esma_casp"]
    req = Request(url, headers={"User-Agent":"AML339 regulatory research/1.0","Accept":"text/csv"})
    with build_opener(OfficialRedirect).open(req, timeout=30) as resp:
        if not allowed(resp.geturl()) or resp.status!=200: raise ValueError("Unvalidated download")
        raw=resp.read(limit+1)
        if len(raw)>limit: raise ValueError("Payload size exceeded")
        modified=resp.headers.get("Last-Modified")
    doc=inventory(raw)
    index, stats=build(ROOT)
    prior_paths=("docs/aml339/wave21_regulatory_candidates.json",
                 "docs/aml339/wave22_estonia_candidates.json",
                 "docs/aml339/wave23_lithuania_candidates.json")
    indexed=[]
    for rel in prior_paths:
        path=ROOT/rel
        if path.exists():
            for row in read(path)["candidates"]: index.add(row,"research",rel)
            indexed.append(rel)
    pauses=read(ROOT/"data/aml339_http_cooldowns.json")["hosts"]
    now=dt.datetime.now(dt.timezone.utc)
    results=[assess(c,index,pauses,now) for c in doc["candidates"]]
    report={"schema":"aml339_esma_research_snapshot_v1","source":url,"last_modified":modified,
            "sha256":hashlib.sha256(raw).hexdigest(),"checked_at":now.isoformat(),
            "rows":doc["rows"],"country_rows":doc["country_rows"],"target_rows":doc["target_rows"],
            "target_groups":doc["target_groups"],"state_counts":dict(Counter(c["state"] for c in doc["candidates"])),
            "identity_review_count":sum(c["identity_review_required"] for c in doc["candidates"]),
            "indexed_prior_batches":indexed,"missing_prior_batches":[x for x in prior_paths if x not in indexed],
            "dispositions":dict(Counter(r["status"] for r in results)), "admissions":0,"results":results}
    with open("esma_research_snapshot.json","w",encoding="utf-8") as f: json.dump(report,f,indent=2,ensure_ascii=False)
    print("ESMA_INVENTORY",json.dumps({k:v for k,v in report.items() if k!="results"}))
    for r in results:
        c=r["candidate"]
        print("ESMA_LEAD",json.dumps({"name":c["name"],"aliases":c["aliases"],"country":c["country"],"status":r["status"],"state":c["state"],"legal_basis":c["legal_basis"],"identity_review_required":c["identity_review_required"]},ensure_ascii=False))
if __name__=="__main__": main()
