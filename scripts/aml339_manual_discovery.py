"""Low-frequency, read-only discovery of manual-review leads on approved employer pages.

No LinkedIn fetch, form submission, hidden endpoints or verified-alert promotion.
Only factual title, location and public review link are retained.
"""
from __future__ import annotations
import argparse, datetime as dt, json, os, re, sys, tempfile, time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from urllib.robotparser import RobotFileParser
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"experiments"/"aml339"))
from scripts import aml339_manual_review as manual
from hourly_http_guard import Guard, load as load_pauses, merge as merge_pauses, save as save_pauses, PausedHost

UTC=dt.timezone.utc
UA="AML339-source-audit/1.0"
RELEVANT=re.compile(r"\b(?:AML|KYC|KYB|CDD|EDD|financial crime|anti.money laundering|transaction monitoring|due diligence|sanctions|screening|merchant underwriting|source of (?:funds|wealth))\b",re.I)
EXCLUDE=re.compile(r"\b(?:senior|lead|head|director|manager|MLRO|principal|engineer|developer|product|platform|sales|intern)\b",re.I)
LANGUAGE=re.compile(r"\b(?:fluent|native|fluency in|proficien(?:t|cy) in)\s+(?:Lithuanian|Estonian|Maltese|German)\b",re.I)
LI=re.compile(r"/jobs/view/(?:[a-zA-Z0-9-]*-)?(\d+)/?")
LOCATION=re.compile(r"\b(?:Vilnius|Klaip[eė]da|Kaunas|Tallinn|Tartu|Riga|Madrid|Valencia|M[aá]laga|Saint Julian.s|St\. Julian.s|Sliema|Birkirkara|Ta. Xbiex|Valletta),\s*(?:Lithuania|Estonia|Malta|Spain|Latvia)\b",re.I)

def clean(value):return " ".join(value.split())
def now():return dt.datetime.now(UTC)

