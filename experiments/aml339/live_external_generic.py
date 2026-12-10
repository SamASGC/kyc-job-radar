#!/usr/bin/env python3
"""Audit a registered employer using independent official listing anchors.
Never accepts a guessed ATS or a zero-job board without explicit verification.
"""
import argparse,datetime as dt,json,re
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from live_external50_wave02 import Anchors,read_page,candidate
from live_e2e18_full import audit_one
import live_e2e18_full as audit
from amlradar.sources import Board

def ssc_candidate(job):
    """Include actual investor registration job titles on SS&C only.
    Duties and eligibility remain governed by the unchanged evaluator."""
    return candidate(job) or bool(re.search(r"\b(?:registration (?:team )?(?:analyst|associate|officer)|registration team\b|ongoing due diligence)\b",str(job.get("title","")),re.I))

def audit_workday(row):
    """Use the same bounded, fail-closed Workday parser as original catalog.
    Only exact, independently reviewed Workday tenant/site routes are admitted.
    No fallback requests, guessed pages or zero-listing acceptance.
    """
    sid=row["id"]; url=row["careers_url"]; route=row["route"]
    u=urlsplit(url)
    if (len(route)!=3 or route[0]!="workday" or u.scheme!="https"
        or not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.wd[0-9]+\.myworkdayjobs\.com",route[1])
        or u.hostname!=route[1] or u.netloc!=route[1] or u.query or u.fragment
        or not re.fullmatch(r"[A-Za-z0-9_-]+",route[2])
        or u.path.rstrip("/")!="/"+route[2]):
        raise ValueError("Unapproved Workday tenant/site route")
    previous=audit.candidate
    try:
        if sid=="external-ssctech":
            if route!=["workday","ssctech.wd1.myworkdayjobs.com","SSCTechnologies"]:raise ValueError("Unreviewed SS&C route")
            audit.candidate=ssc_candidate
        result=audit_one({"id":sid,"name":row["name"],"careers_url":url,"route":route},minutes=4)
    finally:
        audit.candidate=previous
    n=result.get("total_listed")
    ok=(result.get("state")=="listing_extracted" and result.get("list_complete") is True
        and type(n) is int and n>0
        and result.get("relevant_leads")==len(result.get("audited",[]))
        and result.get("unverified_in_scope")==0
        and result.get("listing_untrackable_count")==0
        and len(result.get("listing_role_keys",[]))==n)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok

def audit_greenhouse(row):
    """Cross-check the approved public board against its exact API listing."""
    url=row["careers_url"]; route=row["route"]; u=urlsplit(url)
    hosts={"boards-api.greenhouse.io":"job-boards.greenhouse.io",
           "boards-api.eu.greenhouse.io":"job-boards.eu.greenhouse.io"}
    if (len(route)!=3 or route[0]!="greenhouse" or route[1] not in hosts
        or not re.fullmatch(r"[a-z0-9_-]+",route[2])
        or u.scheme!="https" or u.netloc!=hosts[route[1]] or u.query or u.fragment
        or u.path.rstrip("/")!="/"+route[2]):
        raise ValueError("Unapproved Greenhouse board route")
    rx=re.compile(r"/"+re.escape(route[2])+r"/jobs/([0-9]+)/?")
    allowed={u.hostname,"job-boards.greenhouse.io","job-boards.eu.greenhouse.io",
             "boards.greenhouse.io","boards.eu.greenhouse.io"}
    def key(href):
        link=urlsplit(urljoin(url,href)); m=rx.fullmatch(link.path)
        return m[1] if link.scheme=="https" and link.netloc in allowed and m else None
    page=Anchors(); page.feed(read_page(url))
    expected={key(h):title for h,title in page.links.items() if key(h) and title}
    if not expected:raise ValueError("No independent positive job-link proof")
    original=Board.listing; previous=audit.candidate
    def checked(board):
        jobs=original(board)
        by={key(str(j.get("url",""))):j for j in jobs}
        if None in by or len(by)!=len(jobs) or set(expected)!=set(by):
            raise ValueError("Public ATS and visible board job identities disagree")
        for k,title in expected.items():
            if candidate({"title":title}) and not candidate(by[k]):by[k]["title"]=title
        return jobs
    Board.listing=checked; audit.candidate=candidate
    try:result=audit_one({"id":row["id"],"name":row["name"],"careers_url":url,"route":route},minutes=4)
    finally:Board.listing=original; audit.candidate=previous
    n=result.get("total_listed")
    ok=(result.get("state")=="listing_extracted" and result.get("list_complete") is True
        and n==len(expected) and result.get("relevant_leads")==len(result.get("audited",[]))
        and result.get("unverified_in_scope")==0 and result.get("listing_untrackable_count")==0
        and len(result.get("listing_role_keys",[]))==n)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok

