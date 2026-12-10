import datetime as dt
import unittest
from scripts import aml339_manual_discovery as d
from scripts import aml339_manual_review as m
NOW=dt.datetime(2026,12,10,tzinfo=dt.timezone.utc)
URL="https://hub88.io/careers/legal-assistant/"
LIST='<a href="'+URL+'">View vacancy: Legal Assistant</a>'
DETAIL="<h1>Legal Assistant</h1><p>Location: Malta</p><p>Key Responsibilities</p><ul><li>KYC/KYB and UBO identification</li><li>Perform sanctions, PEP, and adverse media screenings.</li></ul><p>Key skills &amp; experience:</p><p>Background in law, compliance or similar</p><p>To apply please send your CV</p><h3>Other vacancy</h3>"
class Hub88(unittest.TestCase):
    def test_scoped(self):
        rows,n=d.hub88(LIST,NOW,lambda u:DETAIL)
        self.assertEqual((len(rows),n),(1,1))
        item=m.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)["entries"][0]
        self.assertFalse(item["application_verified"])
        self.assertIsNone(item["original_date"])
    def test_removed(self):
        self.assertEqual(d.hub88("",NOW,lambda u:self.fail()),([],0))
    def test_wrong_host(self):
        self.assertEqual(d.hub88(LIST.replace("hub88.io","example.com"),NOW,lambda u:self.fail()),([],0))
    def test_wrong_location(self):
        with self.assertRaises(ValueError):d.hub88(LIST,NOW,lambda u:DETAIL.replace("Malta","Estonia"))
    def test_missing_duties(self):
        with self.assertRaises(ValueError):d.hub88(LIST,NOW,lambda u:DETAIL.replace("sanctions","documentation"))
    def test_language_barrier(self):
        self.assertEqual(d.hub88(LIST,NOW,lambda u:DETAIL.replace("Background in law","Fluent Maltese required. Background in law")),([],1))
    def test_closed(self):
        self.assertEqual(d.hub88(LIST,NOW,lambda u:DETAIL.replace("Location: Malta","Location: Malta. Applications closed.")),([],1))
    def test_link_validation(self):
        rows,_=d.hub88(LIST,NOW,lambda u:DETAIL)
        rows[0]["review_url"]="https://hub88.io/careers/"
        with self.assertRaises(ValueError):m.validate(rows[0])
