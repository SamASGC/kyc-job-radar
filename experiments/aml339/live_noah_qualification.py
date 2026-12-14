#!/usr/bin/env python3
"""One reserved alternate-board qualification, not a production audit or migration.

Run only via the production HTTP guard using its exact persisted plan. The
existing corporate Noah worker remains independent and retains its source ID.
"""
import argparse
import datetime as dt
import json
import os
import re
from pathlib import Path
from urllib import request
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from unittest.mock import patch

SOURCE="noah-greenhouse-qualification"
EMPLOYER="external50b-lv-noah"
HOST="boards-api.eu.greenhouse.io"
BOARD_HOST="job-boards.eu.greenhouse.io"
TENANT="noahhqltd"
BOARD="https://"+BOARD_HOST+"/"+TENANT
API="https://"+HOST+"/v1/boards/"+TENANT+"/jobs?content=false"
ROUTE=["greenhouse",HOST,TENANT]
UA="AML339-source-audit/1.0"
MAX_REQUESTS=24
QUALIFICATIONS={"nasdaq":"boards-api.greenhouse.io",SOURCE:HOST}

def stamp(s):
    t=dt.datetime.fromisoformat(s)
    if t.tzinfo is None:raise ValueError("Timezone required")
    return t

def check_plan(plan,state,workday,registry,now):
    hosts=plan.get("source_hosts",{})
    expected=sorted(set(hosts)&set(QUALIFICATIONS))
    if (plan.get("schema")!="aml339_greenhouse_plan_v1"
        or plan.get("allowed_sources")!=[SOURCE]
        or plan.get("qualification_only_sources")!=expected
        or SOURCE not in expected
        or any(hosts[s]!=QUALIFICATIONS[s] for s in expected)
        or EMPLOYER in hosts or SOURCE in plan.get("deferred_sources",{})
        or set(plan.get("deferred_sources",{}))!=set(hosts)-{SOURCE}
        or any(v!="greenhouse_scheduled_deferred" for v in plan["deferred_sources"].values())
        or plan.get("provider_pause_until") is not None
        or plan.get("max_employers_per_window")!=1
        or plan.get("window_minutes")!=60
        or plan.get("minimum_request_spacing_seconds")!=2):
        raise ValueError("Exact Noah shared reservation required")
    created=stamp(plan["created_at"])
    if now.tzinfo is None or not dt.timedelta(0)<=now-created<=dt.timedelta(minutes=30):
        raise ValueError("Expired or future Noah reservation")
    if (state.get("schema")!="aml339_greenhouse_schedule_v1"
        or state.get("last_reserved",{}).get(SOURCE)!=plan["created_at"]):
        raise ValueError("Missing Noah reservation ledger")
    if (workday.get("schema")!="aml339_workday_plan_v1"
        or workday.get("direct_polling_enabled") is not False
        or workday.get("allowed_hosts")!=[] or workday.get("allowed_sources")!={}):
        raise ValueError("Workday suspension must remain in force")
    rows=[r for r in registry.get("sources",[]) if r.get("id")==EMPLOYER]
    if (len(rows)!=1 or rows[0].get("driver")!="wave02"
        or rows[0].get("careers_url")!="https://noah.com/careers"
        or any(r.get("id")==SOURCE for r in registry["sources"])):
        raise ValueError("Existing Noah corporate source identity required")

def allowed(url,data=None):
    raw=url.full_url if hasattr(url,"full_url") else str(url)
    u=urlsplit(raw)
    if (u.scheme!="https" or u.netloc not in (HOST,BOARD_HOST) or u.fragment
        or data is not None or getattr(url,"data",None) is not None
        or (hasattr(url,"get_method") and url.get_method()!="GET")):
        return False
    if u.path=="/robots.txt":return not u.query
    if u.netloc==HOST:
        root="/v1/boards/"+TENANT+"/jobs"
        return (u.path==root and u.query=="content=false" or
                bool(re.fullmatch(re.escape(root)+r"/[0-9]+",u.path)) and u.query in ("","questions=true"))
    return not u.query and bool(re.fullmatch(r"/"+TENANT+r"(?:/jobs/[0-9]+)?/?",u.path))

