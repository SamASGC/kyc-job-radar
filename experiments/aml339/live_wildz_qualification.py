"""One-shot reviewed Wildz Group qualification; never a production receipt."""
import argparse,json,re,time,os
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from urllib import request
from unittest.mock import patch
from hourly_http_guard import Guard,load,save,now,parse_time,PausedHost
import live_external_generic as generic

HOST="careers.wildz.group"
BASE="https://"+HOST
ROW={"id":"external-wildz-group","name":"Wildz Group","careers_url":BASE+"/jobs","route":["teamtailor",HOST,""]}
UA="AML339-source-audit/1.0"
def allowed(url,data=None):
    raw=url.full_url if hasattr(url,"full_url") else str(url)
    u=urlsplit(raw)
    if (u.scheme!="https" or u.netloc!=HOST or u.fragment or data is not None
        or getattr(url,"data",None) is not None or
        (hasattr(url,"get_method") and url.get_method()!="GET")):
        return False
    if u.path in ("/robots.txt","/sitemap"):return not u.query
    if u.path in ("/jobs","/jobs/"):return not u.query or bool(re.fullmatch(r"page=[1-9][0-9]*",u.query))
    return not u.query and bool(re.fullmatch(r"/jobs/[0-9]+-[a-z0-9-]+(?:/applications/new)?/?",u.path))

def qualify(prior,receipt):
    pauses=load(prior)
    guard=Guard(pauses,receipt,set(),False)
    save(receipt,{})
    calls=[];policy=None;last=None;failed=None
    original=request.OpenerDirector.open
    def restricted(opener,url,data=None,*args,**kwargs):
        nonlocal last,policy,failed
        if failed is not None:raise PermissionError('No retry after failed request') from failed
        raw=url.full_url if hasattr(url,"full_url") else str(url)
        if not allowed(url,data):
            failed=PermissionError("Outside reviewed Wildz Group GET scope");raise failed
        if len(calls)>=16:
            failed=PermissionError("Wildz Group request budget exhausted");raise failed
        if raw!=BASE+"/robots.txt":
            if policy is None:
                failed=PermissionError("No reviewed robots policy");raise failed
            ua=url.get_header("User-agent",UA) if hasattr(url,"get_header") else UA
            if not policy.can_fetch(ua,raw) or policy.crawl_delay(ua) or policy.request_rate(ua):
                failed=PermissionError("Robots restriction");raise failed
        if last is not None:time.sleep(max(0,2-(time.monotonic()-last)))
        last=time.monotonic();calls.append(raw)
        try:return guard.request(lambda u,*a,**k:original(opener,u,*a,**k),url,data,*args,**kwargs)
        except Exception as exc:
            failed=exc
            raise
    result=None;verified=False;error=None
    try:
        if HOST in pauses and parse_time(pauses[HOST]["until"])>now():raise PausedHost("Provider cooldown active: "+HOST)
        with patch.object(request.OpenerDirector,"open",restricted):
            with request.urlopen(request.Request(BASE+"/robots.txt",headers={"User-Agent":UA}),timeout=15) as response:
                raw=response.read(65537)
                if response.url!=BASE+"/robots.txt":raise PermissionError("Unexpected robots redirect")
            if len(raw)>65536:raise ValueError("Oversized robots policy")
            text=raw.decode("utf-8","replace")
            if not re.search(r"(?im)^\s*user-agent\s*:",text):raise ValueError("Unreadable robots policy")
            policy=RobotFileParser();policy.parse(text.splitlines())
            # Reuse the already fetched robots policy in the shared auditor.
            read=generic.read_page
            with patch.object(generic,"read_page",side_effect=lambda u: text if u==BASE+"/robots.txt" else read(u)):
                result,verified=generic.audit_teamtailor_reviewed(ROW)
            if failed is not None:
                verified=False;error=type(failed).__name__+": "+str(failed)[:300]
    except Exception as exc:error=type(exc).__name__+": "+str(exc)[:300]
    return {"schema":"aml339_wildz_qualification_v1","checked_at_utc":now().isoformat(),
            "id":ROW["id"],"verified":bool(verified),"production_admitted":False,
            "request_count":len(calls),"requests":calls,"error":error,"evidence":result}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--prior",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if os.environ.get('GITHUB_RUN_ATTEMPT')!='1' or a.out.exists() or a.receipt.exists():
        raise ValueError('One-shot qualification only')
    result=qualify(a.prior,a.receipt)
    a.out.write_text(json.dumps(result,indent=2)+"\n")
    print("WILDZ_QUALIFICATION",json.dumps({k:v for k,v in result.items() if k!="evidence"}),flush=True)
    if not result["verified"]:raise SystemExit("Wildz Group not independently qualified")
