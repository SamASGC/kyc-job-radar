import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE, OPTIONAL, MAX_CONFIGURED_SOURCES

class BetclicAdmission(unittest.TestCase):
    def test_exact_independent_audit_admission(self):
        rows=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
        registry={r["id"]:r for r in rows}
        self.assertEqual(len(rows),len(registry))
        row=registry["external-betclic"]
        self.assertEqual(row["route"],["site_jobs","betclic-group.breezy.hr",r"^/p/[a-f0-9]{14}-[a-z0-9-]+/?$"])
        self.assertEqual(row["job_pattern"],row["route"][2])
        self.assertEqual(row["audit_run"],48682127298)
        self.assertEqual(row["audit_artifact"],16472555745)
        self.assertIn("external-betclic",OPTIONAL)
        self.assertLessEqual(len(CORE+OPTIONAL),MAX_CONFIGURED_SOURCES)
