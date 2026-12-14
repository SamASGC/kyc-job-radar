import unittest
from pathlib import Path
from scripts.aml339_source_manifest import CORE, OPTIONAL, CATALOG_LIVE
from external_live_registry import load_registry

class PrimaryWave2Tests(unittest.TestCase):
    def test_exact_enrollment_and_evidence(self):
        rows={r["id"]:r for r in load_registry() if r["audit_run"]==48455577038}
        self.assertEqual(set(rows),{"nubank","external-embat","external-bitfinex","external-talan","external-bertelsmann-riverty"})
        self.assertIn("nubank",CATALOG_LIVE)
        self.assertEqual(rows["nubank"]["driver"],"catalog")
        for sid in set(rows)-{"nubank"}:
            self.assertEqual(rows[sid]["driver"],"generic")
            self.assertTrue(rows[sid]["careers_url"].startswith("https://"))
        self.assertTrue(all(r["audit_artifact"]>0 for r in rows.values()))
        self.assertFalse({"external-bdo-malta","external-citco","external-csc","external-amex"}&set(CORE+OPTIONAL))
        self.assertEqual(len(CORE+OPTIONAL),len(set(CORE+OPTIONAL)))
        self.assertLessEqual(len(CORE+OPTIONAL),400)

    def test_existing_controls(self):
        p=Path("experiments/aml339/live_external_generic.py").read_text()
        self.assertNotIn('"external-bdo-malta":(',p)
        self.assertIn("set(keys)!=expected",p)
        self.assertIn("rp.can_fetch",p)
        self.assertIn("unverified_in_scope",p)
        c=Path("experiments/aml339/live_catalog_registry.py").read_text()
        self.assertIn('WAVE2_PUBLIC_IDS=frozenset(("nubank",))',c)
        self.assertIn("comparison=ashby_inventory_comparison(expected,jobs,slug)",c)
        self.assertIn('if not comparison["exact_match"]:',c)
        self.assertIn("finally:Board.listing=original;audit.candidate=previous",c)
