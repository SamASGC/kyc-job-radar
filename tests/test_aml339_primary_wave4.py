"""Offline regression for Fyorin qualification and enrollment."""
import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE, OPTIONAL

class PrimaryWave4Tests(unittest.TestCase):
    def test_exact_fyorin_enrollment(self):
        registry=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())
        rows=[r for r in registry["sources"] if r["id"]=="external-fyorin"]
        self.assertEqual(len(rows),1)
        row=rows[0]
        self.assertEqual(row["route"],["smart_external","jobs.smartrecruiters.com","Fyorin"])
        self.assertEqual(row["careers_url"],"https://jobs.smartrecruiters.com/Fyorin")
        self.assertEqual(row["audit_run"],48584214976)
        self.assertEqual(row["audit_artifact"],16423817185)
        self.assertEqual(row["driver"],"generic")
        self.assertIn("external-fyorin",OPTIONAL)
        self.assertLessEqual(len(CORE+OPTIONAL),350)
        self.assertEqual(len(set(CORE+OPTIONAL)),len(CORE+OPTIONAL))
        research=json.loads(Path("experiments/aml339/primary_wave4_20261210.json").read_text())
        self.assertFalse({x["id"] for x in research["external"] if x["decision"]=="hold"} & set(OPTIONAL))
