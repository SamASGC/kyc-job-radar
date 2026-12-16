"""Offline-only validation of Greenhouse's documented content=true response.

Never contacts a provider. No admission, date inference or application proof.
The comparison is a contract test, not permission to fetch both representations.
"""
from urllib.parse import urlsplit
import re

HOSTS={"boards.greenhouse.io","boards.eu.greenhouse.io",
       "job-boards.greenhouse.io","job-boards.eu.greenhouse.io"}

def index(payload,board,*,require_content=False):
    if not isinstance(board,str) or not re.fullmatch(r"[a-z0-9_-]+",board):
        raise ValueError("Invalid reviewed board token")
    if not isinstance(payload,dict) or not isinstance(payload.get("jobs"),list) or not isinstance(payload.get("meta"),dict):
        raise ValueError("Missing documented listing contract")
    jobs=payload["jobs"];total=payload["meta"].get("total")
    if type(total) is not int or total!=len(jobs) or total<=0:
        raise ValueError("Positive complete advertised count not established")
    rows={}
    for job in jobs:
        if not isinstance(job,dict):raise ValueError("Invalid job post")
        sid=job.get("id")
        if type(sid) is not int or sid<=0 or sid in rows:
            raise ValueError("Invalid or duplicate job-post ID")
        if "internal_job_id" not in job or (job["internal_job_id"] is not None and
              (type(job["internal_job_id"]) is not int or job["internal_job_id"]<=0)):
            raise ValueError("Unknown job/prospect identity")
        if not isinstance(job.get("title"),str) or not job["title"].strip():
            raise ValueError("Missing title")
        if not isinstance(job.get("location"),dict) or not isinstance(job["location"].get("name"),str):
            raise ValueError("Missing location field")
        u=urlsplit(str(job.get("absolute_url") or ""))
        if u.scheme!="https" or u.netloc not in HOSTS or u.path.rstrip("/")!=f"/{board}/jobs/{sid}" or u.query or u.fragment:
            raise ValueError("Unreviewed job-post URL")
        if require_content and job["internal_job_id"] is not None:
            if not isinstance(job.get("content"),str) or not job["content"].strip():
                raise ValueError("Missing post description")
        rows[sid]=job
    return rows

def compare(base,expanded,board,visible_ids):
    """Compare exact same-board identities and stable fields without trusting dates."""
    old=index(base,board);new=index(expanded,board,require_content=True)
    visible=list(visible_ids)
    if any(type(x) is not int for x in visible) or len(visible)!=len(set(visible)):
        raise ValueError("Invalid independent visible ID evidence")
    real={sid for sid,job in new.items() if job["internal_job_id"] is not None}
    # Prospect posts must remain accounted for; their appearance on the visible
    # board is a separate issue. This prototype does not resolve a disagreement.
    if set(old)!=set(new) or set(new)!=set(visible):
        raise ValueError("Independent listing identities disagree")
    for sid,job in old.items():
        for field in ("internal_job_id","title","location","absolute_url","updated_at"):
            if field not in job or field not in new[sid] or job[field]!=new[sid][field]:
                raise ValueError("Listing changed or field missing: "+field)
    return {"schema":"aml339_greenhouse_content_comparison_v1",
            "listing_count":len(new),"job_post_count":len(real),
            "prospect_count":len(new)-len(real),
            "descriptions_present":sum(bool(new[sid].get("content")) for sid in real),
            "inventory_match":True,"network_requests":0,
            "application_verified":False,"original_dates_verified":False,
            "production_verified":False}
