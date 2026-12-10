"""Regression fixtures paraphrased from official advertisements, not live job evidence."""
import datetime as dt
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

class MultilocationRequirementsTests(unittest.TestCase):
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
        cls.history=importlib.import_module("alert_history")
    @classmethod
    def tearDownClass(cls):
        for p in cls.paths:sys.path.remove(p)
        cls.temp.cleanup()
    def bvnk(self,**changes):
        # Official https://job-boards.greenhouse.io/bvnk/jobs/5041477101
        # Paraphrased duty/requirement fixture; no date or live verification inferred.
        j={"title":"Onboarding Analyst","location":"Bulgaria, Poland, Malta, Spain, South Africa",
           "url":"https://job-boards.greenhouse.io/bvnk/jobs/5041477101","date":None,"date_field":"",
           "description":"Key Areas of Responsibilities:\nReview corporate KYB applications and identify UBOs.\nConduct PEP, sanctions and adverse media screening and investigate matches.\nWhat we need from you:\nMinimum 2 years of experience in corporate customer onboarding in payments or crypto.\nFluent English.\nWhat you can expect from us:\nFlexible hours."}
        j.update(changes);return j
    def triage(self,j,verified=True):
        e=self.qa.evaluate(j,verified)
        return e,self.policy.triage("bvnk",{**j,"evaluation":e})
    def test_explicit_multicountry_bvnk_recovered_for_review(self):
        for loc in ("Bulgaria, Poland, Malta, Spain, South Africa","South Africa / Poland / Bulgaria / Spain / Malta","Spain; Germany; Malta"):
            e,(item,reason)=self.triage(self.bvnk(location=loc))
            self.assertEqual(e["geography"],"target")
            self.assertIsNone(reason,e)
            self.assertEqual(item["lane"],"promising_date_unconfirmed")
            self.assertIn("Varios países anunciados", " ".join(item["limitations"]))
    def test_ambiguous_location_is_not_relabelled(self):
        for loc in ("London, Spain","Remote - worldwide","London / Madrid (travel only)","Barcelona, Spain","Malta Avenue, London","Spain / South Africa / location TBD"):
            self.assertFalse(self.qa.explicit_target_country_options(loc),loc)
        for loc in ("London, Spain","Remote - worldwide","Barcelona, Spain","Malta Avenue, London","Spain / South Africa / location TBD"):
            self.assertIsNone(self.triage(self.bvnk(location=loc))[1][0],loc)
    def test_contract_role_with_mandatory_screening_remains_blocked(self):
        j=self.bvnk(title="Onboarding Analyst - 6 month contract")
        j["description"]=j["description"].replace("Fluent English.","Hands-on experience with PEP, sanctions and adverse media screening required.\nFluent English.")
        e,(item,reason)=self.triage(j)
        self.assertIn("Experiencia práctica previa en funciones objetivo aparentemente requerida",e["barriers"])
        self.assertIsNone(item)
    def test_date_application_and_novelty_gates_preserved(self):
        now=dt.datetime.now(dt.timezone.utc)
        self.assertIsNone(self.triage(self.bvnk(),False)[1][0])
        self.assertIsNone(self.triage(self.bvnk(date=(now-dt.timedelta(days=9)).isoformat(),date_field="Greenhouse.first_published"))[1][0])
        e,(item,reason)=self.triage(self.bvnk(date=now.isoformat(),date_field="Greenhouse.first_published"))
        self.assertEqual(item["lane"],"confirmed_recent")
        e,(item,reason)=self.triage(self.bvnk(date=now.isoformat(),date_field="ATS.updated_at"))
        self.assertEqual(item["lane"],"promising_date_unconfirmed")
        j=self.bvnk();k=self.policy.listing_identity("bvnk",j)
        prior=self.history.blank_history();prior["novelty"]={"baselined_sources":["bvnk"],"observed_listing_keys":[k]}
        _,report=self.history.select_and_merge([("bvnk",{**j,"evaluation":self.qa.evaluate(j,True)})],prior,configured_sources=["bvnk"],strict_novelty=True,listing_keys={"bvnk":[k]})
        self.assertEqual(report["qualifying_distinct_roles"],1)
        self.assertEqual(sum(report["new_counts"].values()),0)
    def test_regulatory_knowledge_is_not_language(self):
        for line in ("Knowledge of Lithuanian AML regulations required.","Knowledge of Maltese legislation is essential.","Must understand Estonian regulatory framework."):
            j=self.bvnk(description=self.bvnk()["description"].replace("Fluent English.",line))
            self.assertNotIn("Idioma adicional obligatorio no acreditado",self.qa.evaluate(j,True)["barriers"],line)
    def test_actual_mandatory_language_preserved(self):
        for line in ("Fluent Lithuanian required.","Knowledge of Maltese legislation and fluency in Maltese required.","German language proficiency is essential."):
            j=self.bvnk(description=self.bvnk()["description"].replace("Fluent English.",line))
            self.assertIn("Idioma adicional obligatorio no acreditado",self.qa.evaluate(j,True)["barriers"],line)
