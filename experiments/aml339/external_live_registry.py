#!/usr/bin/env python3
"""Single source of truth for audited external employers; research never enrolls itself."""
import argparse,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parent
REGISTRY=ROOT/"external_live_registry.json"
DRIVERS={"wave02","next","generic","catalog","oracle"}
# 147 fixed configured sources + at most 303 dynamic sources = 450.
# The raw registry is not the executable matrix. Only the exact validated
# admitted-worker projection can reach production (253 + 1 qualification max).
MAX_DYNAMIC_SOURCES=303
MAX_ACTIVE_PRODUCTION_WORKERS=253
MAX_ACTIVE_MATRIX_JOBS=254
def load_registry(path=REGISTRY):
    d=json.loads(Path(path).read_text(encoding="utf-8"))
    if d.get("schema")!="aml339_external_live_registry_v1":raise ValueError("Unexpected external registry schema")
    rows=d.get("sources")
    if not isinstance(rows,list) or not rows or len(rows)>MAX_DYNAMIC_SOURCES:raise ValueError("Invalid external source inventory")
    seen=set()
    for row in rows:
        sid=row.get("id")
        if not isinstance(sid,str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,100}",sid) or sid in seen:raise ValueError("Duplicate or invalid external ID")
        if row.get("driver") not in DRIVERS or type(row.get("audit_run")) is not int or row["audit_run"]<=0:raise ValueError("Missing audited driver or run")
        if row["driver"]=="oracle" and (sid!="external-danske-bank" or row.get("route")!=["oracle","ejqi.fa.ocs.oraclecloud.eu","CX_1001"] or row.get("careers_url")!="https://ejqi.fa.ocs.oraclecloud.eu/hcmUI/CandidateExperience/en/sites/CX_1001/jobs"):
            raise ValueError("Unreviewed Oracle source route")
        seen.add(sid)
    return rows
def ids(path=REGISTRY,*,catalog=None):
    return tuple(row['id'] for row in load_registry(path) if catalog is None or (row['driver']=='catalog')==catalog)
def matrix(path=REGISTRY,qualification_plan=None):
    """Full logical roster, including planned deferrals; not executable unfiltered."""
    result={"include":[{"source":row["id"],"driver":row["driver"]} for row in load_registry(path)]}
    if qualification_plan is not None:
        sid="noah-greenhouse-qualification"
        p=qualification_plan
        if p.get("schema")!="aml339_greenhouse_plan_v1" or not isinstance(p.get("allowed_sources"),list) or len(p["allowed_sources"])>1:
            raise ValueError("Invalid qualification matrix reservation")
        if sid in p["allowed_sources"]:
            if sid not in p.get("qualification_only_sources",[]) or p.get("source_hosts",{}).get(sid)!="boards-api.eu.greenhouse.io" or sid in p.get("deferred_sources",{}) or p.get("provider_pause_until") is not None:
                raise ValueError("Invalid Noah qualification matrix reservation")
            if sid in {r["source"] for r in result["include"]}:raise ValueError("Qualification is not a production registry row")
            result["include"].append({"source":sid,"driver":"qualification"})
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--greenhouse-plan",type=Path);a=p.parse_args()
    plan=json.loads(a.greenhouse_plan.read_text()) if a.greenhouse_plan else None
    logical=matrix(qualification_plan=plan)
    if len(logical["include"])>MAX_ACTIVE_MATRIX_JOBS:
        raise ValueError("Raw matrix too large; use validated admitted matrix")
    print(json.dumps(logical,separators=(",",":")))
