#!/usr/bin/env python3
"""Read-only rolling coverage from published Git snapshots, never from candidates."""
import argparse
import datetime as dt
import json
import subprocess
from collections import Counter
from pathlib import Path

UTC=dt.timezone.utc
WINDOW=dt.timedelta(hours=24)
ROOT=Path(__file__).resolve().parents[1]
SNAPSHOT="public/aml339/desktop.json"
SUMMARY="public/aml339/summary.json"

def stamp(value):
    t=dt.datetime.fromisoformat(value)
    if t.tzinfo is None:raise ValueError("Timezone required")
    return t.astimezone(UTC)

def validate(summary,desktop):
    if desktop.get("schema")!="aml339_desktop_v1":raise ValueError("Unknown desktop schema")
    for k in ("checked_at_utc","sources_expected","sources_complete"):
        if k not in summary or summary[k]!=desktop.get(k):raise ValueError("Snapshot mismatch: "+k)
    rows=desktop["sources"]
    ids=[r["id"] for r in rows]
    if (type(desktop["sources_expected"]) is not int or len(ids)!=len(set(ids)) or
        len(ids)!=desktop["sources_expected"] or any(not isinstance(s,str) or not s for s in ids)):
        raise ValueError("Invalid snapshot roster")
    if any(r["status"] not in ("verified","failed") or
           (r["status"]=="verified" and r.get("reason") is not None) for r in rows):
        raise ValueError("Invalid snapshot status")
    verified={r["id"] for r in rows if r["status"]=="verified"}
    if type(desktop["sources_complete"]) is not int or len(verified)!=desktop["sources_complete"]:
        raise ValueError("Verified count mismatch")
    if any(r["employer_id"] not in verified for r in desktop["jobs"]):
        raise ValueError("Role from unverified source")
    return stamp(desktop["checked_at_utc"]),set(ids),verified

def report(snapshots,configured,now,target=250):
    if now.tzinfo is None or type(target) is not int or target<=0:raise ValueError("Invalid report context")
    by_time={}
    reasons_by_time={}
    for summary,desktop in snapshots:
        t,roster,verified=validate(summary,desktop)
        if t>now:raise ValueError("Future snapshot")
        payload=(roster,verified)
        if t in by_time and by_time[t]!=payload:raise ValueError("Conflicting snapshot timestamp")
        reasons={r["id"]:r.get("reason") for r in desktop["sources"]}
        if t in reasons_by_time and reasons_by_time[t]!=reasons:raise ValueError("Conflicting snapshot failure reasons")
        by_time[t]=payload
        reasons_by_time[t]=reasons
    if not by_time:raise ValueError("No published snapshots")
    latest=max(by_time)
    def window(anchor):
        cutoff=anchor-WINDOW
        included=[(t,v) for t,(_,v) in by_time.items() if cutoff<t<=anchor]
        observed={}
        for t,verified in sorted(included):
            for sid in verified:observed[sid]=t
        gaps=configured-set(observed)
        reasons=reasons_by_time[latest]
        # Latest published labels, not a new verification or access permission.
        gap_reasons={sid:("not_in_latest_snapshot" if sid not in reasons else
                         reasons[sid] or ("last_verified_outside_window" if sid in by_time[latest][1] else "unexplained_unverified"))
                     for sid in sorted(gaps)}
        return {"anchor":anchor.isoformat(),"cutoff_exclusive":cutoff.isoformat(),
                "snapshots":len(included),"verified_distinct":len(observed),
                "configured_verified_distinct":len(set(observed)&configured),
                "gap_to_target":max(0,target-len(set(observed)&configured)),
                "verified_ids":sorted(observed),
                "configured_without_verification":sorted(gaps),
                "gap_reasons_latest_snapshot":gap_reasons,
                "gap_reason_counts":dict(sorted(Counter(gap_reasons.values()).items())),
                "last_verified":{sid:t.isoformat() for sid,t in sorted(observed.items())}}
    return {"schema":"aml339_rolling_coverage_v1","report_at":now.isoformat(),
            "target":target,"configured":len(configured),
            "latest_publication":latest.isoformat(),
            "publication_age_minutes":round((now-latest).total_seconds()/60,1),
            "latest_snapshot_verified":len(by_time[latest][1]),
            "latest_snapshot_configured":len(by_time[latest][0]),
            "anchored_at_publication":window(latest),"trailing_24h":window(now),
            "network_requests":0,"admissions":0,
            "limitations":"Published verified source IDs only; no guarantee every employer vacancy was captured. A source may be unavailable because of a scheduled deferral. No missing-publication or provider access claim."}

def git(*args):
    return subprocess.check_output(["git","-C",str(ROOT),*args],text=True)

def read_history(ref,now):
    # Inspect the complete first-parent change history, then stop only once
    # a validated snapshot predates both report windows. Fail on shallow clones.
    if git("rev-parse","--is-shallow-repository").strip()!="false":
        raise ValueError("Full Git history required")
    commits=git("log","--first-parent","--format=%H",ref,"--",SNAPSHOT).splitlines()
    out=[];latest=None;prior=None
    for sha in commits:
        d=json.loads(git("show",sha+":"+SNAPSHOT))
        s=json.loads(git("show",sha+":"+SUMMARY))
        t,_,_=validate(s,d)
        if t>now or (prior is not None and t>prior):
            raise ValueError("Snapshot chronology invalid")
        if latest is None:latest=t
        out.append((s,d));prior=t
        if t<=min(latest,now)-WINDOW:break
        if len(out)>=100:raise ValueError("History bound reached before cutoff")
    return out

def main():
    import sys
    sys.path.insert(0,str(ROOT))
    from scripts.aml339_source_manifest import CORE,OPTIONAL
    p=argparse.ArgumentParser()
    p.add_argument("--ref",default="HEAD")
    p.add_argument("--at")
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    now=stamp(a.at) if a.at else dt.datetime.now(UTC)
    r=report(read_history(a.ref,now),set(CORE+OPTIONAL),now)
    a.out.write_text(json.dumps(r,indent=2)+"\n")
    print("ROLLING_COVERAGE",json.dumps({**{k:v for k,v in r.items() if k not in ("anchored_at_publication","trailing_24h")},
          **{k:{a:b for a,b in r[k].items() if a not in ("verified_ids","configured_without_verification","last_verified","gap_reasons_latest_snapshot")} for k in ("anchored_at_publication","trailing_24h")}}),flush=True)

if __name__=="__main__":main()
