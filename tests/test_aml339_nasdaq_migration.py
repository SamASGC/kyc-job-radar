import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
from urllib.robotparser import RobotFileParser
from scripts.aml339_greenhouse_schedule import inventory,make_plan,SCHEMA
from scripts.aml339_workday_schedule import inventory as workday_inventory
from scripts.aml339_source_manifest import CORE,OPTIONAL

def load_canary():
    path=Path("experiments/aml339/live_nasdaq_migration.py")
    spec=importlib.util.spec_from_file_location("nasdaq_migration_test_module",path)
    mod=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{"live_external50_wave02":types.SimpleNamespace(read_page=Mock()),"live_external_generic":types.SimpleNamespace(audit_greenhouse=Mock())}):
        spec.loader.exec_module(mod)
    return mod
M=load_canary()
class NasdaqMigrationTests(unittest.TestCase):
    def plans(self):
        stamp=dt.datetime.now(dt.timezone.utc)
        state={"schema":SCHEMA,"last_reserved":{sid:(stamp-dt.timedelta(hours=2)).isoformat() for sid in ("n26","bvnk","trumia","emi-trumia-mt","fourthline","ebury","payhawk","modulr")},"next_slot":3}
        p,n=make_plan(inventory(),state,{},stamp)
        self.assertEqual(p["allowed_sources"],["nasdaq"])
        wd={"schema":"aml339_workday_plan_v1","direct_polling_enabled":False,"allowed_hosts":[],"allowed_sources":{},"deferred_sources":{"nasdaq":"workday_scheduled_deferred"}}
        return p,n,wd,stamp
    def test_existing_source_only_and_workday_suspension(self):
        self.assertIn("nasdaq",OPTIONAL)
        self.assertIn("nasdaq",workday_inventory())
        self.assertEqual((CORE+OPTIONAL).count("nasdaq"),1)
        self.assertEqual(len(CORE+OPTIONAL),len(set(CORE+OPTIONAL)))
        p,n,wd,stamp=self.plans()
        self.assertEqual(p["qualification_only_sources"],["nasdaq","noah-greenhouse-qualification"])
        M.check_plan(p,wd)
        with self.assertRaises(ValueError):M.check_plan(p,dict(wd,direct_polling_enabled=True))
        with self.assertRaises(ValueError):M.check_plan(dict(p,allowed_sources=["adyen"]),wd)
        with self.assertRaises(ValueError):M.check_plan(dict(p,created_at=(stamp-dt.timedelta(hours=1)).isoformat()),wd)
    def test_only_one_shared_slot_and_no_automatic_repeat(self):
        p,n,wd,t=self.plans()
        early,_=make_plan(inventory(),n,{},t+dt.timedelta(minutes=59))
        self.assertEqual(early["allowed_sources"],[])
        for i in range(1,151):
            q,n=make_plan(inventory(),n,{},t+dt.timedelta(hours=i))
            self.assertEqual(len(q["allowed_sources"]),1)
            self.assertNotIn("nasdaq",q["allowed_sources"])
    def test_robots_and_exact_routes(self):
        p=RobotFileParser();p.parse(["User-agent: *","Disallow: /nasdaq/jobs/999","Allow: /"])
        policies={M.HOST:p,"job-boards.greenhouse.io":p}
        for u in (M.BOARD,M.API,M.BOARD+"/jobs/123", "https://"+M.HOST+"/v1/boards/nasdaq/jobs/123?questions=true"):
            M.approved_request(u,policies)
        for u in ("https://job-boards.greenhouse.io/other","https://nasdaq.wd1.myworkdayjobs.com/Global_External_Site","https://"+M.HOST+"/v1/boards/other/jobs?content=false",M.BOARD+"/jobs/999"):
            with self.assertRaises(PermissionError):M.approved_request(u,policies)
        with self.assertRaises(PermissionError):M.approved_request(M.API,policies,b"post")
    def test_success_is_never_production_admission(self):
        p,n,wd,t=self.plans()
        with patch.object(M,"check_robots",return_value={}),patch.object(M,"audit_greenhouse",return_value=({"total_listed":50},True)) as audit:
            r=M.qualify({"id":"nasdaq","name":"Nasdaq","route":["workday","old","site"]},p,wd)
        self.assertTrue(r["board_audit_verified"])
        self.assertFalse(r["full_employer_scope_confirmed"])
        self.assertFalse(r["production_admitted"])
        self.assertEqual(audit.call_args.args[0]["route"],M.ROUTE)
    def test_guard_rejects_production_receipt_for_canary(self):
        p,n,wd,t=self.plans()
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/"greenhouse_plan.json").write_text(json.dumps(p))
            (d/"workday_plan.json").write_text(json.dumps(wd))
            (d/"prior.json").write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            env=dict(os.environ,AML339_GREENHOUSE_PLAN_REQUIRED="1",AML339_WORKDAY_PLAN_REQUIRED="1")
            r=subprocess.run([sys.executable,"experiments/aml339/hourly_http_guard.py","run","--prior",str(d/"prior.json"),"--receipt",str(d/"receipt.json"),"experiments/aml339/live_nasdaq_migration.py","--source","nasdaq","--out",str(d/"candidate_nasdaq.json")],env=env,capture_output=True,text=True)
            self.assertNotEqual(r.returncode,0)
            self.assertIn("Qualification-only source cannot supply production evidence",r.stderr)
            self.assertFalse((d/"candidate_nasdaq.json").exists())
