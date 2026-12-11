import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE,OPTIONAL,MAX_CONFIGURED_SOURCES
class Wave32(unittest.TestCase):
    def test_exact_admission(self):
        registry=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
        rows={r["id"]:r for r in registry}
        self.assertEqual(len(rows),len(registry))
        row=rows["external-finco-trust"]
        self.assertEqual(row["route"],["site_jobs","fincotrust.com",r"^/careers/[a-z0-9]+(?:-[a-z0-9]+)*/?$"])
        self.assertEqual(row["job_pattern"],row["route"][2])
        self.assertEqual(row["audit_run"],48806426636)
        self.assertEqual(row["audit_artifact"],16533742482)
        self.assertIn("external-finco-trust",OPTIONAL)
        self.assertNotIn("external-fexserv-funds",CORE+OPTIONAL)
        self.assertLessEqual(len(CORE+OPTIONAL),MAX_CONFIGURED_SOURCES)
