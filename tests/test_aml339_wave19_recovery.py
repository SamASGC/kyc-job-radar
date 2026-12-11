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
