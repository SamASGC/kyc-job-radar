"""Offline Noah alternate-board qualification under existing production budget."""
import copy
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
from urllib import request
from urllib.error import HTTPError

from scripts.aml339_greenhouse_schedule import inventory,make_plan,SCHEMA,NOAH_SOURCE,NOAH_QUALIFICATION
from scripts.aml339_source_manifest import CORE,OPTIONAL,validate_greenhouse_plan
from experiments.aml339.external_live_registry import matrix
from experiments.aml339 import live_noah_qualification as q
from scripts.aml339_coverage_triage import audit

NOW=dt.datetime(2026,12,14,21,0,tzinfo=dt.timezone.utc)
ROOT=Path(__file__).resolve().parents[1]
def setup_plan():
    inv=inventory()
    # All production and other migration candidates were previously reserved.
    # Noah has never been reserved, and is eligible for a noncore turn.
    state={"schema":SCHEMA,"last_reserved":{s:(NOW-dt.timedelta(hours=2)).isoformat() for s in inv if s!=NOAH_QUALIFICATION},"next_slot":1}
    plan,next_state=make_plan(inv,state,{},NOW)
    return plan,next_state,state
def registry():
    return json.loads((ROOT/"experiments/aml339/external_live_registry.json").read_text())
def wd():
    return {"schema":"aml339_workday_plan_v1","direct_polling_enabled":False,"allowed_hosts":[],"allowed_sources":{}}

