"""Offline regression for five audited wave 3 employer admissions."""
import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

class PrimaryWave3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            assert set(z.namelist())=={"amlradar/__init__.py","amlradar/model.py","amlradar/net.py","amlradar/employer_links.py","amlradar/sources.py","fuentes.json","VALIDAR_REAL_SIN_TOCAR_DATOS.py"}
            z.extractall(cls.tmp.name)
        cls.added=[str(Path("experiments/aml339").resolve()),cls.tmp.name]
        sys.path[:0]=cls.added
        cls.g=importlib.import_module("live_external_generic")
        from external_live_registry import load_registry
        cls.rows={x["id"]:x for x in load_registry() if x["audit_run"]==48579747993}

    @classmethod
    def tearDownClass(cls):
        for p in cls.added:sys.path.remove(p)
        cls.tmp.cleanup()

    def test_exact_enrollment_and_evidence(self):
        from scripts.aml339_source_manifest import CORE,OPTIONAL
        expected={"external-abound","external-wincent","external-certik","external-met-group","external-inetum"}
        self.assertEqual(set(self.rows),expected)
        self.assertTrue(expected<=set(OPTIONAL))
        self.assertEqual(len(CORE+OPTIONAL),len(set(CORE+OPTIONAL)))
        self.assertLessEqual(len(CORE+OPTIONAL),400)
        research=json.loads(Path("experiments/aml339/primary_wave3_20261210.json").read_text())
        self.assertFalse({x["id"] for x in research["external"] if x["decision"]=="hold" and x["id"] not in ("external-amex",)}&expected)
        for row in self.rows.values():
            self.assertEqual(row["driver"],"generic")
            self.assertGreater(row["audit_artifact"],0)

    def test_exact_public_ashby_routes(self):
        for sid,slug in (("external-abound","abound"),("external-wincent","wincent")):
            row=self.rows[sid]
            self.assertEqual(row["route"],["ashby","api.ashbyhq.com",slug])
            with patch.object(self.g,"read_page",side_effect=AssertionError("No requests")):
                with self.assertRaises(ValueError):
                    self.g.audit_config(dict(row,careers_url="https://jobs.ashbyhq.com/wrong"))

    def test_lever_identity_equality_and_fail_closed(self):
        row=self.rows["external-certik"]
        url="https://jobs.lever.co/certik/cea4ec5a-c373-4517-a211-5f1dfbaf9489"
        html='<a href="'+url+'">Background Investigator</a>'
        def audit(r,minutes):
            self.g.Board.listing(object())
            return {"state":"listing_extracted","list_complete":True,"total_listed":1,
                    "relevant_leads":0,"audited":[],"unverified_in_scope":0,
                    "listing_untrackable_count":0,"listing_role_keys":["one"]}
        with patch.object(self.g,"read_page",return_value=html),patch.object(self.g,"audit_one",side_effect=audit):
            with patch.object(self.g.Board,"listing",return_value=[{"url":url,"title":"Background Investigator"}]):
                self.assertTrue(self.g.audit_config(row)[1])
            with patch.object(self.g.Board,"listing",return_value=[]):
                with self.assertRaises(ValueError):
                    self.g.audit_config(row)
        with patch.object(self.g,"read_page",side_effect=AssertionError("No requests")):
            with self.assertRaises(ValueError):
                self.g.audit_config(dict(row,id="unreviewed"))
