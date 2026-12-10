import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE, OPTIONAL, MAX_CONFIGURED_SOURCES

class PrimaryWave10Tests(unittest.TestCase):
    def test_exact_fair_play_admission(self):
        rows=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
        registry={r["id"]:r for r in rows}
        self.assertEqual(len(rows),len(registry))
        row=registry["external-fair-play"]
        pattern=r"^/o/[a-z0-9-]+/?$"
        self.assertEqual(row["route"],["site_jobs","werkenbijfairplay.nl",pattern])
        self.assertEqual(row["job_pattern"],pattern)
        self.assertEqual(row["audit_run"],48656209815)
        self.assertEqual(row["audit_artifact"],16459719300)
        self.assertIn("external-fair-play",OPTIONAL)
        self.assertLessEqual(len(CORE+OPTIONAL),MAX_CONFIGURED_SOURCES)
