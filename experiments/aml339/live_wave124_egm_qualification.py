"""One-time exact EGM Assurance read-only qualification; no production enrollment."""
import argparse, datetime as dt, json, re, time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from urllib.robotparser import RobotFileParser
import urllib.request as ur

SOURCE="external-egm-assurance"
HOST="egmassurance.com"
BASE="https://"+HOST
BOARD=BASE+"/careers"
PATTERN=r"^/careers/(?:auditor|accountant|admin|corporate-compliance)/?$"
ROLES={"/careers/auditor","/careers/accountant","/careers/admin","/careers/corporate-compliance"}
def role_key(value):
    u=urlsplit(urljoin(BOARD,str(value or "")))
    if u.scheme!="https" or u.netloc!=HOST or u.query or u.fragment:return None
    return u.path.rstrip("/") if u.path.rstrip("/") in ROLES else None

def permitted(value,method="GET"):
    u=urlsplit(value)
    return method=="GET" and u.scheme=="https" and u.netloc==HOST and not u.query and not u.fragment and u.path.rstrip("/") in ROLES|{"/robots.txt","/careers"}

def visible_inventory(html):
    class Parser(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.hidden=0;self.anchor=None;self.links=[];self.visible=[];self.pagination=False
        def handle_starttag(self,t,attrs):
            a=dict(attrs)
            if t in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if t=="a" and a.get("href"):
                self.anchor=[a["href"],[]]
                if "next" in (a.get("rel") or "").split() or re.search(r"[?&](?:page|offset|start|paged)=",a["href"],re.I):
                    self.pagination=True
        def handle_endtag(self,t):
            if t in ("script","style","template"):
                self.hidden=max(0,self.hidden-1);return
            if not self.hidden and t=="a" and self.anchor:
                self.links.append((self.anchor[0]," ".join(" ".join(self.anchor[1]).split()).casefold()))
                self.anchor=None
        def handle_data(self,d):
            if not self.hidden:
                self.visible.append(d)
                if self.anchor:self.anchor[1].append(d)
    p=Parser();p.feed(html)
    visible=" ".join(" ".join(p.visible).split()).casefold()
    links=[role_key(h) for h,t in p.links if t=="apply now"]
    if ("current open roles" not in visible or p.pagination or
        re.search(r"\b(?:load more|show more|next page|more vacancies)\b",visible)
        or not links or None in links or set(links)!=ROLES):
        raise ValueError("Four current visible EGM role cards not independently established")
    # Reject any previously unreviewed same-host career detail, even outside
    # the exact four role pattern, instead of treating it as navigation.
    for h,t in p.links:
        u=urlsplit(urljoin(BOARD,h))
        if u.scheme=="https" and u.netloc==HOST and u.path.startswith("/careers/") and u.path.rstrip("/")!="/careers" and not role_key(h):
            raise ValueError("Unreviewed EGM career path")
    return set(links)

def run():
    import live_external_generic as generic
    original=ur.OpenerDirector.open
    redirect=ur.HTTPRedirectHandler.redirect_request
    saved_read=generic.read_page
    saved_candidate=generic.candidate
    state={"requests":0,"failed":False,"last":None}
    robots=None
    def denied(*a,**kw):
        state["failed"]=True
        raise PermissionError("Redirect requires access review")
    def bounded(self,url,*args,**kwargs):
        if state["failed"]:raise PermissionError("Previous request failed; no retry")
        raw=url.full_url if hasattr(url,"full_url") else str(url)
        method=url.get_method() if hasattr(url,"get_method") else "GET"
        if not permitted(raw,method) or kwargs.get("data") is not None or (args and args[0] is not None) or state["requests"]>=16:
            state["failed"]=True
            raise PermissionError("Unreviewed path/method or request budget")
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
    result=None;ok=False;error=None;visible_count=None
    try:
        raw=saved_read(BASE+"/robots.txt")
        if not re.search(r"(?im)^\s*user-agent\s*:",raw):raise PermissionError("No readable robots directives")
        robots=RobotFileParser();robots.parse(raw.splitlines())
        page=saved_read(BOARD)
        visible_count=len(visible_inventory(page))
        generic.read_page=lambda url:raw if url==BASE+"/robots.txt" else page if url==BOARD else saved_read(url)
        if SOURCE in generic.SCALE_DIRECT:raise ValueError("Unexpected EGM production adapter")
        generic.SCALE_DIRECT[SOURCE]=(BOARD,PATTERN,"current open roles")
        generic.candidate=lambda j:True
        row={"id":SOURCE,"name":"EGM Assurance","careers_url":BOARD,"route":["site_jobs",HOST,PATTERN],"job_pattern":PATTERN}
        result,ok=generic.audit_exact_direct(row)
        audited=result.get("audited",[])
        # All four details must have current application evidence. No
        # invented email route, external apply link, or title-only inference.
        ok=bool(ok and not state["failed"] and len(audited)==4 and
                {role_key(j.get("url")) for j in audited}==ROLES and
                all(role_key(j.get("apply_url"))==role_key(j.get("url"))
                    and j.get("evaluation",{}).get("application_verified") is True
                    and j.get("description_length",0)>=120 for j in audited))
        if not ok:result.update(state="listing_failed",list_complete=False)
    except Exception as exc:
        error=type(exc).__name__+": "+str(exc)[:240]
    finally:
        ur.OpenerDirector.open=original
        ur.HTTPRedirectHandler.redirect_request=redirect
        generic.read_page=saved_read;generic.candidate=saved_candidate
        generic.SCALE_DIRECT.pop(SOURCE,None)
    return {"schema":"aml339_wave124_egm_canary_v1","source_id":SOURCE,"checked_at":dt.datetime.now(dt.timezone.utc).isoformat(),
            "verified":ok,"admitted":False,"requests":state["requests"],"request_failed":state["failed"],"visible_count":visible_count,"error":error,"evidence":result}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",choices=[SOURCE],required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    doc=run()
    a.out.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n")
    ev=doc["evidence"] or {}
    print("EGM_CANARY",json.dumps({k:v for k,v in doc.items() if k!="evidence"}|{"listed":ev.get("total_listed"),"errors":ev.get("errors"),"unverified":ev.get("unverified_in_scope")},ensure_ascii=False),flush=True)
    if not doc["verified"]:raise SystemExit("Qualification not established; no automatic retry")
if __name__=="__main__":main()
