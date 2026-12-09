#!/usr/bin/env python3
"""Read-only, bounded official career-page qualification. Never visit LinkedIn,
submit forms or accept a partial listing as production coverage."""
import argparse,json,re,time
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit
from urllib.robotparser import RobotFileParser
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import urllib.request as ur

UA="AML339-source-audit/1.0"
SOURCES={
 "coingate":"https://coingate.com/career",
 "paystrax":"https://paystrax.com/career/",
 "caml":"https://www.caml.lt/career",
 "ria-money-transfer":"https://careers.riamoneytransfer.com/search/jobs",
}
class Page(HTMLParser):
    def __init__(self):
        super().__init__();self.links=set();self.visible=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ("script","style"):self.hidden+=1
        if tag=="a" and a.get("href"):self.links.add(a["href"])
    def handle_endtag(self,tag):
        if tag in ("script","style"):self.hidden=max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden:self.visible.append(data.strip())

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",choices=SOURCES,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    url=SOURCES[a.source];origin=urlsplit(url)
    original_open=ur.OpenerDirector.open
    rules=None;last=None
    def bounded_open(self,request,*args,**kw):
        nonlocal last
        raw=request.full_url if hasattr(request,"full_url") else str(request)
        u=urlsplit(raw)
        method=request.get_method() if hasattr(request,"get_method") else "GET"
        if u.scheme!="https" or u.netloc!=origin.netloc or method not in ("GET","HEAD"):
            raise ValueError("Outside reviewed read-only employer origin")
        if u.path!="/robots.txt" and (rules is None or not rules.can_fetch(UA,raw)):
            raise ValueError("Robots permission not established")
        if last is not None:time.sleep(max(0,1.0-(time.monotonic()-last)))
        last=time.monotonic()
        return original_open(self,request,*args,**kw)
    ur.OpenerDirector.open=bounded_open
    def get(target):
        with urlopen(Request(target,headers={"User-Agent":UA,"Accept":"text/html,text/plain"}),timeout=15) as response:
            raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError("Bounded response exceeded")
            return raw.decode("utf-8","replace")
    try:
        # Fail closed if policy cannot be retrieved or is not a valid robots file.
        robots=get("https://"+origin.netloc+"/robots.txt")
        if not re.search(r"(?im)^\s*user-agent\s*:",robots):
            raise ValueError("No readable robots directives")
        rules=RobotFileParser();rules.parse(robots.splitlines())
        page=Page();page.feed(get(url));visible=" ".join(page.visible)
        targets={urljoin(url,h) for h in page.links}
        def same(u,pattern):
            s=urlsplit(u)
            return s.scheme=="https" and s.netloc==origin.netloc and bool(re.fullmatch(pattern,s.path))
        if a.source=="coingate":
            links={u for u in targets if same(u,r"/career/[a-z0-9-]+/?")}
            report={"listing_links":len(links),"three_fincrime_titles_visible":all(x in visible.casefold() for x in ("fincrime kyb specialist","fincrime transaction monitoring analyst","deputy head of fincrime")),"limitations":"Listing only; employer directs applications to LinkedIn, no LinkedIn request made."}
        elif a.source=="paystrax":
            links={re.search(r"/jobs/view/[^/?#]*?(\d+)/?$",urlsplit(u).path)[1] for u in targets if urlsplit(u).hostname in ("www.linkedin.com","lt.linkedin.com","linkedin.com") and re.search(r"/jobs/view/[^/?#]*?(\d+)/?$",urlsplit(u).path)}
            report={"external_job_ids":len(links),"target_titles_visible":all(x in visible.casefold() for x in ("merchant underwriting analyst","ongoing due diligence analyst")),"limitations":"Employer listing only; no external application verification or LinkedIn requests."}
        elif a.source=="caml":
            report={"kyc_cdd_title_visible":bool(re.search(r"KYC\s*/\s*CDD Analyst",visible,re.I)),"limitations":"Inline vacancies; no verified separate job IDs, dates or role-specific application route."}
        else:
            # Employer-declared complete inventory count: no category-only coverage claim.
            def total(text):
                matches=re.findall(r"Showing\s+(\d+)\s*[-–]\s*(\d+)\s+of\s+(\d+)\s+result",text,re.I)
                if len(set(matches))!=1:raise ValueError("Ambiguous page count")
                return tuple(map(int,matches[0]))
            start,end,n=total(visible)
            if start!=1 or n<=0 or n>250 or end!=min(25,n):raise ValueError("Unexpected pagination")
            ids=set()
            for i in range(1,(n+24)//25+1):
                if i==1:q=page
                else:q=Page();q.feed(get(url+"?page="+str(i)))
                s,e,m=total(" ".join(q.visible))
                if (s,e,m)!=((i-1)*25+1,min(i*25,n),n):raise ValueError("Listing changed during audit")
                new={urlsplit(urljoin(url,h)).path.split("/")[2].split("-")[0] for h in q.links if same(urljoin(url,h),r"/jobs/\d+-[a-z0-9-]+/?")}
                if len(new)!=e-s+1 or ids&new:raise ValueError("Missing or repeated job IDs")
                ids|=new
            if len(ids)!=n:raise ValueError("Incomplete listing")
            report={"declared_total":n,"distinct_job_ids":len(ids),"complete_listing":True,"limitations":"Full listing only; original dates, detail and application verification still required."}
        report.update(source=a.source,mode="RESEARCH_ONLY_NO_ENROLLMENT",robots_checked=True,production_enabled=False)
        a.out.write_text(json.dumps(report,indent=2)+"\n")
        print("PRIORITY_EMPLOYER_RESULT",json.dumps(report),flush=True)
    finally:
        ur.OpenerDirector.open=original_open
if __name__=="__main__":main()
