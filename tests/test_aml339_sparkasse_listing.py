import datetime as dt
import unittest
from scripts.aml339_sparkasse_listing import listing_rows,reconcile

TODAY=dt.date(2026,12,12)
HEADER="<table><tr><th>Job Position</th><th>Date Posted</th><th>Location</th><th></th></tr>"
ROW='<tr><td>Finance Reporting Officer</td><td>10/11/2026</td><td>Malta</td><td><a href="/career/Finance-Reporting-Officer">View Role</a></td></tr>'
URL="https://sbm.bank/career/Finance-Reporting-Officer"

class SparkasseListingTests(unittest.TestCase):
    def parse(self,body=ROW):
        return listing_rows(HEADER+body+"</table>",TODAY)
    def test_explicit_listing_metadata(self):
        self.assertEqual(self.parse()[URL],{"title":"Finance Reporting Officer","listing_location":"Malta","listing_date_label":"2026-11-10"})
    def test_reconcile(self):
        job={"url":URL,"title":"Finance Reporting Officer","location":"","original_date":None,"application_verified":False}
        self.assertEqual(reconcile(self.parse(),[job]),[{**job,"location":"Malta"}])
        self.assertEqual(job["location"],"")
    def test_bad_rows(self):
        for row in ("",ROW+ROW,ROW.replace("Malta",""),ROW.replace("Malta","Luxembourg"),ROW.replace("10/11/2026","12/13/2026"),ROW.replace("10/11/2026","13/12/2026"),ROW.replace("/career/Finance","https://elsewhere.test/career/Finance"),ROW.replace("View Role","Apply"),ROW.replace('href="/career/Finance-Reporting-Officer"','href="/career/Finance-Reporting-Officer?x=1"')):
            with self.subTest(row=row),self.assertRaises(ValueError):self.parse(row)
    def test_bad_matches(self):
        job={"url":URL,"title":"Finance Reporting Officer","location":"Malta"}
        for jobs in ([],[job,job],[{**job,"title":"Other"}],[{**job,"location":"Spain"}],[{**job,"url":URL+"2"}]):
            with self.subTest(jobs=jobs),self.assertRaises(ValueError):reconcile(self.parse(),jobs)
    def test_ambiguous_table(self):
        with self.assertRaises(ValueError):
            listing_rows((HEADER+ROW+"</table>")*2,TODAY)
    def test_missing_header(self):
        with self.assertRaises(ValueError):
            listing_rows(HEADER.replace("Date Posted","Date")+ROW+"</table>",TODAY)
