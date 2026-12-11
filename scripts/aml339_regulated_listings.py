"""Limited first-party listing observations; no detail fetches or eligibility claims."""
import re
import datetime as dt
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit
from scripts import aml339_manual_review as manual

RELEVANT=re.compile(r"\b(?:AML|KYC|KYB|CDD|EDD|financial crime|anti.money laundering|transaction monitoring|due diligence|sanctions|screening|source of (?:funds|wealth)|client onboarding|customer onboarding)\b",re.I)
EXCLUDE=re.compile(r"\b(?:senior|lead|head|director|manager|MLRO|principal|engineer|developer|product|platform|sales|intern)\b",re.I)
MALTA=re.compile(r"\b(?:Malta|Valletta|Birkirkara|Swatar|Sliema|Mrie[ħh]el|St\.? Julian.s)\b",re.I)
OUTSIDE=re.compile(r"\b(?:Prague|Czech|Germany|Vienna|Wien|Austria|London|UK|Barcelona)\b",re.I)
def clean(s):return " ".join(s.split())

class Scope(HTMLParser):
    def __init__(self,employer):
        super().__init__(convert_charrefs=True)
        self.employer=employer;self.hidden=0;self.heading=None;self.anchor=None
        self.active=False;self.started=False;self.finished=False
        self.rows=[];self.visible=[];self.advertised=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ("script","style","template"):self.hidden+=1
        if self.hidden:return
        if re.fullmatch(r"h[1-6]",tag):self.heading=(tag,[])
        if tag=="a" and self.active:
            self.anchor=(a.get("href",""),[])
    def handle_endtag(self,tag):
        if tag in ("script","style","template"):
            self.hidden=max(0,self.hidden-1);return
        if self.hidden:return
        if self.anchor and tag=="a":
            href,parts=self.anchor;self.anchor=None
            label=clean(" ".join(parts))
            if label:self.rows.append((href,label))
        if self.heading and tag==self.heading[0]:
            title=clean(" ".join(self.heading[1]));self.heading=None
            if self.employer=="FCM Bank":
                if title.casefold()=="recently opened positions":
                    if self.started:raise ValueError("Repeated vacancy marker")
                    self.started=self.active=True
                elif self.active and title.casefold()=="are you interested? let us know":
                    self.active=False;self.finished=True
            elif self.employer=="Zastrpay":
                match=re.fullmatch(r"We have (\d+) open positions?",title,re.I)
                if match:
                    if self.started:raise ValueError("Repeated advertised count")
                    self.advertised=int(match[1]);self.started=self.active=True
    def handle_data(self,data):
        if self.hidden:return
        if self.heading:self.heading[1].append(data)
        if self.anchor:self.anchor[1].append(data)
        if self.active:self.visible.append(data)

def parse_listing(employer,page,stamp):
    if employer=="Amicorp":return parse_amicorp(page,stamp)
    base=manual.SOURCE_URLS[employer]
    host,pattern=manual.LISTING_ONLY_PATTERNS[employer]
    p=Scope(employer);p.feed(page)
    if not p.started or (employer!="Zastrpay" and not p.finished):
        raise ValueError("Expected bounded vacancy section missing")
    if re.search(r"\b(?:load more|show more|next page|more vacancies)\b",clean(" ".join(p.visible)),re.I):
        raise ValueError("Unreviewed pagination")
    by={}
    for href,label in p.rows:
        u=urlsplit(urljoin(base,href))
        if not (u.scheme=="https" and u.netloc==host and re.fullmatch(pattern,u.path) and not u.query and not u.fragment and not u.username and not u.password):
            if employer!="Zastrpay":raise ValueError("Unexpected linked item in bounded section")
            continue
        path=u.path.rstrip("/")
        if path in by and by[path]!=label:raise ValueError("Conflicting listing title")
        by[path]=label
    if employer=="Zastrpay" and p.advertised!=len(by):
        raise ValueError("Advertised count disagrees")
    if not 0<len(by)<=30:raise ValueError("Positive bounded listing not established")
    out=[]
    for path,label in sorted(by.items()):
        if not RELEVANT.search(label) or EXCLUDE.search(label) or OUTSIDE.search(label):continue
        # FCM has Czech and German operations; Zastrpay also has Austrian jobs.
        # Only accept a location from the listing itself.
        if not MALTA.search(label):continue
        ident=manual.normalize(employer)+"-"+manual.normalize(path)
        out.append({"id":ident,"employer":employer,"title":label,
                    "location":"Malta","source_url":base,"review_url":"https://"+host+path,
                    "observed_at":stamp.isoformat(),"requirements_status":"not_available",
                    "reason":"Enlace en el listado oficial; revisar ubicación exacta, funciones AML, requisitos, fecha y candidatura. No se ha consultado la ficha de destino."})
    return out,len(by)

