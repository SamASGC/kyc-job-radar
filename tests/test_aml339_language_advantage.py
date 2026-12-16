"""Replay Swissquote language requirement without suppressing independent barriers."""
import unittest
from test_aml339_advantage_requirements import evidence, evaluate
from two_lane_alert_preview import triage

LANGUAGE="Idioma adicional obligatorio no acreditado"
OBSERVED="Proficiency in French and English, written and spoken; German is an advantage"

class LanguageAdvantageTests(unittest.TestCase):
    def test_exact_observed_swissquote_requirement(self):
        role,ev=evidence(OBSERVED)
        self.assertNotIn(LANGUAGE,ev["barriers"])
        self.assertEqual(triage("sample",role)[0]["lane"],"promising_date_unconfirmed")

    def test_same_language_mandatory_elsewhere(self):
        for req in (
            "German fluency required; German is an advantage",
            OBSERVED+"\nFluent German required.",
            "Excellent German and English required; Russian is an advantage",
            "Proficiency in French and English; German is an advantage; Estonian fluency required",
        ):
            with self.subTest(req=req):
                self.assertIn(LANGUAGE,evidence(req)[1]["barriers"])

    def test_no_broad_exception(self):
        for req in (
            "Proficiency in French, English and German required.",
            "Proficiency in French and English; German is an advantage but Lithuanian fluency is required.",
            "Proficiency in French and English; German is not an advantage",
        ):
            with self.subTest(req=req):
                self.assertIn(LANGUAGE,evidence(req)[1]["barriers"])

    def test_optional_other_language_does_not_remove_other_barriers(self):
        for req in (OBSERVED+"\nAt least 5 years of experience in AML.",
                    OBSERVED+"\nPrior hands-on experience with PEP and sanctions screening required."):
            self.assertTrue(evidence(req)[1]["barriers"])
        role,_=evidence(OBSERVED)
        role["title"]="Business Control & Risk Manager"
        role["evaluation"]=evaluate(role,True)
        self.assertIn("Puesto directivo o de alta responsabilidad",role["evaluation"]["barriers"])
        self.assertIsNone(triage("sample",role)[0])

    def test_old_and_unverified_stay_excluded(self):
        for role in (evidence(OBSERVED,date="2026-10-08")[0],evidence(OBSERVED,verified=False)[0]):
            self.assertIsNone(triage("sample",role)[0])

    def test_baker_tilly_archived_optional_maltese_clause(self):
        for level in ("strong","excellent"):
            req=f"possess {level} communication (verbal and written) skills in English, with proficiency in Maltese considered an asset, and knowledge of other languages positively regarded."
            with self.subTest(req=req):
                self.assertNotIn(LANGUAGE,evidence(req)[1]["barriers"])
                role,_=evidence(req,verified=False)
                self.assertIsNone(triage("sample",role)[0])

    def test_baker_tilly_optional_clause_never_waives_independent_language(self):
        observed="possess strong communication (verbal and written) skills in English, with proficiency in Maltese considered an asset"
        for req in (observed+"; Maltese fluency required.",
                    observed+"\nFluent German required.",
                    observed+" but Maltese fluency is essential.",
                    observed.replace("considered an asset","required"),
                    observed.replace("considered an asset","not considered an asset"),
                    observed.replace("skills in English","skills in Maltese and English")):
            with self.subTest(req=req):
                self.assertIn(LANGUAGE,evidence(req)[1]["barriers"])
