#!/usr/bin/env python3
"""Compare reviewed regulator rosters offline. Never infer authorisation dates."""
import argparse
import datetime as dt
import json
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA="aml339_regulator_roster_v1"
COVERAGE="national_ordinary_PI_and_EMI_only"
ROOTS={
    "PI":"/en/payment-services/payment-services/payment-institutions/estonian-payment-institutions",
    "EMI":"/en/payment-services/payment-services/e-money-institutions/estonian-e-money-institutions",
}

def official_path(url):
    u=urlsplit(url)
    if (u.scheme!="https" or u.netloc not in ("fi.ee","www.fi.ee")
            or u.query or u.fragment or "%" in u.path or ".." in u.path.split("/")):
        raise ValueError("Invalid regulator record URL")
    return u.path.rstrip("/")

def validate(doc):
    if (doc.get("schema")!=SCHEMA or doc.get("country")!="EE"
            or doc.get("coverage")!=COVERAGE or doc.get("complete") is not True
            or doc.get("method")!="manually_reviewed_official_category_pages"):
        raise ValueError("Incomplete or incompatible roster")
    date=dt.date.fromisoformat(doc["observed_on"])
    groups=doc["categories"]
    if len(groups)!=2 or {x["type"] for x in groups}!=set(ROOTS):
        raise ValueError("Both national categories required exactly once")
    rows={}
    for group in groups:
        typ=group["type"]
        root=ROOTS[typ]
        if official_path(group["source"])!=root:
            raise ValueError("Wrong official category")
        entries=group["entries"]
        if not isinstance(entries,list) or not 1<=len(entries)<=500:
            raise ValueError("Empty or invalid category requires manual review")
        for r in entries:
            path=official_path(r["detail_url"])
            if not path.startswith(root+"/") or "/" in path[len(root)+1:] or not path[len(root)+1:]:
                raise ValueError("Record outside its category")
            if not isinstance(r["name"],str) or not r["name"].strip():
                raise ValueError("Missing legal name")
            stamp=dt.datetime.strptime(r["last_changed"],"%Y-%m-%d %H:%M")
            if stamp.date()>date:raise ValueError("Future register metadata")
            key=(typ,path)
            if key in rows:raise ValueError("Duplicate record URL")
            rows[key]={"type":typ,"name":r["name"],"detail_url":r["detail_url"],"last_changed":r["last_changed"]}
    return date,rows

def compare(previous,current):
    before,a=validate(previous)
    after,b=validate(current)
    if after<before:raise ValueError("Out-of-order snapshots")
    added=[b[k] for k in sorted(b.keys()-a.keys())]
    missing=[a[k] for k in sorted(a.keys()-b.keys())]
    changes=[]
    for k in sorted(a.keys() & b.keys()):
        fields=[f for f in ("name","last_changed") if a[k][f]!=b[k][f]]
        if fields:changes.append({"fields":fields,"before":a[k],"after":b[k]})
    return {"schema":"aml339_regulatory_roster_diff_v1","country":"EE",
            "previous_observed_on":before.isoformat(),"current_observed_on":after.isoformat(),
            "added_record_candidates":added,"missing_record_candidates":missing,
            "changed_records":changes,"unchanged_records":len(a.keys()&b.keys())-len(changes),
            "confirmed_new_licences":[],"confirmed_withdrawals":[],"admissions":0,
            "note":"Record changes only. Verify legal identity and national decision before claiming a new or withdrawn licence."}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--previous",type=Path,required=True)
    p.add_argument("--current",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    result=compare(json.loads(a.previous.read_text()),json.loads(a.current.read_text()))
    a.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    print("REGULATORY_ROSTER_DIFF",json.dumps(result,ensure_ascii=False))

if __name__=="__main__":main()
