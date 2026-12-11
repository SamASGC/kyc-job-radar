import datetime as dt
import unittest
from scripts import aml339_manual_discovery as d
from scripts import aml339_manual_review as m

NOW=dt.datetime(2026,12,11,tzinfo=dt.timezone.utc)
LINK="https://www.linkedin.com/jobs/view/4487736204/"
CARD='<a href="'+LINK+'">Transaction Monitoring Analyst <span>Compliance</span><span>Vilnius, Lithuania</span><span>Full-time</span></a>'
PAGE='<p>DiPocket, a Rain company</p><h2>Open roles</h2>'+CARD

class DiPocket(unittest.TestCase):
    def test_scoped(self):
        rows,n=d.dipocket(PAGE,NOW)
        self.assertEqual((len(rows),n),(1,1))
        item=m.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)["entries"][0]
        self.assertFalse(item["application_verified"])
        self.assertIsNone(item["original_date"])
        self.assertEqual(item["review_url"],LINK)
    def test_group_duplicate(self):
        rows,_=d.dipocket(PAGE,NOW)
        self.assertEqual(m.select({"schema":"aml339_manual_review_input_v1","entries":rows},verified_roles=[{"employer_id":"rain","title":"Transaction Monitoring Analyst"}],now=NOW)["entries"],[])
    def test_senior(self):
        self.assertEqual(d.dipocket(PAGE.replace("Transaction Monitoring Analyst","Senior Transaction Monitoring Analyst"),NOW),([],1))
    def test_wrong_geography(self):
        self.assertEqual(d.dipocket(PAGE.replace("Vilnius, Lithuania","Warsaw, Poland"),NOW),([],1))
    def test_wrong_host(self):
        with self.assertRaises(ValueError):d.dipocket(PAGE.replace("www.linkedin.com","example.com"),NOW)
    def test_identity(self):
        with self.assertRaises(ValueError):d.dipocket(PAGE.replace("Rain","Unknown"),NOW)
    def test_empty(self):
        self.assertEqual(d.dipocket('<p>DiPocket, Rain</p><h2>Open roles</h2><p>No open roles</p>',NOW),([],0))
    def test_unknown_empty(self):
        with self.assertRaises(ValueError):d.dipocket('<p>DiPocket, Rain</p><h2>Open roles</h2>',NOW)
    def test_wrong_review_link(self):
        rows,_=d.dipocket(PAGE,NOW)
        rows[0]["review_url"]="https://dipocket.org/careers"
        with self.assertRaises(ValueError):m.validate(rows[0])
    def test_conflicting_card(self):
        with self.assertRaises(ValueError):d.dipocket(PAGE+CARD.replace("Transaction Monitoring","AML"),NOW)
