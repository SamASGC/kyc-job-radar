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

def reconcile_nasdaq_inventory(payload,expected,parsed,diagnostics):
    """Compare every public job-post ID; exclude only documented prospect posts.

    Greenhouse Job Board API defines a null internal_job_id as a prospect
    post, not a vacancy. No missing/unknown IDs, truncation or title-based
    exception is accepted. Record exact differences even on failure.
    """
    if not isinstance(payload,dict) or not isinstance(payload.get("jobs"),list):
        raise ValueError("Invalid Nasdaq Greenhouse inventory")
    rows=payload["jobs"];meta=payload.get("meta")
    if not isinstance(meta,dict) or type(meta.get("total")) is not int or meta["total"]!=len(rows):
        raise ValueError("Nasdaq API total mismatch")
    if not rows or len(rows)>2000:raise ValueError("Empty or oversized Nasdaq inventory")
    keys=set();prospects=set();actual=set()
    for item in rows:
        if not isinstance(item,dict) or type(item.get("id")) is not int or item["id"]<=0 or "internal_job_id" not in item:
            raise ValueError("Missing or invalid Nasdaq job identity")
        k=str(item["id"]);internal=item["internal_job_id"]
        if k in keys:raise ValueError("Duplicate Nasdaq API job-post ID")
        keys.add(k)
        if internal is None:prospects.add(k)
        elif type(internal) is int and internal>0:actual.add(k)
        else:raise ValueError("Invalid Nasdaq internal job ID")
    visible=set(expected)
    parser_keys=set(parsed)
    visible_jobs=visible-prospects
    diagnostics.update(api_total=len(rows),visible_total=len(visible),
        actual_job_total=len(actual),parsed_total=len(parsed),
        prospect_ids=sorted(prospects),visible_prospect_ids=sorted(visible&prospects),
        visible_only_ids=sorted(visible-keys),api_jobs_not_visible=sorted(actual-visible_jobs),
        parser_missing_ids=sorted(actual-parser_keys),parser_extra_ids=sorted(parser_keys-actual))
    if not actual or visible_jobs!=actual or parser_keys!=actual or len(parsed)!=len(parser_keys):
        raise ValueError("Nasdaq actual vacancy identities disagree")
    return visible_jobs

def audit_greenhouse(row,*,migration_diagnostics=None):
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
    if migration_diagnostics is not None and (row["id"]!="nasdaq" or route!=["greenhouse","boards-api.greenhouse.io","nasdaq"] or url!="https://job-boards.greenhouse.io/nasdaq"):
        raise ValueError("Nasdaq-only migration diagnostics")
    page=Anchors(); page.feed(read_page(url))
    expected={key(h):title for h,title in page.links.items() if key(h) and title}
    if not expected:raise ValueError("No independent positive job-link proof")
    original=Board.listing; previous=audit.candidate
    def checked(board):
        nonlocal expected
        if migration_diagnostics is None:
            jobs=original(board)
        else:
            from unittest.mock import patch
            captured=[];original_js=board.js
            def capture(target,payload=None):
                if target!="https://boards-api.greenhouse.io/v1/boards/nasdaq/jobs?content=false" or payload is not None or captured:
                    raise ValueError("Unexpected Nasdaq listing request")
                data=original_js(target,payload)
                captured.append(data)
                return data
            with patch.object(board,"js",capture):
                jobs=original(board)
            if len(captured)!=1:raise ValueError("Missing Nasdaq inventory evidence")
            parsed=[key(str(j.get("url",""))) for j in jobs]
            if None in parsed:raise ValueError("Invalid Nasdaq parsed job URL")
            real=reconcile_nasdaq_inventory(captured[0],expected,parsed,migration_diagnostics)
            expected={k:v for k,v in expected.items() if k in real}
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

def ashby_inventory_comparison(expected,jobs,slug):
    """Diagnose exact public-ID mismatch without disclosing nonlisted job IDs."""
    from collections import Counter
    from hashlib import sha256
    keys=[ashby_job_key(j.get("url"),slug) if isinstance(j,dict) else None for j in jobs]
    counts=Counter(k for k in keys if k)
    actual=set(counts)
    missing=sorted(expected-actual);extra=sorted(actual-expected)
    duplicates=sorted(k for k,n in counts.items() if n>1)
    digest=lambda k:sha256(k.encode("ascii")).hexdigest()
    return {"schema":"aml339_ashby_inventory_comparison_v1",
            "expected_listed_count":len(expected),"extractor_count":len(keys),
            "extractor_unique_count":len(actual),"invalid_identity_count":keys.count(None),
            "missing_listed_count":len(missing),"unexpected_identity_count":len(extra),
            "duplicate_identity_count":len(duplicates),
            "missing_listed_ids":missing[:1000],
            "unexpected_identity_hashes":[digest(k) for k in extra[:1000]],
            "duplicate_identity_hashes":[digest(k) for k in duplicates[:1000]],
            "truncated":max(len(missing),len(extra),len(duplicates))>1000,
            "exact_match":not (None in keys or duplicates or missing or extra)}

