"""Allowlisted Teamtailor RSS discovery, complementary only, no verified alerts."""
import re,unicodedata
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit
from xml.etree import ElementTree as ET
from scripts import aml339_manual_review as manual

COUNT=re.compile(r"\b(\d+)\s+(?:jobs?|vacantes?|ofertas?(?:\s+de\s+empleo)?|offres?(?:\s+d.emploi)?|postes?)\b",re.I)
AML=re.compile(r"\b(?:AML|KYC|KYB|CDD|EDD|financial crime|anti.money laundering|transaction monitoring|due diligence|sanctions|screening|merchant underwriting|source of (?:funds|wealth)|prevenci[oó]n de blanqueo)\b",re.I)
TITLE=re.compile(AML.pattern+r"|\b(?:compliance|fraud analyst)\b",re.I)
DUTIES=re.compile(r"\b(?:perform|conduct|handling|review|analyse|analyze|monitor|realizar|ejecutar|gestionar|analizar)\w*\b.{0,100}\b(?:AML|KYC|KYB|screening|transaction monitoring|due diligence|sanctions)\b",re.I)
EXCLUDE=re.compile(r"\b(?:senior|lead|head|director|manager|MLRO|principal|engineer|developer|product|platform|sales|intern|analista de datos|automatizaci[oó]n|programador|ingeniero|jefe|responsable de equipo|lawyer|advocate|legal counsel|abogado|abogada)\b",re.I)
LANGS=r"(?:Lithuanian|Estonian|Maltese|German|Italian|Swedish|Norwegian|Danish|Finnish|Dutch|Polish|Russian|Portuguese|Latvian|lituano|estonio|malt[eé]s|alem[aá]n|italiano|sueco|noruego|dan[eé]s|fin[eé]s|neerland[eé]s|polaco|ruso|portugu[eé]s|let[oó]n)"
LANG_TITLE=re.compile(r"\b"+LANGS+r"\s*[- ]?\s*speaking\b",re.I)
LANG_REQ=re.compile(r"\b(?:fluen\w*|native|proficien\w*|command|spoken|written|required|mandatory|professional|dominio|fluidez|nivel alto|nivel avanzado)\b[^.;\n]{0,80}\b"+LANGS+r"\b|\b"+LANGS+r"\b[^.;\n]{0,45}\b(?:fluen\w*|native|proficien\w*|language skills|spoken|written|required|mandatory|obligatorio)\b",re.I)
YEARS=re.compile(r"\b(?:[4-9]|[1-9][0-9])\+?\s*(?:years|yrs|a[nñ]os)\b",re.I)
DEGREE=re.compile(r"\b(?:titulaci[oó]n universitaria|formaci[oó]n universitaria|bachelor.s degree|bachelor(?:\s*\(MQF Level\s*\d+\)\s+in|\s+in)|university degree|advanced compliance certifications|degree in (?:banking|finance|law|criminology))\b",re.I)
LOCAL_EXPERIENCE=re.compile(r"\b(?:experience|experiencia)\b[^.;\n]{0,80}\b(?:in Malta|in Lithuania|in Estonia|en Malta|en Lituania|en Estonia)\b|\b(?:iGaming industry experience|experience (?:of |in )?working with (?:both )?MGA)\b",re.I)
SPECIFIC_SCREENING=re.compile(r"\bexperiencia (?:espec[ií]fica )?en AML Screening\b",re.I)
REQ=re.compile(r"^(?:(?:your |job |key |minimum )?(?:requirements|qualifications)|what you (?:bring|need)|what we expect|education\s*,\s*skills\s*(?:&|and)\s*(?:experience|requirements)|skills\s*(?:&|and)\s*(?:experience|requirements)|about you|requisitos|qu[eé] buscamos|perfil requerido)\s*[:：]?$",re.I)
END=re.compile(r"^(?:nice to have|desirable|preferred qualifications|mejor si tienes|se valorar[aá]|what we offer|ofrecemos|about (?:the|this) role|benefits|about (?:us|the company)|key competencies|the employer offers|location|department|salary)\b",re.I)
BLOCKS=("p","li","div","section","h1","h2","h3","h4","h5","h6","br")

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden=0;self.parts=[];self.lines=[];self.links=[];self.h1=None;self.headings=[]
    def flush(self):
        line=" ".join(" ".join(self.parts).split())
        if line:self.lines.append(line)
        self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","template"):self.hidden+=1
        if self.hidden:return
        if tag in BLOCKS:self.flush()
        if tag=="h1":self.h1=[]
        if tag=="a" and dict(attrs).get("href"):self.links.append(dict(attrs)["href"])
    def handle_endtag(self,tag):
        if tag in ("script","style","template"):self.hidden=max(0,self.hidden-1);return
        if self.hidden:return
        if tag=="h1" and self.h1 is not None:
            self.headings.append(" ".join(" ".join(self.h1).split()));self.h1=None
        if tag in BLOCKS:self.flush()
    def handle_data(self,data):
        if self.hidden:return
        self.parts.append(data)
        if self.h1 is not None:self.h1.append(data)
    def finish(self,s):self.feed(s);self.flush();return self

