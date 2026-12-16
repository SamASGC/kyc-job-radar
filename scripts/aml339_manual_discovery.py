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
from scripts import aml339_teamtailor_manual as teamtailor
from scripts import aml339_regulated_listings as regulated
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
                self.row={"title":title,"level":tag,"text":[],"links":[]}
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

# Explicitly conservative: a known incompatible requirement cannot be promoted
# even to the complementary list. Unclear mandatory language is held for review.
MORE_EXCLUDE=re.compile(r"\b(?:board member|chief|CEO|CFO|CTO|DMLRO|deputy head)\b",re.I)
LANGUAGE_BARRIER=re.compile(r"\b(?:fluen\w*|native|proficien\w*|command|spoken|written|required|mandatory)\b[^.;\n]{0,80}\b(?:Lithuanian|Estonian|Maltese|German)\b|\b(?:Lithuanian|Estonian|Maltese|German)\b[^.;\n]{0,60}\b(?:fluen\w*|native|proficien\w*|language|spoken|written|required|mandatory)\b",re.I)
YEARS_BARRIER=re.compile(r"\b(?:at least |minimum(?: of)? |over |more than )?([4-9]|[1-9][0-9])\+?\s*(?:years|yrs)\b",re.I)

def incompatible(title,requirements):
    return bool(EXCLUDE.search(title) or MORE_EXCLUDE.search(title)
                or LANGUAGE_BARRIER.search(requirements) or YEARS_BARRIER.search(requirements))

class CareerLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links=[];self.href=None;self.parts=[];self.visible=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","template"):self.hidden+=1
        if not self.hidden and tag=="a":
            self.href=dict(attrs).get("href");self.parts=[]
    def handle_endtag(self,tag):
        if tag in ("script","style","template"):self.hidden=max(0,self.hidden-1)
        if not self.hidden and tag=="a" and self.href is not None:
            self.links.append((self.href,clean(" ".join(self.parts))))
            self.href=None;self.parts=[]
    def handle_data(self,data):
        if self.hidden:return
        self.visible.append(data)
        if self.href is not None:self.parts.append(data)

COINGATE_RELEVANT=re.compile(r"\b(?:fincrime|financial crime|compliance|fraud)\b",re.I)

def coingate_inventory(page):
    p=CareerLinks();p.feed(page)
    visible=clean(" ".join(p.visible))
    declared=set(int(x) for x in re.findall(r"\bAll teams\s+(\d+)\b",visible,re.I))
    if len(declared)!=1 or re.search(r"\b(?:load more|show more|next page|more vacancies)\b",visible,re.I):
        raise ValueError("CoinGate declared count or pagination unresolved")
    by={}
    for href,label in p.links:
        u=urlsplit(urljoin(manual.SOURCE_URLS["CoinGate"],href))
        if u.scheme!="https" or u.netloc!="coingate.com" or not re.fullmatch(r"/career/[a-z0-9-]+/?",u.path):continue
        if u.query or u.fragment:continue
        url="https://coingate.com"+u.path.rstrip("/")
        if not label:continue
        if url in by and by[url]!=label:raise ValueError("Conflicting CoinGate listing")
        by[url]=label
    if not 0<len(by)<=30 or len(by)!=next(iter(declared)):raise ValueError("CoinGate declared count differs from unique links")
    return by

def coingate_relevant(label):
    return bool(RELEVANT.search(label) or COINGATE_RELEVANT.search(label))

def coingate_detail(page):
    parser=Headings();parser.feed(page)
    titles={r["title"] for r in parser.rows if r["level"]=="h1"}
    req=[r for r in parser.rows if r["title"].casefold()=="requirements"]
    if len(titles)!=1 or len(req)!=1 or not req[0]["text"]:raise ValueError("CoinGate role requirements not established")
    title=next(iter(titles));requirements="\n".join(req[0]["text"])
    if not re.search(r"\bVilnius\b"," ".join(" ".join(r["text"]) for r in parser.rows),re.I):
        raise ValueError("CoinGate role location missing")
    return title,requirements

def coingate(page,stamp,detail):
    by=coingate_inventory(page)
    candidates=[url for url,label in by.items() if coingate_relevant(label) and not incompatible(label,"")]
    if len(candidates)>6:raise ValueError("CoinGate detail budget exceeded")
    out=[]
    for url in candidates:
        title,requirements=coingate_detail(detail(url))
        # Card labels include metadata; only the heading can supply the title.
        if not by[url].casefold().startswith(title.casefold()):
            raise ValueError("CoinGate listing/detail title disagreement")
        if not coingate_relevant(title) or incompatible(title,requirements):continue
        slug=url.rsplit("/",1)[1]
        item=entry("CoinGate","coingate-"+slug,title,"Vilnius, Lithuania",url,stamp)
        item["requirements_status"]="reviewed_with_gaps"
        out.append(item)
    return out,len(by)

