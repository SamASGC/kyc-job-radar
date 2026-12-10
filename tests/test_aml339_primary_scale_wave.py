import json
import unittest
from pathlib import Path
from zipfile import ZipFile
from scripts.aml339_source_manifest import CORE, OPTIONAL, CATALOG_LIVE
from external_live_registry import load_registry

class PrimaryScaleWaveTests(unittest.TestCase):
    def test_exact_enrollment_and_evidence(self):
        catalog={"binance","yassir","primexbt","booming-games"}
        direct={"external-high-roller","external-greentube"}
        smart={"external-entain","external-evolution"}
        failed={"external-immense-group","external-sms-group-mt","external-baker-tilly-malta"}
        rows={r["id"]:r for r in load_registry() if r["audit_run"]==48454084651}
        self.assertEqual(set(rows),catalog|direct|smart)
        self.assertTrue(catalog<=set(CATALOG_LIVE))
        self.assertFalse(failed&set(CORE+OPTIONAL))
        self.assertEqual(len(CORE+OPTIONAL),len(set(CORE+OPTIONAL)))
        self.assertLessEqual(len(CORE+OPTIONAL),350)
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            original={r["id"]:r for r in json.loads(z.read("fuentes.json"))["sources"]}
        for sid in catalog:
            self.assertEqual(rows[sid]["driver"],"catalog")
            self.assertIn(sid,original)
        for sid in direct|smart:
            self.assertEqual(rows[sid]["driver"],"generic")
            self.assertNotIn(sid,original)
            self.assertTrue(rows[sid]["careers_url"].startswith("https://"))
        for sid in direct:
            self.assertEqual(rows[sid]["job_pattern"],rows[sid]["route"][2])
        for r in rows.values():
            self.assertGreater(r["audit_artifact"],0)
    def test_exact_inventory_controls_preserved(self):
        p=Path("experiments/aml339/live_external_generic.py").read_text()
        self.assertIn("set(keys)!=expected",p)
        self.assertIn("len(result.get(\"listing_role_keys\",[]))==n",p)
        self.assertIn("Single complete public listing not established",p)
        self.assertIn("rp.can_fetch",p)
        self.assertIn("unverified_in_scope",p)
        for sid in ("external-immense-group","external-sms-group-mt","external-baker-tilly-malta"):
            self.assertNotIn('"'+sid+'":(',p)
