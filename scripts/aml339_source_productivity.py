#!/usr/bin/env python3
"""Read-only productivity report over immutable published desktop snapshots.

No provider access, admission, scheduling, or current-vacancy claims.
Counts distinct listing identities (not repeated appearances); career value
is inferred only from the published confirmed duties at the time.
"""
import argparse
from collections import Counter
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"experiments/aml339"))
from two_lane_alert_preview import career_priority, listing_identity
PATH="public/aml339/desktop.json"
PUBLICATION="aml339: publish guarded 18-plus verified expansion"
ORDER={"A":0,"B":1,"C":2,"unknown":3}

def stamp(value):
    t=dt.datetime.fromisoformat(value)
    if t.tzinfo is None:raise ValueError("Timezone required")
    return t.astimezone(dt.timezone.utc)

def validate(d):
    if d.get("schema")!="aml339_desktop_v1":raise ValueError("Unexpected desktop schema")
    ids=[s["id"] for s in d["sources"]]
    if len(ids)!=len(set(ids)) or len(ids)!=d["sources_expected"]:
        raise ValueError("Source inventory mismatch")
    if any(s["status"] not in ("verified","failed") for s in d["sources"]):
        raise ValueError("Unexpected source status")
    verified={s["id"] for s in d["sources"] if s["status"]=="verified"}
    if len(verified)!=d["sources_complete"]:raise ValueError("Coverage mismatch")
    for j in d["jobs"]:
        if j["employer_id"] not in verified or not listing_identity(j["employer_id"],j):
            raise ValueError("Job without verified source or identity")
    stamp(d["checked_at_utc"])
    return verified

def analyse(snapshots):
    """Input is (immutable revision, published snapshot) pairs."""
    snapshots=sorted(snapshots,key=lambda x:stamp(x[1]["checked_at_utc"]))
    if not snapshots:raise ValueError("No published snapshots in window")
    latest=snapshots[-1][1]
    end=stamp(latest["checked_at_utc"])
    stats={}; roles={}; dates=set(); union24=set(); chronology=[]
    for revision,d in snapshots:
        when=stamp(d["checked_at_utc"])
        if when in dates:raise ValueError("Duplicate publication timestamp")
        dates.add(when)
        verified=validate(d)
        if when>=end-dt.timedelta(hours=24):union24.update(verified)
        chronology.append({"revision":revision,"checked_at":d["checked_at_utc"],"verified":len(verified),"published_rows":len(d["jobs"])})
        for row in d["sources"]:
            sid=row["id"]
            s=stats.setdefault(sid,{"source":sid,"configured_scans":0,"verified_scans":0,
                "verified_days":set(),"last_verified":None,"missing_reasons":Counter(),
                "listed_row_observations":0,"selected_row_observations":0,"role_ids":set()})
            s["configured_scans"]+=1
            if sid in verified:
                s["verified_scans"]+=1
                s["verified_days"].add(when.date().isoformat())
                s["last_verified"]=d["checked_at_utc"]
                s["listed_row_observations"]+=row.get("listed") or 0
                s["selected_row_observations"]+=row.get("relevant") or 0
            else:
                reason=row.get("reason")
                if not isinstance(reason,str):reason=json.dumps(reason,sort_keys=True)
                s["missing_reasons"][reason]+=1
        seen_this_scan=set()
        for job in d["jobs"]:
            sid=job["employer_id"]; key=listing_identity(sid,job)
            p=career_priority(job)
            role=roles.setdefault(key,{"identity":key,"source":sid,"title":job["title"].splitlines()[0],
                "url":job["url"],"first_observed":d["checked_at_utc"],"last_observed":None,
                "publication_appearances":0,"historical_priorities":set(),"lanes":set(),"role_keys":set(),
                "ever_new_in_scan":False})
            role["last_observed"]=d["checked_at_utc"]
            role["historical_priorities"].add(p);role["lanes"].add(job["lane"])
            role["role_keys"].add(job["role_key"])
            role["ever_new_in_scan"] |= bool(job.get("new_in_scan"))
            if key not in seen_this_scan:role["publication_appearances"]+=1
            seen_this_scan.add(key);stats[sid]["role_ids"].add(key)
    current={x["id"] for x in latest["sources"]}
    for r in roles.values():
        r["historical_priorities"]=sorted(r["historical_priorities"],key=ORDER.get)
        r["best_historical_priority"]=r["historical_priorities"][0]
        r["lanes"]=sorted(r["lanes"]);r["role_keys"]=sorted(r["role_keys"])
    rows=[]
    for sid,s in sorted(stats.items()):
        counts=Counter(roles[k]["best_historical_priority"] for k in s.pop("role_ids"))
        s["distinct_published_roles"]=sum(counts.values())
        s["distinct_by_priority"]={p:counts[p] for p in ORDER}
        s["verified_days"]=len(s["verified_days"])
        s["missing_reasons"]=dict(s["missing_reasons"].most_common())
        s["currently_configured"]=sid in current
        s["latest_status"]=next((x["status"] for x in latest["sources"] if x["id"]==sid),"not_configured")
        rows.append(s)
    active=[s for s in rows if s["currently_configured"]]
    counts=Counter(r["best_historical_priority"] for r in roles.values())
    result={"schema":"aml339_source_productivity_v1","first_publication":snapshots[0][1]["checked_at_utc"],
            "last_publication":latest["checked_at_utc"],"publications":len(snapshots),
            "publication_days":len({x.date() for x in dates}),"currently_configured":len(current),
            "verified_latest":latest["sources_complete"],"verified_in_last_24h":len(union24 & current),
            "verified_any":sum(s["verified_scans"]>0 for s in active),
            "never_verified":sum(not s["verified_scans"] for s in active),
            "always_verified_no_published_roles":sum(s["verified_scans"]==len(snapshots) and not s["distinct_published_roles"] for s in active),
            "verified_any_no_published_roles":sum(s["verified_scans"]>0 and not s["distinct_published_roles"] for s in active),
            "sources_with_published_roles":sum(s["distinct_published_roles"]>0 for s in active),
            "sources_with_A_or_B":sum(s["distinct_by_priority"]["A"]+s["distinct_by_priority"]["B"]>0 for s in active),
            "distinct_published_roles":len(roles),"distinct_by_priority":{p:counts[p] for p in ORDER},
            "distinct_ever_new":sum(r["ever_new_in_scan"] for r in roles.values()),
            "chronology":chronology,"sources":rows,"roles":sorted(roles.values(),key=lambda r:(ORDER[r["best_historical_priority"]],r["source"],r["title"])),
            "limitations":["Historical published rows, not currently open or individually compatible vacancies.",
                "Eligibility rules, source roster and access policies changed during this window.",
                "Repeated listed and selected row observations are not unique vacancies.",
                "No provider access or schedule changes. Zero yield does not justify removal.",
                "Listing identity follows current policy; historical aliases not resolved beyond that identity."]}
    return result