def ashby_snapshot_listing(board,original,payload,slug):
    """Reuse the already retrieved public response for the original parser.

    Both parsers see the same point-in-time listed inventory. This is not
    independent HTTP corroboration or permission to access another endpoint.
    No extra listing request, no fallbacks and no nonlisted detail access.
    The original Board still performs all of its usual extraction logic.
    """
    from copy import deepcopy
    from unittest.mock import patch
    endpoint="https://api.ashbyhq.com/posting-api/job-board/"+slug
    calls=0;invalid=False
    def snapshot(url,*args,**kwargs):
        nonlocal calls,invalid
        if calls or url!=endpoint or args or kwargs:
            invalid=True
            raise ValueError("Unexpected Ashby listing request shape")
        calls+=1
        # The independent public-ID validator has already required an
        # explicit Boolean isListed on every entry. Never expose unlisted
        # postings to the original extractor or downstream selection.
        listed=dict(payload,jobs=[entry for entry in payload["jobs"] if entry["isListed"] is True])
        return deepcopy(listed)
    with patch.object(board,"js",new=snapshot):
        jobs=original(board)
    if invalid or calls!=1:raise ValueError("Original Ashby parser did not consume reviewed snapshot exactly once")
    return jobs

def audit_ashby(row):
    # Explicit employer board, not arbitrary tenant discovery.
    slug={"external-smarkets":"smarkets","external-abound":"abound","external-wincent":"wincent","external-patrianna":"patrianna","external-polar-software":"polar","external-bitstack":"bitstack"}.get(row["id"])
    if (not slug or row["careers_url"]!="https://jobs.ashbyhq.com/"+slug
        or row["route"]!=["ashby","api.ashbyhq.com",slug]):
        raise ValueError("Unreviewed external Ashby route")
    payload=json.loads(read_page("https://api.ashbyhq.com/posting-api/job-board/"+slug))
    expected=ashby_public_keys(payload,slug)
    original=Board.listing; previous=audit.candidate
    comparison=None
    def checked(board):
        nonlocal comparison
        jobs=ashby_snapshot_listing(board,original,payload,slug)
        comparison=ashby_inventory_comparison(expected,jobs,slug)
        comparison["comparison_basis"]="same_public_response_two_parsers"
        if not comparison["exact_match"]:
            raise ValueError("Ashby extractor differs from public listed identities")
        return jobs
    Board.listing=checked; audit.candidate=candidate
    try:result=audit_one(row,minutes=4)
    finally:Board.listing=original; audit.candidate=previous
    if comparison is not None:result["ashby_inventory_comparison"]=comparison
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
    "external50b-es-uinku":("https://sipay-plus-sl.factorial.es/embed/jobs",r"^/embed/job_posting/[a-z0-9-]+-[0-9]+/?$","vacantes abiertas"),
    "reg50-mifinity-malta":("https://mifinity.com/careers/",r"^/career/[a-z0-9-]+/?$","open roles"),
    "external-onelife":("https://www.onelife.com/en/join-us",r"^/en/join-us/[a-z0-9]+(?:-[a-z0-9]+)*/?$","current career opportunities with onelife"),
    "external-finco-trust":("https://fincotrust.com/careers/",r"^/careers/[a-z0-9]+(?:-[a-z0-9]+)*/?$","open roles"),
    "external-izola-bank":("https://www.izolabank.com/mt-en/who-we-are/join-our-team",r"^/mt-en/jobs/details/[0-9]+/?$","join the izola bank team"),
    "external-sms-group":("https://sms.com.mt/careers/",r"^/(?:careers/)?[a-z0-9]+(?:-[a-z0-9]+)+/?$","job opportunities"),
    "external-rizzo-farrugia":("https://rizzofarrugia.com/about-us/work-with-us/",r"^/job-opportunities/[a-z0-9-]+/?$","job opportunities"),
    "external-betclic":("https://betclic-group.breezy.hr/",r"^/p/[a-f0-9]{14}-[a-z0-9-]+/?$","our openings"),
    "external-fair-play":("https://werkenbijfairplay.nl/",r"^/o/[a-z0-9-]+/?$","vacatures"),
    "external-market-pay":("https://careers.market-pay.com/jobs",r"^/(?:fr/)?jobs/[0-9]+-[a-z0-9-]+/?$","jobs"),
    "external-multisafepay":("https://careers.multisafepay.com/",r"^/o/[a-z0-9-]+/?$","open positions"),
    "external-embat":("https://embat.factorial.com/",r"^/job_posting/[a-z0-9-]+-[0-9]+/?$","open positions"),
    "external-bitfinex":("https://careers.bitfinex.com/",r"^/o/[a-z0-9-]+/?$","jobs"),
    "external-high-roller":("https://highroller-careers.com/",r"^/o/[a-z0-9-]+/?$","open positions"),
    "external-greentube":("https://careers.greentube.com/",r"^/[^/]+-eng-j[0-9]+\.html$","job offers"),
    "external-ganado":("https://ganado.com/careers/",r"^/vacancy/[a-z0-9-]+/?$","current openings"),
}
def positive_inventory(result,expected):
    n=result.get("total_listed")
    return (result.get("state")=="listing_extracted" and result.get("list_complete") is True
        and type(n) is int and n>0 and n==len(expected)
        and len(result.get("listing_role_keys",[]))==n
        and result.get("relevant_leads")==len(result.get("audited",[]))
        and result.get("unverified_in_scope")==0 and result.get("listing_untrackable_count")==0)
