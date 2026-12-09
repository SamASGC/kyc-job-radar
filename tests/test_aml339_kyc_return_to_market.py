"""Offline contract for KYC/KYB return-to-market roles; preserve growth gates."""
import datetime as dt
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile


class ReturnToMarketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            allowed={"amlradar/__init__.py","amlradar/model.py","amlradar/net.py",
                     "amlradar/employer_links.py","amlradar/sources.py",
                     "fuentes.json","VALIDAR_REAL_SIN_TOCAR_DATOS.py"}
            if set(z.namelist())!=allowed:
                raise ValueError("Unexpected original archive members")
            z.extractall(cls.temp.name)
        cls.paths=[str(Path("experiments/aml339").resolve()),cls.temp.name]
        sys.path[:0]=cls.paths
        cls.qa=importlib.import_module("quality_audit")
        cls.policy=importlib.import_module("two_lane_alert_preview")
        cls.history=importlib.import_module("alert_history")

    @classmethod
    def tearDownClass(cls):
        for p in cls.paths:
            sys.path.remove(p)
        cls.temp.cleanup()

    def job(self, **kw):
        base=dict(title="Corporate KYC Analyst",location="Vilnius, Lithuania",
                  url="https://careers.example.org/jobs/1234567",
                  description="\n".join([
                      "Key Responsibilities",
                      "Review corporate documentation and identify ultimate beneficial owners.",
                      "Conduct KYB onboarding and periodic KYC reviews for legal entities.",
                      "Requirements",
                      "2 years of experience in KYC or KYB.",
                      "English fluency required.",
                      "We offer",
                      "A permanent contract and a collaborative team."
                  ]),
                  date=dt.datetime.now(dt.timezone.utc).isoformat(),
                  date_field="Greenhouse.first_published")
        return dict(base,**kw)

    def evaluate_and_triage(self,job,verified=True):
        e=self.qa.evaluate(job,verified)
        row={**job,"evaluation":e}
        return e,self.policy.triage("sample",row)

    def test_pure_kyb_with_verified_recent_date(self):
        e,(item,reason)=self.evaluate_and_triage(self.job())
        self.assertEqual(e["class"],"possible_match_confirmed_recent",e)
        self.assertEqual(e["explicit_duties"],["CDD/EDD/KYB"],e)
        self.assertIsNone(reason)
        self.assertEqual(item["lane"],"confirmed_recent")
        self.assertEqual(item["confirmed_job_duties"],["CDD/EDD/KYB"])

    def test_undated_pure_kyc_is_review_only(self):
        e,(item,reason)=self.evaluate_and_triage(self.job(date=None,date_field=""))
        self.assertIsNone(reason)
        self.assertEqual(item["lane"],"promising_date_unconfirmed")

    def test_old_and_unverified_stay_excluded(self):
        old=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(days=10)).isoformat()
        self.assertIsNone(self.evaluate_and_triage(self.job(date=old))[1][0])
        self.assertEqual(self.evaluate_and_triage(self.job(),False)[1][1],"application_unverified")

    def test_incompatible_geography_and_mandatory_language(self):
        self.assertEqual(self.evaluate_and_triage(self.job(location="Barcelona, Spain"))[1][1],
                         "explicit_barrier")
        j=self.job()
        j["description"]=j["description"].replace("English fluency required.",
                                                  "Fluent Lithuanian required.")
        self.assertEqual(self.evaluate_and_triage(j)[1][1],"explicit_barrier")

    def test_no_title_only_or_generic_due_diligence(self):
        for title,description in [
            ("KYC Analyst","Responsibilities\nHandle account reconciliations.\nRequirements\nPrevious KYC experience."),
            ("Investment Analyst","Responsibilities\nConduct due diligence on potential investment acquisitions.\nRequirements\nEnglish fluency."),
            ("Customer Onboarding Analyst","Responsibilities\nOnboard customers and resolve account setup problems.\nRequirements\nEnglish fluency."),
        ]:
            e,(item,reason)=self.evaluate_and_triage(self.job(title=title,description=description))
            self.assertNotIn("CDD/EDD/KYB",e["explicit_duties"],e)
            self.assertIsNone(item,(title,e,reason))

    def test_kyc_platform_delivery_is_not_operational_kyc(self):
        # Regression from the observed Alter Domus platform-delivery vacancy.
        j=self.job(title="Senior Product & Delivery Specialist - KYC Platforms",
                   description="\n".join([
                       "Key Responsibilities",
                       "Lead requirements workshops with KYC Operations and Client Onboarding.",
                       "Validate KYC platform implementations and maintain the product roadmap.",
                       "Manage IT initiatives and sprint planning.",
                       "Requirements",
                       "3 years of business analysis and IT delivery experience.",
                       "English fluency required."]))
        e,(item,reason)=self.evaluate_and_triage(j)
        self.assertIsNone(item,e)
        self.assertEqual(reason,"explicit_barrier")
        self.assertNotIn("CDD/EDD/KYB",e["explicit_duties"],e)

    def test_technology_workshops_are_not_kyc_duties_even_with_neutral_title(self):
        j=self.job(title="KYC Analyst",description="\n".join([
            "Key Responsibilities",
            "Conduct requirements workshops with KYC and client onboarding stakeholders.",
            "Validate KYC platform implementation and maintain user stories.",
            "Requirements","Previous KYC experience.","English fluency required."]))
        e,(item,reason)=self.evaluate_and_triage(j)
        self.assertNotIn("CDD/EDD/KYB",e["explicit_duties"],e)
        self.assertIsNone(item,(e,reason))

    def test_mixed_technology_mentions_do_not_exclude_actual_kyb_duties(self):
        j=self.job()
        j["description"]=j["description"].replace("Requirements",
            "Maintain KYC platform implementation backlog.\nRequirements")
        e,(item,reason)=self.evaluate_and_triage(j)
        self.assertIsNone(reason,e)
        self.assertIn("CDD/EDD/KYB",item["confirmed_job_duties"])

    def test_existing_growth_duties_remain(self):
        j=self.job(title="Financial Crime Analyst",description="\n".join([
            "Key Responsibilities","Assess source of funds and source of wealth.",
            "Review PEP and sanctions screening alerts.","Requirements",
            "2 years of KYC experience.","English fluency required."]))
        e,(item,reason)=self.evaluate_and_triage(j)
        self.assertIsNone(reason,e)
        self.assertTrue({"SoF","SoW","PEP","Sanctions screening"}<=set(item["confirmed_job_duties"]))

    def test_new_matching_duties_do_not_manufacture_novelty(self):
        j=self.job()
        row={**j,"evaluation":self.qa.evaluate(j,True)}
        k=self.policy.listing_identity("sample",row)
        prior=self.history.blank_history()
        prior["novelty"]={"baselined_sources":["sample"],"observed_listing_keys":[k]}
        state,report=self.history.select_and_merge([("sample",row)],prior,
            configured_sources=["sample"],strict_novelty=True,listing_keys={"sample":[k]})
        self.assertEqual(report["qualifying_distinct_roles"],1)
        self.assertEqual(report["new_counts"]["confirmed_recent"],0)
        self.assertIn(k,state["novelty"]["observed_listing_keys"])

    def test_candidate_prefilter_includes_pure_kyb_titles(self):
        for title in ("Corporate KYB Analyst","Client Onboarding Specialist",
                      "Periodic Review Analyst","Customer Due Diligence Officer"):
            self.assertTrue(self.qa.candidate({"title":title,"description":"","location":"Malta"}),title)


if __name__=="__main__":
    unittest.main()
