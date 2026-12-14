import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.aml339_greenhouse_schedule import inventory,make_plan,SCHEMA
from scripts.aml339_source_manifest import CORE,GREENHOUSE_CORE,collect,core_manifest_valid
from hourly_http_guard import Guard,PausedHost,is_greenhouse

from test_aml339_payabl_quarantine import source
STAMP=dt.datetime(2026,12,11,13,35,tzinfo=dt.timezone.utc)
HOST="boards-api.greenhouse.io"
PAUSE={HOST:{"status":429,"until":"2026-12-12T00:49:37.583208+00:00"}}
def initial():return {"schema":SCHEMA,"last_reserved":{},"next_slot":0}
class GreenhouseBudget(unittest.TestCase):
    def test_inventory(self):
        inv=inventory()
        self.assertEqual(set(inv)&set(CORE),set(GREENHOUSE_CORE))
        self.assertIn("emi-trumia-mt",inv)
        self.assertNotIn("truelayer",inv)
        self.assertTrue(all(is_greenhouse(h) for h in inv.values()))
    def test_active_pause_zero(self):
        p,h=make_plan(inventory(),initial(),PAUSE,STAMP)
        self.assertEqual(p["allowed_sources"],[])
        self.assertEqual(h,initial())
        self.assertTrue(all(v=="greenhouse_provider_cooldown" for v in p["deferred_sources"].values()))
    def test_rotation(self):
        inv=inventory();h=initial();seen=[];time=STAMP
        for i in range(2*len(inv)):
            p,h=make_plan(inv,h,{},time)
            self.assertEqual(len(p["allowed_sources"]),1)
            seen.extend(p["allowed_sources"])
            p2,h2=make_plan(inv,h,{},time+dt.timedelta(minutes=59))
            self.assertEqual(p2["allowed_sources"],[])
            self.assertEqual(h2,h)
            time+=dt.timedelta(hours=1)
        self.assertEqual(set(seen),set(inv))
        self.assertEqual(seen[:4],["n26","emi-trumia-mt","fourthline","ebury"])
        self.assertTrue(all(s in GREENHOUSE_CORE for s in seen[::4]))
        self.assertTrue(all(s not in GREENHOUSE_CORE for i,s in enumerate(seen) if i%4))
        self.assertLessEqual(next(i+1 for i in range(len(seen)) if len(set(seen[:i+1]))==len(inv)),90) # one extra one-shot noncore reservation
    def test_family_block_all_hosts(self):
        with tempfile.TemporaryDirectory() as tmp:
            g=Guard(PAUSE,Path(tmp)/"r.json",allowed_greenhouse=True)
            with patch("hourly_http_guard.now",return_value=STAMP):
                with self.assertRaises(PausedHost):g.request(lambda *a: self.fail(),"https://boards-api.eu.greenhouse.io/v1/boards/a/jobs")
    def test_unreserved_no_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            g=Guard({},Path(tmp)/"r.json",allowed_greenhouse=False)
            with self.assertRaises(PausedHost):g.request(lambda *a:self.fail(),"https://boards-api.greenhouse.io/v1/boards/a/jobs")
            self.assertEqual(g.request(lambda *a:42,"https://other.example/"),42)
    def test_first_429_blocks_other_family_host(self):
        from urllib.error import HTTPError
        with tempfile.TemporaryDirectory() as tmp:
            g=Guard({},Path(tmp)/"r.json",allowed_greenhouse=True)
            def fail(u):raise HTTPError(u,429,"Too Many Requests",{"Retry-After":"1200"},None)
            with patch("hourly_http_guard.now",return_value=STAMP):
                with self.assertRaises(PausedHost):g.request(fail,"https://boards-api.greenhouse.io/jobs")
                with self.assertRaises(PausedHost):g.request(lambda *a:self.fail(),"https://job-boards.eu.greenhouse.io/jobs")
    def test_pacing_actual_opener(self):
        with tempfile.TemporaryDirectory() as tmp:
            g=Guard({},Path(tmp)/"r.json",allowed_greenhouse=True)
            with patch("hourly_http_guard.time.monotonic",side_effect=[10.0,10.0,10.5,12.0]),patch("hourly_http_guard.time.sleep") as sleep:
                for _ in range(2):g.request(lambda *a:42,"https://boards-api.greenhouse.io/jobs",_pace=True)
                sleep.assert_called_once_with(1.5)
    def test_schedule_receipts_and_no_false_coverage(self):
        inv=inventory();p,_=make_plan(inv,initial(),PAUSE,STAMP)
        with tempfile.TemporaryDirectory() as tmp:
            core=Path(tmp)/"core";core.mkdir()
            extra=Path(tmp)/"extra";extra.mkdir()
            for sid in CORE:
                doc=source(sid)
                if sid in GREENHOUSE_CORE:
                    doc["checked_at_utc"]=STAMP.isoformat()
                    doc["sources_requested"]=[sid]
                    doc["sources"]=[{"source_id":sid,"state":"scheduled_deferred","list_complete":False,"total_listed":None,"relevant_leads":None,"audited":[],"unverified_in_scope":0,"errors":[],"greenhouse_deferral":p["deferred_sources"][sid],"plan_created_at":p["created_at"]}]
                (core/f"source_{sid}.json").write_text(json.dumps(doc))
            paths,ids,m=collect(core,extra,prior_pauses=PAUSE,greenhouse_plan=p)
            self.assertTrue(core_manifest_valid(m))
            self.assertEqual(m["core_verified"],15)
            self.assertEqual(set(m["provider_deferred_core"]),set(GREENHOUSE_CORE))
            self.assertEqual(set(ids)&set(inv),set())
            for sid in set(inv)-set(CORE)-{"noah-greenhouse-qualification"}:self.assertEqual(m["missing_or_failed_expansion"][sid],"greenhouse_provider_cooldown")
            self.assertNotIn("noah-greenhouse-qualification",m["missing_or_failed_expansion"])
            with self.assertRaises(ValueError):collect(core,extra,prior_pauses={},greenhouse_plan=p)
            (core/"source_n26.json").unlink()
            with self.assertRaises(ValueError):collect(core,extra,prior_pauses=PAUSE,greenhouse_plan=p)

    def test_selected_new_429_requires_matching_worker_receipt(self):
        inv=inventory();plan,_=make_plan(inv,initial(),{},STAMP)
        self.assertEqual(plan["allowed_sources"],["n26"])
        end="2026-12-12T13:35:00+00:00"
        with tempfile.TemporaryDirectory() as tmp:
            core=Path(tmp)/"core";core.mkdir()
            extra=Path(tmp)/"extra";extra.mkdir()
            for sid in CORE:
                doc=source(sid)
                doc["checked_at_utc"]=STAMP.isoformat()
                doc["sources_requested"]=[sid]
                if sid in plan["deferred_sources"]:
                    doc["sources"]=[{"source_id":sid,"state":"scheduled_deferred","list_complete":False,"total_listed":None,"relevant_leads":None,"audited":[],"unverified_in_scope":0,"errors":[],"greenhouse_deferral":plan["deferred_sources"][sid],"plan_created_at":plan["created_at"]}]
                elif sid=="n26":
                    doc["sources"][0].update(state="listing_failed",list_complete=False,total_listed=None,relevant_leads=None,errors=["PausedHost: HTTP 429; provider paused until "+end])
                (core/f"source_{sid}.json").write_text(json.dumps(doc))
            with self.assertRaises(ValueError):collect(core,extra,prior_pauses={},greenhouse_plan=plan)
            receipt=core/"http_pause_n26.json"
            receipt.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{HOST:{"status":429,"until":end}}}))
            _,ids,m=collect(core,extra,prior_pauses={},greenhouse_plan=plan)
            self.assertTrue(core_manifest_valid(m))
            self.assertEqual(m["provider_deferred_core"]["n26"]["kind"],"observed_http_limit")
            self.assertNotIn("n26",ids)
            doc=json.loads((core/"source_n26.json").read_text())
            doc["sources"][0].update(state="listing_extracted",list_complete=True,total_listed=1,relevant_leads=1,errors=[],unverified_in_scope=1,audited=[{"evaluation":{},"verification_error":"PausedHost: HTTP 429; provider paused until "+end}])
            (core/"source_n26.json").write_text(json.dumps(doc))
            _,ids,m=collect(core,extra,prior_pauses={},greenhouse_plan=plan)
            self.assertNotIn("n26",ids)
            self.assertEqual(m["provider_deferred_core"]["n26"]["kind"],"observed_http_limit")
            receipt.unlink()
            with self.assertRaises(ValueError):collect(core,extra,prior_pauses={},greenhouse_plan=plan)
    def test_guard_cli_deferred_core_has_no_network_or_script_execution(self):
        import subprocess,sys
        from scripts.aml339_greenhouse_schedule import ROOT
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/"prior.json").write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":PAUSE}))
            p,_=make_plan(inventory(),initial(),PAUSE,STAMP)
            (folder/"greenhouse_plan.json").write_text(json.dumps(p))
            (folder/"never.py").write_text("raise RuntimeError('Must never run')\n")
            output=folder/"source_n26.json";receipt=folder/"receipt.json"
            env=dict(os.environ,AML339_GREENHOUSE_PLAN_REQUIRED="1")
            env.pop("AML339_WORKDAY_PLAN_REQUIRED",None)
            result=subprocess.run([sys.executable,str(ROOT/"experiments/aml339/hourly_http_guard.py"),"run","--prior",str(folder/"prior.json"),"--receipt",str(receipt),str(folder/"never.py"),"--source","n26","--out",str(output)],env=env,capture_output=True,text=True,check=True)
            self.assertIn("GREENHOUSE_RESERVATION_DEFERRED",result.stdout)
            self.assertEqual(json.loads(output.read_text())["sources"][0]["state"],"scheduled_deferred")
            self.assertEqual(json.loads(receipt.read_text())["hosts"],{})

    def test_production_manifest_direct_cli_without_pythonpath(self):
        import subprocess,sys
        from scripts.aml339_greenhouse_schedule import ROOT
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            core=root/"core";core.mkdir()
            extra=root/"extra";extra.mkdir()
            plan,_=make_plan(inventory(),initial(),PAUSE,STAMP)
            for sid in CORE:
                doc=source(sid)
                if sid in GREENHOUSE_CORE:
                    doc["checked_at_utc"]=STAMP.isoformat()
                    doc["sources_requested"]=[sid]
                    doc["sources"]=[{"source_id":sid,"state":"scheduled_deferred","list_complete":False,"total_listed":None,"relevant_leads":None,"audited":[],"unverified_in_scope":0,"errors":[],"greenhouse_deferral":plan["deferred_sources"][sid],"plan_created_at":plan["created_at"]}]
                (core/f"source_{sid}.json").write_text(json.dumps(doc))
            (root/"prior.json").write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":PAUSE}))
            (root/"greenhouse_plan.json").write_text(json.dumps(plan))
            env=dict(os.environ)
            env.pop("PYTHONPATH",None)
            result=subprocess.run([sys.executable,str(ROOT/"scripts/aml339_source_manifest.py"),
                "--core-dir",str(core),"--expansion-dir",str(extra),"--paths-out",str(root/"paths.txt"),
                "--ids-out",str(root/"ids.txt"),"--manifest-out",str(root/"coverage.json"),
                "--prior-pauses",str(root/"prior.json"),"--greenhouse-plan",str(root/"greenhouse_plan.json")],
                cwd=root,env=env,capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            manifest=json.loads((root/"coverage.json").read_text())
            self.assertTrue(core_manifest_valid(manifest))
            self.assertEqual(manifest["core_verified"],15)
            self.assertEqual(set(manifest["provider_deferred_core"]),set(GREENHOUSE_CORE))
            self.assertFalse(set(manifest["verified_source_ids"])&set(GREENHOUSE_CORE))