def sms_visible_inventory(html,url,pattern):
    """Reconcile the visible role-card links on the single reviewed SMS board."""
    from html.parser import HTMLParser
    class Cards(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.hidden=0;self.heading=None;self.anchor=None
            self.inside=False;self.finished=False;self.started=False
            self.roles=[];self.current=None
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if re.fullmatch(r"h[1-6]",tag):self.heading=(tag,[])
            if tag=="a":self.anchor=(a.get("href",""),[])
        def handle_endtag(self,tag):
            if tag in ("script","style","template"):
                self.hidden=max(0,self.hidden-1);return
            if self.hidden:return
            if self.heading and tag==self.heading[0]:
                title=" ".join(" ".join(self.heading[1]).split())
                self.heading=None
                if title.casefold()=="job opportunities":
                    if self.started:raise ValueError("Repeated SMS job section")
                    self.started=True;self.inside=True
                elif self.inside and title.casefold()=="why work with us":
                    self.finished=True;self.inside=False
                elif self.inside and tag in ("h1","h2","h3"):
                    self.current={"title":title,"links":[]}
                    self.roles.append(self.current)
            if tag=="a" and self.anchor:
                href,parts=self.anchor;self.anchor=None
                if self.inside and " ".join(" ".join(parts).split()).casefold()=="learn more":
                    if self.current is None:raise ValueError("SMS link lacks role heading")
                    u=urlsplit(urljoin(url,href))
                    if u.scheme!="https" or u.netloc!="sms.com.mt" or u.query or u.fragment or not re.fullmatch(pattern,u.path):
                        raise ValueError("Unreviewed SMS detail link")
                    self.current["links"].append(u.path.rstrip("/"))
        def handle_data(self,data):
            if self.hidden:return
            if self.heading:self.heading[1].append(data)
            if self.anchor:self.anchor[1].append(data)
    p=Cards();p.feed(html)
    if not p.started or not p.finished or not 0<len(p.roles)<=25:
        raise ValueError("Complete SMS role section not established")
    if any(not x["title"] or len(set(x["links"]))!=1 for x in p.roles):
        raise ValueError("Missing or ambiguous SMS role-card link")
    paths=[x["links"][0] for x in p.roles]
    if len(paths)!=len(set(paths)):raise ValueError("Duplicate SMS role identity")
    return set(paths)



def onelife_cards(html,url,pattern):
    from html.parser import HTMLParser
    class Cards(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True);self.hidden=0;self.heading=None;self.anchor=None
            self.started=False;self.rows=[];self.visible=[]
        def handle_starttag(self,t,attrs):
            d=dict(attrs)
            if t in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if t in ("h1","h2","h3","h4"):self.heading=(t,[])
            if t=="a":self.anchor=(d.get("href",""),[])
        def handle_endtag(self,t):
            if t in ("script","style","template"):self.hidden=max(0,self.hidden-1);return
            if self.hidden:return
            if self.heading and t==self.heading[0]:
                title=" ".join(" ".join(self.heading[1]).split())
                self.heading=None
                if title.casefold()=="current career opportunities with onelife":
                    if self.started:raise ValueError("Repeated career section")
                    self.started=True
                elif self.started and t=="h3":
                    if not title:raise ValueError("Missing card title")
                    self.rows.append([title,[]])
            if t=="a" and self.anchor:
                href,parts=self.anchor;self.anchor=None
                if self.started and " ".join(" ".join(parts).split()).casefold()=="see the offer":
                    u=urlsplit(urljoin(url,href))
                    if not self.rows or u.scheme!="https" or u.netloc!="www.onelife.com" or u.query or u.fragment or not re.fullmatch(pattern,u.path):
                        raise ValueError("Unreviewed OneLife card link")
                    self.rows[-1][1].append(u.path.rstrip("/"))
        def handle_data(self,d):
            if self.hidden:return
            if self.heading:self.heading[1].append(d)
            if self.anchor:self.anchor[1].append(d)
    p=Cards();p.feed(html)
    if not p.started or not 0<len(p.rows)<=25 or any(len(set(links))!=1 for _,links in p.rows):
        raise ValueError("Complete OneLife card inventory not established")
    rows={links[0]:title for title,links in p.rows}
    if len(rows)!=len(p.rows):raise ValueError("Duplicate OneLife role identity")
    return rows

def onelife_verify_email(j,expected):
    from amlradar.model import clean,plain
    from amlradar.sources import expired
    p=j.get("_parser");page=j.get("_page",{})
    u=urlsplit(str(j.get("url","")));final=urlsplit(str(page.get("final_url","")))
    key=u.path.rstrip("/")
    if (u.scheme!="https" or u.netloc!="www.onelife.com" or u.query or u.fragment
        or final.scheme!="https" or final.netloc!=u.netloc or final.path.rstrip("/")!=key
        or final.query or final.fragment or key not in expected or p is None):
        raise ValueError("OneLife detail identity mismatch")
    norm=lambda x:clean(x).casefold()
    if {norm(x) for x in p.h1 if norm(x)}!={norm(expected[key])} or norm(j.get("title"))!=norm(expected[key]):
        raise ValueError("OneLife detail title mismatch")
    visible=" ".join(p.visible().split())
    if (j.get("can_apply") is False or expired(j.get("valid_through"))
        or re.search(r"no longer accepting applications|job (?:not found|no longer available)|position has been filled|this (?:job|position) (?:is no longer|has expired)",visible,re.I)):
        raise ValueError("OneLife role closed")
    if len(plain(j.get("description")))<120:
        raise ValueError("OneLife description insufficient")
    if not re.search(r"Interested candidates should submit their application,\s*only your CV,\s*to the following email address:\s*hr@onelife\.com\b",visible,re.I):
        raise ValueError("Exact explicit OneLife application instruction missing")
    j["apply_url"]=j["url"]
    j["application_evidence"]="Official same-role page explicitly directs applications to HR email; no delivery tested."
    j["active_checked_at"]=dt.datetime.now(dt.timezone.utc).isoformat()
    return j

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
    html=read_page(url);p=Inventory();p.feed(html);visible=" ".join(" ".join(p.visible).split()).casefold()
    mifinity_titles=None
    if sid=="reg50-mifinity-malta":
        from regulator50_inventory import mifinity_open_roles
        mifinity_titles=mifinity_open_roles(html)
    expected=set(mifinity_titles) if mifinity_titles is not None else sms_visible_inventory(html,url,pattern) if sid=="external-sms-group" else {key(h) for h in p.links if key(h)}
    if marker not in visible or not 0<len(expected)<=(100 if sid=="external-betclic" else 25) or p.pagination or re.search(r"\b(?:load more|show more|next page|more vacancies)\b",visible):
        raise ValueError("Single complete public listing not established")
    card_titles=onelife_cards(html,url,pattern) if sid=="external-onelife" else None
    if card_titles is not None and set(card_titles)!=expected:raise ValueError("OneLife card/link inventory mismatch")
    if sid=="external-betclic":
        # Same requisition can appear under multiple locations; distinct URL aliases cannot count twice.
        ids={k.split("/")[2].split("-")[0] for k in expected}
        if len(ids)!=len(expected):raise ValueError("Breezy requisition aliases disagree")
    if sid=="external50b-es-uinku":
        # Factorial embed lists spontaneous applications separately at /embed/apply.
        # Only numeric requisition detail URLs are accepted; never collapse aliases
        # by title or count an open application as a vacancy.
        numbers={k.rsplit("-",1)[1] for k in expected}
        if len(numbers)!=len(expected):
            raise ValueError("Sipay duplicate numeric requisition identity")
    if sid=="external-ganado":
        counts={int(m) for m in re.findall(r"\b([0-9]+)\s+current openings\b",visible)}
        if counts!={len(expected)}:raise ValueError("Ganado advertised inventory count disagrees with visible job links")
    if sid=="external-market-pay":
        counts={int(m) for m in re.findall(r"\b([0-9]+)\s+jobs\b",visible)}
        numeric_ids={re.search(r"/jobs/([0-9]+)-",k)[1] for k in expected}
        if counts!={len(expected)} or len(numeric_ids)!=len(expected):
            raise ValueError("Market Pay advertised count or distinct numerical IDs disagree")
    if sid=="external-fair-play":
        counts={int(m) for m in re.findall(r"\b([0-9]+)\s+vacatures\b",visible)}
        if counts!={len(expected)}:raise ValueError("Fair Play advertised inventory count disagrees")
    if any(not rp.can_fetch(ua,"https://"+host+k) for k in expected):raise PermissionError("Job detail disallowed by robots")
    original=Board.listing;previous=audit.candidate;original_verify=Board.verify
    def checked(board):
        jobs=original(board)
        keys=[key(j.get("url")) for j in jobs]
        if None in keys or len(keys)!=len(set(keys)) or set(keys)!=expected:
            raise ValueError("Direct public listing IDs disagree")
        # Small boards: don't lose AML roles behind generic Learn More links.
        # Use the actual path as an additional candidate signal, not as an
        # eligibility decision or fabricated job title.
        if card_titles is not None:
            for j,k in zip(jobs,keys):j["title"]=card_titles[k]
        if mifinity_titles is not None:
            for j,k in zip(jobs,keys):
                # Prefer actual visible role-card title, not a generic link label.
                if candidate({"title":mifinity_titles[k]}) or not str(j.get("title","")).strip():
                    j["title"]=mifinity_titles[k]
        return jobs
    def select(job):
        k=key(job.get("url")) or ""
        # This small explicitly reviewed board uses generic link labels and
        # some neutral titles hide AML duties. Audit all listed details, within
        # the existing hard 25-role bound; the evaluator still decides fit.
        if sid in ("external50b-es-uinku","external-ganado","external-market-pay","external-fair-play","external-rizzo-farrugia","external-sms-group","external-izola-bank","external-finco-trust","external-onelife"):return True
        return candidate(job) or candidate({"title":re.sub(r"[-_/]+"," ",k)})
    Board.listing=checked;audit.candidate=select
    if card_titles is not None:
        def verify_email(board,j):return onelife_verify_email(j,card_titles)
        Board.verify=verify_email
    try:result=audit_one(row,minutes=4)
    finally:Board.listing=original;audit.candidate=previous;Board.verify=original_verify
    ok=positive_inventory(result,expected)
    if sid=="external50b-es-uinku":
        # The verified Factorial application must belong to the same exact
        # requisition, not the general-interest or another vacancy form.
        for j in result.get("audited",[]):
            if j.get("detail_skipped_outside_geo") or j.get("application_skipped_after_detail_geo"):
                continue
            k=key(j.get("url"))
            u=urlsplit(str(j.get("apply_url") or ""))
            if (k is None or u.scheme!="https" or u.netloc!=host or u.query or u.fragment
                    or u.path.rstrip("/")!=k.replace("/embed/job_posting/","/embed/apply/",1)
                    or j.get("evaluation",{}).get("application_verified") is not True):
                ok=False
                result.setdefault("errors",[]).append("Sipay exact same-requisition application identity missing")
                break
    if mifinity_titles is not None:
        from regulator50_inventory import inventory_proof,reconciled
        result["inventory_reconciliation"]=inventory_proof(sid,["https://"+host+k for k in sorted(expected)])
        ok=ok and reconciled(sid,result)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok


def audit_lever_external(row):
    slug={"external-certik":"certik","external-source-ai":"source.ai"}.get(row["id"])
    if not slug or row["route"]!=["lever","api.lever.co",slug] or row["careers_url"]!="https://jobs.lever.co/"+slug:
        raise ValueError("Unreviewed Lever route")
    url=row["careers_url"]
    rx=re.compile(r"/"+re.escape(slug)+r"/([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})/?$",re.I)
    def key(href):
        u=urlsplit(urljoin(url,href));m=rx.fullmatch(u.path)
        return m[1].lower() if u.scheme=="https" and u.netloc=="jobs.lever.co" and m else None
    page=Anchors();page.feed(read_page(url))
    expected={key(h):title for h,title in page.links.items() if key(h) and title}
    if not expected:raise ValueError("No independent positive job-link evidence")
    original=Board.listing;previous=audit.candidate
    def checked(board):
        jobs=original(board);keys=[key(str(j.get("url") or "")) for j in jobs]
        if None in keys or len(keys)!=len(set(keys)) or set(keys)!=set(expected):
            raise ValueError("Public Lever and extractor job identities disagree")
        for j,k in zip(jobs,keys):
            if candidate({"title":expected[k]}) and not candidate(j):j["title"]=expected[k]
        return jobs
    Board.listing=checked;audit.candidate=candidate
    try:result=audit_one(row,minutes=4)
    finally:Board.listing=original;audit.candidate=previous
    ok=positive_inventory(result,expected)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok



def teamtailor_inventory(page,sitemap,host):
    """Match Teamtailor's advertised count to the employer's full public sitemap."""
    from html.parser import HTMLParser
    base="https://"+host+"/jobs"
    def key(href):
        u=urlsplit(urljoin(base,href))
        if u.scheme!="https" or u.netloc!=host or u.query or u.fragment:return None
        m=re.fullmatch(r"/jobs/([0-9]+)-[a-z0-9-]+/?",u.path)
        return m[1] if m else None
    class Visible(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True);self.hidden=0;self.text=[];self.keys=set()
        def handle_starttag(self,tag,attrs):
            if tag in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if tag=="a":
                k=key(dict(attrs).get("href",""))
                if k:self.keys.add(k)
        def handle_endtag(self,tag):
            if tag in ("script","style","template"):self.hidden=max(0,self.hidden-1)
        def handle_data(self,data):
            if not self.hidden:self.text.append(data)
    p=Visible();p.feed(page)
    s=Visible();s.feed(sitemap)
    # The reviewed Spanish May portal explicitly labels its total "vacantes".
    # Keep English-only matching for every other employer; all independent
    # sitemap identity/count and application checks remain mandatory.
    count_label=r"(?:jobs|vacantes)" if host=="jobs.mayconsulting.es" else r"jobs"
    counts={int(x) for x in re.findall(r"\b([0-9]+)\s+"+count_label+r"\b"," ".join(" ".join(p.text).split()),re.I)}
    if len(counts)!=1 or counts!={len(s.keys)} or not 0<len(s.keys)<=100 or not p.keys or not p.keys<=s.keys:
        raise ValueError("Teamtailor full inventory not established")
    if "job openings" not in " ".join(s.text).casefold():raise ValueError("Teamtailor sitemap marker absent")
    return s.keys,key

def shine_inventory(page,sitemap):
    return teamtailor_inventory(page,sitemap,"careers.shine.co")

TEAMTAILOR_REVIEWED={"external-shine":"careers.shine.co",
    "external-iute-group":"careers.iute.com","external-nordplay":"careers.nordplay.com",
    "external-may-business-consulting":"jobs.mayconsulting.es",
    "external-eeze":"careers.eeze.com","external-wildz-group":"careers.wildz.group"}

def audit_teamtailor_reviewed(row):
    from urllib.robotparser import RobotFileParser
    host=TEAMTAILOR_REVIEWED.get(row["id"])
    if not host:raise ValueError("Unreviewed Teamtailor employer")
    base="https://"+host+"/jobs"
    sitemap="https://"+host+"/sitemap"
    if row["careers_url"]!=base or row["route"]!=["teamtailor",host,""]:
        raise ValueError("Unreviewed Teamtailor route")
    robots=read_page("https://"+host+"/robots.txt")
    if not re.search(r"(?im)^\s*user-agent\s*:",robots):raise ValueError("No readable robots directives")
    rp=RobotFileParser();rp.parse(robots.splitlines());ua="AML339-source-audit/1.0"
    if not all(rp.can_fetch(ua,u) for u in (base,sitemap)) or rp.crawl_delay(ua) or rp.request_rate(ua):
        raise PermissionError("Robots policy requires separate review")
    expected,key=teamtailor_inventory(read_page(base),read_page(sitemap),host)
    old=Board.listing;select=audit.candidate
    def checked(board):
        jobs=old(board)
        keys=[key(str(j.get("url") or "")) for j in jobs]
        if None in keys or len(keys)!=len(set(keys)) or set(keys)!=expected:
            raise ValueError("Teamtailor full official listing differs from extractor")
        if any(not rp.can_fetch(ua,j["url"]) for j in jobs):raise PermissionError("Role access disallowed")
        return jobs
    Board.listing=checked;audit.candidate=candidate
    try:result=audit_one(row,minutes=4)
    finally:Board.listing=old;audit.candidate=select
    ok=positive_inventory(result,expected)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok

def audit_shine(row):
    return audit_teamtailor_reviewed(row)


# Recruitee Careers Site API (public GET, no authentication):
# https://docs.recruitee.com/reference/offers
# An approved employer route is still required. No tenant guessing or automatic
# enrollment; translated/cross-tenant links and incomplete listings fail closed.
RECRUITEE_REVIEWED={"external-vcfc":"vcfc"}

def recruitee_key(url,host):
    u=urlsplit(str(url or ""))
    m=re.fullmatch(r"/o/([a-z0-9]+(?:-[a-z0-9]+)*)/?",u.path)
    return m[1] if u.scheme=="https" and u.netloc==host and not u.query and not u.fragment and m else None

def recruitee_inventory(payload,host):
    if not isinstance(payload,dict) or not isinstance(payload.get("offers"),list):
        raise ValueError("Unexpected Recruitee public API contract")
    offers=payload["offers"]
    if not 0<len(offers)<=100 or any(payload.get(k) for k in ("next","next_page","next_cursor","has_more","pagination")):
        raise ValueError("Empty, oversized or potentially partial Recruitee inventory")
    by={};ids=set()
    for offer in offers:
        if not isinstance(offer,dict):raise ValueError("Invalid public offer")
        k=recruitee_key(offer.get("careers_url"),host)
        ident=offer.get("id")
        title=offer.get("title")
        if (offer.get("status")!="published" or not k or offer.get("slug")!=k
                or type(ident) is not int or ident<=0 or ident in ids or k in by
                or not isinstance(title,str) or not title.strip()):
            raise ValueError("Invalid, unpublished or duplicate Recruitee identity")
        by[k]=title.strip()
        ids.add(ident)
    return by

def recruitee_visible_keys(page,host):
    from html.parser import HTMLParser
    class Visible(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True);self.hidden=0;self.keys=set()
        def handle_starttag(self,tag,attrs):
            if tag in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if tag=="a":
                k=recruitee_key(urljoin("https://"+host+"/",dict(attrs).get("href","")),host)
                if k:self.keys.add(k)
        def handle_endtag(self,tag):
            if tag in ("script","style","template"):self.hidden=max(0,self.hidden-1)
    p=Visible();p.feed(page);return p.keys

def recruitee_reconcile(jobs,expected,host):
    if not isinstance(jobs,list):raise ValueError("Invalid extractor listing")
    keys=[recruitee_key(j.get("url"),host) for j in jobs]
    if None in keys or len(keys)!=len(set(keys)) or set(keys)!=set(expected):
        raise ValueError("Recruitee extractor and public inventory differ")
    # Use the authoritative public title to avoid generic card labels hiding
    # candidates. Do not copy API dates or change downstream verification.
    for j,k in zip(jobs,keys):
        j["title"]=expected[k]
    return jobs

def audit_recruitee(row):
    from urllib.robotparser import RobotFileParser
    slug=RECRUITEE_REVIEWED.get(row["id"])
    if not slug:raise ValueError("Unreviewed Recruitee employer")
    host=slug+".recruitee.com";base="https://"+host+"/"
    api=base+"api/offers/"
    if row["careers_url"]!=base or row["route"]!=["recruitee",host,slug]:
        raise ValueError("Unreviewed Recruitee route")
    robots=read_page(base+"robots.txt")
    if not re.search(r"(?im)^\s*user-agent\s*:",robots):raise ValueError("No readable robots directives")
    rp=RobotFileParser();rp.parse(robots.splitlines());ua="AML339-source-audit/1.0"
    if not all(rp.can_fetch(ua,u) for u in (base,api)) or rp.crawl_delay(ua) or rp.request_rate(ua):
        raise PermissionError("Recruitee robots policy requires separate review")
    expected=recruitee_inventory(json.loads(read_page(api)),host)
    if recruitee_visible_keys(read_page(base),host)!=set(expected):
        raise ValueError("Recruitee public HTML and API inventories differ")
    if any(not rp.can_fetch(ua,base+"o/"+k) or not rp.can_fetch(ua,base+"o/"+k+"/c/new") for k in expected):
        raise PermissionError("Recruitee role or application access disallowed")
    original=Board.listing;previous=audit.candidate
    def checked(board):
        return recruitee_reconcile(original(board),expected,host)
    Board.listing=checked;audit.candidate=candidate
    try:
        # Keep the original site_jobs parser and all downstream verification.
        result=audit_one(dict(row,route=["site_jobs",host,r"^/o/[a-z0-9]+(?:-[a-z0-9]+)*/?$"]),minutes=4)
    finally:
        Board.listing=original;audit.candidate=previous
    ok=positive_inventory(result,expected)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok


# Documented public Personio XML, enabled by the employer. Never use private
# recruiting API credentials or substitute another tenant/domain on failure.
PERSONIO_REVIEWED={
    "reg50-nomupay-europe":("nomupay.jobs.personio.com","en"),
    "external-novicap":("novicap.jobs.personio.com","es"),
    "external-monument-re":("monument-re-insurance.jobs.personio.de","en"),
}

def personio_key(url,host):
    u=urlsplit(str(url or ""))
    m=re.fullmatch(r"/job/([1-9][0-9]*)/?",u.path)
    if u.scheme!="https" or u.netloc!=host or u.fragment or not m:return None
    if u.query and not re.fullmatch(r"language=(?:en|es|de|fr)",u.query):return None
    return m[1]

def personio_xml_inventory(raw):
    from xml.etree import ElementTree as ET
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)",raw,re.I):raise ValueError("Unsafe Personio XML")
    root=ET.fromstring(raw)
    if root.tag!="workzag-jobs" or any(c.tag!="position" for c in root):
        raise ValueError("Unexpected Personio feed structure")
    rows={}
    for p in root:
        ids=p.findall("id");titles=p.findall("name")
        if len(ids)!=1 or len(titles)!=1:raise ValueError("Ambiguous Personio fields")
        key=(ids[0].text or "").strip();title=(titles[0].text or "").strip()
        if not re.fullmatch(r"[1-9][0-9]*",key) or not title or key in rows:
            raise ValueError("Missing or duplicate Personio requisition")
        rows[key]=title
    if not 0<len(rows)<=100:raise ValueError("Empty or oversized Personio feed")
    return rows

