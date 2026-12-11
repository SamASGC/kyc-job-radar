import datetime as dt
import unittest
from scripts import aml339_regulated_listings as r
from scripts import aml339_manual_review as m
NOW=dt.datetime(2026,12,11,tzinfo=dt.timezone.utc)
F="<h2>Recently opened positions</h2><h3><a href='/file/1097'>AML Officer Malta</a></h3><h3><a href='/file/1135'>AML Analyst Prague</a></h3><h2>Are you interested? Let us know</h2>"
Z="<h2>We have 1 open position</h2><a href='/en/jobs/aml-officer'>AML Officer Malta</a>"
class Regulated(unittest.TestCase):
    def test_scoped(self):
        for employer,page,count in [("FCM Bank",F,2),("Zastrpay",Z,1)]:
            with self.subTest(employer=employer):
                rows,n=r.parse_listing(employer,page,NOW)
                self.assertEqual((len(rows),n),(1,count))
                result=m.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)["entries"][0]
                self.assertFalse(result["application_verified"])
                self.assertIsNone(result["original_date"])
    def test_fcm_location_missing(self):
        self.assertEqual(r.parse_listing("FCM Bank",F.replace("Officer Malta","Officer"),NOW),([],2))
    def test_za_count(self):
        with self.assertRaises(ValueError):r.parse_listing("Zastrpay",Z.replace("1 open position","2 open positions"),NOW)
    def test_fcm_missing_boundary(self):
        with self.assertRaises(ValueError):r.parse_listing("FCM Bank",F.replace("Are you interested? Let us know","Something else"),NOW)
    def test_fcm_wrong_link(self):
        with self.assertRaises(ValueError):r.parse_listing("FCM Bank",F.replace("/file/1097","https://example.com/file/1097"),NOW)
    def test_senior(self):
        self.assertEqual(r.parse_listing("Zastrpay",Z.replace("AML Officer","Senior AML Officer"),NOW),([],1))
    def test_pagination(self):
        with self.assertRaises(ValueError):r.parse_listing("FCM Bank",F.replace("</h3>","</h3><p>Load more</p>",1),NOW)
    def test_manual_link_validation(self):
        rows,_=r.parse_listing("FCM Bank",F,NOW)
        rows[0]["review_url"]="https://example.com/aml-officer"
        with self.assertRaises(ValueError):m.validate(rows[0])
    def test_employer_aliases(self):
        self.assertEqual(m.employer_key("C2D Payment Solutions Ltd"),m.employer_key("Zastrpay"))
        self.assertEqual(m.employer_key("FCM Bank Limited"),m.employer_key("FCM Bank"))
    def test_requirements_not_verified(self):
        rows,_=r.parse_listing("Zastrpay",Z,NOW)
        rows[0]["requirements_status"]="reviewed_with_gaps"
        with self.assertRaises(ValueError):m.validate(rows[0])