def coingate_scope_proof(page,observed):
    """Reuse the ordinary visit's responses. No access to application targets."""
    by=coingate_inventory(page)
    rows=[]
    for url,label in sorted(by.items()):
        row={"path":urlsplit(url).path,"card_label":label[:300],"detail_observed":False,
             "application_verified":False}
        if not coingate_relevant(label):row["disposition"]="outside_target_title"
        elif incompatible(label,""):row["disposition"]="title_excluded"
        else:
            if url not in observed:raise ValueError("Missing CoinGate selected detail observation")
            title,req=coingate_detail(observed[url])
            if not label.casefold().startswith(title.casefold()):raise ValueError("CoinGate listing/detail title disagreement")
            p=CareerLinks();p.feed(observed[url])
            hosts=set()
            for href,text in p.links:
                if text.casefold()!="apply for this role":continue
                u=urlsplit(urljoin(url,href))
                if u.scheme=="https" and u.hostname and not u.username and not u.password:
                    hosts.add(u.hostname)
            row.update(detail_observed=True,title=title,
                disposition="requirements_excluded" if incompatible(title,req) else
                    "manual_verification_required" if coingate_relevant(title) else "outside_target_title",
                application_link_hosts=sorted(hosts),
                language_evidence=[x[:240] for x in req.splitlines() if LANGUAGE_BARRIER.search(x)][:5],
                experience_evidence=[x[:240] for x in req.splitlines() if YEARS_BARRIER.search(x)][:5])
        rows.append(row)
    return {"schema":"aml339_scoped_observation_proof_v1","scope":"advertised_count_and_visible_job_paths",
            "advertised_count":len(by),"visible_unique_job_paths":len(by),"listing_count_reconciled":True,
            "complete_inventory_verified":False,"application_verified":False,"additional_requests":0,
            "detail_observations":sum(r["detail_observed"] for r in rows),
            "blocker":"external_or_unverified_application_and_unreviewed_details","rows":rows}

def paymont(page,stamp):
    p=Headings();p.feed(page)
    visible=" ".join(r["title"]+" "+" ".join(r["text"]) for r in p.rows)
    count=set(int(x) for x in re.findall(r"\bHiring now\s+(\d+)\s+open positions\b",visible,re.I))
    if len(count)!=1 or not re.search(r"All positions are based in Vilnius, Lithuania",visible,re.I):
        raise ValueError("Paymont listing count or location missing")
    roles=section(page,"open positions",{"what we offer"})
    grouped=[]
    for r in roles:
        if r["level"]=="h3":grouped.append([r["title"],[]])
        elif grouped:grouped[-1][1].append(r)
    if not grouped or len(grouped)!=next(iter(count)):raise ValueError("Paymont declared count differs from role headings")
    out=[]
    for title,details in grouped:
        if not (RELEVANT.search(title) or re.search(r"\bFCP\b",title,re.I)) or incompatible(title,""):continue
        req=[r for r in details if r["title"].casefold()=="requirements"]
        if len(req)!=1 or not req[0]["text"]:raise ValueError("Paymont role requirements not established")
        if incompatible(title,"\n".join(req[0]["text"])):continue
        item=entry("Paymont","paymont-"+manual.normalize(title),title,"Vilnius, Lithuania",manual.SOURCE_URLS["Paymont"],stamp)
        item["requirements_status"]="reviewed_with_gaps"
        out.append(item)
    return out,len(grouped)

