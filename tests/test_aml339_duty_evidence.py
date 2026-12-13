"""Offline heading interoperability and non-admitting diagnostic regression."""
import unittest
from test_aml339_advantage_requirements import evaluate
from two_lane_alert_preview import triage
from scripts.aml339_second_look import review

def job(description, title="Operations Specialist", location="Madrid, Spain", verified=True, date=None):
    row={"title":title,"url":"https://careers.example.org/jobs/123456","location":location,
         "description":description,"date":date,"date_field":"Greenhouse.first_published"}
    row["evaluation"]=evaluate(row,verified)
    return row

class DutyEvidenceTests(unittest.TestCase):
    def test_existing_personio_fixture_heading_is_understood(self):
        # The localized Personio parser test preserves this heading and
        # sentence. This is a synthetic interoperability replay, not an
        # assertion about Novicap's current vacancy.
        row=job("Tus tareas\nRevisar documentación de clientes y realizar comprobaciones KYC.\nTu perfil\nExperience in payments operations.\nSe valorará\nKnowledge of sanctions screening.")
        ev=row["evaluation"]
        self.assertIn("CDD/EDD/KYB",ev["explicit_duties"])
        self.assertNotIn("Sanctions screening",ev["explicit_duties"])
        self.assertTrue(evaluate.__globals__["description_candidate"](row))
        self.assertEqual(triage("sample",row)[0]["lane"],"promising_date_unconfirmed")

    def test_profile_and_optional_headings_are_not_duties(self):
        for heading in ("Tu perfil","Tus requisitos","Se valorará","Lo que ofrecemos"):
            row=job("Tus tareas\nReconcile payment balances.\n"+heading+"\nReview transaction monitoring alerts and sanctions screening cases.")
            self.assertFalse(row["evaluation"]["explicit_duties"],heading)
            self.assertFalse(evaluate.__globals__["description_candidate"](row),heading)
            self.assertIsNone(triage("sample",row)[0])

    def test_mandatory_profile_requirement_still_blocks(self):
        row=job("Tus tareas\nRevisar expedientes KYC.\nTu perfil\nFluent German required.")
        self.assertIn("Idioma adicional obligatorio no acreditado",row["evaluation"]["barriers"])
        self.assertIsNone(triage("sample",row)[0])

    def test_unknown_heading_diagnostic_does_not_infer_duty(self):
        row=job("Scope of the position\nReview PEP and sanctions screening alerts.\nAdditional information about the position.")
        ev=row["evaluation"]
        self.assertFalse(ev["explicit_duties"])
        d=ev["missing_duty_diagnostics"]
        self.assertEqual(d[0]["section"],"unknown")
        self.assertEqual(d[0]["previous_short_line"],"Scope of the position")
        self.assertTrue(d[0]["action_word"])
        self.assertEqual(d[0]["skills"],["PEP","Sanctions screening"])
        self.assertIsNone(triage("sample",row)[0])
        self.assertEqual(review([("sample",row)]),[])

    def test_diagnostics_are_bounded_and_do_not_waive_other_gates(self):
        desc="Requirements\n"+"\n".join("Knowledge of sanctions screening "+str(i)+" "+("x"*300) for i in range(12))
        row=job(desc)
        d=row["evaluation"]["missing_duty_diagnostics"]
        self.assertEqual(len(d),6)
        self.assertTrue(all(x["section"]=="requirements" and len(x["text"])<=230 for x in d))
        self.assertIsNone(triage("sample",row)[0])
        for rejected in (job(desc,verified=False),job(desc,location="London, UK"),
                         job(desc+"\nFluent German required.")):
            self.assertEqual(rejected["evaluation"]["missing_duty_diagnostics"],[])

    def test_diagnostic_fields_not_exposed_in_admitted_item(self):
        row=job("Responsibilities\nReview KYC cases.\nRequirements\nKnowledge of PEP and sanctions screening.")
        ev=row["evaluation"]
        self.assertTrue(ev["missing_duty_diagnostics"])
        item,err=triage("sample",row)
        self.assertIsNone(err)
        self.assertNotIn("missing_duty_diagnostics",item)
        self.assertEqual(item["confirmed_job_duties"],["CDD/EDD/KYB"])
