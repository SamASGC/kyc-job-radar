"""Offline regression fixtures paraphrased from official job adverts; not live vacancies."""
import datetime as dt
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

class DutyRecallPrecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            assert set(z.namelist())=={"amlradar/__init__.py","amlradar/model.py","amlradar/net.py","amlradar/employer_links.py","amlradar/sources.py","fuentes.json","VALIDAR_REAL_SIN_TOCAR_DATOS.py"}
            z.extractall(cls.temp.name)
        cls.paths=[str(Path("experiments/aml339").resolve()),cls.temp.name]
        sys.path[:0]=cls.paths
        cls.qa=importlib.import_module("quality_audit")
        cls.policy=importlib.import_module("two_lane_alert_preview")
    @classmethod
    def tearDownClass(cls):
        for p in cls.paths:sys.path.remove(p)
        cls.temp.cleanup()
    def job(self,title,description,location="Malta"):
        return dict(title=title,description=description,location=location,url="https://careers.example.org/jobs/123456",date=None,date_field="")
    def test_fyst_mission_and_language(self):
        # https://jobs.ashbyhq.com/fyst/552d97fb-5239-4272-a434-857cb7ccc763
        j=self.job("Operations Support Specialist","Your Mission\nProcess KYC cases and review identity documentation.\nWhat Makes You a Great Fit\nFluency in Russian and intermediate English.\nWhy You'll Love It Here\nBenefits.")
        self.assertTrue(self.qa.description_candidate(j))
        e=self.qa.evaluate(j,True)
        self.assertIn("CDD/EDD/KYB",e["explicit_duties"])
        self.assertIn("Idioma adicional obligatorio no acreditado",e["barriers"])
        self.assertIsNone(self.policy.triage("sample",{**j,"evaluation":e})[0])
    def test_smarkets_c2(self):
        # https://jobs.ashbyhq.com/smarkets/1d074712-6f3e-4b1d-9a12-f1486e12c165/
        j=self.job("Junior Customer Operations Executive","Responsibilities:\nVerify identity documents for KYC.\nRole Requirements:\nEnglish level C2 is essential.\nNice to have:\nSwedish language skills.")
        self.assertTrue(self.qa.description_candidate(j))
        self.assertIn("Inglés C2 obligatorio no acreditado",self.qa.evaluate(j,True)["barriers"])
    def test_neutral_title_requires_duties_and_valid_location(self):
        j=self.job("Payments Operations Associate","Your Mission\nReview merchants' KYC documents and investigate transaction monitoring alerts.\nWhat Makes You a Great Fit\n2 years of operations experience.\nWhy You'll Love It Here\nTraining.")
        self.assertTrue(self.qa.description_candidate(j))
        self.assertTrue(self.qa.candidate(j))
        e=self.qa.evaluate(j,True)
        self.assertTrue({"CDD/EDD/KYB","TM"}<=set(e["explicit_duties"]))
        self.assertIsNotNone(self.policy.triage("sample",{**j,"evaluation":e})[0])
        self.assertIsNone(self.policy.triage("sample",{**j,"evaluation":self.qa.evaluate(j,False)})[0])
        for loc in ("Barcelona, Spain","London, UK"):
            self.assertFalse(self.qa.description_candidate({**j,"location":loc}))
        for t in ("Payments Operations Manager","Operations Engineer","Sales Account Executive"):
            self.assertFalse(self.qa.description_candidate({**j,"title":t}))
    def test_requirements_optional_and_benefits_never_rescue(self):
        for heading in ("What Makes You a Great Fit","What we're looking for","Our Successful Candidate Will Have The Following","Se valorará","Why You'll Love It Here","Nice to have"):
            j=self.job("Payments Operations Associate","Your Mission\nReconcile payment balances.\n"+heading+"\nReview KYC cases and sanctions alerts.")
            self.assertFalse(self.qa.description_candidate(j),heading)
            self.assertFalse({"CDD/EDD/KYB","Sanctions screening"}&set(self.qa.evaluate(j,True)["explicit_duties"]),heading)
    def test_range_minimum_not_upper_bound(self):
        for text,blocked in [("2–4 years of experience",False),("3 to 6 years of experience",False),("4–6 years of experience",True),("5+ years of experience",True)]:
            j=self.job("KYC Analyst","Responsibilities\nReview KYC cases.\nRequirements\n"+text)
            self.assertEqual("Exige más de tres años de experiencia" in self.qa.evaluate(j,True)["barriers"],blocked,text)
    def test_spanish_duties_and_optional_section(self):
        j=self.job("Analista de operaciones","Responsabilidades principales\nRevisar expedientes KYC y verificar titulares reales.\nRequisitos\nExperiencia en operaciones.\nSe valorará\nConocimientos de sanciones.",location="Madrid, Spain")
        self.assertTrue(self.qa.description_candidate(j))
        self.assertIn("CDD/EDD/KYB",self.qa.evaluate(j,True)["explicit_duties"])
    def test_english_c1_c2_alternative_not_blocked(self):
        j=self.job("KYC Analyst","Responsibilities\nReview KYC records.\nRequirements\nEnglish C1/C2 required.")
        self.assertNotIn("Inglés C2 obligatorio no acreditado",self.qa.evaluate(j,True)["barriers"])
