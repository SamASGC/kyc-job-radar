"""Offline proof of Talexio pagination; no HTTP, API guessing or enrollment.

Only an exact advertised page range with matching distinct requisition IDs
can contribute evidence. A caller must separately establish the observed
public navigation links and collect all pages under existing guards.
"""
import re
from urllib.parse import urljoin,urlsplit

def page_ids(origin, links, visible):
    if urlsplit(origin).scheme!="https":raise ValueError("HTTPS origin required")
    counts=set(tuple(map(int,m)) for m in re.findall(
        r"\b(\d+)\s*[-–—]\s*(\d+)\s+of\s+(\d+)\b",visible,re.I))
    if len(counts)!=1:raise ValueError("Unique advertised page range required")
    start,end,total=next(iter(counts))
    if not 1<=start<=end<=total<=250:raise ValueError("Invalid or oversized inventory")
    ids={}
    for href in links:
        u=urlsplit(urljoin(origin,href))
        if u.scheme!="https" or u.netloc!=urlsplit(origin).netloc or u.query or u.fragment:continue
        m=re.fullmatch(r"/jobs/([0-9]+)/([a-z0-9-]+)/?",u.path)
        if not m:continue
        k=m[1]
        if k in ids and ids[k]!=m[2]:raise ValueError("Conflicting requisition alias")
        ids[k]=m[2]
    if len(ids)!=end-start+1:raise ValueError("Page count and requisition identities disagree")
    return start,end,total,frozenset(ids)

def complete_inventory(pages):
    """Coverage proof only, not a live audit or permission to follow a route."""
    if not pages:raise ValueError("No observed pages")
    cursor=1; total=pages[0][2]; seen=set()
    for start,end,n,ids in pages:
        if n!=total or start!=cursor or end<start or len(ids)!=end-start+1 or seen.intersection(ids):
            raise ValueError("Gap, overlap, inventory change or duplicate requisition")
        seen.update(ids);cursor=end+1
    if cursor!=total+1 or len(seen)!=total:raise ValueError("Incomplete advertised inventory")
    return frozenset(seen)
