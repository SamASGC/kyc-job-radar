"""Replay archived Ramp, Paynovate and Ganado excerpts without provider access."""
import unittest
from test_aml339_advantage_requirements import evaluate, BARRIER
from two_lane_alert_preview import triage

RAMP="Carry out first-line (1LoD) KYB reviews of business customers onboarding with Ramp's Swedish payment institution: company verification, beneficial ownership, sanctions/PEP/adverse-media screening, and risk assessment"
PAYNOVATE="Demonstrates a strong understanding of AML/KYC fundamentals, including UBO identification, PEP and sanctions screening, adverse media analysis, and risk-based decision-making."
GANADO="Knowledge of AML/CFT obligations, sanctions screening, and regulatory requirements will be considered an asset."

def job(description,location="Madrid, Spain",date=None,verified=True,title="Operations Specialist"):
    row={"title":title,"description":description,"location":location,"date":date,
         "date_field":"Greenhouse.first_published","url":"https://careers.example.org/jobs/123456"}
    row["evaluation"]=evaluate(row,verified)
    return row

class AMLVocabularyTests(unittest.TestCase):
    def test_exact_ramp_phrase_has_adverse_media_but_stays_outside_scope(self):
        row=job("Responsibilities\n"+RAMP+"\nRequirements\nExperience in KYB.",
                location="Stockholm, Sweden",date="2026-10-26",title="KYB/AML Analyst, Sweden")
        self.assertTrue({"CDD/EDD/KYB","PEP","Sanctions screening","Adverse media"}<=set(row["evaluation"]["explicit_duties"]))
        self.assertIsNone(triage("sample",row)[0])

    def test_explicit_hyphen_variants_in_real_duties(self):
        for phrase in ("adverse-media","adverse‑media","adverse media","negative-news","negative media"):
            with self.subTest(phrase=phrase):
                row=job("Responsibilities\nReview "+phrase+" screening alerts.\nDocument the outcome of each review and maintain accurate records for the compliance team.\nRequirements\nExperience in KYB.",date="fresh")
                self.assertIn("Adverse media",row["evaluation"]["explicit_duties"])
                self.assertEqual(triage("sample",row)[0]["lane"],"confirmed_recent")

    def test_requirement_variant_does_not_weaken_barrier(self):
        row=job("Responsibilities\nReview KYC cases.\nRequirements\nPrior hands-on experience with negative-news analysis required.")
        self.assertIn(BARRIER,row["evaluation"]["barriers"])
        self.assertNotIn("Adverse media",row["evaluation"]["explicit_duties"])
        self.assertIsNone(triage("sample",row)[0])

    def test_observed_qualification_phrases_do_not_become_duties(self):
        for phrase in (PAYNOVATE,GANADO):
            row=job("Responsibilities\nReconcile payment balances.\n"+phrase)
            ev=row["evaluation"]
            self.assertFalse(ev["explicit_duties"])
            self.assertFalse(evaluate.__globals__["description_candidate"](row))
            self.assertIsNone(triage("sample",row)[0])
            self.assertTrue(ev["functions"])

    def test_qualification_line_does_not_erase_following_real_duty(self):
        row=job("Responsibilities\n"+GANADO+"\nReview PEP alerts.\nRequirements\nExperience in KYC.")
        self.assertEqual(row["evaluation"]["explicit_duties"],["PEP"])
        self.assertIsNotNone(triage("sample",row)[0])

    def test_optional_requirements_and_generic_screening_not_promoted(self):
        for desc in ("Responsibilities\nReconcile payment balances.\nRequirements\nKnowledge of adverse-media screening.",
                     "Responsibilities\nReconcile payment balances.\nNice to have\nKnowledge of negative-news screening.",
                     "Responsibilities\nScreen job applicants and conduct name screening.",
                     "Responsibilities\nReview customer feedback and conduct watchlist screening."):
            row=job(desc)
            self.assertFalse(row["evaluation"]["explicit_duties"])
            self.assertIsNone(triage("sample",row)[0])

    def test_other_admission_gates_unchanged(self):
        desc="Responsibilities\nReview adverse-media alerts.\nRequirements\nExperience in KYC."
        for row in (job(desc,verified=False),job(desc,location="London, UK"),
                     job(desc,date="2026-10-26"),job(desc+"\nFluent German required.")):
            self.assertIsNone(triage("sample",row)[0])