def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT,text=True)

def read_snapshot(revision):
    return json.loads(git("show",revision+":"+PATH))

def history(revision,days):
    if not re.fullmatch(r"[a-f0-9]{40,64}",revision):raise ValueError("Pin an immutable Git revision")
    if not 1<=days<=90:raise ValueError("Window must be 1–90 days")
    anchor=read_snapshot(revision)
    end=stamp(anchor["checked_at_utc"]); start=end-dt.timedelta(days=days)
    # First-parent history avoids branch previews and unpublished experiments.
    # Filter by published snapshot timestamp as well as commit metadata.
    lines=git("log","--first-parent","--format=%H%x09%s","--since="+(start-dt.timedelta(days=1)).isoformat(),
              revision,"--",PATH).splitlines()
    out=[]
    for line in lines:
        sha,subject=line.split("\t",1)
        if not subject.startswith(PUBLICATION):continue
        d=read_snapshot(sha)
        if start<=stamp(d["checked_at_utc"])<=end:out.append((sha,d))
    if not out or not any(stamp(d["checked_at_utc"])==end for _,d in out):
        raise ValueError("Pinned publication not found in guarded history")
    return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--revision",required=True);p.add_argument("--days",type=int,default=21)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    result=analyse(history(a.revision,a.days))
    result["requested_window_days"]=a.days;result["anchor_revision"]=a.revision
    a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("SOURCE_PRODUCTIVITY",json.dumps({k:v for k,v in result.items() if k not in ("chronology","sources","roles","limitations")},ensure_ascii=False))
    print("PRODUCTIVE_SOURCES",json.dumps([s for s in result["sources"] if s["distinct_published_roles"]],ensure_ascii=False))
    print("UNVERIFIED_SOURCES",json.dumps([{"source":s["source"],"missing_reasons":s["missing_reasons"]} for s in result["sources"] if s["currently_configured"] and not s["verified_scans"]],ensure_ascii=False))
    print("HIGH_VOLUME_NO_PUBLISHED",json.dumps(sorted([s for s in result["sources"] if s["verified_scans"] and not s["distinct_published_roles"]],key=lambda s:-s["selected_row_observations"])[:12],ensure_ascii=False))
    print("DISTINCT_ROLES",json.dumps(result["roles"],ensure_ascii=False))
if __name__=="__main__":main()
