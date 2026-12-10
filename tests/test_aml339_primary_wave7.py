import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE, OPTIONAL, MAX_CONFIGURED_SOURCES

class PrimaryWave7Tests(unittest.TestCase):
    def test_multisafepay_enrolled_market_pay_requires_later_evidence(self):
        rows=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
        registry={r["id"]:r for r in rows}
        self.assertEqual(len(rows),len(registry))
        row=registry["external-multisafepay"]
        self.assertEqual(row["route"],["site_jobs","careers.multisafepay.com",r"^/o/[a-z0-9-]+/?$"])
        self.assertEqual(row["job_pattern"],row["route"][2])
        self.assertEqual(row["audit_run"],48611779349)
        self.assertEqual(row["audit_artifact"],16436690929)
        self.assertIn("external-multisafepay",OPTIONAL)
        # Wave 7 rejected Market Pay. Only later, distinct complete evidence
        # can authorize enrollment; never reuse wave 7 failed qualification.
        if "external-market-pay" in registry:
            self.assertNotEqual(registry["external-market-pay"]["audit_run"],48611779349)
            self.assertNotEqual(registry["external-market-pay"]["audit_artifact"],16436690929)
        self.assertLessEqual(len(CORE+OPTIONAL),MAX_CONFIGURED_SOURCES)
