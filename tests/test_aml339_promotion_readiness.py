import datetime as dt
import unittest
from scripts.aml339_promotion_readiness import CANDIDATES,plan,stamp
from scripts.aml339_research_preflight import Index

class PromotionReadinessTests(unittest.TestCase):
    def setUp(self):
        self.rows=[{"id":k,"name":v[0],"manual_name":v[0],"careers_url":v[1],"route":v[2]} for k,v in CANDIDATES.items()]
        self.urls={v[0]:v[1] for v in CANDIDATES.values()}
        self.index=Index()
        for name,url in self.urls.items():self.index.add({"name":name,"careers_url":url},"manual","registry")
        self.manual={"schema":"aml339_manual_review_input_v1","source_status":{name:{"attempted_at":"2026-12-11T10:36:31+00:00"} for name in self.urls}}
    def run_plan(self,t="2026-12-12T10:36:31+00:00",pauses=None):
        return plan(self.rows,self.manual,pauses or {},self.index,stamp(t),self.urls)
    def test_before_window(self):
        r=self.run_plan("2026-12-12T10:36:30+00:00")
        self.assertTrue(all(x["status"]=="minimum_24h_interval" for x in r["results"]))
    def test_at_window_not_permission(self):
        r=self.run_plan()
        self.assertTrue(all(x["status"]=="requires_fresh_live_qualification" and not x["network_authorised"] and not x["admitted"] for x in r["results"]))
        self.assertEqual(r["admissions"],0)
    def test_active_pause(self):
        r=self.run_plan(pauses={"vcfc.recruitee.com":{"until":"2026-12-12T12:00:00+00:00","status":429}})
        self.assertEqual(r["results"][0]["status"],"active_host_pause")
    def test_new_observer_attempt(self):
        self.manual["source_status"]["VCFC"]["attempted_at"]="2026-12-12T10:00:00+00:00"
        self.assertEqual(self.run_plan()["results"][0]["status"],"minimum_24h_interval")
    def test_active_duplicate(self):
        self.index.add({"id":"external-vcfc"},"active","registry")
        self.assertEqual(self.run_plan()["results"][0]["status"],"already_primary")
    def test_missing_timestamp(self):
        self.manual["source_status"]["VCFC"]={}
        self.assertEqual(self.run_plan()["results"][0]["status"],"missing_observation_timestamp")
    def test_future_timestamp(self):
        self.manual["source_status"]["VCFC"]["attempted_at"]="2026-12-13T10:00:00+00:00"
        with self.assertRaises(ValueError):self.run_plan()
    def test_changed_route(self):
        self.rows[0]["route"]=["recruitee","other.recruitee.com","other"]
        with self.assertRaises(ValueError):self.run_plan()
    def test_missing_complementary_identity(self):
        del self.urls["VCFC"]
        self.assertEqual(self.run_plan()["results"][0]["status"],"complementary_identity_not_established")
    def test_wrong_roster(self):
        self.rows.pop()
        with self.assertRaises(ValueError):self.run_plan()

    def test_existing_failed_qualification_does_not_authorise_retry(self):
        state=self.manual["source_status"]["May Business Consulting"]
        state["qualification"]={"source_id":"external-may-business-consulting",
            "checked_at_utc":"2026-12-11T10:38:00+00:00","verified":False,"admitted":False,
            "access_review_required":False,"error":"ValueError: Teamtailor sitemap marker absent"}
        row=next(x for x in self.run_plan()["results"] if x["manual_name"]=="May Business Consulting")
        self.assertEqual(row["status"],"qualification_failed_review_required")
        self.assertFalse(row["network_authorised"])
        state["qualification"]["verified"]=True
        self.assertEqual(next(x for x in self.run_plan()["results"] if x["manual_name"]=="May Business Consulting")["status"],"qualification_verified_pending_reviewed_admission")
        state["qualification"]["access_review_required"]=True
        self.assertEqual(next(x for x in self.run_plan()["results"] if x["manual_name"]=="May Business Consulting")["status"],"qualification_access_review_required")
        state["qualification"]["source_id"]="wrong"
        self.assertEqual(next(x for x in self.run_plan()["results"] if x["manual_name"]=="May Business Consulting")["status"],"invalid_qualification_receipt_review_required")

    def test_observer_access_review_remains_held_after_interval(self):
        self.manual["source_status"]["VCFC"]["state"]="access_review_required"
        self.assertEqual(self.run_plan()["results"][0]["status"],"observer_access_review_required")
