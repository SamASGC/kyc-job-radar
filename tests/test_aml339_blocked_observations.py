import copy
import json
import unittest
from pathlib import Path
from scripts import aml339_blocked_observations as blocked

CHECKED="2026-12-12T14:00:00+00:00"
DEFERRED="workday_scheduled_deferred"
class BlockedObservationsTests(unittest.TestCase):
    def setUp(self):
        self.doc=json.loads(Path("data/aml339_blocked_observations.json").read_text())
        self.manifest={"verified_source_ids":[],"missing_or_failed_expansion":{"western-union":DEFERRED},
           "workday_schedule":{"direct_polling_enabled":False,"deferred_sources":{"western-union":DEFERRED}}}
    def select(self,checked=CHECKED,roles=()):
        return blocked.select(self.doc,self.manifest,checked,roles)
    def test_two_manual_only(self):
        rows=self.select()
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]["requisition_id"],"JR0132564")
        self.assertTrue(all(not r["application_verified"] and not r["new_in_scan"] for r in rows))
        self.assertIn("no se suman a la cobertura",blocked.render(rows))
    def test_no_future_or_expired(self):
        self.assertEqual(self.select("2026-12-12T12:46:13+00:00"),[])
        self.assertEqual(self.select("2026-12-15T13:51:21+00:00"),[])
    def test_no_verified_duplicate(self):
        self.assertEqual(len(self.select(roles=[{"url":self.doc["observations"][0]["url"]}])),1)
        self.manifest["verified_source_ids"]=["western-union"]
        self.assertEqual(self.select(),[])
    def test_requires_exact_suspension(self):
        self.manifest["workday_schedule"]["direct_polling_enabled"]=True
        self.assertEqual(self.select(),[])
        self.manifest["workday_schedule"]["direct_polling_enabled"]=False
        self.manifest["missing_or_failed_expansion"]={}
        self.assertEqual(self.select(),[])
    def test_rejects_bad_identity_url_and_dates(self):
        original=copy.deepcopy(self.doc)
        for key,value in [("source_id","new-employer"),("url","https://careers.westernunion.com.example/job-details/12/role/"),("listed_posted_date","2026-12-13"),("estimated_end_date","2026-12-01"),("location","Barcelona, Spain")]:
            self.doc=copy.deepcopy(original)
            self.doc["observations"][0][key]=value
            with self.assertRaises(ValueError):self.select()
        self.doc=copy.deepcopy(original)
        self.doc["observations"].append(copy.deepcopy(self.doc["observations"][0]))
        with self.assertRaises(ValueError):self.select()
    def test_escape_manual_note(self):
        self.doc["observations"][0]["note"]="<script>alert(1)</script>"
        page=blocked.render(self.select())
        self.assertNotIn("<script>",page)
        self.assertIn("&lt;script&gt;",page)

    def test_guidehouse_scope_unknown_deadline_and_expiry(self):
        self.manifest["missing_or_failed_expansion"]["guidehouse"]=DEFERRED
        self.manifest["workday_schedule"]["deferred_sources"]["guidehouse"]=DEFERRED
        rows=self.select("2026-12-14T21:05:00+00:00")
        gh=[r for r in rows if r["source_id"]=="guidehouse"]
        self.assertEqual({r["requisition_id"] for r in gh},{"47428","47108"})
        self.assertTrue(all(r["estimated_end_date"] is None and not r["application_verified"] and not r["new_in_scan"] for r in gh))
        self.assertIn("Guidehouse",blocked.render(gh))
        self.assertIn("Cierre estimado: no indicado",blocked.render(gh))
        self.assertEqual(self.select("2026-12-17T21:04:29+00:00"),[])
        self.manifest["verified_source_ids"]=["guidehouse"]
        self.assertFalse(any(r["source_id"]=="guidehouse" for r in self.select("2026-12-14T21:05:00+00:00")))
    def test_guidehouse_exact_requisition_and_link_required(self):
        gh=next(r for r in self.doc["observations"] if r["source_id"]=="guidehouse")
        gh["requisition_id"]="99999"
        with self.assertRaises(ValueError):self.select()
    def test_western_union_still_requires_end_date(self):
        self.doc["observations"][0]["estimated_end_date"]=None
        with self.assertRaises(ValueError):self.select()