def personio_html_keys(page,host):
    from html.parser import HTMLParser
    class Visible(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True);self.hidden=0;self.keys=set()
        def handle_starttag(self,tag,attrs):
            if tag in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if tag=="a":
                k=personio_key(urljoin("https://"+host+"/",dict(attrs).get("href","")),host)
                if k:self.keys.add(k)
        def handle_endtag(self,tag):
            if tag in ("script","style","template"):self.hidden=max(0,self.hidden-1)
    p=Visible();p.feed(page);return p.keys

def personio_reconcile(jobs,expected,host):
    keys=[personio_key(j.get("url"),host) for j in jobs]
    if None in keys or len(keys)!=len(set(keys)) or set(keys)!=set(expected):
        raise ValueError("Personio extractor and XML identities differ")
    for j,k in zip(jobs,keys):
        # Do not populate date, requirements, geography or application status
        # from this independent identity reconciliation.
        if candidate({"title":expected[k]}) or not str(j.get("title","")).strip():
            j["title"]=expected[k]
    return jobs


def personio_xml_descriptions(raw):
    """Use only the documented requisition-specific HTML description blocks."""
    from xml.etree import ElementTree as ET
    from amlradar.model import plain
    titles=personio_xml_inventory(raw)
    root=ET.fromstring(raw);out={}
    for p in root:
        key=(p.findtext("id") or "").strip()
        blocks=[]
        for block in p.findall("./jobDescriptions/jobDescription"):
            heading=(block.findtext("name") or "").strip()
            value=plain(block.findtext("value") or "")
            if value:blocks.append((heading+"\n"+value).strip())
        out[key]="\n".join(blocks)
    if set(out)!=set(titles):raise ValueError("Description identity mismatch")
    return out

