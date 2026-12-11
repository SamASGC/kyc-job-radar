import datetime as dt
import unittest
from scripts import aml339_manual_discovery as d
from scripts import aml339_manual_review as m
NOW=dt.datetime(2026,12,11,tzinfo=dt.timezone.utc)
E="RSM Malta"
URL="https://rsm-malta-careers.talexio.com/jobs/92103/due-diligence-specialist"
LIST="""<p>Sort by Relevance</p><a href="/jobs/92103/due-diligence-specialist">Junior Due Diligence Specialist</a><a href="/jobs/99999/accountant">Accountant</a><p>Rows per page: 2</p><p>1–2 of 15</p><footer>Careers site powered by</footer>"""
DETAIL="""<h2>Junior Due Diligence Specialist</h2><p>Closing date 31/01/2027</p><p>Published on 29/09/2026</p><p>Malta</p><h2>Job Description</h2><p>Perform screening and transaction reviews.</p><p>Have over 1 year of professional experience.</p><p>English and ideally Maltese.</p>"""
class Talexio(unittest.TestCase):
    def test_partial_scope(self):
        rows,n=d.talexio_parser(E)(LIST,NOW,lambda url:DETAIL)
        self.assertEqual((len(rows),n),(1,2))
        self.assertIn("2 de 15",rows[0]["reason"])
        self.assertEqual(rows[0]["review_url"],URL)
        item=m.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)["entries"][0]
        self.assertFalse(item["application_verified"])
        self.assertIsNone(item["original_date"])
    def test_bad_range(self):
        with self.assertRaises(ValueError):d.talexio_parser(E)(LIST.replace("1–2 of 15","1–3 of 15"),NOW,lambda u:DETAIL)
    def test_missing_location(self):
        with self.assertRaises(ValueError):d.talexio_parser(E)(LIST,NOW,lambda u:DETAIL.replace("<p>Malta</p>","<p>Germany</p>"))
    def test_expired(self):
        self.assertEqual(d.talexio_parser(E)(LIST,NOW,lambda u:DETAIL.replace("31/01/2027","30/11/2026")),([],2))
    def test_language_barrier(self):
        self.assertEqual(d.talexio_parser(E)(LIST,NOW,lambda u:DETAIL.replace("ideally Maltese","fluent Maltese")),([],2))
    def test_wrong_tenant(self):
        rows,_=d.talexio_parser(E)(LIST,NOW,lambda u:DETAIL)
        rows[0]["review_url"]=URL.replace("rsm-malta-careers","finanzi")
        with self.assertRaises(ValueError):m.validate(rows[0])
    def test_aliases(self):
        self.assertEqual(m.employer_key("AgriBank plc"),m.employer_key("Lidion Bank"))
    def test_no_read_more_only(self):
        with self.assertRaises(ValueError):d.talexio_parser(E)(LIST.replace("Junior Due Diligence Specialist","Read More"),NOW,lambda u:DETAIL)
