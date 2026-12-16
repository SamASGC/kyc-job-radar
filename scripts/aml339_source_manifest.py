#!/usr/bin/env python3
"""Combine 18 mandatory with 20+50 optional catalog and 5 outside-catalog EMIs.

The 18 original sources remain configured. Payabl and Corpay may be
quarantined per scan; the remaining core must pass. Failed or unverified
quarantined and optional sources cannot contribute live roles or history.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

# The production workflow invokes this file by path, not as a module.
# Direct execution sets sys.path[0] to scripts/, so add the repository root
# for validate_greenhouse_plan's absolute scripts.* import.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "aml339"))
from alert_history import verify_input_coverage
from regulator50_inventory import envelope_verified as regulator50_verified
from batch50_sources import BATCH50
from growth_wave50_sources import WAVE50_B

CORE = (
    "vinted", "verifo-lithuania", "demivolt-lithuania", "lt-neo-finance",
    "swedbank", "luminor", "n26", "wise", "corpay", "openpayd",
    "transfergo", "bvnk", "bnf-bank-malta", "medirect-bank-malta",
    "payabl", "airwallex", "mollie", "truelayer",
)
EXPANSION = (
    "iq-eq", "aztec-group", "ebury", "nexpay",
    "nium", "keyrock", "mirabaud", "convera",
    "complyadvantage", "hawk", "clearbank", "modulr",
    "lemonway", "ecommpay", "crossmint", "moonpay",
    "genome", "wallester", "bybit", "zilch",
)
# Separately audited employers NOT in the immutable original 339-source ZIP.
REGULATED = (
    "emi-trumia-mt", "emi-zen-lt",
    "emi-andaria-mt", "emi-finxp-mt", "emi-paydo-mt",
)
REGULATOR50 = ("reg50-nomupay-europe", "reg50-mifinity-malta")
REG100_LIVE = ("reg100-be-paynovate", "reg100-lu-pingpong-europe-s-a")
# Payabl: provider throttling. Corpay: intermittent incomplete listing.
# Both still scan under the existing schedule; quarantine only failed evidence.
QUARANTINABLE_CORE = ("payabl", "corpay")
STRICT_CORE = tuple(sid for sid in CORE if sid not in QUARANTINABLE_CORE)

# Only these original core sources have an evidenced Greenhouse API route.
# An arbitrary parser failure or missing artifact is never a provider deferral.
GREENHOUSE_CORE = ("n26", "bvnk", "transfergo")
GREENHOUSE_HOST = "boards-api.greenhouse.io"
GREENHOUSE_REASON = "greenhouse_provider_cooldown"
GREENHOUSE_SCHEDULE_REASON = "greenhouse_scheduled_deferred"
def _stamp(value):
    stamp=dt.datetime.fromisoformat(value)
    if stamp.tzinfo is None:raise ValueError("Timezone required")
    return stamp

def greenhouse_deferral(envelope, sid, prior):
    if sid not in GREENHOUSE_CORE or not isinstance(prior,dict):return None
    record=prior.get(GREENHOUSE_HOST)
    if not isinstance(record,dict) or record.get("status") not in (429,503):return None
    obj=envelope["sources"][0]
    if (obj.get("state")!="listing_failed" or obj.get("list_complete") is not False
        or obj.get("errors")!=["PausedHost: Provider cooldown active: "+GREENHOUSE_HOST]
        or obj.get("audited")!=[] or obj.get("total_listed") is not None
        or obj.get("unverified_in_scope")!=0):return None
    checked=_stamp(envelope["checked_at_utc"])
    until=_stamp(record["until"])
    if not checked<until or checked>dt.datetime.now(dt.timezone.utc):return None
    return {"host":GREENHOUSE_HOST,"status":record["status"],"until":record["until"],
            "checked_at_utc":envelope["checked_at_utc"]}

def validate_greenhouse_plan(plan, prior):
    from hourly_http_guard import greenhouse_pause_until
    from scripts.aml339_greenhouse_schedule import inventory, QUALIFICATION_ONLY
    if not isinstance(plan,dict) or plan.get("schema")!="aml339_greenhouse_plan_v1":
        raise ValueError("Invalid Greenhouse plan")
    hosts=plan.get("source_hosts")
    selected=plan.get("allowed_sources")
    deferred=plan.get("deferred_sources")
    created=_stamp(plan["created_at"])
    if (hosts!=inventory() or not isinstance(selected,list) or len(selected)>1
        or not set(selected)<=set(hosts) or not isinstance(deferred,dict)
        or set(deferred)!=set(hosts)-set(selected)
        or plan.get("qualification_only_sources",[])!=sorted(set(hosts)&set(QUALIFICATION_ONLY))
        or created>dt.datetime.now(dt.timezone.utc)):
        raise ValueError("Invalid Greenhouse plan coverage")
    family=greenhouse_pause_until(prior or {},created)
    reason=GREENHOUSE_REASON if family else GREENHOUSE_SCHEDULE_REASON
    if (plan.get("provider_pause_until")!=(family.isoformat() if family else None)
        or (family and selected) or any(v!=reason for v in deferred.values())):
        raise ValueError("Greenhouse plan conflicts with pause evidence")
    # Non-production reservation keys must never become roster deferrals.
    return {sid:reason for sid,reason in deferred.items() if sid in set(CORE+OPTIONAL)}

def reservation_deferral(envelope,sid,plan):
    if not plan or sid not in GREENHOUSE_CORE or sid not in plan["deferred_sources"]:return None
    obj=envelope["sources"][0]
    reason=plan["deferred_sources"][sid]
    if (obj.get("state")!="scheduled_deferred" or obj.get("list_complete") is not False
        or obj.get("greenhouse_deferral")!=reason or obj.get("plan_created_at")!=plan["created_at"]
        or obj.get("errors")!=[] or obj.get("audited")!=[] or obj.get("total_listed") is not None
        or obj.get("unverified_in_scope")!=0 or envelope.get("sources_requested")!=[sid]):
        raise ValueError("Invalid scheduled core receipt")
    checked=_stamp(envelope["checked_at_utc"])
    if not _stamp(plan["created_at"])<=checked<=dt.datetime.now(dt.timezone.utc):
        raise ValueError("Invalid reservation receipt timestamp")
    return {"kind":"reservation","host":plan["source_hosts"][sid],"reason":reason,
            "until":plan.get("provider_pause_until"),"plan_created_at":plan["created_at"],
            "checked_at_utc":envelope["checked_at_utc"]}

def observed_greenhouse_limit(envelope,sid,path,plan):
    # A newly encountered provider limit is independently corroborated by the
    # guard receipt from this exact worker, not by the listing failure alone.
    if not plan or sid not in GREENHOUSE_CORE or sid not in plan["allowed_sources"]:return None
    from hourly_http_guard import load, is_greenhouse
    receipt=path.with_name(f"http_pause_{sid}.json")
    if not receipt.is_file():return None
    pauses=load(receipt)
    obj=envelope["sources"][0]
    errors=obj.get("errors",[])
    errors=errors+[row.get("verification_error","") for row in obj.get("audited",[]) if isinstance(row,dict)]
    checked=_stamp(envelope["checked_at_utc"])
    if not _stamp(plan["created_at"])<=checked<=dt.datetime.now(dt.timezone.utc):return None
    if obj.get("state")!="listing_failed" and obj.get("unverified_in_scope",0)==0:return None
    for host,record in sorted(pauses.items()):
        if not is_greenhouse(host) or record.get("status") not in (429,503):continue
        until=record["until"]
        expected=f"PausedHost: HTTP {record['status']}; provider paused until {until}"
        if expected in errors and checked<_stamp(until):
            return {"kind":"observed_http_limit","host":host,"status":record["status"],"until":until,
                    "checked_at_utc":envelope["checked_at_utc"],"plan_created_at":plan["created_at"]}
    return None

def validate_core_deferrals(excluded, proof):
    if not isinstance(excluded,dict) or not isinstance(proof,dict):
        raise ValueError("Invalid core deferral metadata")
    if set(excluded)!=set(excluded)&(set(QUARANTINABLE_CORE)|set(GREENHOUSE_CORE)):
        raise ValueError("Unexpected quarantined core")
    expected=set(excluded)&set(GREENHOUSE_CORE)
    if expected!=set(proof):raise ValueError("Missing or unexpected Greenhouse pause proof")
    for sid,record in proof.items():
        if isinstance(record,dict) and record.get("kind")=="observed_http_limit":
            from hourly_http_guard import is_greenhouse
            if (set(record)!={"kind","host","status","until","checked_at_utc","plan_created_at"}
                or excluded[sid]!=GREENHOUSE_REASON or not is_greenhouse(record["host"])
                or record["status"] not in (429,503)
                or not _stamp(record["plan_created_at"])<=_stamp(record["checked_at_utc"])<_stamp(record["until"])
                or _stamp(record["checked_at_utc"])>dt.datetime.now(dt.timezone.utc)):
                raise ValueError("Invalid observed Greenhouse rate-limit proof")
            continue
        if isinstance(record,dict) and record.get("kind")=="reservation":
            from hourly_http_guard import is_greenhouse
            if (set(record)!={"kind","host","reason","until","plan_created_at","checked_at_utc"}
                or record["reason"]!=excluded[sid] or record["reason"] not in (GREENHOUSE_REASON,GREENHOUSE_SCHEDULE_REASON)
                or not is_greenhouse(record["host"])
                or not _stamp(record["plan_created_at"])<=_stamp(record["checked_at_utc"])<=dt.datetime.now(dt.timezone.utc)
                or (record["reason"]==GREENHOUSE_REASON and (not record["until"] or not _stamp(record["plan_created_at"])<_stamp(record["until"])))
                or (record["reason"]==GREENHOUSE_SCHEDULE_REASON and record["until"] is not None)):
                raise ValueError("Invalid Greenhouse reservation proof")
            continue
        if (excluded[sid]!=GREENHOUSE_REASON or not isinstance(record,dict)
            or set(record)!={"host","status","until","checked_at_utc"}
            or record["host"]!=GREENHOUSE_HOST or record["status"] not in (429,503)
            or not _stamp(record["checked_at_utc"])<_stamp(record["until"])
            or _stamp(record["checked_at_utc"])>dt.datetime.now(dt.timezone.utc)):
            raise ValueError("Invalid Greenhouse pause proof")
    return len(STRICT_CORE)-len(expected)

def core_manifest_valid(manifest):
    try:
        excluded=manifest.get("missing_or_failed_core",{})
        required=validate_core_deferrals(excluded,manifest.get("provider_deferred_core",{}))
        return (manifest.get("core_expected")==len(CORE)
                and manifest.get("strict_core_expected")==len(STRICT_CORE)
                and manifest.get("strict_core_verified")==required
                and manifest.get("core_verified")==len(CORE)-len(excluded)
                and set(CORE)&set(manifest.get("verified_source_ids",[]))==set(CORE)-set(excluded))
    except (ValueError,TypeError,KeyError):return False

from external_live_registry import ids as external_live_ids, MAX_DYNAMIC_SOURCES
MAX_CONFIGURED_SOURCES = 450
EXTERNAL50_LIVE = external_live_ids(catalog=False)
CATALOG_LIVE = external_live_ids(catalog=True)
DYNAMIC_LIVE = EXTERNAL50_LIVE + CATALOG_LIVE
if set(DYNAMIC_LIVE)&set(CORE+EXPANSION+BATCH50+WAVE50_B+REGULATED+REGULATOR50+REG100_LIVE):
    raise ValueError("Duplicate live external employer identity")
OPTIONAL = EXPANSION + BATCH50 + WAVE50_B + REGULATED + REGULATOR50 + REG100_LIVE + DYNAMIC_LIVE
if len(CORE+OPTIONAL)!=len(set(CORE+OPTIONAL)):
    raise ValueError("Duplicate configured source")
if len(CORE+OPTIONAL)>MAX_CONFIGURED_SOURCES:
    raise ValueError("Final configured source ceiling exceeded")
if len(CORE+OPTIONAL)-len(DYNAMIC_LIVE)+MAX_DYNAMIC_SOURCES!=MAX_CONFIGURED_SOURCES:
    raise ValueError("Fixed inventory and dynamic source ceiling disagree")


def collect(core_dir: Path, optional_dir: Path, workday_plan=None, *, payabl_scheduled_deferred=False, prior_pauses=None, greenhouse_plan=None, promoted_plan=None, source_access_review=None):
    # Isolate the two known intermittent core providers; other core evidence
    # remains mandatory. Malformed or mismatched artifacts still fail closed.
    gh_deferred=validate_greenhouse_plan(greenhouse_plan,prior_pauses) if greenhouse_plan is not None else {}
    raw_core_paths = sorted(core_dir.rglob("source_*.json"))
    if len(raw_core_paths)>len(CORE):
        raise ValueError("Duplicate/unexpected original core evidence")
    core_by_id={}
    for path in raw_core_paths:
        envelope=json.loads(path.read_text(encoding="utf-8"))
        roles=envelope.get("sources")
        if (envelope.get("mode")!="READ_ONLY_ISOLATED_NO_PRODUCTION_DATA"
                or envelope.get("total_configured_sources")!=339
                or not isinstance(roles,list) or len(roles)!=1):
            raise ValueError("Malformed original core evidence")
        sid=roles[0].get("source_id")
        if sid not in CORE or path.name != f"source_{sid}.json" or sid in core_by_id:
            raise ValueError("Wrong or duplicate original core source identity")
        core_by_id[sid]=path
    if payabl_scheduled_deferred and "payabl" in core_by_id:
        raise ValueError("Scheduled-deferred Payabl unexpectedly supplied live evidence")
    missing_required=set(STRICT_CORE)-set(core_by_id)
    if missing_required:
        raise ValueError("Missing mandatory core evidence: "+repr(sorted(missing_required)))
    core_paths=[]
    core_ids=[]
    excluded_core={}
    provider_deferred_core={}
    for sid in CORE:
        path=core_by_id.get(sid)
        if path is None:
            # Never invent a listing or reuse a previous snapshot in place of
            # fresh source evidence; this source contributes zero roles today.
            if sid in QUARANTINABLE_CORE:
                excluded_core[sid]=("payabl_scheduled_deferred" if sid=="payabl" and payabl_scheduled_deferred else "no_live_source_evidence")
                continue
            raise ValueError("Missing mandatory core evidence: "+sid)
        # Only a precise guard refusal backed by the scan-start pause ledger
        # can exempt an otherwise mandatory Greenhouse source.
        envelope=json.loads(path.read_text(encoding="utf-8"))
        proof=reservation_deferral(envelope,sid,greenhouse_plan)
        if proof is not None:
            excluded_core[sid]=proof["reason"]
            provider_deferred_core[sid]=proof
            continue
        proof=observed_greenhouse_limit(envelope,sid,path,greenhouse_plan)
        if proof is not None:
            excluded_core[sid]=GREENHOUSE_REASON
            provider_deferred_core[sid]=proof
            continue
        proof=greenhouse_deferral(envelope,sid,prior_pauses)
        if proof is not None:
            excluded_core[sid]=GREENHOUSE_REASON
            provider_deferred_core[sid]=proof
            continue
        try:
            source = verify_input_coverage([path],[sid],require_complete=True)[sid]
            if sid in (*QUARANTINABLE_CORE,*GREENHOUSE_CORE) and source.get("unverified_in_scope", 0) != 0:
                raise ValueError("Unverified in-scope role details: "+sid)
        except ValueError:
            if sid not in QUARANTINABLE_CORE:
                raise
            excluded_core[sid]="incomplete_or_rate_limited_source"
            continue
        core_paths.append(path)
        core_ids.append(sid)
    if set(STRICT_CORE)-set(core_ids)-set(provider_deferred_core):
        raise ValueError("Incomplete hard mandatory core: refuse publication")
    extras = sorted(optional_dir.rglob("candidate_*.json")) if optional_dir.exists() else []
    if len(extras) > len(OPTIONAL):
        raise ValueError("Duplicate/unexpected extra source artifact")
    by_id = {}
    for path in extras:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("total_configured_sources") != 339:
                raise ValueError("Wrong source catalog")
            if data.get("mode") != "READ_ONLY_ISOLATED_NO_PRODUCTION_DATA":
                raise ValueError("Wrong source evidence mode")
            arr = data.get("sources")
            if not isinstance(arr, list) or len(arr) != 1:
                raise ValueError("Not a single-source evidence file")
            obj = arr[0]
            sid = obj.get("source_id")
            if sid not in OPTIONAL or path.name != f"candidate_{sid}.json":
                raise ValueError("Unexpected or mismatched source identifier")
            # External sources cannot claim they were part of the original 339.
            # Reject unverified source-registry injection in either direction.
            if sid in REGULATED and (data.get("source_registry") != "regulated_emi_sidecar_v1"
                                     or data.get("original_catalog_sources") != 339):
                raise ValueError("Missing verifiable external EMI registry declaration")
            if sid in REGULATOR50 and (data.get("source_registry") != "regulated_employer_sidecar_v2"
                                       or data.get("original_catalog_sources") != 339):
                raise ValueError("Missing verifiable newly discovered regulated employer registry")
            if sid in REGULATOR50 and not regulator50_verified(sid,data):
                # Reject failed, legacy, missing or contradictory proof without
                # blocking publication of independently verified employers.
                obj=dict(obj,state="listing_failed",list_complete=False)
            if sid in REG100_LIVE and (data.get("source_registry") != "regulated_emi_reg100_live_v1"
                                       or data.get("original_catalog_sources") != 339):
                raise ValueError("Missing verified regulator100 official ATS source registry")
            if sid in EXTERNAL50_LIVE and (data.get("source_registry") != "external_regulated50_wave02_live_v1"
                                          or data.get("original_catalog_sources") != 339):
                raise ValueError("Missing external50 production source registry")
            if sid in EXTERNAL50_LIVE and data.get("verified") is not True:
                obj=dict(obj,state="listing_failed",list_complete=False)
            if sid in CATALOG_LIVE and (data.get("source_registry")!="original_339" or data.get("verified") is not True):
                obj=dict(obj,state="listing_failed",list_complete=False)
            if sid in EXPANSION+BATCH50+WAVE50_B+CATALOG_LIVE and data.get("source_registry") not in (None,"original_339"):
                raise ValueError("Unexpected or mismatched source identifier")
            if sid in (greenhouse_plan or {}).get("qualification_only_sources",[]):
                raise ValueError("Qualification-only source supplied production evidence")
            if sid in by_id:
                raise ValueError("Duplicate source evidence")
            by_id[sid] = (path, obj, None)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError(f"Invalid optional artifact {path.name}: {exc}") from exc

    accepted = []
    skipped = {}
    for sid in OPTIONAL:
        data = by_id.get(sid)
        if data is None:
            skipped[sid] = "no_live_source_evidence"
            continue
        path, obj, _ = data
        if obj.get("state") != "listing_extracted" or obj.get("list_complete") is not True:
            skipped[sid] = "partial_or_failed_listing"
            continue
        audited = obj.get("audited")
        if not isinstance(obj.get("relevant_leads"), int) or not isinstance(audited, list) or len(audited) != obj["relevant_leads"]:
            skipped[sid] = "incomplete_role_detail_audit"
            continue
        if any(not isinstance(role.get("evaluation"), dict) for role in audited):
            skipped[sid] = "missing_role_evaluation"
            continue
        if obj.get("unverified_in_scope", 0) != 0:
            # A future optional source should be added only after all relevant
            # in-scope details can be checked, never by title alone.
            skipped[sid] = "unverified_in_scope_details"
            continue
        accepted.append(path)

    if gh_deferred:
        if not set(gh_deferred)<=set(excluded_core)|set(skipped):
            raise ValueError("Greenhouse deferred source supplied verified evidence")
        for sid,reason in gh_deferred.items():
            if sid in skipped:skipped[sid]=reason
    if workday_plan is not None:
        if workday_plan.get("schema")!="aml339_workday_plan_v1":
            raise ValueError("Invalid Workday plan schema")
        deferred=workday_plan["deferred_sources"]
        if not set(deferred)<=set(excluded_core)|set(skipped):
            raise ValueError("A scheduled-deferred source unexpectedly supplied verified evidence")
        if any(reason not in ("workday_provider_cooldown","workday_scheduled_deferred") for reason in deferred.values()):
            raise ValueError("Invalid Workday deferral reason")
        for sid,reason in deferred.items():
            (excluded_core if sid in excluded_core else skipped)[sid]=reason
    if promoted_plan is not None:
        from promoted_daily_schedule import validate
        promoted_deferred=validate(promoted_plan,prior_pauses or {},dt.datetime.now(dt.timezone.utc))
        if not set(promoted_deferred)<=set(skipped) or set(promoted_deferred)&set(by_id):
            raise ValueError("Unreserved promoted source supplied production evidence")
        for sid,reason in promoted_deferred.items():skipped[sid]=reason
    from source_access_review import REASON,validate as validate_access_review
    # Historical/offline fixture callers may omit this; production CLI below
    # always binds the current explicitly reviewed holds.
    access_reviews=validate_access_review(source_access_review or {},set(OPTIONAL),dt.datetime.now(dt.timezone.utc))
    if set(access_reviews)&set(by_id) or not set(access_reviews)<=set(skipped):
        raise ValueError("Source under access review supplied live evidence")
    for sid in access_reviews:skipped[sid]=REASON
    paths = core_paths + accepted
    ids = tuple(core_ids) + tuple(sid for sid in OPTIONAL if sid not in skipped)
    verify_input_coverage(paths, ids, require_complete=True)
    manifest = {
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "configured_original": 339,
        "core_expected": len(CORE),
        "core_verified": len(core_ids),
        "strict_core_expected":len(STRICT_CORE),
        "strict_core_verified":len(set(STRICT_CORE) & set(core_ids)),
        "provider_deferred_core":provider_deferred_core,
        "missing_or_failed_core":excluded_core,
        "expansion_expected": len(OPTIONAL),
        "expansion_verified": len(accepted),
        "original_optional_expected": len(EXPANSION),
        "bulk50_expected": len(BATCH50),
        "bulk50_verified": sum(sid not in skipped for sid in BATCH50),
        "bulk50_verified_ids": [sid for sid in BATCH50 if sid not in skipped],
        "growth50_expected":len(WAVE50_B),
        "growth50_verified":sum(sid not in skipped for sid in WAVE50_B),
        "growth50_verified_ids":[sid for sid in WAVE50_B if sid not in skipped],
        "regulated_external_expected": len(REGULATED),
        "regulated_external_verified": sum(sid not in skipped for sid in REGULATED),
        "regulated_external_ids": list(REGULATED),
        "regulator50_discovered": 50,
        "regulator50_live_expected": len(REGULATOR50),
        "regulator50_live_verified": sum(sid not in skipped for sid in REGULATOR50),
        "regulator50_live_verified_ids": [sid for sid in REGULATOR50 if sid not in skipped],
        "reg100_research_leads": 100,
        "reg100_live_expected": len(REG100_LIVE),
        "reg100_live_verified": sum(sid not in skipped for sid in REG100_LIVE),
        "reg100_live_verified_ids": [sid for sid in REG100_LIVE if sid not in skipped],
        "catalog_live_expected":len(CATALOG_LIVE),
        "catalog_live_verified":sum(sid not in skipped for sid in CATALOG_LIVE),
        "catalog_live_verified_ids":[sid for sid in CATALOG_LIVE if sid not in skipped],
        "external50_research_leads":50,
        "external50_live_expected":len(EXTERNAL50_LIVE),
        "external50_live_verified":sum(sid not in skipped for sid in EXTERNAL50_LIVE),
        "external50_live_verified_ids":[sid for sid in EXTERNAL50_LIVE if sid not in skipped],
        "total_verified": len(paths),
        "verified_source_ids": list(ids),
        "missing_or_failed_expansion": skipped,
        "new_sources_are_optional": True,
        "core_failures_block_publication": True,
        "quarantinable_core_source_ids":list(QUARANTINABLE_CORE),
        "quarantined_provider_role_count":0,
        "workday_schedule":workday_plan,
        "greenhouse_schedule":greenhouse_plan,
        "promoted_schedule":promoted_plan,
        "source_access_review":access_reviews,
    }
    if not core_manifest_valid(manifest):raise ValueError("Invalid core deferral contract")
    return paths, ids, manifest


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--core-dir", required=True)
    p.add_argument("--expansion-dir", required=True)
    p.add_argument("--paths-out", required=True)
    p.add_argument("--ids-out", required=True)
    p.add_argument("--manifest-out", required=True)
    p.add_argument("--workday-plan",type=Path)
    p.add_argument("--payabl-scheduled-deferred",action="store_true")
    p.add_argument("--prior-pauses",type=Path)
    p.add_argument("--greenhouse-plan",type=Path)
    p.add_argument("--promoted-plan",type=Path)
    a = p.parse_args()
    plan=json.loads(a.workday_plan.read_text()) if a.workday_plan else None
    pauses=None
    if a.prior_pauses:
        from hourly_http_guard import load
        pauses=load(a.prior_pauses)
    from source_access_review import HOLDS
    paths, ids, manifest = collect(Path(a.core_dir), Path(a.expansion_dir),plan,payabl_scheduled_deferred=a.payabl_scheduled_deferred,prior_pauses=pauses,greenhouse_plan=json.loads(a.greenhouse_plan.read_text()) if a.greenhouse_plan else None,promoted_plan=json.loads(a.promoted_plan.read_text()) if a.promoted_plan else None,source_access_review=HOLDS)
    Path(a.paths_out).write_text("\n".join(map(str, paths)) + "\n", encoding="utf-8")
    Path(a.ids_out).write_text(",".join(ids) + "\n", encoding="utf-8")
    Path(a.manifest_out).write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print("AML339_GUARDED_EXPANSION", json.dumps({
        "core": manifest["core_verified"],
        "new": manifest["expansion_verified"],
        "failed_optional": manifest["missing_or_failed_expansion"],
    }, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
