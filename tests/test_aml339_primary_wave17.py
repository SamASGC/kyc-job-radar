import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE, OPTIONAL, MAX_CONFIGURED_SOURCES

class RizzoAdmission(unittest.TestCase):
    def test_exact_independent_audit_admission(self):
        rows=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
        registry={r["id"]:r for r in rows}
        self.assertEqual(len(rows),len(registry))
        row=registry["external-rizzo-farrugia"]
        self.assertEqual(row["route"],["site_jobs","rizzofarrugia.com",r"^/job-opportunities/[a-z0-9-]+/?$"])
        self.assertEqual(row["careers_url"],"https://rizzofarrugia.com/about-us/work-with-us/")
        self.assertEqual(row["job_pattern"],row["route"][2])
        self.assertEqual(row["audit_run"],48686587942)
        self.assertEqual(row["audit_artifact"],16474294199)
        self.assertIn("external-rizzo-farrugia",OPTIONAL)
        self.assertLessEqual(len(CORE+OPTIONAL),MAX_CONFIGURED_SOURCES)
