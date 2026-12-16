#!/usr/bin/env python3
"""Offline rehearsal of a sequential external-worker matrix partition.

Not imported by production. Does not enroll employers or execute jobs.
"""
import argparse,json,re
from pathlib import Path
from external_live_registry import DRIVERS,MAX_DYNAMIC_SOURCES,matrix,load_registry
from scripts.aml339_source_manifest import CORE,OPTIONAL,MAX_CONFIGURED_SOURCES

MATRIX_LIMIT=256
PLANNED_DYNAMIC_LIMIT=303  # 450 total, design scenario only
FIRST_BLOCK=253
MAX_EXTERNAL_PARALLEL=6
QUALIFICATION="noah-greenhouse-qualification"

def partition(rows,*,qualification_expected=False):
    """Retain the original ordering and one qualification-only slot.

    The caller supplies already reviewed matrix rows or synthetic test rows.
    This structural check is NOT a source registry or access validation.
    """
    if not isinstance(rows,list) or not rows or type(qualification_expected) is not bool:
        raise ValueError("Invalid matrix rehearsal")
    seen=set();production=[];qualification=[]
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"source","driver"}:
            raise ValueError("Unexpected matrix row")
        sid=row["source"];driver=row["driver"]
        if not isinstance(sid,str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,100}",sid) or sid in seen:
            raise ValueError("Duplicate or invalid source")
        seen.add(sid)
        if sid==QUALIFICATION:
            if driver!="qualification":raise ValueError("Qualification identity is not a production source")
            qualification.append(dict(row))
        elif driver in DRIVERS:
            production.append(dict(row))
        else:
            raise ValueError("Unreviewed driver")
    if len(qualification)!=int(qualification_expected) or not 1<=len(production)<=PLANNED_DYNAMIC_LIMIT:
        raise ValueError("Qualification or planned capacity mismatch")
    chunks=[production[:FIRST_BLOCK]+qualification,production[FIRST_BLOCK:]]
    blocks=[]
    for i,chunk in enumerate(chunks):
        if not chunk:continue
        if len(chunk)>MATRIX_LIMIT:raise ValueError("Matrix platform limit exceeded")
        blocks.append({"id":"external_block_"+str(i+1),"needs_previous":i>0,
                       "matrix":{"include":chunk},"max_parallel":MAX_EXTERNAL_PARALLEL})
    actual=[row for block in blocks for row in block["matrix"]["include"]]
    if len(actual)!=len(rows) or {r["source"] for r in actual}!=seen:
        raise ValueError("Incomplete matrix partition")
    return {"schema":"aml339_external_matrix_rehearsal_v1",
            "production_rows":len(production),"qualification_only_rows":len(qualification),
            "matrix_jobs":len(rows),"blocks":blocks,
            "execution_enabled":False,"network_requests":0,"admissions":0,
            "deployment_requirements":["single durable admission and provider plans shared by every block",
                "block two starts only after block one finishes and its cooldown receipts are reconciled",
                "same source-specific artifact names; no duplicated production or qualification workers",
                "all blocks terminate before manifest collection and publication",
                "no parallelism increase, new schedules, or retries; preserve provider guards",
                "validate runtime, cancellation, stale revision, skipped block and publication behavior"]}

def rehearsal(qualification_plan):
    live=matrix(qualification_plan=qualification_plan)["include"]
    expected=any(r["source"]==QUALIFICATION for r in live)
    actual=partition(live,qualification_expected=expected)
    configured=len(CORE+OPTIONAL);dynamic=len(load_registry())
    fixed=configured-dynamic
    if dynamic!=actual["production_rows"] or fixed+MAX_DYNAMIC_SOURCES!=MAX_CONFIGURED_SOURCES:
        raise ValueError("Production registry capacity mismatch")
    # Placeholders exist exclusively in this offline report; never write a registry.
    extra=[{"source":f"synthetic-rehearsal-{n:03d}","driver":"generic"}
           for n in range(PLANNED_DYNAMIC_LIMIT-dynamic)]
    if {r["source"] for r in extra}&{r["source"] for r in live}:
        raise ValueError("Placeholder collides with real source")
    hypothetical=partition(live+extra,qualification_expected=expected)
    def summarize(p):
        return {k:v for k,v in p.items() if k!="blocks"}|{"blocks":[
            {"id":b["id"],"jobs":len(b["matrix"]["include"]),"needs_previous":b["needs_previous"],
             "max_parallel":b["max_parallel"]} for b in p["blocks"]]}
    return {"schema":"aml339_matrix_capacity_rehearsal_v1",
            "actual_configured":configured,"actual_dynamic":dynamic,
            "actual_cap":MAX_CONFIGURED_SOURCES,"hypothetical_configured":fixed+PLANNED_DYNAMIC_LIMIT,
            "synthetic_placeholder_count":len(extra),"current":summarize(actual),
            "hypothetical":summarize(hypothetical),
            "limitations":"Structural offline rehearsal only. Placeholders are not employers, audited routes, reservations or coverage. Sequential dependency is a design constraint, not an implemented workflow. Current registry, live matrix, provider cooldown propagation and publication remain unchanged."}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--greenhouse-plan",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    result=rehearsal(json.loads(a.greenhouse_plan.read_text()))
    a.out.write_text(json.dumps(result,indent=2)+"\n")
    print("MATRIX_REHEARSAL",json.dumps(result),flush=True)
