import json
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from scripts.aml339_source_manifest import CORE, OPTIONAL, CATALOG_LIVE
from external_live_registry import load_registry

class PrimaryPublicBatchTests(unittest.TestCase):
    def test_exact_enrollment_and_evidence(self):
        expected={"finary":6,"dourolabs":3,"rushstreetinteractive":20}
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            original={r["id"]:r for r in json.loads(z.read("fuentes.json"))["sources"]}
        rows={r["id"]:r for r in load_registry() if r["audit_run"]==48451340586}
        self.assertEqual(set(rows),set(expected))
        self.assertTrue(set(expected)<=set(CATALOG_LIVE))
        self.assertFalse({"capimoney","sportygroup"}&set(CATALOG_LIVE))
        self.assertEqual(len(CORE+OPTIONAL),len(set(CORE+OPTIONAL)))
        for sid in expected:
            self.assertEqual(rows[sid]["driver"],"catalog")
            self.assertGreater(rows[sid]["audit_artifact"],0)
            route=original[sid]["route"]
            self.assertIn(route[0],("ashby","greenhouse"))
            self.assertEqual(sum(original[x]["route"]==route for x in set(CORE+OPTIONAL)&set(original)),1)
    def test_source_specific_audit_does_not_change_default(self):
        p=Path("experiments/aml339/live_catalog_registry.py").read_text()
        self.assertIn('PUBLIC_BATCH_IDS=frozenset(("finary","dourolabs","rushstreetinteractive"))',p)
        self.assertIn("comparison=ashby_inventory_comparison(expected,jobs,slug)",p)
        self.assertIn('if not comparison["exact_match"]:',p)
        self.assertIn('r["ashby_inventory_comparison"]=comparison',p)
        self.assertIn("finally:Board.listing=original;audit.candidate=previous",p)
        self.assertIn("if catalog.read_bytes()!=original",p)
