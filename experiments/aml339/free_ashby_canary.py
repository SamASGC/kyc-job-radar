#!/usr/bin/env python3
"""One-shot, read-only qualification of documented public Ashby job boards.

No enrollment, scheduling, posting, or writes to production state.
Only listed public job records; no application form submission.
"""
import argparse
import json
import re
import urllib.request as ur
from pathlib import Path
from urllib.parse import urlsplit
from live_e2e18_full import audit_one
from amlradar.sources import Board

BOARDS={"capimoney":"Capi Money","finary":"Finary","dourolabs.xyz":"Douro Labs","smarkets":"Smarkets"}
ORIGINAL_IDS={"capimoney":"capimoney","finary":"finary","dourolabs.xyz":"dourolabs"}
ALLOWED={"api.ashbyhq.com","jobs.ashbyhq.com"}
UUID=re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",re.I)

def job_key(url,slug):
    u=urlsplit(str(url or ""))
    parts=u.path.strip("/").split("/")
    if (u.scheme!="https" or u.netloc!="jobs.ashbyhq.com"
        or len(parts)!=2 or parts[0].casefold()!=slug.casefold()
        or not UUID.fullmatch(parts[1])):
        return None
    return parts[1].lower()

def public_keys(payload,slug):
    if not isinstance(payload,dict) or str(payload.get("apiVersion"))!="1" or not isinstance(payload.get("jobs"),list):
        raise ValueError("Unexpected public API contract")
    keys=set()
    for row in payload["jobs"]:
        if not isinstance(row,dict) or type(row.get("isListed")) is not bool:
            raise ValueError("Missing explicit listing status")
        if not row["isListed"]:continue
        k=job_key(row.get("jobUrl"),slug)
        if not k or k in keys or not str(row.get("title","")).strip():
            raise ValueError("Invalid or duplicate listed identity")
        keys.add(k)
    if not keys:raise ValueError("No positive public listing evidence")
    return keys

def self_test():
    slug="doit"
    url="https://jobs.ashbyhq.com/doit/593969cc-c034-4718-b24d-0825ee0a596f"
    r={"jobUrl":url,"isListed":True,"title":"Test"}
    assert public_keys({"apiVersion":"1","jobs":[r]},slug)=={url.rsplit("/",1)[1]}
    for jobs in ([r,r],[dict(r,isListed=False)],[dict(r,jobUrl=url.replace("doit/","other/"))],[dict(r,isListed=None)]):
        try:public_keys({"apiVersion":"1","jobs":jobs},slug)
        except ValueError:pass
        else:raise AssertionError("Invalid public listing accepted")

def source_row(slug):
    catalog=json.loads(Path("fuentes.json").read_text())["sources"]
    if len(catalog)!=339 or len({r["id"] for r in catalog})!=339:
        raise ValueError("Original inventory mismatch")
    route=["ashby","api.ashbyhq.com",slug]
    matches=[r for r in catalog if [str(x).casefold() for x in r.get("route",[])]==route]
    if len(matches)>1:raise ValueError("Duplicate original route")
    if len(matches)==1 and matches[0]["id"]==ORIGINAL_IDS[slug]:return matches[0]
    if slug=="smarkets" and not matches:
        if any("smarkets" in (str(r.get("id",""))+" "+str(r.get("name",""))).casefold() for r in catalog):
            raise ValueError("Existing original employer identity requires review")
        return {"id":"external-smarkets","name":"Smarkets","careers_url":"https://jobs.ashbyhq.com/smarkets","route":route}
    raise ValueError("Exact original source identity not proven")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--source",choices=BOARDS,required=True)
    p.add_argument("--active",type=Path,required=True)
    a=p.parse_args()
    self_test()
    source=source_row(a.source)
    active=json.loads(a.active.read_text())
    if any(x["id"]==source["id"] or x["id"]==a.source for x in active["sources"]):
        raise ValueError("Already configured; do not duplicate")
    # Keep any redirect or unexpected HTTP method outside this audit's scope.
    # The outer production HTTP guard still handles existing cooldowns and 429s.
    original_open=ur.OpenerDirector.open
    def allowed_open(self,url,*args,**kw):
        raw=url.full_url if hasattr(url,"full_url") else str(url)
        u=urlsplit(raw)
        method=url.get_method() if hasattr(url,"get_method") else "GET"
        data=kw.get("data") if "data" in kw else (args[0] if args else None)
        if u.scheme!="https" or u.netloc not in ALLOWED or method not in ("GET","HEAD") or data is not None:
            raise ValueError("Outside approved public read-only Ashby audit")
        return original_open(self,url,*args,**kw)
    ur.OpenerDirector.open=allowed_open
    original_listing=Board.listing
    try:
        endpoint="https://api.ashbyhq.com/posting-api/job-board/"+a.source
        with ur.urlopen(ur.Request(endpoint,headers={"User-Agent":"AML339 source qualification/1.0","Accept":"application/json"}),timeout=15) as response:
            data=response.read(5_000_001)
        if len(data)>5_000_000:raise ValueError("Public listing truncated")
        expected=public_keys(json.loads(data),a.source)
        def checked(board):
            jobs=original_listing(board)
            keys=[job_key(j.get("url"),a.source) for j in jobs]
            if None in keys or len(keys)!=len(set(keys)) or set(keys)!=expected:
                raise ValueError("Existing extractor differs from public listed job identities")
            return jobs
        Board.listing=checked
        result=audit_one(source,minutes=4)
    finally:
        Board.listing=original_listing
        ur.OpenerDirector.open=original_open
    n=result.get("total_listed")
    ok=(result.get("state")=="listing_extracted" and result.get("list_complete") is True
        and n==len(expected) and result.get("relevant_leads")==len(result.get("audited",[]))
        and result.get("unverified_in_scope")==0 and result.get("listing_untrackable_count")==0
        and len(result.get("listing_role_keys",[]))==n)
    summary={"mode":"RESEARCH_ONLY_NO_ENROLLMENT","source":source["id"],"board":a.source,
             "verified_technical":ok,"public_listed":len(expected),"extractor_listed":n,
             "matched":result.get("relevant_leads"),"unverified":result.get("unverified_in_scope"),
             "errors":result.get("errors",[]),"permission_and_identity_review_required":True}
    a.out.write_text(json.dumps(summary,indent=2)+"\n")
    print("FREE_ASHBY_CANARY",json.dumps(summary),flush=True)
    if not ok:raise SystemExit("Full audit not proven")

if __name__=="__main__":main()
