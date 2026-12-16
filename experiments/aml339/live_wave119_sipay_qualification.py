"""Exact Sipay qualification and reusable guarded board audit. Run under hourly_http_guard."""
import argparse, datetime as dt, json, re, time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
import urllib.request as ur

HOST="sipay-plus-sl.factorial.es"
BASE="https://"+HOST
SOURCE="external50b-es-uinku"
PATTERN=r"^/embed/job_posting/[a-z0-9-]+-[0-9]+/?$"
ALLOWED=re.compile(r"^/(?:robots\.txt|embed/jobs/?|embed/(?:job_posting|apply)/[a-z0-9-]+-[0-9]+/?)$")
def permitted(url, method="GET"):
    u=urlsplit(url)
    return method=="GET" and u.scheme=="https" and u.netloc==HOST and not u.query and not u.fragment and bool(ALLOWED.fullmatch(u.path))

def guarded_audit(row,generic):
    """Reuse the exact canary restrictions in ordinary reserved production."""
    if (row.get("id")!=SOURCE or row.get("careers_url")!=BASE+"/embed/jobs"
            or row.get("route")!=["site_jobs",HOST,PATTERN] or row.get("job_pattern")!=PATTERN):
        raise ValueError("Unreviewed Sipay source scope")
    saved_read=generic.read_page
    # The outer guard remains installed. This stricter, local wrapper also
    # stops on any error or redirect and forbids cross-origin / POST access.
    original=ur.OpenerDirector.open
    redirect=ur.HTTPRedirectHandler.redirect_request
    state={"requests":0,"failed":False,"last":None}
    robots=None
    def denied(*args,**kwargs):
        state["failed"]=True
        raise PermissionError("Redirect requires separate access review")
    def bounded(self,url,*args,**kwargs):
        nonlocal robots
        if state["failed"]:raise PermissionError("Prior request failed; no retry")
        raw=url.full_url if hasattr(url,"full_url") else str(url)
        method=url.get_method() if hasattr(url,"get_method") else "GET"
        if (not permitted(raw,method) or kwargs.get("data") is not None
                or (args and args[0] is not None) or state["requests"]>=20):
            state["failed"]=True
            raise PermissionError("Outside exact GET scope or request budget")
        if urlsplit(raw).path!="/robots.txt":
            ua=url.get_header("User-agent","") if hasattr(url,"get_header") else ""
            ua=ua or "Python-urllib"
            if robots is None or not robots.can_fetch(ua,raw) or robots.crawl_delay(ua) or robots.request_rate(ua):
                state["failed"]=True
                raise PermissionError("Robots permission not established")
        if state["last"] is not None:time.sleep(max(0,2-(time.monotonic()-state["last"])))
        state["last"]=time.monotonic();state["requests"]+=1
        try:return original(self,url,*args,**kwargs)
        except Exception:
            state["failed"]=True
            raise
    ur.OpenerDirector.open=bounded
    ur.HTTPRedirectHandler.redirect_request=denied
    result=None;ok=False;error=None
    try:
        raw=generic.read_page(BASE+"/robots.txt")
        if not re.search(r"(?im)^\s*user-agent\s*:",raw):
            raise PermissionError("No readable robots directives")
        robots=RobotFileParser();robots.parse(raw.splitlines())
        read=generic.read_page
        generic.read_page=lambda url:raw if url==BASE+"/robots.txt" else read(url)
        result,ok=generic.audit_exact_direct(row)
        ok=bool(ok and not state["failed"])
    except Exception as exc:
        error=type(exc).__name__+": "+str(exc)[:240]
    finally:
        ur.OpenerDirector.open=original
        ur.HTTPRedirectHandler.redirect_request=redirect
        generic.read_page=saved_read
    return result,ok,{"requests":state["requests"],"request_failed":state["failed"],"error":error}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",choices=[SOURCE],required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    import live_external_generic as generic
    row={"id":SOURCE,"name":"Sipay Group / Uinku Payments","careers_url":BASE+"/embed/jobs",
         "route":["site_jobs",HOST,PATTERN],"job_pattern":PATTERN}
    result,ok,details=guarded_audit(row,generic)
    doc={"schema":"aml339_wave119_sipay_canary_v1","source_id":SOURCE,"checked_at":dt.datetime.now(dt.timezone.utc).isoformat(),
         "verified":ok,"admitted":False,"scope":"Sipay Plus Factorial embed board only",**details,"evidence":result}
    a.out.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n")
    print("SIPAY_CANARY",json.dumps({k:v for k,v in doc.items() if k!="evidence"}|{"listed":(result or {}).get("total_listed"),"errors":(result or {}).get("errors")},ensure_ascii=False),flush=True)
    if not ok:raise SystemExit("Qualification not established; no automatic retry")
if __name__=="__main__":main()