def audit_smart_external(row):
    """External SmartRecruiters: resolve the exact previously audited Wise
    route schema from the immutable, repaired original catalog. Never guess a
    provider route or accept an incomplete or duplicate listing."""
    url=row["careers_url"]; route=row["route"]; u=urlsplit(url)
    if (len(route)!=3 or route[:2]!=["smart_external","jobs.smartrecruiters.com"]
        or not re.fullmatch(r"[A-Za-z0-9_-]+",route[2])
        or u.scheme!="https" or u.netloc!="jobs.smartrecruiters.com"
        or u.query or u.fragment or u.path.rstrip("/")!="/"+route[2]):
        raise ValueError("Unapproved SmartRecruiters company route")
    original=json.loads(Path("fuentes.json").read_text())["sources"]
    if len(original)!=339 or len({x["id"] for x in original})!=339:
        raise ValueError("Unexpected original catalog")
    templates={tuple(r) for x in original for r in [x.get("route",[])]
               if len(r)==3 and "smart" in str(r[0]).lower()
               and sum(str(v).lower()=="wise" for v in r[1:])==1}
    if len(templates)!=1:
        raise ValueError("No unique known SmartRecruiters route")
    parsed=[route[2] if str(v).lower()=="wise" else v for v in next(iter(templates))]
    if any([str(v).lower() for v in x.get("route",[])]==[str(v).lower() for v in parsed] for x in original):
        raise ValueError("Original SmartRecruiters company already catalogued")
    previous=audit.candidate
    audit.candidate=candidate
    try:
        result=audit_one({"id":row["id"],"name":row["name"],"careers_url":url,"route":parsed},minutes=4)
    finally:
        audit.candidate=previous
    n=result.get("total_listed")
    ok=(result.get("state")=="listing_extracted" and result.get("list_complete") is True
        and type(n) is int and n>0
        and result.get("relevant_leads")==len(result.get("audited",[]))
        and result.get("unverified_in_scope")==0
        and result.get("listing_untrackable_count")==0
        and len(result.get("listing_role_keys",[]))==n)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok

def ashby_public_keys(payload,slug):
    if not isinstance(payload,dict) or str(payload.get("apiVersion"))!="1" or not isinstance(payload.get("jobs"),list):
        raise ValueError("Unexpected Ashby public API contract")
    keys=set()
    for entry in payload["jobs"]:
        if not isinstance(entry,dict) or type(entry.get("isListed")) is not bool:
            raise ValueError("Missing explicit Ashby listing status")
        if not entry["isListed"]:continue
        k=ashby_job_key(entry.get("jobUrl"),slug)
        if not k or k in keys or not str(entry.get("title","")).strip():
            raise ValueError("Invalid or duplicate listed Ashby job")
        keys.add(k)
    if not keys:raise ValueError("No positive public listing evidence")
    return keys

