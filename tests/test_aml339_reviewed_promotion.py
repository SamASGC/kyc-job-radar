"""Reviewed promotions: atomic roster, daily reservations, no replay of qualification."""
import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts import aml339_manual_review as manual, aml339_manual_discovery as discovery
from scripts.aml339_source_manifest import CORE,OPTIONAL
from external_live_registry import load_registry
from promoted_daily_schedule import decide,validate,HOSTS,SCHEMA
from hourly_http_guard import main as guard_main

ROOT=Path(__file__).resolve().parents[1]
def at(s):return dt.datetime.fromisoformat(s)
SEED={"schema":SCHEMA,"last_reserved":{s:"2026-12-14T09:10:00+00:00" for s in HOSTS}}

class ReviewedPromotionTests(unittest.TestCase):
    def test_exact_registry_and_manual_retirement(self):
        registry={r["id"]:r for r in load_registry()}
        doc=json.loads((ROOT/"data/aml339_manual_review.json").read_text())
        self.assertTrue(set(HOSTS)<=set(OPTIONAL))
        self.assertEqual(len(CORE+OPTIONAL),len(set(CORE+OPTIONAL)))
        self.assertNotIn("external-may-business-consulting",registry)
        for name,sid in manual.RETIRED_PRIMARY.items():
            self.assertEqual(registry[sid]["route"][1],HOSTS[sid])
            self.assertEqual(registry[sid]["audit_run"],49251074150)
            self.assertEqual(registry[sid]["audit_artifact"],16734410171)
            self.assertNotIn(name,manual.ACTIVE_SOURCE_URLS)
            self.assertNotIn(name,doc["source_status"])
            self.assertFalse(any(e["employer"]==name for e in doc["entries"]))
        self.assertIn("May Business Consulting",manual.ACTIVE_SOURCE_URLS)

    def test_no_early_or_repeat_reservation(self):
        plan,state=decide(SEED,{},at("2026-12-15T09:09:59+00:00"),"123")
        self.assertEqual(plan["allowed_sources"],[])
        self.assertEqual(state,SEED)
        now=at("2026-12-15T09:10:00+00:00")
        plan,state=decide(SEED,{},now,"124")
        self.assertEqual(set(plan["allowed_sources"]),set(HOSTS))
        self.assertEqual(validate(plan,{},now,"124"),{})
        plan2,_=decide(state,{},at("2026-12-15T11:10:00+00:00"),"125")
        self.assertEqual(plan2["allowed_sources"],[])

    def test_active_pause_and_tampered_plan(self):
        now=at("2026-12-15T09:10:00+00:00")
        pauses={"vcfc.recruitee.com":{"until":"2026-12-16T00:00:00+00:00","status":429}}
        plan,state=decide(SEED,pauses,now,"123")
        self.assertEqual(plan["deferred_sources"],{"external-vcfc":"promoted_provider_cooldown"})
        self.assertEqual(state["last_reserved"]["external-vcfc"],SEED["last_reserved"]["external-vcfc"])
        self.assertEqual(validate(plan,pauses,now,"123"),plan["deferred_sources"])
        with self.assertRaises(ValueError):validate(dict(plan,allowed_sources=list(HOSTS)),pauses,now,"123")
        with self.assertRaises(ValueError):validate(plan,pauses,now,"124")

    def test_guard_refuses_missing_or_early_plan_before_worker(self):
        now=at("2026-12-14T10:00:00+00:00")
        plan,_=decide(SEED,{},now,"123")
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);prior=p/"prior.json";receipt=p/"http_pause_external-vcfc.json"
            prior.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            args=["guard","run","--prior",str(prior),"--receipt",str(receipt),"live_external_generic.py","--source","external-vcfc","--production","--out",str(p/"candidate_external-vcfc.json")]
            with patch.dict(os.environ,{"AML339_WORKDAY_PLAN_REQUIRED":"0","AML339_GREENHOUSE_PLAN_REQUIRED":"0","GITHUB_RUN_ID":"123"}),patch("sys.argv",args),patch("hourly_http_guard.now",return_value=now),patch("runpy.run_path") as worker:
                with self.assertRaises(FileNotFoundError):guard_main()
                (p/"promoted_plan.json").write_text(json.dumps(plan))
                guard_main()
                worker.assert_not_called()
            self.assertTrue(receipt.is_file())
            self.assertFalse((p/"candidate_external-vcfc.json").exists())

    def test_manual_observer_never_fetches_retired_employers(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);inp=p/"input.json";prior=p/"prior.json";local=p/"local.json"
            inp.write_text(json.dumps({"schema":"aml339_manual_review_input_v1","entries":[],"source_status":{}}))
            with patch.object(discovery,"PARSERS",tuple((n,lambda *a:[]) for n in manual.RETIRED_PRIMARY)),patch.object(discovery,"fetch_board") as fetch:
                result=discovery.refresh(inp,prior,local,force=True)
            fetch.assert_not_called()
            self.assertEqual(result["source_status"],{})
            self.assertEqual(result["entries"],[])

    def test_eeze_admission_preserves_identity_and_qualification_cadence(self):
        sid="external-eeze"
        rows={r["id"]:r for r in load_registry()}
        row=rows[sid]
        self.assertIn(sid,OPTIONAL)
        self.assertNotIn(sid,CORE)
        self.assertEqual(row["driver"],"generic")
        self.assertEqual(row["route"],["teamtailor","careers.eeze.com",""])
        self.assertEqual((row["audit_run"],row["audit_artifact"]),(49364226919,16796635535))
        self.assertIn("Tain",row["aliases"])
        self.assertNotIn(sid,manual.RETIRED_PRIMARY.values())
        state=json.loads((ROOT/"data/aml339_promoted_schedule.json").read_text())
        self.assertEqual(set(state["last_reserved"]),set(HOSTS))
        seed="2026-12-14T18:46:27.048076+00:00"
        self.assertGreaterEqual(at(state["last_reserved"][sid]),at(seed))
        state={"schema":SCHEMA,"last_reserved":{**SEED["last_reserved"],sid:seed}}
        early=at("2026-12-15T18:46:27.048075+00:00")
        due=at("2026-12-15T18:46:27.048076+00:00")
        plan,_=decide(state,{},early,"123")
        self.assertEqual(plan["deferred_sources"][sid],"promoted_scheduled_deferred")
        plan,next_state=decide(state,{},due,"124")
        self.assertIn(sid,plan["allowed_sources"])
        self.assertEqual(validate(plan,{},due,"124"),plan["deferred_sources"])
        plan,_=decide(next_state,{},due+dt.timedelta(hours=1),"125")
        self.assertEqual(plan["deferred_sources"][sid],"promoted_scheduled_deferred")

    def test_eeze_guard_defers_without_worker(self):
        sid="external-eeze"
        state={"schema":SCHEMA,"last_reserved":{**SEED["last_reserved"],sid:"2026-12-14T18:46:27.048076+00:00"}}
        now=at("2026-12-14T19:00:00+00:00")
        plan,_=decide(state,{},now,"123")
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);prior=p/"prior.json";receipt=p/"http_pause_eeze.json"
            prior.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            args=["guard","run","--prior",str(prior),"--receipt",str(receipt),"live_external_generic.py","--source",sid,"--production","--out",str(p/"candidate_eeze.json")]
            with patch.dict(os.environ,{"AML339_WORKDAY_PLAN_REQUIRED":"0","AML339_GREENHOUSE_PLAN_REQUIRED":"0","GITHUB_RUN_ID":"123"}),patch("sys.argv",args),patch("hourly_http_guard.now",return_value=now),patch("runpy.run_path") as worker:
                with self.assertRaises(FileNotFoundError):guard_main()
                (p/"promoted_plan.json").write_text(json.dumps(plan))
                guard_main()
                worker.assert_not_called()
            self.assertFalse((p/"candidate_eeze.json").exists())
