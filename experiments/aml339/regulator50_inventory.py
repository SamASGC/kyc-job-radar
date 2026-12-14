"""Exact current-inventory receipt contract for the two regulator50 sources.

No network, no history mutation, no permanent minimum headcount. The caller
must independently extract the current public inventory before creating proof.
"""
import re
from urllib.parse import urlsplit
from two_lane_alert_preview import listing_identity

SCHEMA="aml339_regulator50_inventory_v1"
METHODS={
    "reg50-nomupay-europe":("personio_html_xml_exact","nomupay.jobs.personio.com",r"/job/[1-9][0-9]*",100),
    "reg50-mifinity-malta":("mifinity_open_roles_exact","mifinity.com",r"/career/[a-z0-9]+(?:-[a-z0-9]+)*",25),
}

def inventory_proof(sid,urls):
    method,host,pattern,limit=METHODS[sid]
    if not isinstance(urls,(list,tuple)) or not 0<len(urls)<=limit:
        raise ValueError("Positive bounded regulator50 inventory required")
    canonical=[]
    for url in urls:
        if not isinstance(url,str):raise ValueError("Invalid regulator50 job URL")
        u=urlsplit(url)
        path=u.path.rstrip("/")
        if u.scheme!="https" or u.netloc!=host or u.query or u.fragment or not re.fullmatch(pattern,path):
            raise ValueError("Unreviewed regulator50 job identity")
        canonical.append("https://"+host+path)
    if len(canonical)!=len(set(canonical)):raise ValueError("Duplicate regulator50 inventory identity")
    keys=sorted(listing_identity(sid,{"url":u}) for u in canonical)
    if not all(keys) or len(keys)!=len(set(keys)):raise ValueError("Untrackable regulator50 job identity")
    return {"schema":SCHEMA,"method":method,"source_id":sid,
            "expected_urls":sorted(canonical),"expected_listing_role_keys":keys,
            "expected_count":len(keys)}

def reconciled(sid,role):
    """Fail closed on absent, contradictory or incomplete current receipts."""
    try:
        if not isinstance(role,dict) or role.get("source_id")!=sid:return False
        proof=role["inventory_reconciliation"]
        if not isinstance(proof,dict) or proof!=inventory_proof(sid,proof["expected_urls"]):return False
        keys=role["listing_role_keys"];rows=role["audited"]
        n=role["total_listed"];matched=role["relevant_leads"]
        return (role.get("state")=="listing_extracted" and role.get("list_complete") is True
                and type(n) is int and n==proof["expected_count"]
                and isinstance(keys,list) and sorted(keys)==proof["expected_listing_role_keys"]
                and type(role.get("listing_untrackable_count")) is int and role["listing_untrackable_count"]==0
                and isinstance(rows,list) and type(matched) is int and 0<=matched<=n and matched==len(rows)
                and all(isinstance(r,dict) and isinstance(r.get("evaluation"),dict) for r in rows)
                and type(role.get("unverified_in_scope")) is int and role["unverified_in_scope"]==0
                and role.get("errors")==[])
    except (KeyError,TypeError,ValueError):return False

def envelope_verified(sid,envelope):
    return (envelope.get("verified") is True and envelope.get("sources_requested")==[sid]
            and isinstance(envelope.get("sources"),list) and len(envelope["sources"])==1
            and reconciled(sid,envelope["sources"][0]))


def mifinity_open_roles(html):
    """Bound the observed role-card section by its exact visible headings."""
    from html.parser import HTMLParser
    from urllib.parse import urljoin
    base="https://mifinity.com/careers/"
    class Cards(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.hidden=0;self.heading=None;self.anchor=None
            self.started=False;self.finished=False;self.active=False
            self.rows={};self.all_paths=set();self.visible=[]
            self.pagination=False
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if tag=="h2":self.heading=[]
            if self.active and tag in ("a","button"):
                href=a.get("href","")
                if ("next" in a.get("rel","").split() or re.search(r"(?:[?&](?:page|offset|start|paged)=|/page/\d)",href,re.I)):
                    self.pagination=True
            if tag=="a":self.anchor=(a.get("href",""),[],self.active)
        def handle_endtag(self,tag):
            if tag in ("script","style","template"):
                self.hidden=max(0,self.hidden-1);return
            if self.hidden:return
            if tag=="h2" and self.heading is not None:
                title=" ".join(" ".join(self.heading).split()).casefold()
                self.heading=None
                if title=="open roles":
                    if self.started:raise ValueError("Repeated MiFinity Open roles heading")
                    self.started=True;self.active=True
                elif title=="benefits that support your life" and self.active:
                    self.active=False;self.finished=True
            if tag=="a" and self.anchor is not None:
                href,parts,in_section=self.anchor;self.anchor=None
                u=urlsplit(urljoin(base,href))
                if not u.path.startswith("/career/"):return
                path=u.path.rstrip("/")
                if u.scheme!="https" or u.netloc!="mifinity.com" or u.query or u.fragment or not re.fullmatch(r"/career/[a-z0-9]+(?:-[a-z0-9]+)*",path):
                    raise ValueError("Unreviewed MiFinity detail identity")
                self.all_paths.add(path)
                if not in_section:return
                title=" ".join(" ".join(parts).split())
                if not title:return
                if path in self.rows and self.rows[path].casefold()!=title.casefold():
                    raise ValueError("Conflicting MiFinity card titles")
                self.rows[path]=title
        def handle_data(self,data):
            if self.hidden:return
            if self.heading is not None:self.heading.append(data)
            if self.anchor is not None:self.anchor[1].append(data)
            if self.active:self.visible.append(data)
    p=Cards();p.feed(html);p.close()
    visible=" ".join(" ".join(p.visible).split())
    if (not p.started or not p.finished or p.active or p.pagination or
        not 0<len(p.rows)<=25 or set(p.rows)!=p.all_paths or
        re.search(r"\b(?:load more|show more|next page|more vacancies)\b",visible,re.I)):
        raise ValueError("Complete MiFinity Open roles section not established")
    return p.rows
