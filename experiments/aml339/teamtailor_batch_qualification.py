"""Isolated Teamtailor batch qualification; never publishes or changes alert history."""
import datetime as dt, hashlib, json, re, sys, time, unicodedata, zipfile
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from urllib.request import Request,build_opener
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree as ET
from html.parser import HTMLParser
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.aml339_manual_discovery import CareerLinks, SameOrigin
from hourly_http_guard import Guard, load, save, merge, now

BOARDS=[
 ("may-business-consulting","https://jobs.mayconsulting.es",False,["maybusinessconsulting","mbc","mayconsulting"]),
 ("market-pay","https://careers.market-pay.com",False,["marketpay","marketpaygateway","marketpaynordicbaltics"]),
 ("nordplay","https://careers.nordplay.com",False,["nordplay","nordplaygroup"]),
 ("hhhub","https://careers.hhhub.eu",True,["hhhub","hhhubuab"]),
 ("italent-plus","https://italentplus.teamtailor.com",True,["italentplus"]),
 ("jobmatchingpartner","https://www.jobmatchingpartner.com",True,["jobmatchingpartner"]),
]
UA="AML339-source-audit/1.0"
RELEVANT=re.compile(r"\b(?:AML|KYC|KYB|CDD|EDD|financial crime|anti.money laundering|transaction monitoring|due diligence|sanctions|screening|merchant underwriting|source of (?:funds|wealth)|prevenci[oó]n de blanqueo|compliance|fraud)\b",re.I)
DUTIES=re.compile(r"(?:\b(?:perform|conduct|handling|review|analyse|analyze|monitor|realizar|ejecutar|gestionar|analizar)\w*\b.{0,100}\b(?:AML|KYC|KYB|screening|transaction monitoring|due diligence|sanctions)\b)",re.I)
COUNT=re.compile(r"\b(\d+)\s+(?:jobs?|vacantes?|ofertas?(?:\s+de\s+empleo)?|offres?(?:\s+d.emploi)?|postes?)\b",re.I)
class Evidence(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.heading=None;self.headings=[];self.visible=[];self.hidden=0;self.control=None;self.controls=[];self.links=[]
    def handle_starttag(self,t,attrs):
        a=dict(attrs)
        if t in ("script","style","template"):self.hidden+=1
        if self.hidden:return
        if t=="h1":self.heading=[]
        if t=="a" and a.get("href"):self.links.append(a["href"])
        if t in ("button","a") and not self.control:self.control=(t,a,[])
    def handle_endtag(self,t):
        if t in ("script","style","template"):self.hidden=max(0,self.hidden-1);return
        if self.hidden:return
        if t=="h1" and self.heading is not None:self.headings.append(" ".join(" ".join(self.heading).split()));self.heading=None
        if self.control and self.control[0]==t:
            tag,a,parts=self.control
            if "disabled" not in a and "hidden" not in a and a.get("aria-disabled")!="true":
                self.controls.append((" ".join(" ".join(parts).split()),{k:v for k,v in a.items() if k in ("href","data-action","data-controller","aria-controls","type")}))
            self.control=None
    def handle_data(self,d):
        if self.hidden:return
        self.visible.append(d)
        if self.heading is not None:self.heading.append(d)
        if self.control:self.control[2].append(d)
def norm(s):return "".join(c for c in unicodedata.normalize("NFKD",str(s).casefold()) if c.isascii() and c.isalnum())
def local(tag):return tag.rsplit("}",1)[-1]
def field(el,name):return next((x.text or "" for x in el if local(x.tag)==name),"").strip()
def identity(origin,url):
    u=urlsplit(urljoin(origin+"/",url));m=re.fullmatch(r"/jobs/([0-9]+)-[^/]+/?",u.path)
    return m[1] if u.scheme=="https" and u.netloc==urlsplit(origin).netloc and m else None
def parse_rss(raw,origin):
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)",raw,re.I):raise ValueError("DTD/entity rejected")
    root=ET.fromstring(raw)
    if root.tag!="rss":raise ValueError("Not RSS")
    by={};guids=set()
    for item in root.findall("./channel/item"):
        url=field(item,"link");ident=identity(origin,url);guid=field(item,"guid");title=field(item,"title");desc=field(item,"description");date=field(item,"pubDate")
        if not all((ident,guid,title,desc,date)) or ident in by or guid in guids:raise ValueError("Invalid/duplicate RSS job")
        stamp=parsedate_to_datetime(date)
        if stamp.tzinfo is None or stamp>now():raise ValueError("Invalid RSS date")
        p=Evidence();p.feed(desc);body=" ".join(p.visible)
        locations=[]
        for loc in item.iter():
            if local(loc.tag)=="location":
                locations.append({local(x.tag):x.text for x in loc if local(x.tag) in ("name","city","country","countryCode","country_code") and x.text})
        by[ident]={"id":ident,"guid":guid,"title":title,"url":url,"published_rss":stamp.isoformat(),"locations":locations,"candidate":bool(RELEVANT.search(title) or DUTIES.search(body))}
        guids.add(guid)
    return by
