import datetime as dt
import unittest
from scripts.aml339_regulated_listings import parse_listing
from scripts import aml339_manual_review as m
NOW=dt.datetime(2026,12,11,tzinfo=dt.timezone.utc)
E="Amicorp"
PAGE="""<h2>The Americas</h2><a href="/careers/other-jd100/">AML Analyst JD100 - Miami (USA) - 01 Nov 2026</a><h2>Europe &amp; Middle East</h2><a href="/careers/aml-analyst-jd200/">AML Analyst JD200 - Ta Xbiex (Malta) - 01 Dec 2026</a><a href="/careers/group-compliance-jd201/">Group Compliance JD201 - Abu Dhabi (UAE) - 13 Nov 2026</a><p>Wherever you are, we’re always just a click away.</p><a href="/contact/">Contact</a>"""
class Amicorp(unittest.TestCase):
    def test_scoped(self):
        rows,n=parse_listing(E,PAGE,NOW)
        self.assertEqual((len(rows),n),(1,2))
        self.assertEqual(rows[0]["id"],"amicorp-200")
        self.assertEqual(rows[0]["requirements_status"],"not_available")
        self.assertFalse(m.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)["entries"][0]["application_verified"])
    def test_no_malta(self):
        self.assertEqual(parse_listing(E,PAGE.replace("Ta Xbiex (Malta)","London (UK)"),NOW),([],2))
    def test_wrong_id(self):
        with self.assertRaises(ValueError):parse_listing(E,PAGE.replace("JD200 -","JD201 -"),NOW)
    def test_missing_end(self):
        with self.assertRaises(ValueError):parse_listing(E,PAGE.replace("Wherever you are","Contact us"),NOW)
    def test_wrong_host(self):
        with self.assertRaises(ValueError):parse_listing(E,PAGE.replace('href="/careers/aml-analyst','href="https://other.example/careers/aml-analyst'),NOW)
    def test_alias(self):
        self.assertEqual(m.employer_key("Amicorp Malta Limited"),m.employer_key(E))
    def test_future(self):
        with self.assertRaises(ValueError):parse_listing(E,PAGE.replace("01 Dec 2026","01 Jan 2027"),NOW)
