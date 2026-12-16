#!/usr/bin/env python3
"""Read-only preflight for four reviewed complementary-source promotions.
Not a reservation, network permit, qualification, or admission.
"""
import argparse
import datetime as dt
import json
from pathlib import Path
from scripts.aml339_research_preflight import ROOT, build, assess, active_pause
from scripts.aml339_manual_review import SOURCE_URLS

UTC=dt.timezone.utc
CANDIDATES={
    "external-vcfc":("VCFC","https://vcfc.recruitee.com/",["recruitee","vcfc.recruitee.com","vcfc"]),
    "external-iute-group":("Iute Group","https://careers.iute.com/jobs",["teamtailor","careers.iute.com",""]),
    "external-may-business-consulting":("May Business Consulting","https://jobs.mayconsulting.es/jobs",["teamtailor","jobs.mayconsulting.es",""]),
    "external-nordplay":("Nordplay","https://careers.nordplay.com/jobs",["teamtailor","careers.nordplay.com",""]),
}
def stamp(value):
    t=dt.datetime.fromisoformat(value)
    if t.tzinfo is None:raise ValueError("Timezone required")
    return t.astimezone(UTC)

def plan(rows,manual,pauses,index,now,source_urls):
    if now.tzinfo is None or manual.get("schema")!="aml339_manual_review_input_v1":
        raise ValueError("Invalid clock or manual ledger")
    if len(rows)!=4 or {r["id"] for r in rows}!=set(CANDIDATES):
        raise ValueError("Unexpected promotion roster")
    out=[]
    for r in rows:
        name,url,route=CANDIDATES[r["id"]]
        if (r.get("manual_name")!=name or r.get("careers_url")!=url
                or r.get("route")!=route):
            raise ValueError("Unreviewed source identity")
        reason="requires_fresh_live_qualification"
        earliest=None
        state=manual["source_status"].get(name,{})
        disposition=assess(r,index,pauses,now)
        hold=active_pause(r,pauses,now)
        if disposition["status"]=="already_primary":
            reason="already_primary"
        elif source_urls.get(name)!=url or disposition["status"]!="already_complementary":
            reason="complementary_identity_not_established"
        elif not state.get("attempted_at"):
            reason="missing_observation_timestamp"
        else:
            last=stamp(state["attempted_at"])
            if last>now:raise ValueError("Future observation")
            earliest=last+dt.timedelta(hours=24)
            qualification=state.get("qualification")
            if hold:reason=hold
            elif state.get("state")=="access_review_required":reason="observer_access_review_required"
            elif qualification is not None:
                # The daily observer already refuses a second qualification
                # when a receipt exists. Reflect this in readiness, rather
                # than advertising an available retry after 24 hours.
                if (not isinstance(qualification,dict) or qualification.get("source_id")!=r["id"]
                    or type(qualification.get("verified")) is not bool
                    or qualification.get("admitted") is not False
                    or type(qualification.get("access_review_required")) is not bool):
                    reason="invalid_qualification_receipt_review_required"
                else:
                    try:completed=stamp(qualification["checked_at_utc"])
                    except (ValueError,TypeError,KeyError):completed=None
                    if completed is None or completed>now:
                        reason="invalid_qualification_receipt_review_required"
                    elif qualification["access_review_required"]:
                        reason="qualification_access_review_required"
                    elif qualification["verified"]:
                        reason="qualification_verified_pending_reviewed_admission"
                    else:
                        reason="qualification_failed_review_required"
            elif now<earliest:reason="minimum_24h_interval"
        out.append({"id":r["id"],"manual_name":name,"status":reason,
                    "earliest_from_observer":earliest.isoformat() if earliest else None,
                    "last_observation":state.get("attempted_at"),
                    "network_authorised":False,"admitted":False})
    return {"schema":"aml339_promotion_readiness_v1","checked_at":now.isoformat(),
            "network_requests":0,"admissions":0,"results":out,
            "note":"Re-read latest main and coordinate with the daily observer before a live test. Cadence readiness is not a reservation. Preserve both pause ledgers and retire the complementary duplicate atomically only after successful admission."}


BAKER_REVIEW="docs/aml339/baker_tilly_reviewed_retry_wave127_20261216.json"

