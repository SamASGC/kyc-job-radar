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

    def test_priority_uses_primary_duties_before_secondary_count(self):
        sid,a=self.row(publication_status="old",functions=["SoF"],explicit_duties=["SoF"])
        sid,b=self.row(publication_status="old",functions=["TM","SAR/STR","Financial crime investigations"],
                       explicit_duties=["TM","SAR/STR","Financial crime investigations"])
        a["title"]="Source of Funds Analyst";a["url"]="https://example.org/jobs/111"
        b["title"]="Financial Crime Investigator";b["url"]="https://example.org/jobs/222"
        rows=review([(sid,b),(sid,a)])
        self.assertEqual([r["career_priority"] for r in rows],["A","B"])
        self.assertIn("Prioridad profesional A",render(rows))
        self.assertFalse(any(r["new_in_scan"] for r in rows))

    def test_title_drift_does_not_duplicate_a_primary_listing(self):
        sid,old=self.row(publication_status="old")
        _,live=self.row()
        old["url"]=live["url"]="https://example.org/jobs/123456"
        old["title"]="AML Analyst";live["title"]="AML Analyst - updated title"
        self.assertEqual(review([(sid,old),(sid,live)]),[])
        self.assertEqual(review([(sid,live),(sid,old)]),[])
        _,old2=self.row(publication_status="old")
        old2["url"]=old["url"];old2["title"]="AML Analyst - corrected title"
        self.assertEqual(len(review([(sid,old),(sid,old2)])),1)
        # Shared general careers URLs still preserve genuinely distinct roles.
        old["url"]=old2["url"]="https://example.org/careers"
        self.assertEqual(len(review([(sid,old),(sid,old2)])),2)
