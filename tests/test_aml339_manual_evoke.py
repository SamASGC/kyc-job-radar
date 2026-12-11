import datetime as dt
import unittest
from scripts import aml339_manual_discovery as d
from scripts import aml339_manual_review as m
NOW=dt.datetime(2026,12,11,tzinfo=dt.timezone.utc)
URL="https://careers.evokeplc.com/en/jobs/42111/aml-officer-row/"
LIST='<h2>Open roles in Malta</h2><a href="'+URL+'">AML Officer ROW</a>'
DETAIL="""<h1>AML Officer ROW</h1><p><a href="/en/locations/malta/">Malta</a></p><h2>The Role</h2><p>Investigations of source of wealth and source of funds.</p><p>To apply demonstrate the following characteristics:</p><p>English, 1 year AML experience.</p><p>What we offer:</p><p>Benefits</p><h2>Additional Details</h2>"""
class Evoke(unittest.TestCase):
    def test_scoped(self):
        rows,n=d.evoke_malta(LIST,NOW,lambda url:DETAIL)
        self.assertEqual((len(rows),n),(1,1))
        item=m.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)["entries"][0]
        self.assertFalse(item["application_verified"])
        self.assertIsNone(item["original_date"])
    def test_required_italian(self):
        self.assertEqual(d.evoke_malta(LIST,NOW,lambda u:DETAIL.replace("English,","Native Italian and English,")),([],1))
    def test_other_country(self):
        with self.assertRaises(ValueError):d.evoke_malta(LIST,NOW,lambda u:DETAIL.replace("Malta","Spain"))
    def test_footer_location_not_enough(self):
        fake=DETAIL.replace('<a href="/en/locations/malta/">Malta</a>','Malta')+'<a href="/en/locations/malta/">Malta</a>'
        with self.assertRaises(ValueError):d.evoke_malta(LIST,NOW,lambda u:fake)
    def test_removed(self):
        self.assertEqual(d.evoke_malta("<h2>Open roles in Malta</h2>",NOW,lambda u:self.fail()),([],0))
    def test_missing_duties(self):
        with self.assertRaises(ValueError):d.evoke_malta(LIST,NOW,lambda u:DETAIL.replace("source of funds","documents"))
    def test_wrong_link(self):
        rows,_=d.evoke_malta(LIST,NOW,lambda u:DETAIL)
        rows[0]["review_url"]="https://example.com/job"
        with self.assertRaises(ValueError):m.validate(rows[0])
    def test_closed(self):
        self.assertEqual(d.evoke_malta(LIST,NOW,lambda u:DETAIL.replace("Benefits","Applications closed")),([],1))