def ashby_job_key(url,slug):
    u=urlsplit(str(url or ""))
    parts=u.path.strip("/").split("/")
    if (u.scheme!="https" or u.netloc!="jobs.ashbyhq.com" or len(parts)!=2
        or parts[0].casefold()!=slug.casefold()
        or not re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",parts[1],re.I)):
        return None
    return parts[1].lower()

def audit_ashby(row):
    # Explicit employer board, not arbitrary tenant discovery.
    slug="smarkets"
    if (row["id"]!="external-smarkets" or row["careers_url"]!="https://jobs.ashbyhq.com/smarkets"
        or row["route"]!=["ashby","api.ashbyhq.com",slug]):
        raise ValueError("Unreviewed external Ashby route")
    expected=ashby_public_keys(json.loads(read_page("https://api.ashbyhq.com/posting-api/job-board/"+slug)),slug)
    original=Board.listing; previous=audit.candidate
    def checked(board):
        jobs=original(board)
        keys=[ashby_job_key(j.get("url"),slug) for j in jobs]
        if None in keys or len(keys)!=len(set(keys)) or set(keys)!=expected:
            raise ValueError("Ashby extractor differs from public listed identities")
        return jobs
    Board.listing=checked; audit.candidate=candidate
    try:result=audit_one(row,minutes=4)
    finally:Board.listing=original; audit.candidate=previous
    n=result.get("total_listed")
    ok=(result.get("state")=="listing_extracted" and result.get("list_complete") is True
        and n==len(expected) and result.get("relevant_leads")==len(result.get("audited",[]))
        and result.get("unverified_in_scope")==0 and result.get("listing_untrackable_count")==0
        and len(result.get("listing_role_keys",[]))==n)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok


# Explicit direct employer boards reviewed in the December scale wave.
# Exact same-origin inventory, not merely a subset of visible links.
SCALE_DIRECT={
    "external-embat":("https://embat.factorial.com/",r"^/job_posting/[a-z0-9-]+-[0-9]+/?$","open positions"),
    "external-bitfinex":("https://careers.bitfinex.com/",r"^/o/[a-z0-9-]+/?$","jobs"),
    "external-high-roller":("https://highroller-careers.com/",r"^/o/[a-z0-9-]+/?$","open positions"),
    "external-greentube":("https://careers.greentube.com/",r"^/[^/]+-eng-j[0-9]+\.html$","job offers"),
}
def positive_inventory(result,expected):
    n=result.get("total_listed")
    return (result.get("state")=="listing_extracted" and result.get("list_complete") is True
        and type(n) is int and n>0 and n==len(expected)
        and len(result.get("listing_role_keys",[]))==n
        and result.get("relevant_leads")==len(result.get("audited",[]))
        and result.get("unverified_in_scope")==0 and result.get("listing_untrackable_count")==0)
def audit_exact_direct(row):
    from urllib.robotparser import RobotFileParser
    from html.parser import HTMLParser
    sid=row["id"]
    url,pattern,marker=SCALE_DIRECT[sid]
    host=urlsplit(url).netloc
    if row["careers_url"]!=url or row["route"]!=["site_jobs",host,pattern] or row.get("job_pattern")!=pattern:
        raise ValueError("Unreviewed direct board")
    class Inventory(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True);self.links=[];self.visible=[];self.hidden=0;self.pagination=False
        def handle_starttag(self,t,attrs):
            a=dict(attrs)
            if t in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if t=="a" and a.get("href"):
                self.links.append(a["href"])
                link=urlsplit(urljoin(url,a["href"]))
                if "next" in a.get("rel","").split() or re.search(r"(?:[?&](?:page|offset|start|paged)=|/page/\d)",link.geturl(),re.I):
                    self.pagination=True
        def handle_endtag(self,t):
            if t in ("script","style","template"):self.hidden=max(0,self.hidden-1)
        def handle_data(self,d):
            if not self.hidden:self.visible.append(d)
    robots=read_page("https://"+host+"/robots.txt")
    if not re.search(r"(?im)^\s*user-agent\s*:",robots):raise ValueError("No readable robots directives")
    rp=RobotFileParser();rp.parse(robots.splitlines());ua="AML339-source-audit/1.0"
    # This original Board driver cannot promise a board-specific robots pace;
    # refuse if provider publishes a stricter crawl or request rate.
    if not rp.can_fetch(ua,url) or rp.crawl_delay(ua) or rp.request_rate(ua):
        raise PermissionError("Robots policy requires separate review")
    def key(href):
        u=urlsplit(urljoin(url,str(href or "")))
        return u.path.rstrip("/") if u.scheme=="https" and u.netloc==host and re.fullmatch(pattern,u.path) and not u.query and not u.fragment else None
    p=Inventory();p.feed(read_page(url));visible=" ".join(" ".join(p.visible).split()).casefold()
    expected={key(h) for h in p.links if key(h)}
    if marker not in visible or not 0<len(expected)<=25 or p.pagination or re.search(r"\b(?:load more|show more|next page|more vacancies)\b",visible):
        raise ValueError("Single complete public listing not established")
    if any(not rp.can_fetch(ua,"https://"+host+k) for k in expected):raise PermissionError("Job detail disallowed by robots")
    original=Board.listing;previous=audit.candidate
    def checked(board):
        jobs=original(board)
        keys=[key(j.get("url")) for j in jobs]
        if None in keys or len(keys)!=len(set(keys)) or set(keys)!=expected:
            raise ValueError("Direct public listing IDs disagree")
        # Small boards: don't lose AML roles behind generic Learn More links.
        # Use the actual path as an additional candidate signal, not as an
        # eligibility decision or fabricated job title.
        return jobs
    def select(job):
        k=key(job.get("url")) or ""
        return candidate(job) or candidate({"title":re.sub(r"[-_/]+"," ",k)})
    Board.listing=checked;audit.candidate=select
    try:result=audit_one(row,minutes=4)
    finally:Board.listing=original;audit.candidate=previous
    ok=positive_inventory(result,expected)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok


# Official documented public Pinpoint feeds (all postings, not deprecated jobs.json).
PINPOINT_BOARDS={
    "external-bdo-malta":("bdo-malta.pinpointhq.com","BDO Malta"),
    "external-gaming-innovation-group":("gig.pinpointhq.com","Gaming Innovation Group"),
    "external-davies":("davies.pinpointhq.com","Davies"),
    "external-anthesis":("anthesisgroup.pinpointhq.com","Anthesis Group"),
}
def pinpoint_key(url,host):
    u=urlsplit(str(url or ""))
    m=re.fullmatch(r"/(?:[a-z]{2}(?:-[A-Za-z]{2})?/)?postings/([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})/?",u.path,re.I)
    return m[1].lower() if u.scheme=="https" and u.netloc==host and m and not u.query and not u.fragment else None

def pinpoint_rows(payload,rss,host):
    import xml.etree.ElementTree as ET
    from amlradar.model import plain
    def norm(s):return " ".join(plain(str(s or "")).split()).casefold()
    if not isinstance(payload,dict) or not isinstance(payload.get("data"),list) or not 0<len(payload["data"])<=300:
        raise ValueError("Invalid or oversized Pinpoint posting inventory")
    if payload.get("next") or (isinstance(payload.get("links"),dict) and payload["links"].get("next")):
        raise ValueError("Unexpected pagination")
    rows={};numeric={}
    for x in payload["data"]:
        if not isinstance(x,dict):raise ValueError("Malformed posting")
        k=pinpoint_key(x.get("url"),host);ident=str(x.get("id",""))
        title=str(x.get("title","")).strip();loc=x.get("location")
        if not k or k in rows or not ident or not title or not isinstance(loc,dict) or not str(loc.get("name","")).strip():
            raise ValueError("Untrackable or duplicate Pinpoint posting")
        if x.get("path")!=urlsplit(x["url"]).path:raise ValueError("Posting path mismatch")
        if not isinstance(x.get("description"),str) or not x["description"].strip():raise ValueError("Missing description")
        if any(x.get(f) is not None and not isinstance(x[f],str) for f in ("key_responsibilities","skills_knowledge_expertise")):
            raise ValueError("Invalid posting sections")
        body=x["description"]
        if x.get("key_responsibilities"):body+="\n<h2>Key Responsibilities</h2>\n"+x["key_responsibilities"]
        if x.get("skills_knowledge_expertise"):body+="\n<h2>Requirements</h2>\n"+x["skills_knowledge_expertise"]
        rows[k]={"title":title,"url":x["url"],"location":str(loc["name"]).strip(),"description":body,"pinpoint_id":ident}
        numeric.setdefault(ident,[]).append(k)
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)",rss,re.I):raise ValueError("Unsafe RSS")
    root=ET.fromstring(rss)
    if root.tag!="rss":raise ValueError("Not RSS")
    seen=set()
    for item in root.findall("./channel/item"):
        href=(item.findtext("link") or "").strip();title=(item.findtext("title") or "").strip()
        k=pinpoint_key(href,host)
        if not k:
            u=urlsplit(href)
            m=re.fullmatch(r"/(?:[a-z]{2}/)?jobs/([0-9]+)/?",u.path)
            ids=numeric.get(m[1],[]) if m and u.scheme=="https" and u.netloc==host and not u.query and not u.fragment else []
            k=ids[0] if len(ids)==1 else None
        if k not in rows or k in seen:
            print("PINPOINT_IDENTITY_DIAGNOSTIC",json.dumps({"host":host,"rss_path":urlsplit(href).path,"rss_host":urlsplit(href).netloc,"rss_query_names":[x.split("=",1)[0] for x in urlsplit(href).query.split("&") if x],"rss_title":title[:120],"json_examples":[{"path":urlsplit(j["url"]).path,"id":j["pinpoint_id"],"title":j["title"][:120]} for j in list(rows.values())[:6]],"json_count":len(rows),"seen_count":len(seen),"duplicate":k in seen}),flush=True)
            raise ValueError("RSS identity mismatch or duplicate")
        job=rows[k]
        if norm(title) not in (norm(job["title"]),norm(job["title"]+" - "+job["location"])):
            raise ValueError("RSS title mismatch")
        seen.add(k)
    if seen!=set(rows):raise ValueError("RSS and JSON posting inventories differ")
    return rows

