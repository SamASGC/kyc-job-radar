"""Replay role-specific geographic evidence and actual requirement structures offline."""
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from zipfile import ZipFile

TITLE="AML Screening Support Officer"
URL="https://ganado.com/vacancy/aml-screening-support-officer/"
SOURCE={"id":"external-ganado","name":"Ganado","route":["site_jobs","ganado.com",""]}
# Short reconstructed fixtures using observed heading and criterion phrases.
GANADO="""Working within the Compliance team, the AML Screening Support Officer will be tasked with screening against Sanctions, Politically Exposed Persons (PEPs), Law Enforcements and Adverse Media.
Responsibilities include:
Analyse screening alerts and determine appropriate escalation.
Review ongoing sanctions alerts and maintain accurate audit trails.
Assist with periodic reviews of customer screening data.
Skills/Expectations
Excellent written and verbal communication skills in English.
Previous experience in AML screening, compliance, customer due diligence, or a similar role will be considered an asset.
Knowledge of AML/CFT obligations, sanctions screening, and regulatory requirements will be considered an asset."""
IZOLA="""Key Responsibilities
Perform CDD and EDD on customers.
Review sanctions, PEP and adverse media hits and assess source of funds and source of wealth.
Skills and Capabilities Required
A minimum of 3 years experience working in a local Bank is required.
Excellent written and verbal communication skills, including fluency in English and Maltese;
Benefits
Training and development opportunities."""

class LocationRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            assert set(z.namelist())=={"amlradar/__init__.py","amlradar/model.py","amlradar/net.py","amlradar/employer_links.py","amlradar/sources.py","fuentes.json","VALIDAR_REAL_SIN_TOCAR_DATOS.py"}
            z.extractall(cls.temp.name)
        cls.paths=[str(Path("experiments/aml339").resolve()),cls.temp.name]
        sys.path[:0]=cls.paths
        cls.audit=importlib.import_module("live_e2e18_full")
        cls.qa=importlib.import_module("quality_audit")
        cls.policy=importlib.import_module("two_lane_alert_preview")
    @classmethod
    def tearDownClass(cls):
        for p in cls.paths:sys.path.remove(p)
        cls.temp.cleanup()
    def row(self,**kw):
        return dict({"title":TITLE,"url":URL,"location":"","date":None,"description":GANADO,
                     "_page":{"final_url":URL},"_parser":SimpleNamespace(h1=[TITLE],visible=lambda:"Navigation Other Malta "+TITLE+" Responsibilities include")},**kw)
    def test_exact_role_country_and_requirements_replay(self):
        row=self.row()
        proof=self.audit.recover_ganado_screening_location(SOURCE,row,URL)
        self.assertEqual(proof["location"],"Malta")
        row["location"]=proof["location"]
        row["evaluation"]=self.qa.evaluate(row,True)
        ev=row["evaluation"]
        self.assertEqual(ev["barriers"],[])
        self.assertTrue({"PEP","Sanctions screening","Adverse media"}<=set(ev["explicit_duties"]))
        self.assertEqual(self.policy.triage("external-ganado",row)[0]["lane"],"promising_date_unconfirmed")
    def test_wrong_role_host_redirect_or_conflicting_country_no_recovery(self):
        for row in (self.row(location="Luxembourg"),self.row(remote=True),
                    self.row(title="Anti-Financial Crime Associate"),
                    self.row(_page={"final_url":"https://ganado.com/vacancy/another/"}),
                    self.row(_parser=SimpleNamespace(h1=[TITLE],visible=lambda:"Other Luxembourg "+TITLE)),
                    self.row(_parser=SimpleNamespace(h1=[TITLE,TITLE],visible=lambda:"Other Malta "+TITLE)),
                    self.row(_parser=SimpleNamespace(h1=[TITLE],visible=lambda:"Malta company office "+TITLE)),
                    self.row(_parser=SimpleNamespace(h1=[TITLE],visible=lambda:"Other Malta "+TITLE+" Other Luxembourg "+TITLE))):
            self.assertIsNone(self.audit.recover_ganado_screening_location(SOURCE,row,URL))
        self.assertIsNone(self.audit.recover_ganado_screening_location({"id":"other"},self.row(),URL))
        self.assertIsNone(self.audit.recover_ganado_screening_location(SOURCE,self.row(),"https://other.example/job"))
    def test_izola_hidden_requirements_are_barriers(self):
        row=self.row(title="Customer Due Diligence Officer",description=IZOLA)
        ev=self.qa.evaluate(row,True)
        self.assertIn("Idioma adicional obligatorio no acreditado",ev["barriers"])
        self.assertIn("Experiencia obligatoria en un banco local no acreditada",ev["barriers"])
        row["evaluation"]=ev
        self.assertIsNone(self.policy.triage("sample",row)[0])
    def test_advisory_requirement_header_does_not_hide_minimum(self):
        row=self.row(title="Anti-Financial Crime Regulatory Advisor",location="Malta",
                     description="Day-to-day duties include:\nAdvise clients on sanctions and AML matters.\nThe candidate should:\nHave at least 4-5 years of advisory experience within the anti-financial crime field.")
        self.assertIn("Exige más de tres años de experiencia",self.qa.evaluate(row,True)["barriers"])
    def test_mandatory_clause_not_waived_by_asset(self):
        row=self.row(location="Malta",description=GANADO+"\nPrior hands-on experience with PEP screening is required.")
        self.assertIn("Experiencia práctica previa en funciones objetivo aparentemente requerida",self.qa.evaluate(row,True)["barriers"])
    def test_existing_detail_verification_only_and_no_new_requests(self):
        row=self.row()
        fake=Mock()
        fake.listing.return_value=[row]
        fake.complete=True;fake.warnings=[]
        with patch.object(self.audit,"Client"),patch.object(self.audit,"Board",return_value=fake),patch.object(self.audit,"candidate",return_value=True):
            result=self.audit.audit_one(SOURCE)
        self.assertTrue(result["list_complete"])
        self.assertEqual(result["audited"][0]["location"],"Malta")
        self.assertEqual(result["audited"][0]["location_evidence"]["kind"],"same_role_explicit_country_header")
        fake.hydrate.assert_called_once_with(row)
        fake.verify.assert_called_once_with(row)
        fake.read_post.assert_not_called()
    def test_failed_application_never_applies_recovered_location(self):
        row=self.row()
        fake=Mock()
        fake.listing.return_value=[row]
        fake.complete=True;fake.warnings=[]
        fake.verify.side_effect=ValueError("Application missing")
        with patch.object(self.audit,"Client"),patch.object(self.audit,"Board",return_value=fake),patch.object(self.audit,"candidate",return_value=True):
            result=self.audit.audit_one(SOURCE)
        self.assertEqual(result["unverified_in_scope"],1)
        self.assertIsNone(result["audited"][0]["location_evidence"])
        self.assertEqual(result["audited"][0]["location"],"")
        self.assertFalse(result["audited"][0]["evaluation"]["application_verified"])

    def sipay_row(self,**kw):
        url="https://sipay-plus-sl.factorial.es/embed/job_posting/sdr-319980"
        return dict({"title":"SDR","url":url,"location":"","date":None,
                     "description":"Responsabilidades:\nProspectar clientes B2B.\nQué te ofrecemos:\nModelo híbrido con oficina en Madrid Norte.\nSalario fijo y variable.",
                     "_page":{"final_url":url},"_parser":SimpleNamespace(h1=["SDR"],posts=lambda:[])},**kw)

    def test_sipay_reconstructed_same_role_phrase_not_a_live_claim(self):
        source={"id":"external50b-es-uinku","name":"Sipay Plus","route":["site_jobs","sipay-plus-sl.factorial.es",""]}
        row=self.sipay_row()
        proof=self.audit.recover_sipay_sdr_location(source,row,row["url"])
        self.assertEqual(proof["location"],"Madrid Norte, Spain")
        row["location"]=proof["location"]
        ev=self.qa.evaluate(row,True)
        self.assertEqual(ev["geography"],"target")
        self.assertEqual(ev["publication_status"],"undated")
        self.assertEqual(ev["explicit_duties"],[])
        row["evaluation"]=ev
        self.assertIsNone(self.policy.triage(source["id"],row)[0])

    def test_sipay_does_not_infer_from_company_address_or_other_vacancy(self):
        source={"id":"external50b-es-uinku","route":["site_jobs","sipay-plus-sl.factorial.es",""]}
        for row in (self.sipay_row(description="Nuestra sede está en Madrid Norte."),
                    self.sipay_row(title="Prácticas SDR Junior"),
                    self.sipay_row(location="Barcelona, Spain"),
                    self.sipay_row(remote=True),
                    self.sipay_row(_page={"final_url":"https://sipay-plus-sl.factorial.es/embed/job_posting/sdr-111111"}),
                    self.sipay_row(_parser=SimpleNamespace(h1=["SDR","SDR"],posts=lambda:[])),
                    self.sipay_row(_parser=SimpleNamespace(h1=["SDR"],posts=lambda:[{"title":"SDR","jobLocation":{"address":{"addressCountry":"FR"}}}])),
                    self.sipay_row(description="Modelo híbrido con oficina en Madrid Norte.\nUbicación: París"),
                    self.sipay_row(description="Modelo híbrido con oficina en Madrid Norte.\nBarcelona"),
                    self.sipay_row(description="Modelo híbrido con oficina en Madrid Norte.\nModelo híbrido con oficina en Madrid Norte.")):
            self.assertIsNone(self.audit.recover_sipay_sdr_location(source,row,row["url"]))
        row=self.sipay_row()
        self.assertIsNone(self.audit.recover_sipay_sdr_location(source,row,"https://other.example/job"))
        self.assertIsNone(self.audit.recover_sipay_sdr_location({"id":"other"},row,row["url"]))

    def test_sipay_proof_applies_only_after_existing_application_verification(self):
        source={"id":"external50b-es-uinku","name":"Sipay Plus","route":["site_jobs","sipay-plus-sl.factorial.es",""]}
        for failed in (False,True):
            row=self.sipay_row()
            fake=Mock()
            fake.listing.return_value=[row]
            fake.complete=True;fake.warnings=[]
            if failed:fake.verify.side_effect=ValueError("Application missing")
            with patch.object(self.audit,"Client"),patch.object(self.audit,"Board",return_value=fake),patch.object(self.audit,"candidate",return_value=True):
                result=self.audit.audit_one(source)
            audited=result["audited"][0]
            self.assertEqual(audited["location"],"" if failed else "Madrid Norte, Spain")
            self.assertEqual(audited["evaluation"]["application_verified"],not failed)
            self.assertEqual(result["unverified_in_scope"],int(failed))
            fake.hydrate.assert_called_once_with(row)
            fake.verify.assert_called_once_with(row)
            fake.read_post.assert_not_called()
