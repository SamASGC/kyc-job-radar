"""Baker Tilly Malta: exact role-card reconciliation and explicit email application proof.

Used only during the existing reserved complementary observation, with its
same-origin no-redirect robots-checked reader and bounded shared cache.
No production enrollment, form submission, mail delivery test or date inference.
"""
import re
import datetime as dt
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit
from unittest.mock import patch

HOST="www.bakertilly.mt"
BOARD="https://"+HOST+"/careers/vacancies/"
PATTERN=r"^/careers/vacancies/[a-z0-9]+(?:-[a-z0-9]+)*/?$"
SOURCE="external-baker-tilly-malta"
NAME="Baker Tilly Malta"
CDD={
    "/careers/vacancies/customer-due-diligence-cdd-associate":"Customer Due Diligence (CDD) Associate",
    "/careers/vacancies/customer-due-diligence-cdd-executive":"Customer Due Diligence (CDD) Executive",
}
MAX_ROLES=12
def norm(text):
    return " ".join(str(text or "").split()).casefold()

def key(url):
    u=urlsplit(urljoin(BOARD,str(url or "")))
    if u.scheme!="https" or u.netloc!=HOST or u.query or u.fragment or not re.fullmatch(PATTERN,u.path):
        return None
    return u.path.rstrip("/")