class NoahQualification(unittest.TestCase):
    def test_exact_reservation_no_duplicate_production_source(self):
        plan,state,previous=setup_plan()
        self.assertEqual(plan["allowed_sources"],[NOAH_QUALIFICATION])
        self.assertNotIn(NOAH_QUALIFICATION,CORE+OPTIONAL)
        self.assertNotIn(NOAH_SOURCE,inventory())
        self.assertIn(NOAH_SOURCE,OPTIONAL)
        self.assertEqual(state["last_reserved"][NOAH_QUALIFICATION],NOW.isoformat())
        self.assertEqual({k:v for k,v in state["last_reserved"].items() if k!=NOAH_QUALIFICATION},previous["last_reserved"])
        q.check_plan(plan,state,wd(),registry(),NOW)
        self.assertEqual(matrix()["include"].count({"source":NOAH_SOURCE,"driver":"wave02"}),1)
        self.assertEqual(matrix(qualification_plan=plan)["include"][-1],{"source":NOAH_QUALIFICATION,"driver":"qualification"})
        self.assertEqual(len(matrix(qualification_plan=plan)["include"]),len(matrix()["include"])+1)
        p,n=make_plan(inventory(),state,{},NOW+dt.timedelta(minutes=59))
        self.assertEqual(p["allowed_sources"],[])
        self.assertEqual(matrix(qualification_plan=p),matrix())
        # A failed or never-started canary consumes its reservation permanently.
        for i in range(1,151):
            p,n=make_plan(inventory(),n,{},NOW+dt.timedelta(hours=i))
            self.assertNotIn(NOAH_QUALIFICATION,p["allowed_sources"])
            self.assertLessEqual(len(p["allowed_sources"]),1)
        p,_=make_plan(inventory(),dict(previous,next_slot=0),{},NOW)
        self.assertIn(p["allowed_sources"][0],CORE)
        p,n=make_plan(inventory(),previous,{"boards-api.greenhouse.io":{"status":429,"until":(NOW+dt.timedelta(hours=1)).isoformat()}},NOW)
        self.assertEqual(p["allowed_sources"],[])
        self.assertEqual(n,previous)
        self.assertEqual(matrix(qualification_plan=p),matrix())

    def test_plan_fail_closed(self):
        p,n,_=setup_plan()
        for bad in (dict(p,allowed_sources=[]),dict(p,allowed_sources=[NOAH_SOURCE]),
                    dict(p,qualification_only_sources=["nasdaq"]),dict(p,provider_pause_until=NOW.isoformat()),
                    dict(p,created_at=(NOW-dt.timedelta(minutes=31)).isoformat()),
                    dict(p,source_hosts=dict(p["source_hosts"],**{NOAH_QUALIFICATION:"boards-api.greenhouse.io"})),
                    dict(p,minimum_request_spacing_seconds=0)):
            with self.assertRaises(ValueError):q.check_plan(bad,n,wd(),registry(),NOW)
        with self.assertRaises(ValueError):q.check_plan(p,dict(n,last_reserved={}),wd(),registry(),NOW)
        with self.assertRaises(ValueError):q.check_plan(p,n,dict(wd(),direct_polling_enabled=True),registry(),NOW)
        with self.assertRaises(ValueError):q.check_plan(p,n,wd(),{"sources":[]},NOW)

    def test_exact_get_only_paths(self):
        for url in (q.BOARD,q.API,q.BOARD+"/jobs/5044546101","https://"+q.HOST+"/v1/boards/noahhqltd/jobs/5044546101?questions=true",
                    "https://"+q.HOST+"/robots.txt","https://"+q.BOARD_HOST+"/robots.txt"):
            self.assertTrue(q.allowed(url),url)
        for url in ("http://"+q.BOARD_HOST+"/noahhqltd",q.BOARD+"?gh_src=x",q.BOARD+"/jobs/1#fragment",
                    "https://job-boards.greenhouse.io/noahhqltd","https://"+q.HOST+"/v1/boards/other/jobs?content=false",
                    "https://"+q.HOST+"/v1/boards/noahhqltd/jobs?content=true",
                    "https://noah.com/careers","https://example.wd1.myworkdayjobs.com/site",
                    "https://"+q.HOST+"/v1/boards/noahhqltd/jobs/123?questions=false"):
            self.assertFalse(q.allowed(url),url)
        self.assertFalse(q.allowed(q.API,b"post"))
        self.assertFalse(q.allowed(request.Request(q.API,method="POST")))

    def test_success_or_failure_never_admits(self):
        p,n,_=setup_plan()
        # Mock only the robots read; the real board audit is a test double.
        response=Mock()
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        response.read.return_value=b"User-agent: *\nAllow: /\n"
        def robots(req,timeout):
            response.url=req.full_url
            return response
        auditor=Mock(return_value=({"total_listed":11},True))
        with patch.object(q.request,"urlopen",side_effect=robots):
            r=q.qualify(p,n,wd(),registry(),NOW,auditor)
        self.assertTrue(r["board_audit_verified"])
        self.assertFalse(r["production_admitted"])
        self.assertFalse(r["full_employer_scope_confirmed"])
        self.assertEqual(auditor.call_args.args[0]["id"],NOAH_SOURCE)
        self.assertEqual(auditor.call_args.args[0]["route"],q.ROUTE)
        response.read.return_value=b"User-agent: *\nDisallow: /\n"
        auditor.reset_mock()
        with patch.object(q.request,"urlopen",side_effect=robots):
            r=q.qualify(p,n,wd(),registry(),NOW,auditor)
        self.assertFalse(r["board_audit_verified"])
        auditor.assert_not_called()

    def test_guard_rejects_production_output_and_wrong_plan(self):
        p,n,_=setup_plan()
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/"greenhouse_plan.json").write_text(json.dumps(p))
            (d/"workday_plan.json").write_text(json.dumps(wd()))
            (d/"prior.json").write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            env=dict(os.environ,AML339_GREENHOUSE_PLAN_REQUIRED="1",AML339_WORKDAY_PLAN_REQUIRED="1")
            base=[sys.executable,str(ROOT/"experiments/aml339/hourly_http_guard.py"),"run",
                  "--prior",str(d/"prior.json"),"--receipt",str(d/"receipt.json"),
                  str(ROOT/"experiments/aml339/live_noah_qualification.py"),"--source",NOAH_QUALIFICATION]
            for plan,out,err in (("greenhouse_plan.json","candidate_external50b-lv-noah.json","Qualification-only source cannot supply production evidence"),
                                 ("other.json","qualification_noah.json","same durable reservation plan")):
                run=subprocess.run(base+["--plan",str(d/plan),"--out",str(d/out)],env=env,capture_output=True,text=True)
                self.assertNotEqual(run.returncode,0)
                self.assertIn(err,run.stderr)
                self.assertFalse((d/out).exists())

    def test_manifest_and_published_coverage_ignore_qualification_id(self):
        p,n,_=setup_plan()
        self.assertNotIn(NOAH_QUALIFICATION,validate_greenhouse_plan(p,{}))
        # Replay the real historical snapshot with one synthetic qualification
        # deferral added, leaving its entire production roster unchanged.
        s=json.loads((ROOT/"public/aml339/summary.json").read_text())
        d=json.loads((ROOT/"public/aml339/desktop.json").read_text())
        now=dt.datetime.now(dt.timezone.utc)
        # Once the qualification plan has actually been published, derive
        # the historical no-qualification control without duplicating its ID.
        for obj in (s,d):
            plan=obj["greenhouse_schedule"]
            plan["source_hosts"].pop(NOAH_QUALIFICATION,None)
            plan["qualification_only_sources"]=[x for x in plan["qualification_only_sources"] if x!=NOAH_QUALIFICATION]
            plan["allowed_sources"]=[x for x in plan["allowed_sources"] if x!=NOAH_QUALIFICATION]
            plan["deferred_sources"].pop(NOAH_QUALIFICATION,None)
        before=audit(s,d,set(CORE+OPTIONAL),now)
        for obj in (s,d):
            plan=obj["greenhouse_schedule"]
            plan["source_hosts"][NOAH_QUALIFICATION]=q.HOST
            plan["qualification_only_sources"].append(NOAH_QUALIFICATION)
            plan["deferred_sources"][NOAH_QUALIFICATION]=next(iter(plan["deferred_sources"].values()))
        after=audit(s,d,set(CORE+OPTIONAL),now)
        self.assertEqual(before["counts"],after["counts"])
        self.assertEqual(before["greenhouse_inventory"],after["greenhouse_inventory"])
        self.assertEqual(before["published_primary"],after["published_primary"])
        self.assertNotIn(NOAH_QUALIFICATION,after["sources"])
        self.assertIn(NOAH_SOURCE,after["sources"])