def baker_plan(review,manual,pauses,index,now,source_urls):
    """One specifically reviewed retry, not a generic failed-receipt override."""
    from experiments.aml339.baker_tilly_proof import SOURCE,NAME,BOARD,HOST,PATTERN
    if (now.tzinfo is None or manual.get("schema")!="aml339_manual_review_input_v1"
            or review.get("schema")!="aml339_baker_tilly_reviewed_retry_v1"
            or review.get("source_id")!=SOURCE or review.get("manual_name")!=NAME
            or review.get("name")!=NAME or review.get("careers_url")!=BOARD
            or review.get("route")!=["site_jobs",HOST,PATTERN]
            or review.get("job_pattern")!=PATTERN
            or review.get("decision")!="one_reviewed_qualification_in_existing_daily_observation"):
        raise ValueError("Invalid reviewed Baker Tilly retry identity")
    h=review.get("historical",{})
    if (h.get("run")!=48454084651 or h.get("artifact")!=16358223283
            or h.get("archive_sha256")!="6c5a324de81c82881c767f990d10515fcee278f7759c11569031a26d293cad7b"
            or h.get("result_sha256")!="076084bae920fa3df20967e81d268bc187de39d28c5c6f47a4b2f0feac89443c"
            or h.get("cooldown_sha256")!="b3e3cf0fdaac0d41649ac647cb7892c291046824fc353f79d59e2e119e555a4d"
            or h.get("verified") is not False or h.get("listed")!=10
            or h.get("matched")!=2 or h.get("unverified_in_scope")!=2
            or h.get("untrackable")!=0 or h.get("errors")!=[] or h.get("warnings")!=[]
            or h.get("cooldown_hosts")!={}
            or h.get("verification_errors")!=["SourceError: No se encontró acceso directo a candidatura"]*2
            or review.get("constraints")!={"minimum_hours":24,"minimum_spacing_seconds":2,"max_extra_gets":12,"no_automatic_retry":True,"no_schedule_change":True,"no_admission":True,"email_delivery_tested":False}):
        raise ValueError("Historical Baker Tilly failure or qualification limits changed")
    if stamp(h["checked_at"])>now:
        raise ValueError("Future historical audit")
    row={"id":SOURCE,"name":NAME,"manual_name":NAME,"careers_url":BOARD,
         "route":["site_jobs",HOST,PATTERN],"job_pattern":PATTERN}
    state=manual.get("source_status",{}).get(NAME,{})
    disposition=assess(row,index,pauses,now)
    reason="requires_fresh_live_qualification"
    last=stamp(state["attempted_at"]) if state.get("attempted_at") else None
    if last and last>now:raise ValueError("Future observation")
    earliest=last+dt.timedelta(hours=24) if last else None
    if disposition["status"]=="already_primary":reason="already_primary"
    elif source_urls.get(NAME)!=BOARD or disposition["status"]!="already_complementary":reason="complementary_identity_not_established"
    elif active_pause(row,pauses,now):reason=active_pause(row,pauses,now)
    elif state.get("state")=="access_review_required":reason="observer_access_review_required"
    elif any(m.get("category")=="research" and (str(m.get("decision") or "").casefold().startswith(("hold","quarantine","access_review","failed"))) for m in disposition["matches"]):
        reason="new_historical_hold_review_required"
    elif state.get("qualification") is not None:reason="qualification_receipt_review_required"
    elif last is None:reason="missing_observation_timestamp"
    elif state.get("state")!="listing_observed":reason="latest_observation_review_required"
    elif state.get("scope_evidence",{}).get("blocker")!="independent_inventory_and_application_proof":
        reason="scope_evidence_review_required"
    elif now<earliest:reason="minimum_24h_interval"
    return {"candidate":row,"status":reason,"earliest_from_observer":earliest.isoformat() if earliest else None,
            "network_authorised":False,"admitted":False}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    def read(rel):return json.loads((ROOT/rel).read_text())
    rows=read("docs/aml339/research_ledger_wave37_20261211.json")["reviews"][:4]
    manual=read("data/aml339_manual_review.json")
    pauses={}
    for rel in ("data/aml339_http_cooldowns.json","data/aml339_manual_review_pauses.json"):
        d=read(rel)
        if d["schema"]!="aml339_http_pause_v1":raise ValueError("Invalid cooldown ledger")
        for host,v in d["hosts"].items():
            if host not in pauses or stamp(v["until"])>stamp(pauses[host]["until"]):
                pauses[host]=v
    index,_=build(ROOT)
    report=plan(rows,manual,pauses,index,dt.datetime.now(UTC),SOURCE_URLS)
    a.out.write_text(json.dumps(report,indent=2)+"\n")
    print("PROMOTION_READINESS",json.dumps(report))
if __name__=="__main__":main()
