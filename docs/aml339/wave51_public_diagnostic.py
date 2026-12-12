"""Read-only public Bit2Me and Depa diagnostics. Never submit or load application forms."""
import json,re,os
from pathlib import Path
from html.parser import HTMLParser
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.parse import urlsplit,urljoin
from urllib.robotparser import RobotFileParser
UA="AML339-source-audit/1.0"
class SameHost(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if urlsplit(newurl).scheme!="https" or urlsplit(newurl).netloc!=urlsplit(req.full_url).netloc:
            raise ValueError("Cross-origin redirect refused")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def get(url):
    with build_opener(SameHost()).open(Request(url,headers={"User-Agent":UA}),timeout=15) as r:
        raw=r.read(2000001)
        if len(raw)>2000000:raise ValueError("Oversized public page")
        return raw.decode("utf-8","replace"),r.url
def policy(base,urls):
    raw,_=get(base+"/robots.txt")
    if not re.search(r"(?im)^\s*user-agent\s*:",raw):raise ValueError("No readable robots directives")
    rp=RobotFileParser();rp.parse(raw.splitlines())
    if not all(rp.can_fetch(UA,u) for u in urls) or rp.crawl_delay(UA) or rp.request_rate(UA):
        raise PermissionError("robots requires review")
    return rp
class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.hidden=0;self.text=[];self.nodes=[];self.cur=None;self.forms=[];self.inputs=[];self.script_types=[]
    def handle_starttag(self,t,attrs):
        d=dict(attrs)
        if t in ("script","style","template"):
            self.hidden+=1
            if t=="script":self.script_types.append(d.get("type","script"))
        if self.hidden:return
        if t in ("a","button","h1","h2","h3"):
            self.cur=(t,{k:d[k] for k in ("href","id","type","class","aria-label","data-target","data-bs-target","aria-controls","data-toggle","data-bs-toggle","role") if k in d},[])
        if t=="form":
            self.forms.append({k:d[k] for k in ("id","method","action","class") if k in d})
        if t in ("input","textarea","select"):
            self.inputs.append({"type":d.get("type",t),"name":d.get("name",""),"required":"required" in d})
    def handle_endtag(self,t):
        if t in ("script","style","template"):self.hidden=max(0,self.hidden-1);return
        if self.hidden:return
        if self.cur and self.cur[0]==t:
            tag,attrs,parts=self.cur
            self.nodes.append({"tag":tag,"attrs":attrs,"text":" ".join(" ".join(parts).split())[:300]});self.cur=None
    def handle_data(self,d):
        if self.hidden:return
        self.text.append(d)
        if self.cur:self.cur[2].append(d)
def page(url):
    raw,final=get(url);p=Page();p.feed(raw)
    return p,final
def bit2me():
    base="https://empleo.bit2me.com";url=base+"/jobs";rp=policy(base,[url])
    p,final=page(url)
    if final.rstrip("/")!=url:raise ValueError("Listing redirect")
    counts={tuple(map(int,m)) for m in re.findall(r"Tenemos\s+(\d+)\s+ofertas\s+y\s+(\d+)\s+vacantes"," ".join(" ".join(p.text).split()),re.I)}
    links={}
    for n in p.nodes:
        u=urlsplit(urljoin(url,n["attrs"].get("href","")))
        if n["tag"]=="a" and u.scheme=="https" and u.netloc=="empleo.bit2me.com" and re.fullmatch(r"/jobs/[a-z0-9-]+/?",u.path) and not u.query and not u.fragment:
            links[u.geturl()]=n["text"]
    if not 0<len(links)<=10 or counts!={(len(links),len(links))}:raise ValueError("Advertised inventory mismatch")
    details=[]
    for link,title in links.items():
        if not rp.can_fetch(UA,link):raise PermissionError("Role access disallowed")
        q,dest=page(link)
        if dest.rstrip("/")!=link.rstrip("/"):raise ValueError("Role redirected")
        # Record only public markup, never hidden input values or user data.
        details.append({"url":link,"card_title":title,"headings":[n["text"] for n in q.nodes if n["tag"]=="h1"],"application_controls":[n for n in q.nodes if re.search(r"aplica|inscr[ií]b|candidatura|solicita|apply",n["text"],re.I)],"forms":q.forms,"input_types":[v for v in q.inputs if v["type"]!="hidden"],"closed":bool(re.search(r"\boferta cerrada\b"," ".join(q.text),re.I))})
    return {"advertised_counts":sorted(counts),"listed":len(links),"details":details}
def depa():
    base="https://depa.finance";url=base+"/careers";policy(base,[url])
    p,final=page(url)
    if final.rstrip("/")!=url:raise ValueError("Listing redirect")
    return {"visible_role_links":[n for n in p.nodes if n["tag"]=="a" and re.search(r"Valencia|Remote|Open Positions",n["text"],re.I)],"has_compliance_team":bool(re.search(r"\bcompliance team\b"," ".join(p.text),re.I)),"scope":"Listing only. No Notion or application requests."}
out={}
for name,fn in [("bit2me",bit2me),("depa",depa)]:
    try:out[name]=fn()
    except Exception as e:out[name]={"error":type(e).__name__+": "+str(e)[:300]}
    print("WAVE51_DIAG",json.dumps({"source":name,"result":out[name]},ensure_ascii=False),flush=True)
Path(os.environ["GITHUB_WORKSPACE"],"evidence","public_diagnostic.json").write_text(json.dumps(out,ensure_ascii=False,indent=2))
