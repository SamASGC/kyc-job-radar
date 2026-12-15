"""Offline exact Ashby comparison including failed receipt, no extra requests."""
import importlib,unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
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
        board=SimpleNamespace(js=Mock(side_effect=AssertionError("Unplanned listing network request")))
        endpoint="https://api.ashbyhq.com/posting-api/job-board/nubank"
        def extract(b):
            payload=b.js(endpoint)
            return [{"url":payload["jobs"][0]["jobUrl"]}]
        def run(*args,**kwargs):
            with self.assertRaisesRegex(ValueError,"differs from public listed identities"):self.c.Board.listing(board)
            return {"state":"listing_failed","list_complete":False,"total_listed":None}
        original=self.c.Board.listing
        with patch.object(self.c,"read_page",return_value=json.dumps(payload)) as fetch,patch.object(self.c.Board,"listing",new=extract),patch.object(self.c,"audit_one",side_effect=run):
            r=self.c.audit_public_batch(row)
            self.assertEqual(fetch.call_count,1)
        self.assertIs(self.c.Board.listing,original)
        self.assertFalse(r["list_complete"])
        self.assertEqual(r["ashby_inventory_comparison"]["missing_listed_ids"],[b])
        self.assertEqual(r["ashby_inventory_comparison"]["comparison_basis"],"same_public_response_two_parsers")
        board.js.assert_not_called()

    def test_pinned_original_board_consumes_same_listed_snapshot(self):
        import copy
        base="https://jobs.ashbyhq.com/nubank"
        keys=["00000000-0000-0000-0000-"+str(i).zfill(12) for i in range(1,4)]
        row={"id":"nubank","name":"Nubank","careers_url":base,
             "route":["ashby","api.ashbyhq.com","nubank"]}
        payload={"apiVersion":"1","jobs":[
            {"id":k,"jobUrl":base+"/"+k,"applyUrl":base+"/"+k+"/application","isListed":i<2,
             "title":"AML Analyst "+str(i),"location":"Vilnius, Lithuania",
             "descriptionPlain":"Review and maintain KYC documentation.","publishedAt":"2026-12-14T08:00:00Z",
             "secondaryLocations":[],"isRemote":False} for i,k in enumerate(keys)]}
        pristine=copy.deepcopy(payload)
        client=Mock()
        original=self.g.Board.listing
        board=self.g.Board(row,client,max_minutes=4)
        with patch.object(board,"js",side_effect=AssertionError("Unexpected second network request")) as external:
            jobs=self.g.ashby_snapshot_listing(board,original,payload,"nubank")
            external.assert_not_called()
            self.assertIs(board.js,external)
        expected=self.g.ashby_public_keys(payload,"nubank")
        self.assertEqual(expected,set(keys[:2]))
        self.assertTrue(self.g.ashby_inventory_comparison(expected,jobs,"nubank")["exact_match"])
        self.assertEqual(payload,pristine)
        self.assertEqual(len(jobs),2)
        self.assertTrue(all(j["date_field"]=="Ashby.publishedAt" for j in jobs))

    def test_snapshot_rejects_changed_route_and_second_read_and_no_read(self):
        endpoint="https://api.ashbyhq.com/posting-api/job-board/nubank"
        board=SimpleNamespace(js=Mock(side_effect=AssertionError("Unplanned network")))
        old=board.js
        key="00000000-0000-0000-0000-000000000001"
        payload={"apiVersion":"1","jobs":[{"isListed":True,"jobUrl":"https://jobs.ashbyhq.com/nubank/"+key,"title":"AML Analyst"}]}
        for original in (lambda b:b.js(endpoint+"?includeCompensation=true"),
                         lambda b:(b.js(endpoint),b.js(endpoint)),
                         lambda b:[]):
            with self.assertRaises(ValueError):self.g.ashby_snapshot_listing(board,original,payload,"nubank")
            self.assertIs(board.js,old)
        def catches_repeat(b):
            b.js(endpoint)
            try:b.js(endpoint)
            except ValueError:pass
            return []
        with self.assertRaises(ValueError):self.g.ashby_snapshot_listing(board,catches_repeat,payload,"nubank")
        self.assertIs(board.js,old)
        self.assertFalse(old.called)
        def mutate(b):
            copy=b.js(endpoint)
            copy["jobs"][0]["title"]="changed"
            return []
        self.g.ashby_snapshot_listing(board,mutate,payload,"nubank")
        self.assertEqual(payload["jobs"][0]["title"],"AML Analyst")

    def test_external_adapter_uses_one_read_and_never_treats_unlisted_as_public(self):
        import json
        slug="smarkets";base="https://jobs.ashbyhq.com/"+slug
        keys=["00000000-0000-0000-0000-"+str(i).zfill(12) for i in range(1,3)]
        row={"id":"external-smarkets","name":"Smarkets","careers_url":base,"route":["ashby","api.ashbyhq.com",slug]}
        payload={"apiVersion":"1","jobs":[{"isListed":i==0,"jobUrl":base+"/"+k,"title":"AML Analyst"} for i,k in enumerate(keys)]}
        board=SimpleNamespace(js=Mock(side_effect=AssertionError("Unplanned network")))
        from two_lane_alert_preview import listing_identity
        def extract(b):
            return [{"url":x["jobUrl"]} for x in b.js("https://api.ashbyhq.com/posting-api/job-board/"+slug)["jobs"]]
        def run(*args,**kwargs):
            jobs=self.g.Board.listing(board)
            return {"state":"listing_extracted","list_complete":True,"total_listed":len(jobs),
                    "listing_role_keys":[listing_identity(row["id"],j) for j in jobs],
                    "relevant_leads":0,"audited":[],"unverified_in_scope":0,"listing_untrackable_count":0}
        with patch.object(self.g,"read_page",return_value=json.dumps(payload)) as fetch,patch.object(self.g.Board,"listing",new=extract),patch.object(self.g,"audit_one",side_effect=run):
            role,ok=self.g.audit_ashby(row)
        self.assertTrue(ok)
        self.assertEqual(fetch.call_count,1)
        self.assertEqual(role["total_listed"],1)
        self.assertTrue(role["ashby_inventory_comparison"]["exact_match"])
        board.js.assert_not_called()
        payload["jobs"][1].pop("isListed")
        with patch.object(self.g,"read_page",return_value=json.dumps(payload)),patch.object(self.g,"audit_one") as auditor:
            with self.assertRaisesRegex(ValueError,"Missing explicit Ashby listing status"):self.g.audit_ashby(row)
            auditor.assert_not_called()
