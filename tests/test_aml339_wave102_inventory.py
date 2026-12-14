"""Historical artifact replay only; never current source verification."""
import copy,json,unittest
from pathlib import Path
from experiments.aml339.two_lane_alert_preview import listing_identity

DOC=Path("docs/aml339/production_reconciliation_wave102_20261214.json")

def compare(row):
    keys=[listing_identity(row["source_id"],{"url":u}) for u in row["public_observed_urls"]]
    archived=row["listing_role_keys"]
    if (not all(keys) or len(keys)!=len(set(keys)) or len(archived)!=len(set(archived))
        or row["listed"]!=len(archived)):
        raise ValueError("Invalid or duplicate inventory identities")
    return {"matched":len(set(keys)&set(archived)),"only_public":sorted(set(keys)-set(archived)),
            "only_archive":sorted(set(archived)-set(keys)),
            "historical_floor_conflict":row["listed"]<row["historical_minimum"] and row["worker_conclusion"]=="failure" and row["published_status"]=="verified"}

class HistoricalInventoryReplay(unittest.TestCase):
    def setUp(self):self.doc=json.loads(DOC.read_text())
    def test_exact_five_identities_and_worker_floor_conflicts(self):
        for row in self.doc["observations"]:
            r=compare(row)
            self.assertEqual(r["matched"],row["listed"])
            self.assertEqual(r["only_public"],[])
            self.assertEqual(r["only_archive"],[])
            self.assertTrue(r["historical_floor_conflict"])
    def test_count_equality_is_not_identity_equality(self):
        row=copy.deepcopy(self.doc["observations"][0])
        row["public_observed_urls"][0]="https://nomupay.jobs.personio.com/job/9999999"
        r=compare(row)
        self.assertEqual(r["matched"],1)
        self.assertEqual(len(r["only_public"]),1)
        self.assertEqual(len(r["only_archive"]),1)
        row["public_observed_urls"][0]=row["public_observed_urls"][1]
        with self.assertRaises(ValueError):compare(row)
    def test_noah_failed_qualification_does_not_replace_corporate_evidence(self):
        r=self.doc["noah"]
        self.assertEqual(r["requests"],["https://job-boards.eu.greenhouse.io/robots.txt"])
        self.assertEqual(r["request_count"],1)
        self.assertFalse(r["board_audit_verified"])
        self.assertFalse(r["production_admitted"])
        self.assertTrue(r["corporate_verified"])
