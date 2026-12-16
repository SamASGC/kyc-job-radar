"""Reviewed source-specific access holds, not timed rate-limit pauses.

HTTP 403 on a known enrolled source is not proof of vacancy closure.
Only a separately reviewed change may remove a hold. No automatic retry.
"""
import datetime as dt
import re

SCHEMA="aml339_source_access_review_v1"
REASON="source_access_review_required"
HOLDS={
    "bigbank":{
        "source_id":"bigbank","reason":REASON,"http_status":403,
        "checked_at_utc":"2026-12-16T02:40:48.679833+00:00",
        "run_id":49703202048,"artifact_id":16955194144,
        "artifact_sha256":"8e216b705777779b8749a9b66f655ade645d2366fda179458596622da241873e",
        "source_error":"SourceError: HTTP 403","automatic_retry":False,
    }
}

def validate(records,known,checked):
    if checked.tzinfo is None or not isinstance(records,dict):raise ValueError("Invalid source access review")
    for sid,row in records.items():
        if (sid not in known or not isinstance(row,dict) or row.get("source_id")!=sid
            or row.get("reason")!=REASON or row.get("http_status") not in (401,403,410)
            or row.get("automatic_retry") is not False
            or type(row.get("run_id")) is not int or row["run_id"]<=0
            or type(row.get("artifact_id")) is not int or row["artifact_id"]<=0
            or not re.fullmatch(r"[a-f0-9]{64}",str(row.get("artifact_sha256","")))
            or row.get("source_error")!="SourceError: HTTP "+str(row["http_status"])):
            raise ValueError("Invalid reviewed access hold")
        stamp=dt.datetime.fromisoformat(row["checked_at_utc"])
        if stamp.tzinfo is None or stamp>checked:raise ValueError("Invalid access hold timestamp")
    return records
