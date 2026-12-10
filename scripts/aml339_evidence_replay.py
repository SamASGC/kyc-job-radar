"""Read-only replay of one completed AML339 run. No employer requests or history edits."""
import argparse,json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"experiments"/"aml339"))
from two_lane_alert_preview import triage,KNOWN_FIRST_POSTING,PURPOSE

def analyze(records):
    reasons=Counter();classes=Counter();barriers=Counter();uncertainties=Counter()
    near=[];date_gap=[];qualifying=set();fresh_flags=[]
    for sid,role in records:
        e=role.get("evaluation") or {}
        item,why=triage(sid,role)
        reasons[why or "qualifying"]+=1
        classes[e.get("class","missing")]+=1
        if item:qualifying.add(item["role_key"])
        geo=e.get("geography");verified=e.get("application_verified") is True
        duties=set(e.get("explicit_duties") or [])&PURPOSE
        if geo not in ("target","swiss_future") or not verified:continue
        for b in e.get("barriers") or []:barriers[b]+=1
        if e.get("barriers") or not duties:continue
        for f in e.get("uncertainties") or []:uncertainties[f]+=1
        row={"source":sid,"title":role.get("title"),"url":role.get("url"),
             "location":role.get("location"),"class":e.get("class"),
             "date_status":e.get("publication_status"),"date_field":e.get("date_field"),
             "duties":sorted(duties),"uncertainties":e.get("uncertainties",[])}
        if why=="not_eligible_for_either_lane" and e.get("publication_status")=="fresh":
            if e.get("date_field") not in KNOWN_FIRST_POSTING and e.get("class")=="possible_match_confirmed_recent":
                date_gap.append(row)
            elif e.get("date_field") in KNOWN_FIRST_POSTING:fresh_flags.append(row)
            else:near.append(row)
    return {"evaluated":len(records),"qualifying_distinct":len(qualifying),"reasons":dict(reasons),
            "classes":dict(classes),"in_scope_verified_barriers":dict(barriers),
            "in_scope_verified_uncertainties":dict(uncertainties),
            "fresh_untrusted_date_gap":date_gap,"fresh_known_date_uncertainties":fresh_flags,"other_fresh_near_misses":near}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    audit=a.root/"aml339-main18-audit"
    manifest=json.loads((audit/"coverage_manifest.json").read_text())
    report=json.loads((audit/"reports/alerts.json").read_text())
    expected=set(manifest["verified_source_ids"]);by={}
    for path in a.root.rglob("*.json"):
        if not (path.name.startswith("source_") or path.name.startswith("candidate_")):continue
        d=json.loads(path.read_text())
        if d.get("mode")!="READ_ONLY_ISOLATED_NO_PRODUCTION_DATA" or d.get("total_configured_sources")!=339:continue
        for obj in d.get("sources",[]):
            sid=obj.get("source_id")
            if sid not in expected:continue
            if sid in by:raise ValueError("Duplicate verified artifact: "+sid)
            if obj.get("state")!="listing_extracted" or obj.get("list_complete") is not True:raise ValueError("Incomplete source "+sid)
            if len(obj["audited"])!=obj["relevant_leads"]:raise ValueError("Incomplete detail audit "+sid)
            by[sid]=obj["audited"]
    if set(by)!=expected:raise ValueError("Missing evidence: "+repr(sorted(expected-set(by))))
    records=[(sid,role) for sid in sorted(by) for role in by[sid]]
    result=analyze(records)
    assert result["evaluated"]==report["roles_evaluated"],(result["evaluated"],report["roles_evaluated"])
    assert result["qualifying_distinct"]==report["qualifying_distinct_roles"],(result["qualifying_distinct"],report["qualifying_distinct_roles"])
    result.update(source_count=len(by),checked_at=report["checked_at_utc"],history_new_counts=report["new_counts"])
    a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print("AML339_REPLAY_RESULT",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
