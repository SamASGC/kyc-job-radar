"""Offline exact Ashby comparison including failed receipt, no extra requests."""
import importlib,unittest
from unittest.mock import patch
import test_aml339_requirement_boundaries as boundary

class AshbyComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        boundary.RequirementBoundaryTests.setUpClass()
        cls.g=importlib.import_module("live_external_generic")
        cls.c=importlib.import_module("live_catalog_registry")
    @classmethod
    def tearDownClass(cls):
        boundary.RequirementBoundaryTests.tearDownClass()
    def test_exact_and_equal_count_mismatch(self):
        a,b,c=("00000000-0000-0000-0000-"+str(i).zfill(12) for i in range(1,4))
        job=lambda k:{"url":"https://jobs.ashbyhq.com/nubank/"+k}
        r=self.g.ashby_inventory_comparison({a,b},[job(a),job(b)],"nubank")
        self.assertTrue(r["exact_match"])
        r=self.g.ashby_inventory_comparison({a,b},[job(a),job(c)],"nubank")
        self.assertFalse(r["exact_match"])
        self.assertEqual(r["missing_listed_ids"],[b])
        self.assertEqual(r["unexpected_identity_count"],1)
        self.assertNotIn(c,str(r))
        r=self.g.ashby_inventory_comparison({a,b},[job(a),job(a),{"url":"https://other.invalid/nubank/"+b}],"nubank")
        self.assertFalse(r["exact_match"])
        self.assertEqual(r["duplicate_identity_count"],1)
        self.assertEqual(r["invalid_identity_count"],1)
    def test_catalog_failed_receipt_retains_comparison_and_restores_board(self):
        import json
        a,b=("00000000-0000-0000-0000-"+str(i).zfill(12) for i in range(1,3))
        base="https://jobs.ashbyhq.com/nubank"
        row={"id":"nubank","name":"Nubank","careers_url":base,"route":["ashby","api.ashbyhq.com","nubank"]}
        payload={"apiVersion":"1","jobs":[{"isListed":True,"jobUrl":base+"/"+k,"title":"Public job"} for k in (a,b)]}
        def run(*args,**kwargs):
            with self.assertRaisesRegex(ValueError,"differs from public listed identities"):self.c.Board.listing(object())
            return {"state":"listing_failed","list_complete":False,"total_listed":None}
        original=self.c.Board.listing
        with patch.object(self.c,"read_page",return_value=json.dumps(payload)) as fetch,patch.object(self.c.Board,"listing",return_value=[{"url":base+"/"+a}]),patch.object(self.c,"audit_one",side_effect=run):
            r=self.c.audit_public_batch(row)
            self.assertEqual(fetch.call_count,1)
        self.assertIs(self.c.Board.listing,original)
        self.assertFalse(r["list_complete"])
        self.assertEqual(r["ashby_inventory_comparison"]["missing_listed_ids"],[b])
