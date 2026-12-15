"""Offline contract for the new, explicitly reviewed external Ashby source."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from types import SimpleNamespace
from zipfile import ZipFile

class SmarketsEnrollmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            assert set(z.namelist())=={"amlradar/__init__.py","amlradar/model.py","amlradar/net.py","amlradar/employer_links.py","amlradar/sources.py","fuentes.json","VALIDAR_REAL_SIN_TOCAR_DATOS.py"}
            z.extractall(cls.tmp.name)
        cls.added=[str(Path("experiments/aml339").resolve()),cls.tmp.name]
        sys.path[:0]=cls.added
        import live_external_generic as generic
        from external_live_registry import load_registry
        cls.g=generic
        cls.row=next(r for r in load_registry() if r["id"]=="external-smarkets")
    @classmethod
    def tearDownClass(cls):
        for p in cls.added:sys.path.remove(p)
        cls.tmp.cleanup()

    def test_exact_identity_and_no_duplicate(self):
        from scripts.aml339_source_manifest import CORE,OPTIONAL
        self.assertIn(self.row["id"],OPTIONAL)
        self.assertEqual(len(CORE+OPTIONAL),len(set(CORE+OPTIONAL)))
        self.assertEqual(self.row["route"],["ashby","api.ashbyhq.com","smarkets"])
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            rows=json.loads(z.read("fuentes.json"))["sources"]
        self.assertFalse(any("smarkets" in (r["id"]+" "+r["name"]).casefold() for r in rows))

    def test_public_keys_exclude_unlisted_and_reject_duplicates(self):
        slug="smarkets"
        row={"jobUrl":"https://jobs.ashbyhq.com/smarkets/1d074712-6f3e-4b1d-9a12-f1486e12c165/","title":"Test","isListed":True}
        hidden=dict(row,isListed=False,jobUrl="https://jobs.ashbyhq.com/smarkets/24d3dbd2-3836-42a0-b3ae-ed6312323256")
        self.assertEqual(self.g.ashby_public_keys({"apiVersion":"1","jobs":[row,hidden]},slug),{"1d074712-6f3e-4b1d-9a12-f1486e12c165"})
        for rows in ([row,row],[hidden],[dict(row,isListed=None)],[dict(row,jobUrl=row["jobUrl"].replace("smarkets/","other/"))]):
            with self.assertRaises(ValueError):self.g.ashby_public_keys({"apiVersion":"1","jobs":rows},slug)
        with patch.object(self.g,"read_page",side_effect=AssertionError("No requests")):
            with self.assertRaises(ValueError):self.g.audit_config(dict(self.row,id="unreviewed"))

    def test_independent_public_list_must_match_extractor(self):
        url="https://jobs.ashbyhq.com/smarkets/1d074712-6f3e-4b1d-9a12-f1486e12c165/"
        payload=json.dumps({"apiVersion":"1","jobs":[{"jobUrl":url,"isListed":True,"title":"Test"}]})
        board=SimpleNamespace(js=Mock(side_effect=AssertionError("Unplanned listing network request")))
        endpoint="https://api.ashbyhq.com/posting-api/job-board/smarkets"
        def extract(b):
            return [{"url":x["jobUrl"]} for x in b.js(endpoint)["jobs"]]
        def incomplete(b):
            b.js(endpoint)
            return []
        def run(row,minutes):
            self.g.Board.listing(board)
            return {"state":"listing_extracted","list_complete":True,"total_listed":1,
                    "relevant_leads":0,"audited":[],"unverified_in_scope":0,
                    "listing_untrackable_count":0,"listing_role_keys":["one"]}
        with patch.object(self.g,"read_page",return_value=payload),patch.object(self.g,"audit_one",side_effect=run):
            with patch.object(self.g.Board,"listing",new=extract):
                self.assertTrue(self.g.audit_config(self.row)[1])
            with patch.object(self.g.Board,"listing",new=incomplete):
                with self.assertRaises(ValueError):self.g.audit_config(self.row)

        board.js.assert_not_called()
