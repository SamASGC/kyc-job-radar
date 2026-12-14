#!/usr/bin/env python3
"""Conservative Greenhouse reservation, no HTTP requests.
One employer per >=60-minute window across AML339 production workers.
One core reservation per four turns; other turns cover the remaining employers.
Oldest reservation wins; reviewed priority only breaks ties.
"""
import argparse, datetime as dt, hashlib, json, sys
from pathlib import Path
from zipfile import ZipFile
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.aml339_source_manifest import CORE, OPTIONAL, GREENHOUSE_CORE
from hourly_http_guard import load, parse_time, is_greenhouse, greenhouse_pause_until
SCHEMA="aml339_greenhouse_schedule_v1"
PLAN="aml339_greenhouse_plan_v1"
WINDOW=dt.timedelta(minutes=60)
EARLIEST=dt.datetime.min.replace(tzinfo=dt.timezone.utc)
# No priority starvation: this ordering only breaks equal/never-reserved timestamps.
PRIORITY=("n26","bvnk","transfergo","emi-trumia-mt","fourthline","ebury","payhawk","modulr","nasdaq","adyen","gocardless","sumup","stripe","inbank","lhv-ee","bitpanda","coinbase","monzo","xapo-bank","noah-greenhouse-qualification")
PRIORITY_RANK={sid:i for i,sid in enumerate(PRIORITY)}
# A distinct employer-published ATS is a migration candidate, not an admission.
# Retain the old Workday suspension and use at most one existing noncore slot.
NOAH_SOURCE="external50b-lv-noah"
NOAH_QUALIFICATION="noah-greenhouse-qualification"
QUALIFICATION_ONLY={"nasdaq":"boards-api.greenhouse.io",NOAH_QUALIFICATION:"boards-api.eu.greenhouse.io"}
# Explicit review of run 48986518974: inventory mismatch, no recorded provider pause.
# Exactly one second qualification, at least 24h after that reservation.
NASDAQ_REVIEWED_RESERVATION="2026-12-12T14:37:54.435634+00:00"
NASDAQ_RETRY_MINIMUM=dt.timedelta(hours=24)
def inventory(root=ROOT):
    archive=root/"experiments/aml339/full_original_339_sources.zip"
    if hashlib.sha256(archive.read_bytes()).hexdigest()!="e8a08263115c4bbbaf02d4a4ae59431a7e4b16a0a7c79e339ff2f53ef9aadc02":
        raise ValueError("Original source archive integrity mismatch")
    with ZipFile(archive) as z: original=json.loads(z.read("fuentes.json"))["sources"]
    rows={r["id"]:r for r in original}
    external=json.loads((root/"experiments/aml339/external_live_registry.json").read_text())["sources"]
    rows.update({r["id"]:r for r in external if r.get("driver")!="catalog" and r.get("route")})
    # Explicit reviewed effective routes from repair_sources and regulated sidecar.
    rows["truelayer"]={"route":["ashby","api.ashbyhq.com","truelayer"],"careers_url":"https://jobs.ashbyhq.com/truelayer"}
    rows["emi-trumia-mt"]={"route":["greenhouse","boards-api.greenhouse.io","trumia"]}
    result={}
    for sid in sorted(set(CORE+OPTIONAL)):
        row=rows.get(sid,{})
        route=row.get("route",[])
        host=route[1] if len(route)==3 else ""
        career_host=urlsplit(row.get("careers_url") or "").hostname or ""
        if (route and route[0]=="greenhouse") or is_greenhouse(host) or is_greenhouse(career_host):
            result[sid]=host if is_greenhouse(host) else career_host
            if not is_greenhouse(result[sid]):raise ValueError("Unrecognized Greenhouse host: "+sid)
    for sid,host in QUALIFICATION_ONLY.items():
        if sid==NOAH_QUALIFICATION:
            # This reservation identity is not a configured employer. Preserve
            # the existing independently audited corporate route and history.
            old=next((r for r in external if r["id"]==NOAH_SOURCE),{})
            if (sid in set(CORE+OPTIONAL) or sid in result or NOAH_SOURCE not in OPTIONAL
                or NOAH_SOURCE in result or old.get("driver")!="wave02"
                or old.get("careers_url")!="https://noah.com/careers"):
                raise ValueError("Unexpected Noah corporate source identity")
        elif sid not in set(OPTIONAL) or sid in result or rows[sid]["route"][0]!="workday":
            raise ValueError("Unexpected migration candidate identity: "+sid)
        result[sid]=host
    if set(result)&set(CORE)!=set(GREENHOUSE_CORE):
        raise ValueError("Core Greenhouse inventory changed; review required")
    return result
