import json
import unittest
from pathlib import Path

class BetclicQualificationManifest(unittest.TestCase):
    def test_exact_reviewed_route(self):
        manifest=json.loads(Path("experiments/aml339/primary_wave14_20261210.json").read_text())
        row=next(r for r in manifest["external"] if r["id"]=="external-betclic")
        self.assertEqual(row["route"],["site_jobs","betclic-group.breezy.hr",r"^/p/[a-f0-9]{14}-[a-z0-9-]+/?$"])
        self.assertEqual(row["careers_url"],"https://betclic-group.breezy.hr/")
        self.assertEqual(row["decision"],"audit")