def qualify(plan,state,workday,registry,now,auditor):
    check_plan(plan,state,workday,registry,now)
    policies={};calls=[];failed=None
    original=request.OpenerDirector.open
    def restricted(opener,url,data=None,*args,**kwargs):
        nonlocal failed
        raw=url.full_url if hasattr(url,"full_url") else str(url)
        u=urlsplit(raw)
        if failed is not None:raise PermissionError("No retry after qualification request failure") from failed
        if not allowed(url,data) or len(calls)>=MAX_REQUESTS:
            failed=PermissionError("Outside reviewed Noah GET scope or request budget")
            raise failed
        if u.path!="/robots.txt":
            ua=url.get_header("User-agent",UA) if hasattr(url,"get_header") else UA
            p=policies.get(u.netloc)
            if p is None or not p.can_fetch(ua,raw) or p.crawl_delay(ua) or p.request_rate(ua):
                failed=PermissionError("Robots permission not established")
                raise failed
        calls.append(raw)
        try:
            # The outer production guard enforces the shared cooldown and
            # two-second pacing, including every redirect opener call.
            return original(opener,url,data,*args,**kwargs)
        except Exception as exc:
            failed=exc
            raise
    result=None;verified=False;error=None
    try:
        with patch.object(request.OpenerDirector,"open",restricted):
            for host,target in ((BOARD_HOST,BOARD),(HOST,API)):
                with request.urlopen(request.Request("https://"+host+"/robots.txt",headers={"User-Agent":UA}),timeout=15) as response:
                    raw=response.read(65537)
                    if urlsplit(response.url).netloc!=host:raise PermissionError("Unexpected robots redirect")
                if len(raw)>65536:raise ValueError("Oversized robots policy")
                text=raw.decode("utf-8","replace")
                if not re.search(r"(?im)^\s*user-agent\s*:",text):raise ValueError("Unreadable robots policy")
                p=RobotFileParser();p.parse(text.splitlines())
                if not p.can_fetch(UA,target) or p.crawl_delay(UA) or p.request_rate(UA):
                    raise PermissionError("Robots policy requires separate review")
                policies[host]=p
            result,verified=auditor({"id":EMPLOYER,"name":"Noah","careers_url":BOARD,"route":ROUTE})
            if failed is not None:verified=False;error=type(failed).__name__+": "+str(failed)[:220]
    except Exception as exc:
        error=type(exc).__name__+": "+str(exc)[:220]
    return {"schema":"aml339_noah_qualification_v1","checked_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
            "reservation_id":SOURCE,"source_id":EMPLOYER,"reservation_created_at":plan["created_at"],
            "new_route":ROUTE,"old_board":"https://noah.com/careers","board":BOARD,
            "board_audit_verified":bool(verified),"full_employer_scope_confirmed":False,
            "production_admitted":False,"request_count":len(calls),"requests":calls,
            "error":error,"evidence":result}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",required=True,choices=[SOURCE])
    p.add_argument("--plan",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if (a.out.name!="qualification_noah.json" or a.out.exists()
        or os.environ.get("AML339_WORKDAY_PLAN_REQUIRED")!="1"
        or os.environ.get("AML339_GREENHOUSE_PLAN_REQUIRED")!="1"
        or os.environ.get("GITHUB_RUN_ATTEMPT")!="1"):
        raise ValueError("Guarded qualification-only output required")
    from live_external_generic import audit_greenhouse
    read=lambda p:json.loads(p.read_text())
    result=qualify(read(a.plan),read(a.plan.with_name("greenhouse_next.json")),
                   read(a.plan.with_name("workday_plan.json")),read(Path("external_live_registry.json")),
                   dt.datetime.now(dt.timezone.utc),audit_greenhouse)
    a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print("NOAH_QUALIFICATION",json.dumps({k:v for k,v in result.items() if k!="evidence"}),flush=True)
    if not result["board_audit_verified"]:raise SystemExit("Alternate board not qualified")
if __name__=="__main__":main()
