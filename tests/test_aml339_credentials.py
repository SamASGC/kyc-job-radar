"""Replay observed optional degree and protect independent mandatory requirements."""
import unittest
from test_aml339_advantage_requirements import evidence, BARRIER
from two_lane_alert_preview import triage

DEGREE="Titulación universitaria terminada posiblemente obligatoria (Derecho en curso)"
CAMS="Certificación CAMS obligatoria no acreditada"
LANGUAGE="Idioma adicional obligatorio no acreditado"
YEARS="Exige más de tres años de experiencia"
ALTER="A degree in law, business, finance or economics (preferable but not essential);"

class CredentialTests(unittest.TestCase):
    def test_exact_alter_domus_preferable_not_essential(self):
        role,ev=evidence(ALTER,date="fresh",location="Vilnius, Lithuania")
        self.assertNotIn(DEGREE,ev["uncertainties"])
        self.assertEqual(triage("sample",role)[0]["lane"],"confirmed_recent")

    def test_historical_alter_domus_stays_old(self):
        role,ev=evidence(ALTER,date="2026-10-08",location="Vilnius, Lithuania")
        self.assertNotIn(DEGREE,ev["uncertainties"])
        self.assertIsNone(triage("sample",role)[0])

    def test_bounded_equivalent_experience_not_mandatory_degree(self):
        for req in ("University degree or equivalent experience required.",
                    "Bachelor’s degree or equivalent professional experience.",
                    "A degree in law or finance (not essential)."):
            role,ev=evidence(req,date="fresh")
            self.assertNotIn(DEGREE,ev["uncertainties"])
            self.assertEqual(triage("sample",role)[0]["lane"],"confirmed_recent")

    def test_degree_required_policy_preserved(self):
        for req in ("Bachelor's degree required.", "University degree mandatory.",
                    "A degree in law or finance is essential."):
            role,ev=evidence(req,date="fresh")
            self.assertIn(DEGREE,ev["uncertainties"])
            self.assertIsNone(triage("sample",role)[0])
        self.assertIn(YEARS,evidence("Degree qualified or at least 8 years of working experience in the FCC space.")[1]["barriers"])

    def test_optional_credential_does_not_hide_other_requirements(self):
        for credential in (ALTER,"University degree or equivalent experience;",
                           "CAMS certification preferred;"):
            for req,expected in ((" Fluent Estonian required.",LANGUAGE),
                                 (" At least five years of AML experience.",YEARS),
                                 (" Prior hands-on experience with PEP screening required.",BARRIER)):
                with self.subTest(credential=credential,requirement=req):
                    self.assertIn(expected,evidence(credential+req)[1]["barriers"])

    def test_cams_optional_vs_mandatory(self):
        for req in ("CAMS certification preferred.", "CAMS is an advantage.",
                    "CAMS certification (not required)."):
            role,ev=evidence(req,date="fresh")
            self.assertNotIn(CAMS,ev["barriers"])
            self.assertEqual(triage("sample",role)[0]["lane"],"confirmed_recent")
        for req in ("CAMS certification required.", "CAMS is mandatory.",
                    "Must hold a CAMS certification.", ALTER+" CAMS certification is essential."):
            role,ev=evidence(req,date="fresh")
            self.assertIn(CAMS,ev["barriers"])
            self.assertIsNone(triage("sample",role)[0])

    def test_application_geography_and_novelty_eligibility_unchanged(self):
        for role in (evidence(ALTER,verified=False)[0],evidence(ALTER,location="London")[0],
                     evidence(ALTER,date="2026-10-08")[0]):
            self.assertIsNone(triage("sample",role)[0])
