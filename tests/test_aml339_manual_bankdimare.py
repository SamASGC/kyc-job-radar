import datetime as dt
import unittest
from scripts import aml339_manual_discovery as d
from scripts import aml339_manual_review as m
NOW=dt.datetime(2026,12,11,tzinfo=dt.timezone.utc)
URL="https://www.bankdimare.com/career/banking-operations-officer"
TITLE="Banking Operations Officer (Fluent in English)"
LIST='<h1>Careers at Bank DiMare</h1><a href="'+URL+'">'+TITLE+'</a><a href="/career/payments-officer">Payments Officer</a>'
DETAIL='<h1>'+TITLE+'</h1><p>Location</p><p>Msida, Malta</p><h3>Role & Responsibilities:</h3><p>Perform CDD and KYB reviews.</p><h3>Skills & Experience:</h3><p>Two years of KYC experience. English.</p>'
class BankDiMare(unittest.TestCase):
    def test_scoped(self):
        rows,n=d.bankdimare(LIST,NOW,lambda url:DETAIL)
        self.assertEqual((len(rows),n),(1,2))
        item=m.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)["entries"][0]
        self.assertFalse(item["application_verified"])
        self.assertIsNone(item["original_date"])
    def test_wrong_geography(self):
        with self.assertRaises(ValueError):d.bankdimare(LIST,NOW,lambda url:DETAIL.replace("Msida, Malta","Berlin, Germany"))
    def test_missing_requirements(self):
        with self.assertRaises(ValueError):d.bankdimare(LIST,NOW,lambda url:DETAIL.replace("Skills & Experience","Benefits"))
    def test_alias(self):
        self.assertEqual(m.employer_key("Bank DiMare Limited"),m.employer_key("Novum Bank Limited"))
    def test_wrong_link(self):
        rows,_=d.bankdimare(LIST,NOW,lambda url:DETAIL)
        rows[0]["review_url"]="https://novumbank.bamboohr.com/careers/1"
        with self.assertRaises(ValueError):m.validate(rows[0])
    def test_pagination(self):
        with self.assertRaises(ValueError):d.bankdimare(LIST+"<p>Load more</p>",NOW,lambda url:DETAIL)
