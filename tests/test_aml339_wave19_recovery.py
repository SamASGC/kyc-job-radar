import copy
import datetime as dt
import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE, STRICT_CORE, OPTIONAL, MAX_CONFIGURED_SOURCES
from scripts.aml339_recovery_preflight import validate_snapshot

class RecoveryWave19Tests(unittest.TestCase):
    def setUp(self):
        self.summary=json.loads(Path("public/aml339/summary.json").read_text())
        self.desktop=json.loads(Path("public/aml339/desktop.json").read_text())
        self.state=json.loads(Path("data/aml339_main18_state.json").read_text())
        self.now=dt.datetime.fromisoformat(self.summary["checked_at_utc"])+dt.timedelta(minutes=30)
    def validate(self):
        return validate_snapshot(self.summary,self.desktop,self.state,self.now)
    def test_actual_last_successful_snapshot(self):
        result=self.validate()
        self.assertEqual(result["snapshot_configured"],self.summary["sources_expected"])
        self.assertEqual(result["registry_configured"],len(CORE+OPTIONAL))
        self.assertEqual(result["network_job_checks"],0)
    def test_strict_core_exclusion_rejected(self):
        self.summary["missing_or_failed_core"]["n26"]="paused"
        with self.assertRaises(ValueError):self.validate()
    def test_stale_recovery_rejected(self):
        self.now+=dt.timedelta(hours=37)
        with self.assertRaises(ValueError):self.validate()
    def test_inconsistent_desktop_rejected(self):
        self.desktop["sources_complete"]-=1
        with self.assertRaises(ValueError):self.validate()
    def test_duplicate_source_rejected(self):
        self.desktop["sources"][-1]=copy.deepcopy(self.desktop["sources"][0])
        with self.assertRaises(ValueError):self.validate()
    def test_novelty_disabled_rejected(self):
        self.summary["novelty_guard_enabled"]=False
        with self.assertRaises(ValueError):self.validate()
    def test_bitstack_audit_identity(self):
        reg=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())
        row=next(r for r in reg["sources"] if r["id"]=="external-bitstack")
        self.assertEqual(row["route"],["ashby","api.ashbyhq.com","bitstack"])
        self.assertEqual(row["audit_run"],48689405938)
        self.assertEqual(row["audit_artifact"],16475023509)
        self.assertIn("external-bitstack",OPTIONAL)
        self.assertLessEqual(len(CORE+OPTIONAL),MAX_CONFIGURED_SOURCES)
    def test_scheduled_scan_not_triggered_by_push(self):
        wf=Path(".github/workflows/aml339_main18.yml").read_text().split("\nenv:",1)[0]
        self.assertNotIn("\n  push:",wf)
        self.assertIn('cron: "23 0-6,8-23 * * *"',wf)
        self.assertIn('cron: "23 7 * * *"',wf)
        self.assertIn("workflow_dispatch:",wf)
    def test_progress_distinguishes_registry_from_snapshot(self):
        page=Path("public/aml339/progress.html").read_text()
        self.assertIn('aria-valuemax="400"',page)
        self.assertIn('147+d.sources.length',page)
        self.assertIn('put("publishedConfigured",n)',page)
        self.assertIn('main/data/aml339_http_cooldowns.json',page)

    def with_core_reservation(self):
        # Construct a consistent reservation from the current snapshot,
        # independent of whether the latest production scan queried N26.
        sid="n26";host="boards-api.greenhouse.io"
        checked=dt.datetime.fromisoformat(self.summary["checked_at_utc"])
        created=(checked-dt.timedelta(minutes=5)).isoformat()
        observed=(checked-dt.timedelta(minutes=1)).isoformat()
        until=(checked+dt.timedelta(hours=1)).isoformat()
        proof=copy.deepcopy(self.summary.get("provider_deferred_core",{}))
        # Restore other deferred Greenhouse core sources to a verified state
        # for this controlled fixture, then add exactly one reservation.
        for old_sid in list(proof):
            if old_sid==sid:continue
            self.summary["missing_or_failed_core"].pop(old_sid)
            row=next(r for r in self.desktop["sources"] if r["id"]==old_sid)
            row.update(status="verified",reason=None)
        reason="greenhouse_provider_cooldown"
        self.summary["missing_or_failed_core"][sid]=reason
        next(r for r in self.desktop["sources"] if r["id"]==sid).update(status="failed",reason=reason)
        proof={sid:{"kind":"reservation","host":host,"reason":reason,"until":until,"plan_created_at":created,"checked_at_utc":observed}}
        plan={"schema":"aml339_greenhouse_plan_v1","created_at":created,"source_hosts":{sid:host},"allowed_sources":[],"deferred_sources":{sid:reason},"provider_pause_until":until}
        for doc in (self.summary,self.desktop):
            doc["provider_deferred_core"]=copy.deepcopy(proof)
            doc["greenhouse_schedule"]=copy.deepcopy(plan)
            doc["sources_complete"]=sum(r["status"]=="verified" for r in self.desktop["sources"])
        self.summary["core_sources_complete"]=len(CORE)-len(self.summary["missing_or_failed_core"])
        self.summary["strict_core_sources_complete"]=len(STRICT_CORE)-1
    def test_evidenced_reservation_is_not_a_verified_source(self):
        self.with_core_reservation()
        r=self.validate()
        self.assertEqual(r["strict_core"],len(STRICT_CORE)-1)
        self.assertEqual(r["provider_deferred_core"],1)
    def test_reservation_without_proof_rejected(self):
        self.with_core_reservation()
        for d in (self.summary,self.desktop):d["provider_deferred_core"]={}
        with self.assertRaises(ValueError):self.validate()
    def test_reservation_wrong_plan_rejected(self):
        self.with_core_reservation()
        for d in (self.summary,self.desktop):d["greenhouse_schedule"]["deferred_sources"]={}
        with self.assertRaises(ValueError):self.validate()
    def test_reservation_proof_mismatch_rejected(self):
        self.with_core_reservation()
        self.desktop["provider_deferred_core"]={}
        with self.assertRaises(ValueError):self.validate()
    def test_reservation_future_to_snapshot_rejected(self):
        self.with_core_reservation()
        for d in (self.summary,self.desktop):
            d["provider_deferred_core"]["n26"]["checked_at_utc"]=(dt.datetime.fromisoformat(self.summary["checked_at_utc"])+dt.timedelta(seconds=1)).isoformat()
        with self.assertRaises(ValueError):self.validate()
    def test_reservation_does_not_allow_unrelated_mandatory_failure(self):
        self.with_core_reservation()
        self.summary["missing_or_failed_core"]["wise"]="listing_failed"
        with self.assertRaises(ValueError):self.validate()