def vcfc(page,stamp,detail):
    p=CareerLinks();p.feed(page)
    if not re.search(r"\bOpen positions\b"," ".join(p.visible),re.I):
        raise ValueError("VCFC public listing section missing")
    by={}
    for href,label in p.links:
        u=urlsplit(urljoin(manual.SOURCE_URLS["VCFC"],href))
        if u.scheme!="https" or u.netloc!="vcfc.recruitee.com" or not re.fullmatch(r"/o/[a-z0-9-]+/?",u.path) or u.query or u.fragment:continue
        url="https://vcfc.recruitee.com"+u.path.rstrip("/")
        if not label or label.casefold()=="view job":continue
        if url in by and by[url]!=label:raise ValueError("Conflicting public role label")
        by[url]=label
    if not by or len(by)>50:raise ValueError("Unproven or oversized public board")
    candidates=[url for url,title in by.items() if (RELEVANT.search(title) or re.search(r"\bfraud analyst\b",title,re.I)) and not incompatible(title,"")]
    if len(candidates)>6:raise ValueError("VCFC detail budget exceeded")
    out=[]
    for url in candidates:
        parser=Headings();parser.feed(detail(url))
        titles={r["title"] for r in parser.rows if r["level"]=="h1"}
        req=[r for r in parser.rows if r["title"].casefold()=="job requirements"]
        desc=[r for r in parser.rows if r["title"].casefold()=="job description"]
        if titles!={by[url]} or len(req)!=1 or not req[0]["text"] or len(desc)!=1 or not desc[0]["text"]:
            raise ValueError("VCFC role title or detail not established")
        title=by[url]
        requirements="\n".join(req[0]["text"])
        if incompatible(title,requirements):continue
        if not RELEVANT.search(" ".join(desc[0]["text"])):continue
        if not re.search(r"\bBirkirkara,\s*(?:Birkirkara,\s*)?Malta\b"," ".join(" ".join(r["text"]) for r in parser.rows),re.I):
            raise ValueError("VCFC role location missing")
        item=entry("VCFC","vcfc-"+url.rsplit("/",1)[1],title,"Birkirkara, Malta",url,stamp)
        item["requirements_status"]="reviewed_with_gaps"
        item["reason"]="Ficha del portal empresarial observada; revisar experiencia exigida, especialmente herramientas de TM, fecha original y candidatura."
        out.append(item)
    return out,len(by)

