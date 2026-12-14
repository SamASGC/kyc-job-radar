#!/usr/bin/env python3
"""Read-only full job auditing of regulator-sourced employer portals.

Both legal entities are independent from the 339 original catalog, and are
NOT automatically promoted to active alerts unless official listing, job
identity, jobs-by-country and relevant role details verify in production.
"""
import argparse,datetime as dt,json
from pathlib import Path
from live_external_generic import audit_config
from regulator50_inventory import reconciled
from two_lane_alert_preview import triage

SOURCES={
 "reg50-nomupay-europe":{
   "id":"reg50-nomupay-europe","name":"NomuPay / UAB NomuPay Europe",
   "route":["personio","nomupay.jobs.personio.com",""],
   "careers_url":"https://nomupay.jobs.personio.com/",
   "regulatory_reference":"https://www.lb.lt/en/sfi-financial-market-participants//uab-nomupay-europe",
   "review_undated":True,
 },
 "reg50-mifinity-malta":{
   "id":"reg50-mifinity-malta","name":"MiFinity Malta Limited",
   "route":["site_jobs","mifinity.com","^/career/[a-z0-9-]+/?$"],
   "job_pattern":"^/career/[a-z0-9-]+/?$",
   "careers_url":"https://mifinity.com/careers/",
   "default_location":"Malta/UK/Ireland (confirm EACH listing)",
   "regulatory_reference":"https://fsr.mfsa.mt/Licences/",
   "review_undated":True,
 },
}

def audit_current(source):
    """One current independently reconciled inventory, no historical floor.

    Always return a failed receipt if a parser, policy or consistency check
    fails, including failures before the underlying Board listing starts.
    """
    sid=source["id"]
    try:
        role,ok=audit_config(source)
        verified=ok is True and reconciled(sid,role)
        if not isinstance(role,dict) or role.get("source_id")!=sid:
            raise ValueError("Mismatched regulator50 audit identity")
        if not verified:
            role=dict(role,state="listing_failed",list_complete=False)
            role["errors"]=list(role.get("errors") or [])+["Current regulator50 inventory or role evidence incomplete"]
    except Exception as exc:
        verified=False
        role={"source_id":sid,"employer":source["name"],"state":"listing_failed","list_complete":False,
              "total_listed":None,"relevant_leads":None,"audited":[],"warnings":[],
              "listing_role_keys":[],"listing_untrackable_count":0,"unverified_in_scope":0,
              "errors":[type(exc).__name__+": "+str(exc)[:220]]}
    return role,verified

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",required=True,choices=tuple(SOURCES))
    p.add_argument("--minutes",type=int,default=4)
    p.add_argument("--out",required=True)
    a=p.parse_args()
    from pathlib import Path
    data=json.loads(Path("experiments/aml339/regulator50_external_candidates.json").read_text(encoding="utf-8"))
    originals={c["id"]:c for c in data["candidates"]}
    assert a.source in originals
    assert originals[a.source]["careers_url"]==SOURCES[a.source]["careers_url"]
    if a.minutes!=4:raise ValueError("Regulator50 current-inventory audit uses the reviewed four-minute bound")
    role,verified=audit_current(SOURCES[a.source])
    for row in role.get("audited",[]):
       item,reason=triage(a.source,row)
       print("REG50_EVALUATED_JOB",json.dumps({
          "source":a.source,"title":row.get("title"),"url":row.get("url"),
          "location":row.get("location"),
          "evaluation":row.get("evaluation"),
          "lane":item["lane"] if item else None,"reason":reason
       },ensure_ascii=False)[:2800],flush=True)
    envelope={
       "checked_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
       "mode":"READ_ONLY_ISOLATED_NO_PRODUCTION_DATA",
       "source_registry":"regulated_employer_sidecar_v2",
       "verified":verified,
       "original_catalog_sources":339,
       "total_configured_sources":339,
       "sources_requested":[a.source],
       "sources":[role],
    }
    Path(a.out).write_text(json.dumps(envelope,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("REG50_LIVE_SOURCE",json.dumps({
        "id":a.source,
        "verified":verified,
        "state":role.get("state"),"list_complete":role.get("list_complete"),
        "total_listed":role.get("total_listed"),
        "title_matched":role.get("relevant_leads"),
        "roles_checked":len(role.get("audited",[])),
        "unverified_in_scope":role.get("unverified_in_scope"),
        "errors":role.get("errors"),"warnings":role.get("warnings")
    },ensure_ascii=False),flush=True)
    if not verified:raise SystemExit("Current regulator50 inventory NOT fully verified: "+a.source)

if __name__=="__main__":main()
