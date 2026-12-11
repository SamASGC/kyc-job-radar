"""Read-only SOFTSWISS inventory proof, separate from employer admission.

Follow only visible next-page links. No hidden APIs, form submits, guessed
pagination or retries. Positive inventory does not establish application fit.
"""
import argparse,json,re,time
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.robotparser import RobotFileParser
from hourly_http_guard import Guard,load,save,now

ROOT="https://careers.softswiss.com/vacancies/"
HOST="careers.softswiss.com"
UA="AML339-source-audit/1.0"
MAX_PAGES=12
SIZE=6

def clean(s):return " ".join(s.split())

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden=0;self.visible=[];self.links=[];self.anchor=None
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","template"):self.hidden+=1
        if not self.hidden and tag=="a":
            self.anchor=(dict(attrs).get("href",""),[])
    def handle_endtag(self,tag):
        if tag in ("script","style","template"):self.hidden=max(0,self.hidden-1)
        if not self.hidden and tag=="a" and self.anchor is not None:
            href,parts=self.anchor;self.links.append((href,clean(" ".join(parts))));self.anchor=None
    def handle_data(self,data):
        if not self.hidden:
            self.visible.append(data)
            if self.anchor is not None:self.anchor[1].append(data)

def same_origin(url):
    u=urlsplit(url)
    return u.scheme=="https" and u.netloc==HOST and not u.fragment

def parse_page(page,url,index):
    p=Page();p.feed(page)
    counts={int(x) for x in re.findall(r"\b(\d+)\s+Open Vacancies\b",clean(" ".join(p.visible)),re.I)}
    if len(counts)!=1:raise ValueError("Missing or conflicting advertised count")
    total=counts.pop()
    if not 0<total<=SIZE*MAX_PAGES:raise ValueError("Unreviewed inventory size")
    roles={};nexts=set()
    for href,label in p.links:
        target=urljoin(url,href)
        if not same_origin(target):
            if label.casefold()=="next page":raise ValueError("Off-origin pagination")
            continue
        u=urlsplit(target)
        if label.casefold()=="next page":
            if u.path not in ("/vacancies","/vacancies/") or u.query!="pages="+str(index+1):
                raise ValueError("Unexpected pagination destination")
            nexts.add(target);continue
        if not u.query and re.fullmatch(r"/vacancies/[a-z0-9-]+/?",u.path):
            key=u.path.rstrip("/")
            if not label:raise ValueError("Role identity without visible text")
            if key in roles and roles[key]!=label:raise ValueError("Conflicting role labels")
            roles[key]=label
    expected=min(SIZE,total-(index-1)*SIZE)
    if expected<=0 or len(roles)!=expected:raise ValueError(f"Unexpected page cardinality: page={index}, expected={expected}, observed={len(roles)}, advertised={total}")
    remaining=index*SIZE<total
    if len(nexts)!=int(remaining):raise ValueError("Missing or unexpected next-page link")
    return total,roles,next(iter(nexts),None)

def inventory(fetch):
    index=1;url=ROOT;total=None;roles={};seen=set();pages=[]
    while url:
        if index>MAX_PAGES or url in seen:raise ValueError("Pagination loop or budget exceeded")
        seen.add(url)
        n,current,nxt=parse_page(fetch(url),url,index)
        if total is not None and n!=total:raise ValueError(f"Advertised total changed during scan: page={index}, initial={total}, observed={n}")
        if roles.keys() & current.keys():raise ValueError("Duplicate requisition across pages")
        total=n;roles.update(current);pages.append({"url":url,"count":len(current)})
        url=nxt;index+=1
    if len(roles)!=total:raise ValueError("Incomplete advertised inventory")
    # Recheck the first page once to catch same-count reordering during scan.
    n,first,_=parse_page(fetch(ROOT),ROOT,1)
    if n!=total or list(first)!=list(roles)[:len(first)]:
        raise ValueError("Inventory changed during scan")
    return {"inventory_complete":True,"advertised":total,"pages":pages,"identities":sorted(roles)}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        raise ValueError("Redirect requires separate review")

def guarded_inventory(prior,receipt):
    guard=Guard(load(prior),receipt,set())
    save(receipt,{})
    opener=build_opener(NoRedirect())
    rules=None;last=None;interval=1.0
    def fetch(url):
        nonlocal last
        if not same_origin(url):raise ValueError("Outside reviewed origin")
        if urlsplit(url).path!="/robots.txt" and (rules is None or not rules.can_fetch(UA,url)):
            raise PermissionError("Robots permission not established")
        if last is not None:time.sleep(max(0,interval-(time.monotonic()-last)))
        last=time.monotonic()
        with guard.request(opener.open,Request(url,headers={"User-Agent":UA,"Accept":"text/html,text/plain"}),timeout=15) as r:
            raw=r.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError("Response exceeds bounded size")
        return raw.decode("utf-8","replace")
    robots=fetch("https://"+HOST+"/robots.txt")
    if not re.search(r"(?im)^\s*user-agent\s*:",robots):raise ValueError("No readable robots directives")
    rules=RobotFileParser();rules.parse(robots.splitlines())
    rate=rules.request_rate(UA)
    interval=max(1.0,rules.crawl_delay(UA) or 1.0,rate.seconds/rate.requests if rate else 1.0)
    if interval>10:raise ValueError("Crawl delay exceeds audit budget")
    return inventory(fetch)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--prior",type=Path,required=True);p.add_argument("--receipt",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        result=guarded_inventory(a.prior,a.receipt)
    except Exception as exc:
        result={"inventory_complete":False,"error":type(exc).__name__+": "+str(exc)[:240]}
    result.update(source="external-softswiss",checked_at_utc=now().isoformat(),admission_verified=False,mode="INVENTORY_ONLY")
    a.out.write_text(json.dumps(result,indent=2)+"\n")
    print("SOFTSWISS_INVENTORY",json.dumps(result),flush=True)
    if not result["inventory_complete"]:raise SystemExit("Inventory not proven")

if __name__=="__main__":main()