def inventory(html):
    class Parser(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.hidden=0;self.head=None;self.anchor=None;self.started=False
            self.rows=[];self.visible=[];self.all_keys=[];self.pagination=False
        def handle_starttag(self,t,attrs):
            a=dict(attrs)
            if t in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if t in ("h1","h2"):self.head=(t,[])
            if t=="a" and a.get("href"):
                self.anchor=[a["href"],[]]
                k=key(a["href"])
                if k:self.all_keys.append(k)
                if "next" in (a.get("rel") or "").split() or re.search(r"[?&](?:page|offset|start|paged)=|/page/\d",a["href"],re.I):
                    self.pagination=True
        def handle_endtag(self,t):
            if t in ("script","style","template"):
                self.hidden=max(0,self.hidden-1);return
            if self.hidden:return
            if self.head and t==self.head[0]:
                title=" ".join(" ".join(self.head[1]).split())
                self.head=None
                if t=="h1" and norm(title)=="vacancies":
                    if self.started:raise ValueError("Repeated vacancies heading")
                    self.started=True
                elif self.started and t=="h2":
                    self.rows.append({"title":title,"text":[],"links":[]})
            if t=="a" and self.anchor:
                href,parts=self.anchor;self.anchor=None
                if norm(" ".join(parts))=="details and application":
                    k=key(href)
                    if not self.started or not self.rows or not k:
                        raise ValueError("Unreviewed Baker Tilly role-card link")
                    self.rows[-1]["links"].append(k)
        def handle_data(self,d):
            if self.hidden:return
            self.visible.append(d)
            if self.head:self.head[1].append(d)
            elif self.started and self.rows:self.rows[-1]["text"].append(d)
            if self.anchor:self.anchor[1].append(d)
    p=Parser();p.feed(html);p.close()
    visible=" ".join(" ".join(p.visible).split())
    if not p.started or p.pagination or re.search(r"\b(?:load more|show more|next page|more vacancies)\b",visible,re.I):
        raise ValueError("Complete single-page Baker Tilly board not established")
    # Only role-card headings with exact CTA are recognised. Non-role footer
    # headings may follow the listing; a gap within the role cards cannot.
    rows={};finished=False
    for row in p.rows:
        if not row["links"]:
            if rows and norm(row["title"]) in {"services","legal","now, for tomorrow"}:finished=True
            else:raise ValueError("Unexplained heading outside complete role cards")
            continue
        if finished or len(row["links"])!=1 or not row["title"]:
            raise ValueError("Incomplete or repeated Baker Tilly role card")
        k=row["links"][0]
        if k in rows:raise ValueError("Duplicate Baker Tilly requisition")
        if not re.search(r"\bPiet[àa],\s*Malta\b"," ".join(row["text"]),re.I):
            raise ValueError("Unreviewed card geography")
        rows[k]=row["title"]
    if not 0<len(rows)<=MAX_ROLES or set(rows)!=set(p.all_keys):
        raise ValueError("Baker Tilly role cards and visible requisition links disagree")
    for k,title in CDD.items():
        if k in rows and norm(rows[k])!=norm(title):
            raise ValueError("Known CDD role title changed")
    return rows

def verify_email(job,expected):
    from amlradar.model import plain
    from amlradar.sources import expired
    p=job.get("_parser");page=job.get("_page",{})
    k=key(job.get("url"));final=key(page.get("final_url"))
    # key() accepts relative listing links, but details must be absolute.
    for value in (job.get("url"),page.get("final_url")):
        u=urlsplit(str(value or ""))
        if u.scheme!="https" or u.netloc!=HOST:raise ValueError("Unverified detail origin")
    if k is None or k!=final or k not in expected or p is None:
        raise ValueError("Baker Tilly detail identity mismatch")
    if [norm(x) for x in p.h1 if norm(x)]!=[norm(expected[k])] or norm(job.get("title"))!=norm(expected[k]):
        raise ValueError("Baker Tilly detail title mismatch")
    visible=" ".join(p.visible().split())
    if (job.get("can_apply") is False or expired(job.get("valid_through"))
        or re.search(r"\b(?:no longer accepting|position filled|position has been filled|applications closed|vacancy closed|no longer available|job not found|vacancy expired)\b",visible,re.I)):
        raise ValueError("Baker Tilly vacancy closed")
    if len(plain(job.get("description")))<120:
        raise ValueError("Baker Tilly detail insufficient")
    if len(re.findall(r"\bJoin our team\s+Apply now\s*\(\s*apply@bakertilly\.mt\s*\)",visible,re.I))!=1:
        raise ValueError("Explicit same-role email application instruction missing")
    if not re.search(r"\bJob location\s+Baker Tilly Malta\s*[-–]\s*Piet[aà][’']?\s*\(Malta\)",visible,re.I):
        raise ValueError("Explicit same-role location missing")
    loc=norm(job.get("location"))
    if loc and loc not in {"malta","pietà, malta","pieta, malta","pieta’ (malta)","pieta' (malta)","baker tilly malta - pieta’ (malta)","baker tilly malta - pieta' (malta)"}:
        raise ValueError("Conflicting extracted role geography")
    if job.get("remote") is True:raise ValueError("Unreviewed remote-only role")
    if not loc:job["location"]="Pietà, Malta"
    job["apply_url"]=job["url"]
    job["application_evidence"]="Official same-role page explicitly directs applications to its published HR email; no delivery tested."
    job["active_checked_at"]=dt.datetime.now(dt.timezone.utc).isoformat()
    return job

def audit_baker(row,reader,manual_listed):
    import live_e2e18_full as audit
    from amlradar.sources import Board
    from scripts.aml339_shared_qualification import SharedClient
    from live_external_generic import positive_inventory
    if row.get("id")!=SOURCE or row.get("name")!=NAME or row.get("careers_url")!=BOARD or row.get("route")!=["site_jobs",HOST,PATTERN] or row.get("job_pattern")!=PATTERN:
        raise ValueError("Unreviewed Baker Tilly route")
    expected=inventory(reader(BOARD))
    if type(manual_listed) is not int or manual_listed!=len(set(expected)&set(CDD)):
        raise ValueError("Scoped CDD count and full inventory disagree")
    allowed={BOARD,"https://"+HOST+"/robots.txt"}|{"https://"+HOST+k+s for k in expected for s in ("","/")}
    def exact_read(url):
        if url not in allowed:raise PermissionError("Unreviewed Baker Tilly request path")
        # Canonicalise only observed detail trailing slash; no redirect or retry.
        k=key(url)
        return reader("https://"+HOST+k+"/" if k else url)
    original=Board.listing
    def checked(board):
        jobs=original(board);keys=[key(j.get("url")) for j in jobs]
        if None in keys or len(keys)!=len(set(keys)) or set(keys)!=set(expected):
            raise ValueError("Baker Tilly original extractor and card inventory disagree")
        for j,k in zip(jobs,keys):
            j["title"]=expected[k]
            # Do not let an uncertain listing skip detail/application proof.
            # All observed cards explicitly name Pietà, Malta.
            if norm(j.get("location")) not in ("","malta","pietà, malta","pieta, malta"):
                raise ValueError("Unexpected extracted card location")
            j["location"]="Pietà, Malta"
        return jobs
    with patch.object(audit,"Client",lambda **kwargs:SharedClient(exact_read,**kwargs)),patch.object(Board,"listing",checked),patch.object(Board,"verify",lambda board,j:verify_email(j,expected)),patch.object(audit,"candidate",lambda j:True):
        result=audit.audit_one(row,minutes=4)
    audited=result.get("audited",[])
    ok=(positive_inventory(result,expected) and len(audited)==len(expected)
        and {key(j.get("url")) for j in audited}==set(expected)
        and all(key(j.get("apply_url"))==key(j.get("url"))
                and j.get("evaluation",{}).get("application_verified") is True
                and not j.get("detail_skipped_outside_geo")
                and not j.get("application_skipped_after_detail_geo") for j in audited))
    result["inventory_reconciliation"]={"scope":"Baker Tilly Malta exact visible board","card_count":len(expected),"scoped_cdd_count":manual_listed,"card_paths":sorted(expected),"email_delivery_tested":False}
    if not ok:result.update(state="listing_failed",list_complete=False)
    return result,ok