class Headings(HTMLParser):
    """Segment visible HTML by headings, keeping only link destinations and text."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[];self.row=None;self.heading=None;self.parts=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ("script","style","template"):self.hidden+=1
        if self.hidden:return
        if re.fullmatch(r"h[1-6]",tag):
            self.heading=tag;self.parts=[]
        elif tag=="a" and self.row is not None and a.get("href"):
            self.row["links"].append(a["href"])
    def handle_endtag(self,tag):
        if tag in ("script","style","template"):
            self.hidden=max(0,self.hidden-1);return
        if self.hidden:return
        if self.heading==tag:
            title=clean(" ".join(self.parts));self.heading=None
            if title and title not in ("+","−","-"):
                self.row={"title":title,"text":[],"links":[]}
                self.rows.append(self.row)
    def handle_data(self,data):
        if self.hidden:return
        if self.heading:self.parts.append(data)
        elif self.row is not None and data.strip():self.row["text"].append(clean(data))

def section(page,start,end):
    p=Headings();p.feed(page)
    result=[];inside=False;finished=False
    for r in p.rows:
        label=r["title"].casefold()
        if label==start:inside=True;continue
        if inside and label in end:finished=True;break
        if inside:result.append(r)
    if not finished or not result:raise ValueError("Expected complete listing section not established")
    return result

def entry(employer,ident,title,loc,link,stamp):
    return {"id":ident,"employer":employer,"title":title,"location":loc,
            "source_url":manual.SOURCE_URLS[employer],"review_url":link,
            "observed_at":stamp.isoformat(),"requirements_status":"not_available",
            "reason":"Detectada en el listado oficial. Comprobar funciones, experiencia, idioma, fecha original y candidatura; no se ha verificado el anuncio de destino."}

def paystrax(page,stamp):
    rows=section(page,"open vacancies",{"our teams"})
    by={}
    for row in rows:
        title=row["title"];body=clean(" ".join(row["text"]))
        ids=set()
        for link in row["links"]:
            u=urlsplit(urljoin(manual.SOURCE_URLS["PAYSTRAX"],link))
            m=LI.fullmatch(u.path)
            if u.scheme=="https" and u.hostname in ("www.linkedin.com","linkedin.com","lt.linkedin.com") and m:
                ids.add(m[1])
        locations=set(LOCATION.findall(body))
        if not ids:continue
        if len(ids)!=1 or len(locations)!=1:raise ValueError("Ambiguous vacancy card")
        ident=next(iter(ids));loc=next(iter(locations))
        signature=(title,loc)
        if ident in by and by[ident]!=signature:raise ValueError("Conflicting repeated job ID")
        by[ident]=signature
    if not by:raise ValueError("No positive job-card evidence")
    out=[]
    for ident,(title,loc) in by.items():
        if not RELEVANT.search(title) or EXCLUDE.search(title):continue
        if not loc.casefold().endswith(manual.COUNTRIES) or "barcelona" in loc.casefold():continue
        out.append(entry("PAYSTRAX","paystrax-"+ident,title,loc,
                         "https://www.linkedin.com/jobs/view/"+ident+"/",stamp))
    return out,len(by)

def caml(page,stamp):
    rows=section(page,"current openings",{"let us know about you","tell us about your engagement"})
    out=[];seen=set();listed=0
    for row in rows:
        title=row["title"];body=clean(" ".join(row["text"]))
        # Recognize role cards, not subheadings such as Requirements.
        if not re.search(r"\b(?:full.time|part.time)\b",body,re.I):continue
        if not re.search(r"\bVilnius\b",body,re.I):continue
        listed+=1
        if not RELEVANT.search(title) or EXCLUDE.search(title) or LANGUAGE.search(body):continue
        # Require explicit junior/mid level, not a senior role of unknown scope.
        if not re.search(r"\b(?:junior.mid|junior|mid)\b",body,re.I) or re.search(r"\bmid.senior\b",body,re.I):continue
        ident="caml-"+manual.normalize(title)
        if ident in seen:continue
        seen.add(ident)
        out.append(entry("CAML",ident,title,"Vilnius, Lithuania",manual.SOURCE_URLS["CAML"],stamp))
    if not listed:raise ValueError("No positive role-card evidence")
    return out,listed

class SameOrigin(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        raise ValueError("Redirect requires review")

def fetch_board(employer,prior,receipt):
    url=manual.SOURCE_URLS[employer];origin=urlsplit(url).netloc
    guard=Guard(prior,receipt,set())
    opener=build_opener(SameOrigin())
    rules=None;last=None
    def fetch(target):
        nonlocal last
        u=urlsplit(target)
        if u.scheme!="https" or u.netloc!=origin:raise ValueError("Outside reviewed origin")
        if u.path!="/robots.txt" and (rules is None or not rules.can_fetch(UA,target)):
            raise ValueError("Robots permission not established")
        if last is not None:time.sleep(max(0,1.0-(time.monotonic()-last)))
        last=time.monotonic()
        req=Request(target,headers={"User-Agent":UA,"Accept":"text/html,text/plain"})
        with guard.request(opener.open,req,timeout=15) as response:
            raw=response.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError("Response exceeds bounded size")
        return raw.decode("utf-8","replace")
    robots=fetch("https://"+origin+"/robots.txt")
    if not re.search(r"(?im)^\s*user-agent\s*:",robots):raise ValueError("No readable robots directives")
    rules=RobotFileParser();rules.parse(robots.splitlines())
    if not rules.can_fetch(UA,url):raise ValueError("Robots disallows career page")
    # Honor any explicit crawl delay before the listing request.
    delay=rules.crawl_delay(UA)
    if delay and delay>10:raise ValueError("Crawl delay exceeds audit budget")
    if delay:time.sleep(delay)
    return fetch(url)

def atomic_json(path,doc):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    temp.replace(path)

def refresh(input_file,shared_pauses,local_pauses,force=False):
    doc=json.loads(input_file.read_text(encoding="utf-8"))
    stamp=now()
    # Validate curated input before replacing anything.
    manual.select(doc,now=stamp)
    old=doc.get("source_status",{})
    prior=merge_pauses(load_pauses(shared_pauses),[load_pauses(local_pauses)],stamp)
    entries=[];statuses={}
    for employer,parser in (("PAYSTRAX",paystrax),("CAML",caml)):
        prev=old.get(employer,{})
        last=prev.get("attempted_at")
        if prev.get("state")=="access_review_required" or (
            not force and last and stamp<manual.timestamp(last)+dt.timedelta(hours=24)):
            statuses[employer]=prev
            entries.extend(e for e in doc["entries"] if e["employer"]==employer)
            continue
        receipt=local_pauses.with_name("manual_receipt_"+employer.lower()+".json")
        save_pauses(receipt,{})
        state={"attempted_at":stamp.isoformat()}
        try:
            page=fetch_board(employer,prior,receipt)
            found,listed=parser(page,stamp)
            # Validate entire batch before making it available.
            manual.select({"schema":"aml339_manual_review_input_v1","entries":found},now=stamp)
            entries.extend(found)
            state.update(state="listing_observed",listed=listed,leads=len(found))
        except HTTPError as exc:
            state.update(state="access_review_required" if exc.code in (401,403) else "unavailable",
                         reason="HTTP "+str(exc.code))
        except PausedHost:
            state.update(state="unavailable",reason="provider cooldown")
        except (ValueError,OSError) as exc:
            state.update(state="unavailable",reason=type(exc).__name__)
        finally:
            prior=merge_pauses(prior,[load_pauses(receipt)],now())
            receipt.unlink(missing_ok=True)
        statuses[employer]=state
        print("MANUAL_DISCOVERY",json.dumps({"employer":employer,**state}),flush=True)
    updated={"schema":"aml339_manual_review_input_v1","refresh_mode":"daily_official_listing",
             "source_status":statuses,"entries":entries}
    manual.select(updated,now=stamp)
    save_pauses(local_pauses,prior)
    atomic_json(input_file,updated)
    return updated

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",type=Path,required=True)
    p.add_argument("--shared-pauses",type=Path,required=True)
    p.add_argument("--local-pauses",type=Path,required=True)
    p.add_argument("--force",action="store_true",help="Isolated qualification only")
    a=p.parse_args()
    refresh(a.input,a.shared_pauses,a.local_pauses,a.force)
if __name__=="__main__":main()