def audit(sid,origin,agency,aliases,prior,out):
    host=urlsplit(origin).netloc;guard=Guard(prior,out,set());opener=build_opener(SameOrigin())
    rules=None;last=None;delay=1
    def fetch(path):
        nonlocal last
        url=urljoin(origin+"/",path);u=urlsplit(url)
        if u.scheme!="https" or u.netloc!=host:raise ValueError("Unreviewed origin")
        if u.path!="/robots.txt" and not rules.can_fetch(UA,url):raise PermissionError("robots disallows")
        if last is not None:time.sleep(max(0,delay-(time.monotonic()-last)))
        last=time.monotonic()
        req=Request(url,headers={"User-Agent":UA,"Accept":"application/rss+xml, application/xml, text/xml, text/html, text/plain"})
        with guard.request(opener.open,req,timeout=12) as res:raw=res.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError("Response bound exceeded")
        return raw
    robots=fetch("/robots.txt").decode("utf-8")
    if not re.search(r"(?im)^\s*user-agent\s*:",robots):raise ValueError("No readable robots directives")
    rules=RobotFileParser();rules.parse(robots.splitlines())
    delay=max(1,rules.crawl_delay(UA) or 1)
    rate=rules.request_rate(UA)
    if rate:delay=max(delay,rate.seconds/rate.requests)
    if delay>10:raise ValueError("Crawl delay exceeds bound")
    p=CareerLinks();p.feed(fetch("/jobs").decode("utf-8","replace"))
    counts=set(map(int,COUNT.findall(" ".join(p.visible))))
    if len(counts)!=1:raise ValueError("No unique declared board count: "+str(sorted(counts)))
    count=next(iter(counts))
    if not 0<count<100:raise ValueError("Board count outside one-feed bound")
    rows=parse_rss(fetch("/jobs.rss"),origin)
    keys={identity(origin,h) for h,t in p.links if identity(origin,h)}
    # Bounded page traversal only when the public list does not fit on page one.
    for page in range(2,7):
        if len(keys)>=count:break
        pp=CareerLinks();pp.feed(fetch("/jobs?page="+str(page)).decode("utf-8","replace"))
        kk={identity(origin,h) for h,t in pp.links if identity(origin,h)}
        if not kk-keys:break
        keys|=kk
    result={"id":sid,"origin":origin,"agency":agency,"board_count":count,"html_unique":len(keys),"rss_count":len(rows),"exact_identity_agreement":set(rows)==keys and len(keys)==count,"relevant":[]}
    if not result["exact_identity_agreement"]:
        result["status"]="INCOMPLETE_LISTING";return result
    candidates=[r for r in rows.values() if r["candidate"]]
    result["candidate_count"]=len(candidates)
    if len(candidates)>12:
        result["status"]="DETAIL_BUDGET_EXCEEDED";return result
    for r in candidates:
        try:
            detail=Evidence();detail.feed(fetch(r["url"]).decode("utf-8","replace"))
            title_ok=norm(r["title"]) in {norm(x) for x in detail.headings}
            text=" ".join(detail.visible)
            apply_links=[h for h in detail.links if re.fullmatch(r"/jobs/"+r["id"]+r"-[^/]+/applications/new/?",urlsplit(urljoin(origin+"/",h)).path) and urlsplit(urljoin(origin+"/",h)).netloc==host]
            controls=[(label,a) for label,a in detail.controls if re.fullmatch(r"(?:Apply(?: for this job)?|Enviar CV|Postuler|Solicitar empleo|Inscribirse)",label,re.I)]
            result["relevant"].append({**r,"detail_title_match":title_ok,"detail_text_relevant":bool(RELEVANT.search(text)),"apply_link":bool(apply_links),"apply_control_observed":bool(controls),"closed_marker":bool(re.search(r"no longer accepting applications|job is no longer available|offre expirée|oferta ya no está disponible",text,re.I))})
        except Exception as e:
            result["relevant"].append({**r,"detail_error":type(e).__name__+": "+str(e)[:160]})
            # Stop after any access refusal or unexpected request error; never retry.
            break
    result["status"]="LISTING_AND_DETAIL_EVIDENCE" if len(result["relevant"])==len(candidates) and all(x.get("detail_title_match") and not x.get("closed_marker") and (x.get("apply_link") or x.get("apply_control_observed")) for x in result["relevant"]) else "DETAIL_EVIDENCE_INCOMPLETE"
    return result