def audit_pinpoint(row):
    from urllib.request import Request,build_opener,HTTPRedirectHandler
    from urllib.robotparser import RobotFileParser
    from html.parser import HTMLParser
    import time
    from amlradar.model import plain
    from quality_audit import evaluate,role_geography,prioritize
    from two_lane_alert_preview import listing_identity
    sid=row["id"];host,name=PINPOINT_BOARDS[sid]
    root="https://"+host
    if row["name"]!=name or row["careers_url"]!=root+"/jobs" or row["route"]!=["pinpoint_public",host,"postings.json"]:
        raise ValueError("Unreviewed Pinpoint route")
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,*a,**kw):return None
    opener=build_opener(NoRedirect())
    last=None;robots=None;interval=1.0;deadline=time.monotonic()+240
    def fetch(url):
        nonlocal last
        u=urlsplit(url)
        if u.scheme!="https" or u.netloc!=host or u.query or u.fragment:raise ValueError("Unreviewed URL")
        if robots is not None and not all(robots.can_fetch(agent,url) for agent in ("AML339-source-audit/1.0","*")):
            raise PermissionError("Robots disallows "+u.path)
        if last is not None:time.sleep(max(0,interval-(time.monotonic()-last)))
        if time.monotonic()>deadline:raise TimeoutError("Source read budget")
        last=time.monotonic()
        with opener.open(Request(url,headers={"User-Agent":"AML339-source-audit/1.0","Accept":"text/html, application/json, application/rss+xml, application/xml, text/plain"}),timeout=12) as res:
            raw=res.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError("Response exceeds read budget")
        return raw.decode("utf-8")
    raw=fetch(root+"/robots.txt")
    if not re.search(r"(?im)^\s*user-agent\s*:",raw):raise ValueError("No readable robots directives")
    robots=RobotFileParser();robots.parse(raw.splitlines())
    for agent in ("AML339-source-audit/1.0","*"):
        rate=robots.request_rate(agent)
        interval=max(interval,robots.crawl_delay(agent) or 1,rate.seconds/rate.requests if rate else 1)
    if interval>10:raise ValueError("Robots pacing exceeds bounded audit")
    rows=pinpoint_rows(json.loads(fetch(root+"/postings.json")),fetch(root+"/jobs.rss"),host)
    class Page(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True);self.h1=[];self.inh=False;self.links=[];self.form=None;self.forms=[];self.label=None;self.visible=[];self.hidden=0
        def handle_starttag(self,t,attrs):
            a=dict(attrs)
            if t in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if t=="h1":self.inh=True
            if t=="a" and a.get("href") and "hidden" not in a and a.get("aria-disabled")!="true":self.label=[a["href"],[]]
            if t=="form":self.form={"action":a.get("action",""),"method":a.get("method","").lower(),"fields":[]}
            if self.form is not None and t in ("input","textarea","select") and "disabled" not in a:
                self.form["fields"].append((a.get("name",""),a.get("type","").lower()))
        def handle_endtag(self,t):
            if t in ("script","style","template"):self.hidden=max(0,self.hidden-1);return
            if self.hidden:return
            if t=="h1":self.inh=False
            if t=="a" and self.label:self.links.append((self.label[0]," ".join(self.label[1]).strip()));self.label=None
            if t=="form" and self.form is not None:self.forms.append(self.form);self.form=None
        def handle_data(self,d):
            if self.hidden:return
            self.visible.append(d)
            if self.inh:self.h1.append(d)
            if self.label:self.label[1].append(d)
    def norm(s):return " ".join(plain(str(s or "")).split()).casefold()
    def verify(job):
        url=job["url"];path=urlsplit(url).path.rstrip("/")
        p=Page();p.feed(fetch(url));body=norm(" ".join(p.visible))
        if norm(" ".join(p.h1))!=norm(job["title"]) or norm(job["location"]) not in body:
            raise ValueError("Posting title/location not confirmed")
        if re.search(r"no longer accepting applications|job is no longer available|position has been filled",body):raise ValueError("Closed posting")
        app=root+path+"/applications/new"
        if not any(urljoin(url,h)==app and re.search(r"\bapply(?: now)?\b",label,re.I) for h,label in p.links):
            raise ValueError("Same-posting apply link unavailable")
        form=Page();form.feed(fetch(app))
        def actual(f):
            a=urlsplit(urljoin(app,f["action"]))
            # A POST form is merely inspected; no data is entered or submitted.
            if a.scheme!="https" or a.netloc!=host or f["method"]!="post" or a.path.rstrip("/")!=path+"/applications":return False
            fields=[(n.casefold(),t) for n,t in f["fields"]]
            return any("email" in n or t=="email" for n,t in fields) and any("first_name" in n or "firstname" in n for n,t in fields)
        if not any(actual(f) for f in form.forms):raise ValueError("Individual application form not confirmed")
        job["apply_url"]=app
    result={"source_id":sid,"employer":name,"state":"listing_extracted","list_complete":True,
        "total_listed":len(rows),"relevant_leads":0,"audited_offset":0,"audited":[],"warnings":[],"errors":[],
        "skipped_details_outside_geo":0,"attempted_in_scope_details":0,"skipped_application_after_detail_geo":0,
        "unverified_in_scope":0,"listing_role_keys":sorted({listing_identity(sid,j) for j in rows.values()}),
        "listing_untrackable_count":0}
    selected=sorted((j for j in rows.values() if candidate(j)),key=prioritize);result["relevant_leads"]=len(selected)
    for job in selected:
        geo=role_geography(job["location"]);verified=False;err=""
        if geo in ("outside_scope","excluded_barcelona"):
            result["skipped_details_outside_geo"]+=1;err="LOCATION_OUTSIDE_SCOPE: detail not fetched"
        else:
            result["attempted_in_scope_details"]+=1
            try:verify(job);verified=True
            except Exception as exc:
                result["unverified_in_scope"]+=1;err=type(exc).__name__+": "+str(exc)[:180]
        result["audited"].append({"title":job["title"],"url":job["url"],"apply_url":job.get("apply_url") if verified else None,
            "location":job["location"],"hiring_organization":"","description_length":len(plain(job["description"])),
            "verification_error":err,"detail_skipped_outside_geo":geo in ("outside_scope","excluded_barcelona"),
            "application_skipped_after_detail_geo":False,"evaluation":evaluate(job,verified)})
        if result["unverified_in_scope"]:break
    ok=positive_inventory(result,rows) and "" not in result["listing_role_keys"]
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok


