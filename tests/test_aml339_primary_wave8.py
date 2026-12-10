import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE, OPTIONAL, MAX_CONFIGURED_SOURCES

class PrimaryWave8Tests(unittest.TestCase):
    def test_exact_market_pay_admission(self):
        rows=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
        registry={r["id"]:r for r in rows}
        self.assertEqual(len(rows),len(registry))
        row=registry["external-market-pay"]
        pattern=r"^/(?:fr/)?jobs/[0-9]+-[a-z0-9-]+/?$"
        self.assertEqual(row["route"],["site_jobs","careers.market-pay.com",pattern])
        self.assertEqual(row["job_pattern"],pattern)
        self.assertRegex("/fr/jobs/8749722-sales-manager-tier-1-tier-2",pattern)
        self.assertRegex("/jobs/8707707-customer-operations-specialist",pattern)
        self.assertNotRegex("/other/jobs/123-test",pattern)
        self.assertEqual(row["audit_run"],48625407070)
        self.assertEqual(row["audit_artifact"],16442868493)
        self.assertEqual(row["audit_manifest"],"experiments/aml339/primary_wave8_20261210.json")
        self.assertIn("external-market-pay",OPTIONAL)
        self.assertLessEqual(len(CORE+OPTIONAL),MAX_CONFIGURED_SOURCES)