class SameOrigin(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        raise ValueError("Redirect requires review")

BIT2ME_DETAIL_MAX=3

def bit2me_detail_signal(page,expected_title):
    """Visible first-party detail only; a CTA is not a verified application."""
    h=Headings();h.feed(page)
    titles=[r["title"] for r in h.rows if r["level"]=="h1"]
    if titles!=[expected_title]:raise ValueError("Bit2Me listing/detail title disagreement")
    p=CareerLinks();p.feed(page)
    visible=clean(" ".join(p.visible))
    closed=bool(re.search(r"\b(?:oferta cerrada|oferta no disponible|proceso cerrado|vacante cerrada)\b",visible,re.I))
    class ApplyControl(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.hidden=0;self.control=None;self.labels=[]
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag in ("script","style","template"):self.hidden+=1
            if not self.hidden and tag in ("button","a") and self.control is None:
                self.control=(tag,[],("disabled" in a or a.get("aria-disabled","").casefold()=="true"))
        def handle_endtag(self,tag):
            if tag in ("script","style","template"):self.hidden=max(0,self.hidden-1);return
            if not self.hidden and self.control and self.control[0]==tag:
                if not self.control[2]:self.labels.append(clean(" ".join(self.control[1])))
                self.control=None
        def handle_data(self,data):
            if not self.hidden and self.control:self.control[1].append(data)
    controls=ApplyControl();controls.feed(page);controls.close()
    cta=any(re.fullmatch(r"[¡!¿? ]*(?:aplica ahora|inscr[ií]bete ahora)[¡!¿? ]*",label,re.I) for label in controls.labels)
    # A displayed day/month without a year never establishes original_date.
    labels=sorted(set(re.findall(r"\bPublicada\s+\d{1,2}\s+de\s+[a-záéíóúñ]+(?:\s+de\s+\d{4})?\b",visible,re.I)))
    return {"title":expected_title,"closed_signal":closed,"application_cta_signal":cta,
            "displayed_date_labels":labels[:3],"application_verified":False,"original_date":None}

def bit2me_selected(page,stamp,detail):
    rows,listed=regulated.bit2me(page,stamp)
    if len(rows)>BIT2ME_DETAIL_MAX:raise ValueError("Bit2Me selected detail budget exceeded")
    out=[]
    for row in rows:
        signal=bit2me_detail_signal(detail(row["review_url"]),row["title"])
        if signal["closed_signal"] or not signal["application_cta_signal"]:continue
        out.append(row)
    return out,listed

def bit2me_scope_proof(page,observed):
    by=regulated.bit2me_inventory(page)
    base="https://empleo.bit2me.com"
    selected={base+path:title for path,title,city in regulated.bit2me_candidates(by)}
    if len(selected)>BIT2ME_DETAIL_MAX:raise ValueError("Bit2Me selected detail budget exceeded")
    rows=[]
    for path,label in sorted(by.items()):
        url=base+path
        row={"path":path,"card_label":label[:300],"detail_observed":False,"application_verified":False,
             "disposition":"outside_selected_listing_scope"}
        if url in selected:
            if url not in observed:raise ValueError("Missing Bit2Me selected detail observation")
            signal=bit2me_detail_signal(observed[url],selected[url])
            row.update(signal,detail_observed=True,disposition="closed_detail" if signal["closed_signal"] else
                       "manual_verification_required" if signal["application_cta_signal"] else "application_signal_missing")
        rows.append(row)
    return {"schema":"aml339_scoped_observation_proof_v1","scope":"advertised_count_and_selected_public_details",
            "listing_count_reconciled":True,"advertised_count":len(by),"visible_unique_job_paths":len(by),
            "complete_inventory_verified":False,"application_verified":False,
            "additional_proof_requests":0,"selected_detail_observations":len(selected),
            "blocker":"application_form_not_verified","rows":rows}

SCOPED_PROOF_EMPLOYERS={"Baker Tilly Malta","Hub88","Zerafa","DiPocket","CoinGate","Bit2Me"}

def scoped_proof(employer,page,observed):
    """Diagnostic evidence from responses already read by the observer.

    Link counts are not inventory proof; explicit application wording is
    not a verified application. Never fetch, infer dates or enroll here.
    """
    if employer=="CoinGate":return coingate_scope_proof(page,observed)
    if employer=="Bit2Me":return bit2me_scope_proof(page,observed)
    base=manual.SOURCE_URLS[employer]
    origin=urlsplit(base).netloc
    p=CareerLinks();p.feed(page)
    visible=clean(" ".join(p.visible))
    proof={"schema":"aml339_scoped_observation_proof_v1",
           "scope":"linked_roles" if employer in ("Baker Tilly Malta","Hub88") else
                   "inline_role" if employer=="Zerafa" else "external_listing_links",
           "complete_inventory_verified":False,"application_verified":False,
           "pagination_signal":bool(re.search(r"\b(?:load more|show more|next page|more vacancies)\b",visible,re.I)),
           "additional_requests":0}
    if employer=="DiPocket":
        ids=set()
        for href,label in p.links:
            u=urlsplit(href)
            m=LI.fullmatch(u.path)
            if u.scheme=="https" and u.hostname in ("www.linkedin.com","linkedin.com","lt.linkedin.com") and not u.username and not u.password and m:
                ids.add(m[1])
        proof.update(visible_external_job_ids=len(ids),destination_details_read=0,
                     known_primary_group="rain",blocker="external_application_and_group_scope")
        return proof
    if employer=="Zerafa":
        h=Headings();h.feed(page)
        headings=[r["title"][:160] for r in h.rows if r["level"]=="h2"]
        proof.update(visible_h2_count=len(headings),heading_sample=headings[:20],
                     blocker="inline_requisition_identity_and_application")
        return proof
    pattern=r"/careers/vacancies/[a-z0-9-]+/?" if employer=="Baker Tilly Malta" else r"/careers/[a-z0-9-]+/?"
    paths=set()
    for href,label in p.links:
        u=urlsplit(urljoin(base,href))
        if u.scheme=="https" and u.netloc==origin and not u.query and not u.fragment and re.fullmatch(pattern,u.path):
            paths.add(u.path.rstrip("/"))
    known={urlsplit(base).path.rstrip("/")+"/"+k for k in BAKER_ROLES} if employer=="Baker Tilly Malta" else {"/careers/legal-assistant"}
    details=[]
    for url,body in sorted(observed.items()):
        u=urlsplit(url)
        path=u.path.rstrip("/")
        if u.scheme!="https" or u.netloc!=origin or u.query or u.fragment or path not in paths&known:continue
        h=Headings();h.feed(body)
        titles=[r["title"] for r in h.rows if r["level"]=="h1"]
        # Record only a textual signal, not an address or successful application.
        # The complete requisition and closure/identity checks remain separate.
        text=" ".join(r["title"]+" "+" ".join(r["text"]) for r in h.rows)
        explicit=bool(re.search(r"\b(?:to apply|submit your application|send your (?:CV|application)|send us your (?:CV|application))\b",text,re.I))
        details.append({"path":path,"h1_sample":[t[:160] for t in titles[:3]],
                        "application_instruction_signal":explicit})
    proof.update(visible_job_like_paths=len(paths),reviewed_scope_paths=len(paths&known),
                 other_visible_paths=len(paths-known),path_sample=sorted(paths)[:20],
                 observed_details=details[:2],blocker="independent_inventory_and_application_proof")
    return proof

def fetch_board(employer,prior,receipt,parser=None,stamp=None,qualification=None,qualification_dir=None,scope_diagnostics=None):
    url=manual.SOURCE_URLS[employer];origin=urlsplit(url).netloc
    guard=Guard(prior,receipt,set())
    opener=build_opener(SameOrigin())
    rules=None;last=None;interval=1.0;cache={};observed={}
    def fetch(target):
        nonlocal last
        u=urlsplit(target)
        if u.scheme!="https" or u.netloc!=origin:raise ValueError("Outside reviewed origin")
        if u.path!="/robots.txt" and (rules is None or not rules.can_fetch(UA,target)):
            raise PermissionError("Robots permission not established")
        if target in cache:return cache[target]
        if last is not None:time.sleep(max(0,interval-(time.monotonic()-last)))
        last=time.monotonic()
        accept="application/json" if u.path=="/api/offers/" and qualification is not None else ("application/rss+xml, application/xml, text/xml" if u.path.endswith(".rss") else "text/html,text/plain")
        req=Request(target,headers={"User-Agent":UA,"Accept":accept})
        with guard.request(opener.open,req,timeout=15) as response:
            if response.status!=200:raise ValueError("Expected HTTP 200")
            raw=response.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError("Response exceeds bounded size")
        result=raw.decode("utf-8","replace")
        if qualification is not None:cache[target]=result
        if scope_diagnostics is not None:observed[target]=result
        return result
    robots=fetch("https://"+origin+"/robots.txt")
    if not re.search(r"(?im)^\s*user-agent\s*:",robots):raise ValueError("No readable robots directives")
    rules=RobotFileParser();rules.parse(robots.splitlines())
    if not rules.can_fetch(UA,url):raise PermissionError("Robots disallows career page")
    # Honor any explicit crawl delay before the listing request.
    delay=rules.crawl_delay(UA)
    rate=rules.request_rate(UA)
    floor=2.0 if employer=="Baker Tilly Malta" and qualification is not None else 1.0
    interval=max(floor,delay or floor,rate.seconds/rate.requests if rate else floor)
    if interval>10:raise ValueError("Crawl delay exceeds audit budget")
    page=fetch(url)
    result=parser(page,stamp,fetch) if parser is not None else page
    if scope_diagnostics is not None:
        scope_diagnostics.update(scoped_proof(employer,page,observed))
    if qualification is None:return result
    from scripts.aml339_shared_qualification import qualify,save_receipt
    audited=qualify(qualification,fetch,cache,result[1])
    return (*result,save_receipt(qualification_dir,audited))

def atomic_json(path,doc):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    temp.replace(path)

def teamtailor_parser(employer):
    return lambda page,stamp,fetch:teamtailor.parse_board(employer,page,stamp,fetch)


def inline_professional(page,stamp,employer):
    """Observe bounded, explicitly described roles on a local professional firm's
    careers page. No full-inventory claim, no application verification, no date
    inference; the listing itself is the manual review URL.
    """
    config={
        "Zerafa":("h2","Client Services Executive",("Junior Lawyer","Law Students / Summer Interns"),"Malta"),
        "GVZH":("h2","Compliance Administrator | Malta",("Corporate Services Executive | Malta",),"Malta"),
    }
    level,title,ends,loc=config[employer]
    p=Headings();p.feed(page)
    starts=[i for i,row in enumerate(p.rows) if row["level"]==level and row["title"].casefold()==title.casefold()]
    if len(starts)!=1:
        raise ValueError("Inline role heading missing or ambiguous")
    start=starts[0]
    finish=next((i for i in range(start+1,len(p.rows)) if p.rows[i]["level"]==level),None)
    if finish is None or p.rows[finish]["title"] not in ends:
        raise ValueError("Inline role boundary not established")
    rows=p.rows[start:finish]
    text="\n".join(row["title"]+"\n"+"\n".join(row["text"]) for row in rows)
    # Do not qualify mere company service descriptions or generic applications.
    if not re.search(r"\b(?:sanctions screening|carrying out screening|investigating hits)\b",text,re.I):
        raise ValueError("No explicitly described operational screening duty")
    if not re.search(r"\b(?:AML|CDD|KYC)\b",text,re.I):
        raise ValueError("No explicit financial crime context")
    if not re.search(r"\b(?:qualifications and experience|required qualifications|previous experience)\b",text,re.I):
        raise ValueError("Requirements section missing")
    if not re.search(r"\b(?:English)\b",text,re.I):
        raise ValueError("Role language evidence missing")
    if re.search(r"\b(?:no longer accepting|position filled|applications closed|vacancy closed)\b",text,re.I):
        return [],1
    # A new language/experience barrier is a reason to withhold, not infer fit.
    req=re.split(r"(?i)(?:required qualifications and experience|qualifications and experience)",text,maxsplit=1)
    if len(req)!=2 or incompatible(title,req[1]):
        return [],1
    if employer=="Zerafa":
        if not re.search(r"\bMalta Business Registry\b",text,re.I) or not re.search(r"\bValletta\b"," ".join(" ".join(row["text"]) for row in p.rows),re.I):
            raise ValueError("Local employer and role geography not established")
        if not re.search(r"\bsanctions screening\b",text,re.I) or not re.search(r"\badverse media\b",text,re.I):
            raise ValueError("Specific screening duties no longer established")
        note="Funciones explícitas de investigación de coincidencias de sanciones/adverse media y CDD corporativo; confirmar sede, proporción de tareas, requisitos y fecha original."
    else:
        if not re.search(r"\bsource of (?:wealth|funds)\b|\bSo[FW]\b",text,re.I):
            raise ValueError("Source-of-funds/wealth duty no longer established")
        note="Funciones de screening y revisión de origen de fondos/patrimonio junto a tareas administrativas; comprobar peso real, experiencia exigida, fecha original y vía de candidatura."
    item=entry(employer,manual.normalize(employer)+"-"+manual.normalize(title),title,loc,manual.SOURCE_URLS[employer],stamp)
    item["requirements_status"]="reviewed_with_gaps"
    item["reason"]=note
    return [item],1

def inline_parser(employer):
    return lambda page,stamp:inline_professional(page,stamp,employer)


# Scoped professional-services observations only; never assert full inventory,
# original date or an application that has been verified. A linked role must
# still be present on the employer's listing on every refresh.
BAKER_ROLES={
    "customer-due-diligence-cdd-associate":"Customer Due Diligence (CDD) Associate",
    "customer-due-diligence-cdd-executive":"Customer Due Diligence (CDD) Executive",
}
def baker_tilly(page,stamp,detail):
    base=manual.SOURCE_URLS["Baker Tilly Malta"]
    parser=CareerLinks();parser.feed(page)
    if not re.search(r"\bVacancies\b"," ".join(parser.visible),re.I):
        raise ValueError("Vacancies section missing")
    if re.search(r"\b(?:load more|show more|next page|more vacancies)\b"," ".join(parser.visible),re.I):
        raise ValueError("Unreviewed pagination")
    links={}
    for href,label in parser.links:
        u=urlsplit(urljoin(base,href))
        if u.scheme!="https" or u.netloc!="www.bakertilly.mt" or u.query or u.fragment:continue
        match=re.fullmatch(r"/careers/vacancies/([a-z0-9-]+)/?",u.path)
        if not match or match[1] not in BAKER_ROLES:continue
        if not label:raise ValueError("Missing linked role label")
        links[match[1]]="https://www.bakertilly.mt"+u.path.rstrip("/")+"/"
    out=[]
    for slug,url in sorted(links.items()):
        title=BAKER_ROLES[slug]
        p=Headings();p.feed(detail(url))
        headings={r["title"] for r in p.rows if r["level"]=="h1"}
        if headings!={title}:raise ValueError("Baker Tilly detail identity mismatch")
        roles=[r for r in p.rows if r["title"].casefold()=="role responsibilities"]
        req=[r for r in p.rows if r["title"].casefold()=="educational and skill requirements"]
        loc=[r for r in p.rows if r["title"].casefold()=="job location"]
        if len(roles)!=1 or len(req)!=1 or len(loc)!=1:raise ValueError("Incomplete role detail")
        duties=" ".join(roles[0]["text"])
        requirements="\n".join(req[0]["text"])
        all_text=" ".join(r["title"]+" "+" ".join(r["text"]) for r in p.rows)
        if re.search(r"\b(?:no longer accepting|position filled|applications closed|vacancy closed)\b",all_text,re.I):continue
        if not re.search(r"\bscreening\b",duties,re.I) or not re.search(r"\bdue diligence\b",duties,re.I):
            raise ValueError("No direct screening and CDD evidence")
        if not re.search(r"\bMalta\b"," ".join(loc[0]["text"]),re.I):
            raise ValueError("Role geography not established")
        if not re.search(r"\bEnglish\b",requirements,re.I):raise ValueError("Role language evidence missing")
        # Strip only the explicitly optional wording seen on these exact roles.
        # All other language and experience barriers use the unchanged filter.
        required=re.sub(r"\bproficiency in Maltese considered an asset\b","",requirements,flags=re.I)
        if incompatible(title,required):continue
        if re.search(r"\b(?:mandatory|required|must have|must possess)\b[^.;\n]{0,80}\b(?:degree|qualification|certification)\b",required,re.I):continue
        item=entry("Baker Tilly Malta","bakertilly-malta-"+slug,title,"Malta",url,stamp)
        item["requirements_status"]="reviewed_with_gaps"
        item["reason"]="Ficha oficial con CDD y screening; comprobar requisitos de formación, fecha original y candidatura por correo. No es una alerta reciente confirmada."
        out.append(item)
    return out,len(links)

def hub88(page,stamp,detail):
    """Observe only the explicitly reviewed screening-related Legal Assistant."""
    url="https://hub88.io/careers/legal-assistant/"
    p=CareerLinks();p.feed(page)
    links=[label for href,label in p.links if urljoin(manual.SOURCE_URLS["Hub88"],href)==url]
    if not links:return [],0
    if not any(re.search(r"\blegal assistant\b",x,re.I) for x in links):raise ValueError("Role identity missing")
    h=Headings();h.feed(detail(url))
    roles=[r for r in h.rows if r["level"]=="h1" and r["title"]=="Legal Assistant"]
    if len(roles)!=1:raise ValueError("Role identity mismatch")
    body=" ".join(roles[0]["text"])
    if re.search(r"\b(?:no longer accepting|position filled|applications closed|vacancy closed)\b",body,re.I):return [],1
    if not re.search(r"\bLocation:\s*Malta\b",body,re.I):raise ValueError("Role geography not established")
    match=re.search(r"Key Responsibilities\s+(.*?)\s+Key skills\s*&\s*experience:\s*(.*?)\s+To apply\b",body,re.I)
    if not match:raise ValueError("Incomplete scoped role detail")
    duties,req=match.groups()
    if not all(re.search(x,duties,re.I) for x in (r"\bKYC\b",r"\bKYB\b",r"\bsanctions\b",r"\bPEP\b",r"\badverse media\b",r"\bscreening[s]?\b")):raise ValueError("No direct screening duties")
    if incompatible("Legal Assistant",req):return [],1
    if re.search(r"\b(?:mandatory|required|must have|must possess)\b[^.;]{0,80}\b(?:degree|qualification|certification)\b",req,re.I):return [],1
    item=entry("Hub88","hub88-legal-assistant","Legal Assistant","Malta",url,stamp)
    item["requirements_status"]="reviewed_with_gaps"
    item["reason"]="Ficha oficial con KYC/KYB y screening directo de sanciones, PEP y adverse media. Comprobar formación, fecha original y candidatura por correo; no es una alerta reciente confirmada."
    return [item],1

def dipocket(page,stamp):
    """Observe employer-hosted public job links; never fetch LinkedIn."""
    parser=CareerLinks();parser.feed(page)
    visible=clean(" ".join(parser.visible))
    if not re.search(r"\bOpen roles\b",visible,re.I):
        raise ValueError("Employer listing section missing")
    if not re.search(r"\bDiPocket\b",visible,re.I) or not re.search(r"\bRain\b",visible,re.I):
        raise ValueError("Employer group identity missing")
    if re.search(r"\b(?:load more|show more|next page|more vacancies)\b",visible,re.I):
        raise ValueError("Unreviewed pagination")
    links={}
    for href,label in parser.links:
        u=urlsplit(href)
        if u.scheme!="https" or u.hostname not in ("www.linkedin.com","linkedin.com","lt.linkedin.com") or u.username or u.password:continue
        m=LI.fullmatch(u.path)
        if not m:continue
        if not label:raise ValueError("Empty job label")
        if m[1] in links and links[m[1]]!=label:raise ValueError("Conflicting job label")
        links[m[1]]=label
    if not links:
        if re.search(r"\b(?:no open roles|no current vacancies)\b",visible,re.I):return [],0
        raise ValueError("No positive job link evidence")
    if len(links)>50:raise ValueError("Unreviewed listing size")
    out=[]
    for ident,label in sorted(links.items()):
        m=re.fullmatch(r"(.+?)\s+Compliance\s+(Vilnius, Lithuania|Tallinn, Estonia|Madrid, Spain|Birkirkara, Malta|Valletta, Malta)\s+Full[- ]time",label,re.I)
        if not m:continue
        title,loc=m.groups()
        if not RELEVANT.search(title) or incompatible(title,""):continue
        item=entry("DiPocket","dipocket-"+ident,title,loc,"https://www.linkedin.com/jobs/view/"+ident+"/",stamp)
        item["reason"]="Enlace publicado por DiPocket (grupo Rain) en su portal oficial. Revisar funciones, idioma, experiencia, fecha y candidatura; sin consulta automática de LinkedIn."
        out.append(item)
    return out,len(links)

def regulated_parser(employer):
    if employer=="Bit2Me":return bit2me_selected
    return lambda page,stamp:regulated.parse_listing(employer,page,stamp)

PARSERS=tuple((employer,regulated_parser(employer)) for employer in manual.LISTING_ONLY_PATTERNS)+(("Depa",regulated_parser("Depa")),("DiPocket",dipocket),("Hub88",hub88),("Baker Tilly Malta",baker_tilly),("Zerafa",inline_parser("Zerafa")),("GVZH",inline_parser("GVZH")),("PAYSTRAX",paystrax),("CAML",caml),("CoinGate",coingate),("Paymont",paymont),("VCFC",vcfc))+tuple(
    (employer,teamtailor_parser(employer)) for employer in manual.TEAMTAILOR_SOURCES)

def refresh(input_file,shared_pauses,local_pauses,force=False,qualification_dir=None):
    if force and qualification_dir is not None:raise ValueError("Qualification cannot force an early visit")
    doc=json.loads(input_file.read_text(encoding="utf-8"))
    stamp=now()
    # Validate curated input before replacing anything.
    manual.select(doc,now=stamp)
    old=doc.get("source_status",{})
    prior=merge_pauses(load_pauses(shared_pauses),[load_pauses(local_pauses)],stamp)
    candidates={}
    if qualification_dir is not None:
        from scripts.aml339_promotion_readiness import ROOT,plan,BAKER_REVIEW,baker_plan
        from scripts.aml339_research_preflight import build
        rows=json.loads((ROOT/"docs/aml339/research_ledger_wave37_20261211.json").read_text())["reviews"][:4]
        index,_=build(ROOT)
        readiness=plan(rows,doc,prior,index,stamp,manual.SOURCE_URLS)
        eligible={r["id"] for r in readiness["results"] if r["status"]=="requires_fresh_live_qualification"}
        candidates={r["manual_name"]:r for r in rows if r["id"] in eligible and not old.get(r["manual_name"],{}).get("qualification")}
        baker=baker_plan(json.loads((ROOT/BAKER_REVIEW).read_text()),doc,prior,index,stamp,manual.SOURCE_URLS)
        if baker["status"]=="requires_fresh_live_qualification":
            candidates["Baker Tilly Malta"]=baker["candidate"]
    entries=[];statuses={}
    for employer,parser in PARSERS:
        if employer in manual.RETIRED_PRIMARY:continue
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
        if prev.get("qualification") or (employer=="Baker Tilly Malta" and "qualification" in prev):
            state["qualification"]=prev["qualification"]
        try:
            if employer in candidates:
                scope={} if employer=="Baker Tilly Malta" else None
                found,listed,proof=fetch_board(employer,prior,receipt,parser,stamp,qualification=candidates[employer],qualification_dir=qualification_dir,**({"scope_diagnostics":scope} if scope is not None else {}))
                state["qualification"]=proof
                if scope:state["scope_evidence"]=scope
            elif employer in SCOPED_PROOF_EMPLOYERS:
                scope={}
                if employer in ("Baker Tilly Malta","Hub88","CoinGate","Bit2Me"):
                    found,listed=fetch_board(employer,prior,receipt,parser,stamp,scope_diagnostics=scope)
                else:
                    page=fetch_board(employer,prior,receipt,scope_diagnostics=scope)
                    found,listed=parser(page,stamp)
                if scope:state["scope_evidence"]=scope
            elif employer in ("CoinGate","VCFC") or employer in manual.TEAMTAILOR_SOURCES:
                found,listed=fetch_board(employer,prior,receipt,parser,stamp)
            else:
                page=fetch_board(employer,prior,receipt)
                found,listed=parser(page,stamp)
            # Validate entire batch before making it available.
            manual.select({"schema":"aml339_manual_review_input_v1","entries":found},now=stamp)
            entries.extend(found)
            state.update(state="listing_observed",listed=listed,leads=len(found))
            if state.get("qualification",{}).get("access_review_required"):
                state.update(state="access_review_required",reason="qualification access review")
        except HTTPError as exc:
            state.update(state="access_review_required" if exc.code in (401,403,410) else "unavailable",
                         reason="HTTP "+str(exc.code))
        except PausedHost:
            state.update(state="unavailable",reason="provider cooldown")
        except PermissionError:
            state.update(state="access_review_required",reason="robots policy")
        except (ValueError,OSError) as exc:
            state.update(state="unavailable",reason=type(exc).__name__)
        except Exception as exc:
            if employer!="Baker Tilly Malta" or employer not in candidates:raise
            state.update(state="unavailable",reason=type(exc).__name__)
        finally:
            if employer=="Baker Tilly Malta" and employer in candidates and "qualification" not in state:
                # A failed observation before the adapter starts is still an
                # attempted reviewed visit. Retain a receipt; do not retry.
                from scripts.aml339_shared_qualification import save_receipt
                failed={"schema":"aml339_shared_qualification_v1","source_id":candidates[employer]["id"],
                        "checked_at_utc":now().isoformat(),"verified":False,"admitted":False,
                        "manual_listed":None,"extra_gets":0,
                        "access_review_required":state.get("state")=="access_review_required",
                        "error":"Pre-qualification observation failed: "+str(state.get("reason","unknown")),
                        "evidence":None}
                state["qualification"]=save_receipt(qualification_dir,failed)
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
    p.add_argument("--qualification-dir",type=Path,help="Single-visit reviewed promotion evidence, no admission")
    a=p.parse_args()
    refresh(a.input,a.shared_pauses,a.local_pauses,a.force,a.qualification_dir)
if __name__=="__main__":main()