def main():
    outdir=Path("evidence");outdir.mkdir(exist_ok=True)
    archive=Path("experiments/aml339/full_original_339_sources.zip")
    assert hashlib.sha256(archive.read_bytes()).hexdigest()=="e8a08263115c4bbbaf02d4a4ae59431a7e4b16a0a7c79e339ff2f53ef9aadc02"
    with zipfile.ZipFile(archive) as z:
        names=[n for n in z.namelist() if n.rsplit("/",1)[-1]=="fuentes.json"];assert len(names)==1
        original=json.loads(z.read(names[0]))["sources"]
    assert len(original)==339
    registry=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
    published=json.loads(Path("public/aml339/desktop.json").read_text())["sources"]
    shared=Path("data/aml339_http_cooldowns.json");assert shared.is_file()
    prior=merge(load(shared),[load(Path("data/aml339_manual_review_pauses.json"))],now())
    reports=[]
    for sid,origin,agency,aliases in BOARDS:
        aliases=set(aliases)|{norm(sid)}
        matches=[]
        for kind,arr in (("original",original),("registry",registry),("published",published)):
            for row in arr:
                names={norm(row.get(k,"")) for k in ("id","name","legal_name","employer")}
                if names&aliases or urlsplit(origin).netloc in json.dumps(row).casefold():
                    matches.append({"inventory":kind,"id":row.get("id"),"name":row.get("name"),"status":row.get("status")})
        receipt=outdir/("http_pause_"+sid+".json");save(receipt,{})
        if any(m["inventory"]=="published" and m["status"]=="verified" for m in matches):
            r={"id":sid,"status":"ALREADY_VERIFIED_NO_REQUEST","agency":agency}
        else:
            try:r=audit(sid,origin,agency,aliases,prior,receipt)
            except Exception as e:r={"id":sid,"origin":origin,"agency":agency,"status":"STOPPED","reason":type(e).__name__+": "+str(e)[:200]}
        prior=merge(prior,[load(receipt)],now())
        r["inventory_matches"]=matches
        reports.append(r)
        print("TEAMTAILOR_BATCH_RESULT",json.dumps(r,ensure_ascii=False),flush=True)
        (outdir/"summary.json").write_text(json.dumps(reports,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
