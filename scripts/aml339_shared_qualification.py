"""Single-visit full audit for previously reviewed complementary employers.

All requests use the caller's existing same-origin/robots/cooldown fetcher.
No new scheduler, provider fallback, application submission or admission.
"""
from __future__ import annotations
import datetime as dt
import json
import time
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from scripts.aml339_promotion_readiness import CANDIDATES

MAX_EXTRA_GETS=12
MAX_SECONDS=35

class SharedRead:
    """Reuse successful observations from this visit, never retry a failure."""
    def __init__(self,fetch,cache,deadline=None):
        self.fetch=fetch;self.cache=cache;self.extra=0;self.failure=None
        self.deadline=min(deadline or float("inf"),time.monotonic()+MAX_SECONDS)
    def __call__(self,url):
        if self.failure is not None:raise self.failure
        if time.monotonic()>=self.deadline:raise TimeoutError("Qualification time budget")
        if url in self.cache:return self.cache[url]
        if self.extra>=MAX_EXTRA_GETS:raise ValueError("Qualification request budget")
        self.extra+=1
        try:
            raw=self.fetch(url)
        except Exception as exc:
            self.failure=exc
            raise
        self.cache[url]=raw
        return raw

class SharedClient:
    """Exact Client.page/json interface; no direct HTTP or POST fallback."""
    def __init__(self,read,timeout=12,deadline=None):
        self.read=read;self.timeout=timeout;self.deadline=deadline
    def get(self,url,payload=None,form=False):
        if payload is not None or form:raise PermissionError("Read-only GET qualification")
        body=self.read(url)
        return {"url":url,"final_url":url,"status":200,"checked_at":dt.datetime.now(dt.timezone.utc).isoformat(),"body":body,"error":""}
    def page(self,url):return self.get(url)
    def json(self,url,payload=None):return json.loads(self.get(url,payload)["body"])

def qualify(row,fetch,cache,listed,deadline=None):
    """Reuse the production generic qualification adapter in the reserved visit.

    A receipt is qualification evidence only: never a production source or alert.
    """
    sid=row["id"]
    baker=sid=="external-baker-tilly-malta"
    if baker:
        from experiments.aml339.baker_tilly_proof import NAME,BOARD,HOST,PATTERN
        name,url,route=NAME,BOARD,["site_jobs",HOST,PATTERN]
        if row.get("job_pattern")!=PATTERN:raise ValueError("Unreviewed Baker Tilly pattern")
    else:name,url,route=CANDIDATES[sid]
    if row["manual_name"]!=name or row["careers_url"]!=url or row["route"]!=route:
        raise ValueError("Unreviewed qualification identity")
    reader=SharedRead(fetch,cache,deadline)
    result=None;ok=False;error=None;exception=None
    try:
        if baker:
            from experiments.aml339.baker_tilly_proof import audit_baker
            result,ok=audit_baker(row,reader,listed)
        else:
            import live_external_generic as generic
            import live_e2e18_full as audit
            with patch.object(generic,"read_page",reader),patch.object(audit,"Client",lambda **kwargs:SharedClient(reader,**kwargs)):
                result,ok=generic.audit_config(row)
        if ok and (reader.failure is not None or (not baker and result.get("total_listed")!=listed)):
            ok=False;error="Manual and complete inventory disagree or request failed"
    except Exception as exc:
        exception=exc
        error=type(exc).__name__+": "+str(exc)[:160]
    failure=reader.failure or exception
    # Blocked or disallowed requests are never silently retried by this audit.
    blocked=isinstance(failure,PermissionError) or isinstance(failure,HTTPError) and failure.code in (401,403,410)
    return {"schema":"aml339_shared_qualification_v1","source_id":sid,
        "checked_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
        "verified":bool(ok),"admitted":False,"manual_listed":listed,
        "extra_gets":reader.extra,"access_review_required":bool(blocked),
        "error":error,"evidence":result}

def save_receipt(directory,receipt):
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/(receipt["source_id"]+".json")
    path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return {k:receipt[k] for k in ("source_id","checked_at_utc","verified","admitted","manual_listed","extra_gets","access_review_required","error")}