def personio_localize_jobs(jobs,expected,descriptions,host,language,sid):
    from amlradar.model import plain
    jobs=personio_reconcile(jobs,expected,host)
    for j in jobs:
        key=personio_key(j["url"],host)
        title=str(j.get("title","")).strip()
        if title.casefold()!=expected[key].casefold():
            raise ValueError("Personio language title mismatch")
        if sid=="external-novicap" and key=="2516722" and title.casefold()=="talent pool":
            # Official general expression of interest, not a requisition for
            # defined work. Keep its inventory identity and never alert on it.
            if descriptions[key].strip() or plain(j.get("description")):
                raise ValueError("Reviewed talent-pool content changed")
            j["_general_interest_only"]=True
            continue
        if len(plain(j.get("description")))<120 and len(plain(descriptions[key]))>=120:
            j["description"]=descriptions[key]
            j["url"]="https://"+host+"/job/"+key+"?language="+language
        # The existing listing has no date evidence; no XML createdAt import.
    return jobs

def personio_confirm_detail(j,host,key,expected_title):
    from amlradar.model import clean
    page=j.get("_page",{});p=j.get("_parser")
    if personio_key(page.get("final_url"),host)!=key or p is None:
        raise ValueError("Personio detail identity mismatch")
    norm=lambda x:clean(x).casefold()
    if {norm(x) for x in p.h1 if norm(x)}!={norm(expected_title)} or norm(j.get("title"))!=norm(expected_title):
        raise ValueError("Personio detail title mismatch")
    links=set()
    for l in p.links:
        u=urlsplit(str(l.get("url","")))
        if (u.scheme=="https" and u.netloc==host and u.path=="/job/"+key+"/apply"
                and not u.fragment and (not u.query or re.fullmatch(r"language=(?:en|es|de|fr)",u.query))):
            links.add(l["url"])
    if len(links)!=1:raise ValueError("Unique same-job application link not established")
    j["apply_url"]=next(iter(links))