def parse_amicorp(page,stamp):
    """Observe explicitly geographically labelled Europe & Middle East links only.
    No assertion of global completeness; no third-party requests.
    """
    base=manual.SOURCE_URLS["Amicorp"]
    class Region(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.hidden=0;self.heading=None;self.anchor=None
            self.started=False;self.finished=False;self.rows=[];self.visible=[]
            self.region=False
        def handle_starttag(self,tag,attrs):
            if tag in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if re.fullmatch(r"h[1-6]",tag):self.heading=(tag,[])
            if tag=="a" and self.region:self.anchor=(dict(attrs).get("href",""),[])
        def handle_endtag(self,tag):
            if tag in ("script","style","template"):
                self.hidden=max(0,self.hidden-1);return
            if self.hidden:return
            if self.heading and tag==self.heading[0]:
                title=clean(" ".join(self.heading[1]));self.heading=None
                if title.casefold()=="europe & middle east":
                    if self.started:raise ValueError("Repeated region")
                    self.started=self.region=True
                elif self.region:
                    self.region=False;self.finished=True
            if tag=="a" and self.anchor:
                href,parts=self.anchor;self.anchor=None
                self.rows.append((href,clean(" ".join(parts))))
        def handle_data(self,data):
            if self.hidden:return
            if self.heading:self.heading[1].append(data)
            if self.anchor:self.anchor[1].append(data)
            if self.region:
                if "wherever you are" in data.casefold():
                    self.region=False;self.finished=True
                else:self.visible.append(data)
    p=Region();p.feed(page)
    if not p.started or not p.finished or re.search(r"\b(?:load more|show more|next page|more vacancies)\b",clean(" ".join(p.visible)),re.I):
        raise ValueError("Bounded Amicorp region missing")
    by={}
    for href,label in p.rows:
        u=urlsplit(urljoin(base,href))
        m=re.fullmatch(r"/(?:ami-news/)?careers/[a-z0-9-]+-jd([0-9]+)/?",u.path)
        # One public role uses a legacy slug without JD number, independently
        # reviewed on the employer's detail page. Never accept arbitrary slugs.
        legacy=u.path.rstrip("/") in ("/careers/senior-account-manager-company-management-services","/ami-news/careers/senior-account-manager-company-management-services")
        if not (u.scheme=="https" and u.netloc=="amicorp.com" and (m or legacy) and not u.query and not u.fragment):
            raise ValueError("Unreviewed region link")
        match=re.search(r"(?P<title>.+?)\s+JD\s*(?P<id>[0-9]+)\s*-\s*(?P<loc>.+?)\s*-\s*(?P<date>[0-9]{1,2}\s+[A-Za-z]{3}\s+[0-9]{4})$",label)
        if not match or (m and m[1]!=match["id"]) or (legacy and (match["id"]!="1595" or "London" not in match["loc"])):raise ValueError("Region role identity not established")
        title=match["title"].lstrip("\uf14b\uf14c\uf00a\uf00c ")
        title=re.sub(r"^[\uE000-\uF8FF\s]+","",title)
        date=dt.datetime.strptime(match["date"],"%d %b %Y").date()
        if date>stamp.date():raise ValueError("Future listed date")
        item=(u.path.rstrip("/"),title,match["loc"],date)
        ident=match["id"]
        if ident in by and by[ident]!=item:raise ValueError("Conflicting region role")
        by[ident]=item
    if not 0<len(by)<=30:raise ValueError("No bounded regional job links")
    out=[]
    for ident,(path,title,loc,date) in by.items():
        if not RELEVANT.search(title) or EXCLUDE.search(title):continue
        if not re.search(r"\bMalta\b",loc,re.I):continue
        if not re.fullmatch(r"[A-Za-zÀ-ž .'\-]+(?:,\s*|\s*\()Malta\)?",loc,re.I):continue
        out.append({"id":"amicorp-"+ident,"employer":"Amicorp","title":title,"location":"Malta",
                    "source_url":base,"review_url":"https://amicorp.com"+path,
                    "observed_at":stamp.isoformat(),"requirements_status":"not_available",
                    "reason":"Listado regional oficial de Europa y Oriente Medio, no inventario global. Comprobar requisitos, fecha original y disponibilidad; ficha de destino no consultada."})
    return out,len(by)
