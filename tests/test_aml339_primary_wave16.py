import json
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE, OPTIONAL, MAX_CONFIGURED_SOURCES

class Wave16Admission(unittest.TestCase):
    def test_independent_audit_admissions(self):
        rows=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
        registry={r["id"]:r for r in rows}
        self.assertEqual(len(rows),len(registry))
        for ident,route,run,artifact in [
            ("external-polar-software",["ashby","api.ashbyhq.com","polar"],48684409175,16472563131),
            ("external-source-ai",["lever","api.lever.co","source.ai"],48684409118,16473562195),
        ]:
            row=registry[ident]
            self.assertEqual(row["route"],route)
            self.assertEqual(row["audit_run"],run)
            self.assertEqual(row["audit_artifact"],artifact)
            self.assertIn(ident,OPTIONAL)
        self.assertLessEqual(len(CORE+OPTIONAL),MAX_CONFIGURED_SOURCES)
