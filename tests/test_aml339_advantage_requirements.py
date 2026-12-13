"""Replay a real Wallester rejection and protect the independent hard gates."""
import ast
import datetime as dt
import re
import unittest
from pathlib import Path
from two_lane_alert_preview import triage

# Execute the actual evaluator and constants without importing HTTP adapters.
def load_evaluator():
    tree=ast.parse(Path("experiments/aml339/quality_audit.py").read_text())
    nodes=[n for n in tree.body if not isinstance(n,(ast.Import,ast.ImportFrom)) and not (isinstance(n,ast.If) and isinstance(n.test,ast.Compare))]
    def freshness(value,hours=72):
        return "undated" if not value else "fresh" if value=="fresh" else "old"
    ns={"re":re,"clean":lambda x: str(x or "").strip(),"plain":lambda x: str(x or ""),"freshness":freshness}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"<actual quality evaluator>", "exec"),ns)
    return ns["evaluate"]

evaluate=load_evaluator()
ADVANTAGE="Experience in AML investigations, transaction monitoring, fraud investigations, or financial crime operations is an advantage."
BARRIER="Experiencia práctica previa en funciones objetivo aparentemente requerida"

def evidence(requirement, date=None, verified=True, location="Tallinn, Estonia"):
    role={"title":"Senior AML Investigation Specialist","url":"https://wallester.bamboohr.com/careers/96","location":location,
          "description":"Responsibilities\nReview and investigate transaction monitoring alerts and suspicious transactions.\nInvestigate sanctions, PEP, and adverse media screening hits.\nRequirements\n"+requirement,
          "date":date,"date_field":"Greenhouse.first_published"}
    ev=evaluate(role,verified)
    role["evaluation"]=ev
    return role,ev

class AdvantageRequirementsTests(unittest.TestCase):
    def test_exact_observed_wallester_phrase(self):
        role,ev=evidence(ADVANTAGE)
        self.assertNotIn(BARRIER,ev["barriers"])
        self.assertIn("TM",ev["explicit_duties"])
        self.assertIn("PEP",ev["explicit_duties"])
        self.assertEqual(triage("wallester",role)[0]["lane"],"promising_date_unconfirmed")

    def test_old_post_stays_excluded(self):
        role,ev=evidence(ADVANTAGE,date="2026-10-08")
        self.assertNotIn(BARRIER,ev["barriers"])
        self.assertIsNone(triage("wallester",role)[0])

    def test_fresh_mandatory_prior_skill_stays_excluded(self):
        for req in (
            "Experience in transaction monitoring is required.",
            "Prior hands-on experience with PEP and sanctions screening required.",
            "Experience in transaction monitoring is required; experience in sanctions screening is an advantage.",
            "Experience in transaction monitoring is mandatory and experience in screening is an advantage.",
            ADVANTAGE+"\nExperience in sanctions screening is mandatory.",
        ):
            with self.subTest(req=req):
                self.assertIn(BARRIER,evidence(req,date="fresh")[1]["barriers"])

    def test_independent_hard_gates(self):
        for req in (
            ADVANTAGE+"\nFluent Estonian required.",
            ADVANTAGE+"\nAt least 5 years of experience in AML.",
        ):
            self.assertTrue(evidence(req)[1]["barriers"])
        self.assertIsNone(triage("wallester",evidence(ADVANTAGE,verified=False)[0])[0])
        self.assertIsNone(triage("wallester",evidence(ADVANTAGE,location="London")[0])[0])

    def test_no_general_advantage_bypass(self):
        for req in (
            "Experience in transaction monitoring is an advantage but hands-on experience in sanctions screening is required.",
            "Experience in transaction monitoring is an advantage; hands-on experience in screening.",
            "Experience in transaction monitoring is not an advantage.",
        ):
            self.assertIn(BARRIER,evidence(req)[1]["barriers"])
