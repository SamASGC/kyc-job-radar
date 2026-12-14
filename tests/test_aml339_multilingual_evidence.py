"""Replay actual multilingual archived excerpts using the real offline evaluator."""
import datetime as dt
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

LT="Atlikti sustiprinto klientų tapatybės nustatymo (EDD) analizes, vertinant PP/TF ir tarptautinių sankcijų rizikas;"
FR_KNOWLEDGE="• Vous avez une très bonne connaissance des règlementations AML/KYC/FT et des risques y associés, notamment dans le domaine de la Banque Privée ;"
FR_TEAM="Un·e stagiaire pour l'équipe « Sanctions Financières Internationales (SFI) ». Celle-ci effectue une veille réglementaire, conseille les métiers sur le respect des mesures restrictives et analyse les alertes sur les personnes ou tr"
TITLE="Expert Securities Transfers & Services -CDD 24 mois"
TAG="CDD/EDD/KYB"

class MultilingualEvidenceTests(unittest.TestCase):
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
    def role(self,description,title="Operations Specialist",location="Luxembourg",verified=True,date=None):
        row={"title":title,"description":description,"location":location,"date":date,
             "date_field":"Greenhouse.first_published","url":"https://careers.example.org/jobs/123456"}
        row["evaluation"]=self.qa.evaluate(row,verified)
        return row

    def test_exact_french_contract_artifact(self):
        row=self.role("Banque de Luxembourg - "+TITLE+"\nIntitulé du poste\n"+TITLE+
                      "\nType de contrat\nCDD\nResponsibilities\nProcess securities transfers and maintain settlement records.",
                      title=TITLE)
        self.assertNotIn(TAG,row["evaluation"]["functions"])
        self.assertNotIn(TAG,row["evaluation"]["explicit_duties"])
        self.assertEqual(row["title"],TITLE)
        self.assertIsNone(self.policy.triage("sample",row)[0])

    def test_contract_marker_variants_are_bounded(self):
        for s in ("Type de contrat: CDD","Type de contrat\n\nCDD","CDD de 12 mois",
                  "Contrat à durée déterminée (CDD)","Operations Specialist (CDD 6 mois)"):
            self.assertNotRegex(self.qa.strip_contract_cdd(s),r"\bCDD\b")
        for s in ("Conduct CDD reviews","KYC/CDD/EDD assessments","CDD and KYB",
                  "Review CDD cases for 24 months"):
            self.assertEqual(self.qa.strip_contract_cdd(s),s)

    def test_genuine_cdd_in_same_fixed_term_role_survives(self):
        row=self.role("Type de contrat\nCDD\nResponsibilities\nConduct CDD reviews and document client risk assessments. "
                      "Maintain accurate evidence for the compliance team.\nRequirements\nExperience in KYB.",
                      title="CDD Analyst - CDD 24 mois",date=dt.datetime.now(dt.timezone.utc).isoformat())
        self.assertIn(TAG,row["evaluation"]["functions"])
        self.assertIn(TAG,row["evaluation"]["explicit_duties"])
        self.assertEqual(self.policy.triage("sample",row)[0]["lane"],"confirmed_recent")

    def test_exact_mano_edd_excerpt_remains_diagnostic_only(self):
        row=self.role(LT+"\nTinkamai dokumentuoti EDD analizių metu atliktus vertinimus.",
                      title="Sustiprinto klientų tapatybės nustatymo (EDD) analitikas (-ė)",
                      location="Vilnius, Lithuania",date="2026-10-01")
        e=row["evaluation"]
        self.assertIn(TAG,e["functions"])
        self.assertFalse(e["explicit_duties"])
        self.assertEqual(e["localized_review_evidence"][0]["kind"],"possible_edd_duty_lt")
        self.assertEqual(e["localized_review_evidence"][0]["cues"],["EDD","sanctions risk assessment"])
        self.assertNotIn("Sanctions screening",e["functions"])
        self.assertIsNone(self.policy.triage("sample",row)[0])

    def test_french_qualification_and_team_remit_not_admitted(self):
        for text,kind in ((FR_KNOWLEDGE,"qualification_only_fr"),(FR_TEAM,"team_scope_fr")):
            row=self.role(text)
            self.assertEqual(row["evaluation"]["localized_review_evidence"][0]["kind"],kind)
            self.assertFalse(row["evaluation"]["explicit_duties"])
            self.assertIsNone(self.policy.triage("sample",row)[0])

    def test_diagnostics_bounded_and_independent_of_admission(self):
        row=self.role("\n".join([LT]*10),location="Vilnius, Lithuania")
        self.assertEqual(len(row["evaluation"]["localized_review_evidence"]),6)
        for row in (self.role(LT,verified=False),self.role(LT,location="London, UK"),
                    self.role(LT+"\nRequirements\nFluent German required.")):
            self.assertEqual(row["evaluation"]["localized_review_evidence"],[])
            self.assertIsNone(self.policy.triage("sample",row)[0])

    def test_diagnostics_not_exported_in_admitted_alert(self):
        row=self.role("Responsibilities\nConduct KYC reviews and maintain the case documentation for compliance. "
                      "Review each account against the institution's internal procedures.\nRequirements\n"+FR_KNOWLEDGE)
        self.assertTrue(row["evaluation"]["localized_review_evidence"])
        item,err=self.policy.triage("sample",row)
        self.assertIsNone(err)
        self.assertNotIn("localized_review_evidence",item)
        self.assertEqual(item["confirmed_job_duties"],[TAG])