def audit_config(row):
    if row.get('id') in PINPOINT_BOARDS:return audit_pinpoint(row)
    if row.get("id") in SCALE_DIRECT:
        return audit_exact_direct(row)
    if row.get("route",[None])[0]=="ashby":
        return audit_ashby(row)
    if row.get("route", [None])[0]=="smart_external":
        return audit_smart_external(row)
    if row.get("route", [None])[0]=="greenhouse":
        return audit_greenhouse(row)
    if row.get("route", [None])[0]=="workday":
        return audit_workday(row)
    sid=row["id"]; name=row["name"]; url=row["careers_url"]; route=row["route"]
    host=urlsplit(url).hostname
    if urlsplit(url).scheme!="https" or route[0] not in ("site_jobs","teamtailor") or route[1]!=host:
        raise ValueError("Only approved employer-owned or employer-linked ATS routes")
    pattern=re.compile(row["job_pattern"])
    page=Anchors();page.feed(read_page(url))
    expected={urlsplit(urljoin(url,h)).path.rstrip("/"):title for h,title in page.links.items()
              if urlsplit(urljoin(url,h)).hostname==host and pattern.fullmatch(urlsplit(urljoin(url,h)).path) and title}
    if not expected:raise ValueError("No independent positive job-link evidence; empty/inline/JS board needs dedicated adapter")
    original=Board.listing
    def checked(board):
        jobs=original(board)
        by={urlsplit(str(j.get("url",""))).path.rstrip("/"):j for j in jobs}
        if not set(expected).issubset(by):raise ValueError("Official job IDs missing")
        for key,title in expected.items():
            # A title-based selector must never silently drop a known relevant title.
            if candidate({"title":title}) and not candidate(by[key]):by[key]["title"]=title
            elif not str(by[key].get("title","")).strip():by[key]["title"]=title
        return jobs
    previous=audit.candidate
    Board.listing=checked; audit.candidate=candidate
    try:result=audit_one({"id":sid,"name":name,"careers_url":url,"route":route},minutes=4)
    finally:Board.listing=original; audit.candidate=previous
    ok=(result.get("state")=="listing_extracted" and result.get("list_complete") is True
        and isinstance(result.get("total_listed"),int) and result["total_listed"]>=len(expected)
        and result.get("relevant_leads")==len(result.get("audited",[]))
        and result.get("unverified_in_scope")==0 and result.get("listing_untrackable_count")==0)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok

def main():
    p=argparse.ArgumentParser();p.add_argument("--source",required=True);p.add_argument("--out",required=True)
    p.add_argument("--production",action="store_true");p.add_argument("--candidates",type=Path)
    a=p.parse_args()
    if a.production:
        from external_live_registry import load_registry
        rows=load_registry()
        rows=[x for x in rows if x["driver"]=="generic"]
    else:
        if a.candidates is None:raise ValueError("Explicit reviewed candidate file required")
        rows=json.loads(a.candidates.read_text())["candidates"]
    row=next(x for x in rows if x["id"]==a.source)
    result,ok=audit_config(row)
    envelope={"checked_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"mode":"READ_ONLY_ISOLATED_NO_PRODUCTION_DATA","source_registry":"external_regulated50_wave02_live_v1" if a.production else "external_batch_canary_v1","original_catalog_sources":339,"total_configured_sources":339,"sources_requested":[a.source],"verified":ok,"sources":[result]}
    Path(a.out).write_text(json.dumps(envelope,ensure_ascii=False,indent=2)+"\n")
    print("GENERIC_EXTERNAL_AUDIT",json.dumps({"id":a.source,"verified":ok,"listed":result.get("total_listed"),"errors":result.get("errors")}),flush=True)
    if not ok:raise SystemExit("Incomplete employer audit")
if __name__=="__main__":main()
