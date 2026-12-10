import datetime as dt
import unittest
from scripts.aml339_manual_discovery import inline_professional
from scripts import aml339_manual_review as manual

NOW=dt.datetime(2026,12,10,tzinfo=dt.timezone.utc)
ZER="<h1>Careers</h1><h2>Client Services Executive</h2><p>CDD AML and investigating hits from sanctions screening and adverse media. Malta Business Registry.</p><p>Required Qualifications and Experience</p><p>Excellent English. Degree advantageous.</p><h2>Junior Lawyer</h2><h5>Contact Us</h5><p>Valletta, Malta</p>"
GVZH="<h2>Compliance Administrator | Malta</h2><h3>Job duties</h3><p>Carrying out screening on clients, CDD and SoF.</p><h3>Qualifications and Experience</h3><p>Previous experience. English.</p><h2>Corporate Services Executive | Malta</h2>"

class InlineProfessionalTests(unittest.TestCase):
    def test_exact_operational_zerafa(self):
        rows,n=inline_professional(ZER,NOW,"Zerafa")
        self.assertEqual(n,1)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["location"],"Malta")
        payload=manual.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)
        self.assertFalse(payload["entries"][0]["application_verified"])
        self.assertIsNone(payload["entries"][0]["original_date"])
    def test_gvzh_manual_only(self):
        rows,n=inline_professional(GVZH,NOW,"GVZH")
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["source_url"],rows[0]["review_url"])
        self.assertEqual(manual.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW+dt.timedelta(hours=72))["entries"],[])
    def test_missing_role_boundary(self):
        with self.assertRaises(ValueError):
            inline_professional(ZER.replace("<h2>Junior Lawyer</h2>",""),NOW,"Zerafa")
    def test_new_mandatory_language(self):
        rows,n=inline_professional(GVZH.replace("English.","Fluent Maltese required. English."),NOW,"GVZH")
        self.assertEqual(rows,[])
    def test_missing_duty_rejected(self):
        with self.assertRaises(ValueError):
            inline_professional(GVZH.replace("Carrying out screening","Filing documents"),NOW,"GVZH")
    def test_no_role_if_closed(self):
        rows,n=inline_professional(GVZH.replace("Previous experience.","Applications closed. Previous experience."),NOW,"GVZH")
        self.assertEqual(rows,[])
    def test_duplicate_heading_rejected(self):
        with self.assertRaises(ValueError):
            inline_professional(GVZH+GVZH,NOW,"GVZH")
