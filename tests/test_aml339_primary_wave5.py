"""Offline regression for consolidated December wave 5 enrollments."""
import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE, OPTIONAL

class PrimaryWave5Tests(unittest.TestCase):
    def test_exact_enrollments_and_holds(self):
        rows=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
        registry={r["id"]:r for r in rows}
        self.assertEqual(len(registry),len(rows))
        expected={
            "external-ganado":(["site_jobs","ganado.com",r"^/vacancy/[a-z0-9-]+/?$"],16429706855),
            "external-patrianna":(["ashby","api.ashbyhq.com","patrianna"],16427798968),
        }
        for sid,(route,artifact) in expected.items():
            r=registry[sid]
            self.assertEqual(r["route"],route)
            self.assertEqual(r["audit_run"],48596253460)
            self.assertEqual(r["audit_artifact"],artifact)
            self.assertEqual(r["driver"],"generic")
            self.assertIn(sid,OPTIONAL)
        self.assertEqual(registry["external-ganado"]["job_pattern"],expected["external-ganado"][0][2])
        self.assertIn("external-fyorin",OPTIONAL)
        research=json.loads(Path("experiments/aml339/primary_wave5_20261210.json").read_text())
        self.assertFalse(({r["id"] for r in research["external"]}-set(expected)) & set(registry))
        self.assertLessEqual(len(CORE+OPTIONAL),400)
        self.assertEqual(len(CORE+OPTIONAL),len(set(CORE+OPTIONAL)))
