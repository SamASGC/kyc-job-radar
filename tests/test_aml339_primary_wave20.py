import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE,OPTIONAL,MAX_CONFIGURED_SOURCES

class Wave20Izola(unittest.TestCase):
    def test_exact_audit_receipt(self):
        registry=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
        rows={r["id"]:r for r in registry}
        self.assertEqual(len(rows),len(registry))
        row=rows["external-izola-bank"]
        self.assertEqual(row["route"],["site_jobs","www.izolabank.com",r"^/mt-en/jobs/details/[0-9]+/?$"])
        self.assertEqual(row["job_pattern"],row["route"][2])
        self.assertEqual(row["audit_run"],48691191599)
        self.assertEqual(row["audit_artifact"],16476890719)
        self.assertIn("external-izola-bank",OPTIONAL)
        self.assertLessEqual(len(CORE+OPTIONAL),MAX_CONFIGURED_SOURCES)
    def test_regulator_leads_not_admissions(self):
        plan=json.loads(Path("docs/aml339/regulatory_discovery_plan.json").read_text())
        self.assertEqual(set(plan["priority_countries"]),{"LT","EE","MT","ES"})
        self.assertEqual(len(plan["sources"]),6)
        self.assertTrue(all(r["status"]=="research_only" for r in plan["initial_leads"]))
