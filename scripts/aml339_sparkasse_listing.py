"""Conservative Sparkasse listing recovery. No HTTP, date or application claims."""
from datetime import datetime
from html.parser import HTMLParser
import re
from urllib.parse import urljoin,urlsplit

BASE="https://sbm.bank/Career"
HEADER=("job position","date posted","location","")

def norm(value):
    return " ".join(value.split())

class Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables=[]; self.table=None; self.row=None; self.cell=None
        self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","template"): self.hidden+=1
        if self.hidden:return
        if tag=="table":
            if self.table is not None: raise ValueError("Nested tables")
            self.table=[]
        elif tag=="tr" and self.table is not None:
            if self.row is not None: raise ValueError("Nested rows")
            self.row=[]
        elif tag in ("td","th") and self.row is not None:
            if self.cell is not None: raise ValueError("Nested cells")
            a=dict(attrs)
            if a.get("rowspan","1")!="1" or a.get("colspan","1")!="1":
                raise ValueError("Ambiguous cell span")
            self.cell={"text":[],"links":[]}
        elif tag=="a" and self.cell is not None:
            self.cell["links"].append(dict(attrs).get("href",""))
    def handle_data(self,data):
        if not self.hidden and self.cell is not None:self.cell["text"].append(data)
    def handle_endtag(self,tag):
        if tag in ("script","style","template"):
            self.hidden=max(0,self.hidden-1);return
        if self.hidden:return
        if tag in ("td","th") and self.cell is not None:
            self.row.append(self.cell);self.cell=None
        elif tag=="tr" and self.row is not None:
            if self.cell is not None:raise ValueError("Unclosed cell")
            self.table.append(self.row);self.row=None
        elif tag=="table" and self.table is not None:
            if self.row is not None:raise ValueError("Unclosed row")
            self.tables.append(self.table);self.table=None

def listing_rows(page,today):
    """Return exact role URLs and listing metadata only; not verified vacancies."""
    p=Tables();p.feed(page);p.close()
    if p.table is not None:raise ValueError("Unclosed table")
    def label(c):return norm(" ".join(c["text"]))
    candidates=[t for t in p.tables if t and tuple(label(c).casefold() for c in t[0])==HEADER]
    if len(candidates)!=1:raise ValueError("Missing or ambiguous reviewed table")
    body=candidates[0][1:]
    if not 1<=len(body)<=25:raise ValueError("Unproven inventory or budget exceeded")
    out={}
    for row in body:
        if len(row)!=4:raise ValueError("Unexpected columns")
        title,date,location,cta=map(label,row)
        if not title or location.casefold()!="malta" or cta.casefold()!="view role":
            raise ValueError("Missing or changed role metadata")
        if not re.fullmatch(r"\d{2}/\d{2}/\d{4}",date):raise ValueError("Ambiguous listing date")
        posted=datetime.strptime(date,"%d/%m/%Y").date()
        if posted>today:raise ValueError("Future listing date")
        if any(c["links"] for c in row[:3]) or len(row[3]["links"])!=1:
            raise ValueError("Ambiguous role link")
        u=urlsplit(urljoin(BASE,row[3]["links"][0]))
        if u.scheme!="https" or u.netloc!="sbm.bank" or u.query or u.fragment or not re.fullmatch(r"/career/[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*/?",u.path):
            raise ValueError("Unreviewed role link")
        url="https://sbm.bank"+u.path.rstrip("/")
        if url.casefold() in {v.casefold() for v in out}:
            raise ValueError("Duplicate role identity")
        out[url]={"title":title,"listing_location":"Malta","listing_date_label":posted.isoformat()}
    return out

def reconcile(listing,extracted):
    """Only exact same-URL, same-title matches may carry listing location.
    Does not write original_date, application status, or verification flags.
    """
    by={}
    for job in extracted:
        url=job.get("url","").rstrip("/")
        if url in by or url not in listing:raise ValueError("Unexpected or duplicate extractor URL")
        meta=listing[url]
        if norm(job.get("title","")).casefold()!=meta["title"].casefold():
            raise ValueError("Title mismatch")
        if norm(job.get("location") or "").casefold() not in ("","malta"):
            raise ValueError("Conflicting location")
        by[url]={**job,"location":meta["listing_location"]}
    if set(by)!=set(listing):raise ValueError("Incomplete extractor inventory")
    return list(by.values())