def norm(s):return "".join(c for c in unicodedata.normalize("NFKD",s.casefold()) if c.isascii() and c.isalnum())
def local(tag):return tag.rsplit("}",1)[-1]
def field(el,name):return next((x.text or "" for x in el if local(x.tag)==name),"").strip()
def identity(origin,url):
    u=urlsplit(urljoin(origin+"/",url))
    m=re.fullmatch(r"/jobs/([0-9]+)-[^/]+/?",u.path)
    return m[1] if u.scheme=="https" and u.netloc==urlsplit(origin).netloc and m and not u.query and not u.fragment else None
def requirements(lines):
    out=[];inside=False
    for line in lines:
        label=re.sub(r"^[^\w]+","",line).strip()
        if REQ.fullmatch(label):inside=True;continue
        if inside and END.match(label):break
        if inside:out.append(line)
    return out

def incompatible(title,req):
    if EXCLUDE.search(title) or LANG_TITLE.search(title):return True
    for line in req:
        # Split clauses so optional wording cannot cancel a separate mandatory one.
        for clause in re.split(r"[.;]",line):
            if re.search(r"\b(?:advantage|nice to have|optional|plus|desirable|se valorar[aá]|deseable)\b",clause,re.I):continue
            if LANG_REQ.search(clause) or YEARS.search(clause) or DEGREE.search(clause) or SPECIFIC_SCREENING.search(clause) or LOCAL_EXPERIENCE.search(clause):return True
    return False

def rss_rows(raw,origin,stamp):
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)",raw,re.I):raise ValueError("DTD/entity rejected")
    try:root=ET.fromstring(raw)
    except ET.ParseError as exc:raise ValueError("Invalid RSS XML") from exc
    if root.tag!="rss":raise ValueError("Not RSS")
    rows={};guids=set()
    for item in root.findall("./channel/item"):
        url=field(item,"link");ident=identity(origin,url);guid=field(item,"guid")
        title=field(item,"title");desc=field(item,"description");date=field(item,"pubDate")
        if not all((ident,guid,title,desc,date)) or ident in rows or guid in guids:raise ValueError("Invalid/duplicate RSS job")
        published=parsedate_to_datetime(date)
        if published.tzinfo is None or published>stamp:raise ValueError("Invalid RSS date")
        body=Page().finish(desc);places=set()
        for loc in item.iter():
            if local(loc.tag)!="location":continue
            city=field(loc,"city") or field(loc,"name");country=field(loc,"country")
            if country.casefold() in manual.COUNTRIES and city and "barcelona" not in city.casefold():
                places.add(country if city.casefold()==country.casefold() else city+", "+country)
        rows[ident]=(url,title,body.lines,places)
        guids.add(guid)
    return rows

def parse_board(employer,page,stamp,fetch):
    source=manual.TEAMTAILOR_SOURCES[employer]
    origin="https://"+urlsplit(source).netloc
    p=Page().finish(page)
    counts=set(map(int,COUNT.findall(" ".join(p.lines))))
    if len(counts)!=1 or not 0<next(iter(counts))<100:raise ValueError("Unproven/oversized board count")
    count=next(iter(counts))
    rows=rss_rows(fetch(source+".rss"),origin,stamp)
    keys={identity(origin,h) for h in p.links if identity(origin,h)}
    for n in range(2,7):
        if len(keys)>=count:break
        other=Page().finish(fetch(source+"?page="+str(n)))
        nextkeys={identity(origin,h) for h in other.links if identity(origin,h)}
        if not nextkeys-keys:break
        keys|=nextkeys
    if len(keys)!=count or set(rows)!=keys:raise ValueError("RSS/HTML inventory mismatch")
    candidates=[]
    for ident,(url,title,lines,places) in rows.items():
        if not places or not (TITLE.search(title) or DUTIES.search(" ".join(lines))) or not AML.search(" ".join(lines)):continue
        req=requirements(lines)
        if incompatible(title,req):continue
        candidates.append((ident,url,title,req,places))
    if len(candidates)>6:raise ValueError("Manual detail budget exceeded")
    entries=[]
    for ident,url,title,req,places in candidates:
        detail=Page().finish(fetch(url))
        # A conflicting H1 never authorizes a lead. Keep the whole portal
        # fail-closed until the actual discrepancy is diagnosed.
        observed={norm(x) for x in detail.headings if norm(x)}
        if observed!={norm(title)}:
            raise ValueError("Detail title mismatch for "+ident+": "+repr(detail.headings)[:140])
        if re.search(r"no longer accepting applications|job is no longer available|oferta ya no est[aá] disponible|offre expirée"," ".join(detail.lines),re.I):continue
        detail_req=requirements(detail.lines)
        if not detail_req and not req:continue
        if incompatible(title,req) or incompatible(title,detail_req):continue
        if not AML.search(" ".join(detail.lines)):continue
        loc=sorted(places)[0] if len(places)==1 else None
        if not loc:continue
        reason="Ficha oficial y funciones AML observadas; revisar requisitos concretos y candidatura."
        if "(agencia)" in employer:reason="Anuncio de agencia; empleador final no identificado o no verificado. Revisar requisitos y candidatura."
        entries.append({"id":norm(employer)+"-"+ident,"employer":employer,"title":title,"location":loc,"source_url":source,"review_url":url,"observed_at":stamp.isoformat(),"requirements_status":"reviewed_with_gaps","reason":reason})
    return entries,count