def make_plan(sources, history, pauses, stamp):
    if stamp.tzinfo is None or history.get("schema")!=SCHEMA or not isinstance(history.get("last_reserved"),dict):
        raise ValueError("Invalid Greenhouse schedule history")
    if not sources or set(sources)&set(CORE)!=set(GREENHOUSE_CORE) or any(not is_greenhouse(h) for h in sources.values()):
        raise ValueError("Invalid Greenhouse inventory")
    last=history["last_reserved"]
    times={sid:parse_time(t) for sid,t in last.items()}
    if any(t>stamp for t in times.values()):raise ValueError("Future Greenhouse reservation")
    slot=history.get("next_slot")
    if type(slot) is not int or not 0<=slot<4:raise ValueError("Invalid rotation slot")
    family=greenhouse_pause_until(pauses,stamp)
    available=not family and all(t<=stamp-WINDOW for t in times.values())
    # An attempted migration stays held pending human review; no automatic retry.
    candidates=set(sources)&set(QUALIFICATION_ONLY)
    eligible=set(sources)-{sid for sid in candidates if sid in times}
    reviewed_retry=("nasdaq" in candidates and last.get("nasdaq")==NASDAQ_REVIEWED_RESERVATION
        and times["nasdaq"]<=stamp-NASDAQ_RETRY_MINIMUM)
    if reviewed_retry:eligible.add("nasdaq")
    pools={"core":eligible&set(GREENHOUSE_CORE),"other":eligible-set(GREENHOUSE_CORE)}
    chosen=None
    if available:
        pool=pools["core" if slot==0 else "other"] or pools["core"]
        chosen=min(pool,key=lambda sid:(0 if reviewed_retry and sid=="nasdaq" else 1,times.get(sid,EARLIEST),PRIORITY_RANK.get(sid,len(PRIORITY)),sid))
        slot=(slot+1)%4
    selected=[chosen] if chosen else []
    reason="greenhouse_provider_cooldown" if family else "greenhouse_scheduled_deferred"
    plan={"schema":PLAN,"created_at":stamp.isoformat(),"source_hosts":sources,
          "allowed_sources":selected,"deferred_sources":{sid:reason for sid in sources if sid!=chosen},
          "qualification_only_sources":sorted(candidates),
          "provider_pause_until":family.isoformat() if family else None,
          "max_employers_per_window":1,"window_minutes":60,"minimum_request_spacing_seconds":2}
    return plan,{"schema":SCHEMA,"last_reserved":dict(last,**({chosen:stamp.isoformat()} if chosen else {})),"next_slot":slot}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--prior",type=Path,required=True)
    p.add_argument("--state",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    plan,new=make_plan(inventory(),json.loads(a.state.read_text()),load(a.prior),dt.datetime.now(dt.timezone.utc))
    a.out.mkdir(parents=True,exist_ok=True)
    for name,obj in (("greenhouse_plan.json",plan),("greenhouse_next.json",new)):
        (a.out/name).write_text(json.dumps(obj,indent=2,sort_keys=True)+"\n")
    print("AML339_GREENHOUSE_PLAN",json.dumps(plan),flush=True)
if __name__=="__main__":main()
