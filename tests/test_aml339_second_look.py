import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"experiments"/"aml339"))
from scripts.aml339_second_look import review,render
from two_lane_alert_preview import role_template

class SecondLook(unittest.TestCase):
    def row(self,**evaluation):
        return ("example",role_template(evaluation=evaluation))
    def test_old_compatible(self):
        rows=review([self.row(publication_status="old")])
        self.assertEqual(len(rows),1)
        self.assertFalse(rows[0]["new_in_scan"])
    def test_known_date_uncertainty(self):
        self.assertEqual(len(review([self.row(publication_status="fresh",date_field="Greenhouse.first_published",original_posting_date="2026-12-11")])),1)
    def test_ambiguous_geography(self):
        self.assertEqual(len(review([self.row(geography="mixed_location_review")])),1)
    def test_practical_experience_review(self):
        self.assertEqual(len(review([self.row(barriers=["Experiencia práctica previa en funciones objetivo aparentemente requerida"])])),1)
    def test_hard_exclusions(self):
        for kwargs in ({"geography":"outside_scope"},{"geography":"excluded_barcelona"},{"application_verified":False},{"explicit_duties":[]},{"barriers":["Idioma adicional obligatorio no acreditado"]},{"publication_status":"future"}):
            self.assertEqual(review([self.row(**kwargs)]),[])
    def test_no_duplicates_with_alerts(self):
        self.assertEqual(review([self.row()]),[])
    def test_dedup(self):
        r=self.row(publication_status="old")
        self.assertEqual(len(review([r,r])),1)
    def test_html_escape(self):
        sid,r=self.row(publication_status="old")
        r["title"]="<script>alert(1)</script>"
        self.assertNotIn("<script>",render(review([(sid,r)])))
    def test_unsafe_link(self):
        sid,r=self.row(publication_status="old")
        r["url"]="https://user:password@example.org/job"
        self.assertEqual(review([(sid,r)]),[])

    def test_danske_certificate_issuer_not_language(self):
        from quality_audit import evaluate
        job={"title":"AML Officer","location":"Vilnius, Lithuania (Hybrid)","description":"""Responsibilities
Review sanctions screening alerts and investigate financial crime cases.
Requirements
For this position, it is mandatory to present criminal record certificate(s) issued by Lithuanian or foreign authorities to be eligible for hire. For more information, please refer to Hiring Process."""}
        self.assertNotIn("Idioma adicional obligatorio no acreditado",evaluate(job,True)["barriers"])
        job["description"]+=" Fluent Lithuanian is required."
        self.assertIn("Idioma adicional obligatorio no acreditado",evaluate(job,True)["barriers"])
