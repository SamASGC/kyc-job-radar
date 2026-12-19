#!/usr/bin/env python3
"""Recover missed AML339 schedules using the independently running original radar.
Only dispatch known workflows on main, never change code, source history, or alerts.
A dispatch receipt does not establish a successful scan."""
import datetime as dt
import json
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path

UTC=dt.timezone.utc
MAX_NEAR_DUE_WAIT_SECONDS=180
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

# Exact job names from the current production contract when scan_due is false.
NOOP_JOBS=frozenset({
    "prepare_cooldowns","prepare_external","Verify real new employer ${{ matrix.source }}",
    "Verify new regulated EMI ${{ matrix.source }}","Verify growth50 ${{ matrix.source }}",
    "Verify wave50 ${{ matrix.source }}","Verify regulated EMI reg100 official ATS ${{ matrix.source }}",
    "Verify added ${{ matrix.source }}","Verify ${{ matrix.source }}","persist_cooldowns",
    "Verify dynamically enrolled employer ${{ matrix.source }}",
    "Audit complete scan, preserve history and publish independent page",
})
WORKFLOW_PATH=".github/workflows/aml339_main18.yml"

def noop_candidate(run):
    return (run.get("event")=="schedule" and run.get("head_branch")=="main"
            and run.get("status")=="completed" and run.get("conclusion")=="success"
            and run.get("run_attempt")==1 and run.get("path")==WORKFLOW_PATH
            and type(run.get("id")) is int and run["id"]>0
            and re.fullmatch(r"[a-f0-9]{40}",str(run.get("head_sha",""))) is not None)

def prove_noop(run,data,workflow_matches):
    """No employer worker ran and the admission artifact was not uploaded."""
    if not noop_candidate(run) or workflow_matches is not True or not isinstance(data,dict):
        return False
    jobs=data.get("jobs")
    if not isinstance(jobs,list) or len(jobs)!=data.get("total_count") or len(jobs)!=len(NOOP_JOBS):
        return False
    if not all(isinstance(j,dict) for j in jobs):return False
    if {j.get("name") for j in jobs}!=NOOP_JOBS or len({j.get("id") for j in jobs})!=len(jobs):
        return False
    for j in jobs:
        if (j.get("run_id")!=run["id"] or j.get("run_attempt")!=1 or j.get("head_sha")!=run["head_sha"]
                or j.get("status")!="completed"):return False
        if j["name"]!="prepare_cooldowns":
            if j.get("conclusion")!="skipped" or j.get("steps")!=[]:return False
            continue
        if j.get("conclusion")!="success" or not isinstance(j.get("steps"),list):return False
        steps=j["steps"]
        if not all(isinstance(s,dict) and s.get("status")=="completed" for s in steps):return False
        names=[s.get("name") for s in steps]
        if len(set(names))!=len(names):return False
        states={s["name"]:s.get("conclusion") for s in steps}
        if (states.get("Confirm scan contract still matches the triggering revision")!="success"
                or states.get("Admit and durably reserve one full scan before any source worker")!="success"
                or states.get("Run actions/upload-artifact@v4")!="skipped"
                or any(v!="success" for k,v in states.items() if k!="Run actions/upload-artifact@v4")):
            return False
    return True

def ignore_proven_noop(runs,now,interval,deadline,token):
    """Discount at most the newest scheduled no-op for recovery-attempt timing.
    Never discount a reservation, failed run, unknown run or active worker.
    The original durable admission deadline remains authoritative.
    """
    if not isinstance(runs,list):return runs,None
    relevant=[r for r in runs if r.get("head_branch")=="main" and r.get("event") in ("push","schedule","workflow_dispatch")]
    if len(relevant)<2 or any(r.get("status") in BUSY for r in relevant):return runs,None
    ordered=sorted(relevant,key=lambda r:timestamp(r["created_at"]),reverse=True)
    latest=ordered[0]
    if (now<deadline-dt.timedelta(seconds=MAX_NEAR_DUE_WAIT_SECONDS)
            or not noop_candidate(latest)
            or now-timestamp(latest["created_at"])>=dt.timedelta(minutes=interval)
            or timestamp(latest["created_at"])<=timestamp(ordered[1]["created_at"])):
        return runs,None
    try:
        # Match the exact reviewed workflow bytes, not just its name.
        blob=subprocess.check_output(["git","hash-object",WORKFLOW_PATH],text=True).strip()
        meta=repository_api("contents/"+WORKFLOW_PATH+"?ref="+latest["head_sha"],token)
        matched=meta.get("sha")==blob and meta.get("type")=="file" and meta.get("path")==WORKFLOW_PATH
        jobs=repository_api("actions/runs/"+str(latest["id"])+"/jobs?per_page=100&page=1",token)
        if prove_noop(latest,jobs,matched):
            return [r for r in runs if r.get("id")!=latest["id"]],latest["id"]
    except Exception:
        # An inaccessible, incomplete or changed contract is not proof.
        pass
    return runs,None

def recover(name,interval,stamp,deadline,revision,token,*,clock=lambda:dt.datetime.now(UTC),sleep=time.sleep):
    """At most one bounded wait and one dispatch, with a fresh run-list check."""
    def runs():return api(name+"/runs?branch=main&per_page=30",token)["workflow_runs"]
    first=runs()
    now=clock()
    effective,noop=ignore_proven_noop(first,now,interval,deadline,token)
    decision,due=durable_decision(effective,now,interval,deadline)
    record={"decision":decision,"latest_published":stamp,"durable_next_allowed_at":deadline.isoformat(),
            "recovery_not_before":due.isoformat() if due else None,"wait_seconds":0,
            "proven_noop_run":noop}
    if decision=="near_due":
        seconds=(due-now).total_seconds()
        sleep(seconds)
        record["wait_seconds"]=seconds
        refreshed=runs();now=clock()
        effective,noop=ignore_proven_noop(refreshed,now,interval,deadline,token)
        decision,due=durable_decision(effective,now,interval,deadline)
        record["proven_noop_run"]=noop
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
