#!/usr/bin/env python3
"""Recover missed AML339 schedules using the independently running original radar.
Only dispatch known workflows on main, never change code, source history, or alerts.
A dispatch receipt does not establish a successful scan."""
import datetime as dt
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

UTC=dt.timezone.utc
MAX_NEAR_DUE_WAIT_SECONDS=90
TARGETS={
    "aml339_main18.yml": (60,"public/aml339/summary.json","checked_at_utc"),
}
BUSY={"queued","in_progress","requested","waiting","pending"}
def timestamp(s):
    return dt.datetime.fromisoformat(s.replace("Z","+00:00"))
def decide(runs,now,interval,stamp=None):
    """Never duplicate an in-flight main scan; throttle failed as well as good runs."""
    if not isinstance(runs,list):raise ValueError("Missing workflow run list")
    runs=[r for r in runs if r.get("head_branch")=="main" and r.get("event") in ("push","schedule","workflow_dispatch")]
    if any(r.get("status") in BUSY for r in runs):
        return "in_flight"
    if runs:
        latest=max(timestamp(r["created_at"]) for r in runs)
        if now-latest<dt.timedelta(minutes=interval):return "recent_attempt"
    if stamp and now-timestamp(stamp)<dt.timedelta(minutes=interval):return "fresh_report"
    return "dispatch"
def durable_deadline(now):
    """Reuse the production gate, without writing any reservation."""
    if __package__:
        from .aml339_scan_cadence import decide as admission
    else:
        from aml339_scan_cadence import decide as admission
    def load(path):return json.loads(Path(path).read_text())
    state=load("data/aml339_scan_cadence.json")
    # A missing reservation still uses the conservative publication bootstrap.
    decision,_=admission(state,load("public/aml339/desktop.json"),
        load("data/aml339_greenhouse_schedule.json"),load("data/aml339_workday_schedule.json"),
        now,"1" if state.get("last_run_id")!="1" else "2")
    return timestamp(decision["next_allowed_at"])

def durable_decision(runs,now,interval,deadline):
    """Preserve attempt throttle; durable reservations replace publication age."""
    if not isinstance(runs,list) or now.tzinfo is None or deadline.tzinfo is None:
        raise ValueError("Invalid recovery context")
    relevant=[r for r in runs if r.get("head_branch")=="main" and r.get("event") in ("push","schedule","workflow_dispatch")]
    if any(r.get("status") in BUSY for r in relevant):
        return "in_flight",None
    attempts=[timestamp(r["created_at"]) for r in relevant]
    if any(t.tzinfo is None or t>now for t in attempts):
        raise ValueError("Invalid run chronology")
    attempt_due=max(attempts)+dt.timedelta(minutes=interval) if attempts else deadline
    due=max(deadline,attempt_due)
    if now>=due:return "dispatch",due
    if (due-now).total_seconds()<=MAX_NEAR_DUE_WAIT_SECONDS:
        return "near_due",due
    return ("recent_attempt" if attempt_due>now else "durable_interval"),due

def recover(name,interval,stamp,deadline,revision,token,*,clock=lambda:dt.datetime.now(UTC),sleep=time.sleep):
    """At most one bounded wait and one dispatch, with a fresh run-list check."""
    def runs():return api(name+"/runs?branch=main&per_page=30",token)["workflow_runs"]
    first=runs()
    now=clock()
    decision,due=durable_decision(first,now,interval,deadline)
    record={"decision":decision,"latest_published":stamp,"durable_next_allowed_at":deadline.isoformat(),
            "recovery_not_before":due.isoformat() if due else None,"wait_seconds":0}
    if decision=="near_due":
        seconds=(due-now).total_seconds()
        sleep(seconds)
        record["wait_seconds"]=seconds
        decision,due=durable_decision(runs(),clock(),interval,deadline)
        record["decision"]=decision
        record["recovery_not_before"]=due.isoformat() if due else None
    if decision=="dispatch":
        # A concurrent main update may contain new reservations or changed code.
        # Do not use the stale local ledger in that case; production also has
        # its independent fresh-checkout admission/concurrency gate.
        current=repository_api("git/ref/heads/main",token)["object"]["sha"]
        if current!=revision:record["decision"]="main_changed_no_dispatch"
        else:
            api(name+"/dispatches",token,{"ref":"main"})
            record["decision"]="dispatch_accepted"
    return record

def api(path,token,body=None):
    return repository_api("actions/workflows/"+path,token,body)

def repository_api(path,token,body=None):
    base="https://api.github.com/repos/"+os.environ["GITHUB_REPOSITORY"]+"/"
    req=urllib.request.Request(base+path,headers={
      "Authorization":"Bearer "+token,"Accept":"application/vnd.github+json",
      "X-GitHub-Api-Version":"2022-11-28","User-Agent":"AML339-schedule-recovery",
      "Content-Type":"application/json"},
      data=json.dumps(body).encode() if body is not None else None,
      method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req,timeout=20) as r:
        if body is not None:
            if r.status!=204:raise RuntimeError("Unexpected dispatch status "+str(r.status))
            return None
        return json.load(r)
def main():
    token=os.environ["GH_TOKEN"]
    now=dt.datetime.now(UTC)
    out={"checked_at_utc":now.isoformat(),"targets":{}}
    failed=False
    for name,(interval,path,key) in TARGETS.items():
        try:
            stamp=json.loads(Path(path).read_text())[key] if path else None
            revision=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
            deadline=durable_deadline(now)
            record=recover(name,interval,stamp,deadline,revision,token)
            out["targets"][name]=record
        except Exception as e:
            out["targets"][name]={"decision":"error","error":type(e).__name__+": "+str(e)[:220]}
            failed=True
    Path("aml339-watchdog.json").write_text(json.dumps(out,indent=2)+"\n")
    print("AML339_WATCHDOG",json.dumps(out),flush=True)
    if failed:raise SystemExit("At least one recovery check failed")
if __name__=="__main__":main()
