"""Replay experience alternatives and minimum years without provider access."""
import unittest
from test_aml339_advantage_requirements import evidence, BARRIER
from two_lane_alert_preview import triage

YEARS="Exige más de tres años de experiencia"
CHECKOUT="At least one year of experience in risk monitoring, fraud operations, transaction monitoring, AML/KYC, credit risk, disputes, payments operations, or a comparable analytical or operational environment."
# Preserved complete opening clause of the truncated production trace.
AIRWALLEX="At least five years of relevant experience in financial crime operations, AML investigations, transaction monitoring, sanctions compliance, law enforcement response or correspondent banking"

class ExperienceAlternativesTests(unittest.TestCase):
    def test_exact_checkout_list_is_transferable_but_mexico_stays_out(self):
        role,ev=evidence(CHECKOUT,location="Home-based, Mexico")
        self.assertNotIn(BARRIER,ev["barriers"])
        self.assertTrue(any(x["kind"]=="prior_skill_alternative" for x in ev["requirement_evidence"]))
        self.assertIsNone(triage("sample",role)[0])

    def test_fresh_verified_transferable_alternatives(self):
        for req in ("Experience in KYC, AML or transaction monitoring.",
                    "At least two years of experience in AML or sanctions screening required.",
                    "3+ years of relevant experience in financial crime operations or PEP screening."):
            with self.subTest(req=req):
                role,ev=evidence(req,date="fresh")
                self.assertEqual(ev["barriers"],[])
                self.assertEqual(triage("sample",role)[0]["lane"],"confirmed_recent")

    def test_mixed_and_compound_requirements_are_not_waived(self):
        for req in ("Experience in KYC and transaction monitoring or sanctions screening.",
                    "Experience with KYC, transaction monitoring, case management, or sanctions compliance vendor solutions.",
                    "Experience in KYC or AML; hands-on experience in transaction monitoring required.",
                    "Experience in KYC and transaction monitoring required.",
                    "Experience in KYC or transaction monitoring.\nPrior hands-on experience with PEP screening required.",
                    "Experience in transaction monitoring or sanctions screening required."):
            with self.subTest(req=req):
                self.assertIn(BARRIER,evidence(req)[1]["barriers"])

    def test_word_minimum_cannot_be_waived_by_alternatives(self):
        for req in (AIRWALLEX,"At least five years of experience in AML or transaction monitoring.",
                    "Four years of experience in KYC or sanctions screening.",
                    "At least 5 years of experience in AML or transaction monitoring."):
            self.assertIn(YEARS,evidence(req)[1]["barriers"])

    def test_range_minimum_not_upper_bound(self):
        for req in ("Three to five years of experience in KYC or transaction monitoring.",
                    "2–4 years of experience in AML or sanctions screening."):
            role,ev=evidence(req,date="fresh")
            self.assertNotIn(YEARS,ev["barriers"])
            self.assertEqual(triage("sample",role)[0]["lane"],"confirmed_recent")
        self.assertIn(YEARS,evidence("Four to six years of experience in AML or transaction monitoring.")[1]["barriers"])

    def test_other_gates_preserved(self):
        for role in (evidence(CHECKOUT,verified=False)[0],
                     evidence(CHECKOUT,date="2026-10-08")[0],
                     evidence(CHECKOUT+"\nFluent Estonian required.")[0]):
            self.assertIsNone(triage("sample",role)[0])