def audit_personio(row):
    from urllib.robotparser import RobotFileParser
    approved=PERSONIO_REVIEWED.get(row["id"])
    if approved is None:raise ValueError("Unreviewed Personio employer")
    host,language=approved;base="https://"+host+"/"
    if row["careers_url"]!=base or row["route"]!=["personio",host,""]:
        raise ValueError("Unreviewed Personio route")
    page=base+"?language="+language;feed=base+"xml?language="+language
    robots=read_page(base+"robots.txt")
    if not re.search(r"(?im)^\s*user-agent\s*:",robots):raise ValueError("No readable robots directives")
    rp=RobotFileParser();rp.parse(robots.splitlines());ua="AML339-source-audit/1.0"
    if not all(rp.can_fetch(ua,u) for u in (base,page,feed,base+"xml",base+"xml?language=en")) or rp.crawl_delay(ua) or rp.request_rate(ua):
        raise PermissionError("Personio robots policy requires separate review")
    raw=read_page(feed)
    expected=personio_xml_inventory(raw)
    descriptions=personio_xml_descriptions(raw)
    if personio_html_keys(read_page(page),host)!=set(expected):
        raise ValueError("Personio HTML and XML inventories differ")
    if any(not rp.can_fetch(ua,base+"job/"+k) or not rp.can_fetch(ua,base+"job/"+k+"?apply") for k in expected):
        raise PermissionError("Personio job/application access disallowed")
    original=Board.listing;previous=audit.candidate
    original_read=Board.read_post
    def checked(board):
        return personio_localize_jobs(original(board),expected,descriptions,host,language,row["id"])
    def checked_read(board,j):
        key=personio_key(j.get("url"),host)
        if key not in expected or not rp.can_fetch(ua,j["url"]):
            raise PermissionError("Personio detail access disallowed")
        result=original_read(board,j)
        personio_confirm_detail(j,host,key,expected[key])
        if not rp.can_fetch(ua,j["apply_url"]):
            raise PermissionError("Personio application access disallowed")
        return result
    Board.listing=checked;Board.read_post=checked_read
    audit.candidate=lambda j:not j.get("_general_interest_only") and ((row["id"]!="reg50-nomupay-europe" and len(expected)<=25) or candidate(j))
    try:result=audit_one(row,minutes=4)
    finally:Board.listing=original;Board.read_post=original_read;audit.candidate=previous
    ok=positive_inventory(result,expected)
    if row["id"]=="reg50-nomupay-europe":
        from regulator50_inventory import inventory_proof,reconciled
        result["inventory_reconciliation"]=inventory_proof(row["id"],[base+"job/"+k for k in sorted(expected)])
        ok=ok and reconciled(row["id"],result)
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok

def audit_config(row):
    if row.get('id')=='external50b-es-uinku':
        import sys
        from live_wave119_sipay_qualification import guarded_audit
        result,ok,details=guarded_audit(row,sys.modules[__name__])
        if result is None:
            raise RuntimeError(details['error'] or 'Sipay audit incomplete')
        result['sipay_scope_receipt']=details
        if not ok:result.update(state='listing_failed',list_complete=False)
        return result,ok
    if row.get('route',[None])[0]=='personio':return audit_personio(row)
    if row.get('route',[None])[0]=='recruitee':return audit_recruitee(row)
    if row["id"] in TEAMTAILOR_REVIEWED:return audit_teamtailor_reviewed(row)
    if row.get('route',[None])[0]=='lever':return audit_lever_external(row)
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
