"""Offline FIAU corporate listing parser, awaiting guarded qualification.

Never fetches a page, submits a form, or supplies production evidence.
The GUID in PeopleHR's v query is the requisition identity; a shared path
or Jobsplus permit year is not a job identifier or publication date.
"""
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit, parse_qsl

HOST="fiau.peoplehr.net"
PATH="/Pages/JobBoard/Opening.aspx"
GUID=re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",re.I)
SECTIONS={"Enforcement","Intelligence Analysis","Supervision","Technology & Information Security"}
PERMIT=re.compile(r"Jobsplus Permit No\.\s*(\d+/\d{4})\b",re.I)

def requisition(url):
    try:
        p=urlsplit(url)
        q=parse_qsl(p.query,keep_blank_values=True,strict_parsing=True)
    except (ValueError,TypeError):return None
    if p.scheme!="https" or p.netloc!=HOST or p.path!=PATH or p.fragment or len(q)!=1 or q[0][0]!="v":
        return None
    return q[0][1].lower() if GUID.fullmatch(q[0][1]) else None

def inventory(html):
    class Cards(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.hidden=0;self.heading=None;self.anchor=None
            self.department=None;self.current=None;self.rows={}
            self.departments=set();self.boundary=False
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag in ("script","style","template"):self.hidden+=1
            if self.hidden:return
            if tag in ("h4","h6"):self.heading=(tag,[])
            if tag=="a":self.anchor=(a.get("href",""),[])
        def finish_card(self):
            if self.current is not None:
                title,parts,links=self.current
                permits=PERMIT.findall(" ".join(" ".join(parts).split()))
                if len(permits)!=1 or len(links)!=1:
                    raise ValueError("Incomplete FIAU card or ambiguous permit/link")
                key=links[0]
                if key in self.rows:raise ValueError("Duplicate FIAU requisition")
                self.rows[key]={"title":title,"department":self.department,
                                "permit":permits[0],"url":"https://"+HOST+PATH+"?v="+key}
                self.current=None
        def handle_endtag(self,tag):
            if tag in ("script","style","template"):
                self.hidden=max(0,self.hidden-1);return
            if self.hidden:return
            if self.heading and tag==self.heading[0]:
                _,parts=self.heading;self.heading=None
                title=" ".join(" ".join(parts).split())
                if tag=="h6" and title.casefold()=="useful links":
                    self.finish_card();self.boundary=True
                elif tag=="h4" and not self.boundary:
                    self.finish_card()
                    if title in SECTIONS:
                        if title in self.departments:raise ValueError("Repeated FIAU department")
                        self.department=title;self.departments.add(title)
                    elif self.department:
                        if not title:raise ValueError("Empty FIAU job title")
                        self.current=(title,[],[])
            if tag=="a" and self.anchor:
                url,parts=self.anchor;self.anchor=None
                key=requisition(url)
                text=" ".join(" ".join(parts).split()).casefold()
                if key:
                    if not self.current or self.boundary or text!="read more":
                        raise ValueError("Unassociated FIAU vacancy link")
                    self.current[2].append(key)
                elif text=="read more" and self.current:
                    raise ValueError("Unreviewed FIAU detail link")
        def handle_data(self,data):
            if self.hidden:return
            if self.heading:self.heading[1].append(data)
            if self.anchor:self.anchor[1].append(data)
            if self.current and not self.heading:self.current[1].append(data)
    p=Cards();p.feed(html);p.close()
    if not p.boundary or p.departments!=SECTIONS or not 0<len(p.rows)<=40:
        raise ValueError("Complete FIAU corporate section not established")
    # Explicit source shape only; any later structural change requires review.
    return p.rows
