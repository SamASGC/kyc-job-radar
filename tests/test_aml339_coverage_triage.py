import copy
import datetime as dt
import unittest
from scripts.aml339_coverage_triage import audit

NOW=dt.datetime(2026,12,12,1,tzinfo=dt.timezone.utc)
STAMP="2026-12-12T00:00:00+00:00"
CREATED="2026-12-11T23:59:00+00:00"
def fixture():
    g={"schema":"aml339_greenhouse_plan_v1","created_at":CREATED,
       "source_hosts":{"gh":"boards-api.greenhouse.io"},"allowed_sources":[],
       "deferred_sources":{"gh":"greenhouse_provider_cooldown"},"provider_pause_until":"2026-12-12T00:30:00+00:00",
       "window_minutes":60,"max_employers_per_window":1}
    w={"schema":"aml339_workday_plan_v1","created_at":CREATED,"source_hosts":{"wd":"x.wd1.myworkdayjobs.com"},
       "allowed_sources":{},"deferred_sources":{"wd":"workday_scheduled_deferred"},"provider_pause_until":None,
       "direct_polling_enabled":False,"access_review_required":True}
    s={"checked_at_utc":STAMP,"sources_expected":5,"sources_complete":1,"greenhouse_schedule":g,"workday_schedule":w}
    d=copy.deepcopy(s)
    d.update(schema="aml339_desktop_v1",sources=[
        {"id":"ok","status":"verified","reason":None},
        {"id":"gh","status":"failed","reason":"greenhouse_provider_cooldown"},
        {"id":"wd","status":"failed","reason":"workday_scheduled_deferred"},
        {"id":"payabl","status":"failed","reason":"payabl_scheduled_deferred"},
        {"id":"bad","status":"failed","reason":"detail_failed"}],jobs=[{"employer_id":"ok"}])
    return s,d,{"ok","gh","wd","payabl","bad","new"}

class Coverage(unittest.TestCase):
    def setUp(self):
        self.s,self.d,self.c=fixture()
    def report(self):
        return audit(self.s,self.d,self.c,NOW)
    def both(self,p,k,v):
        self.s[p][k]=copy.deepcopy(v)
        self.d[p][k]=copy.deepcopy(v)
    def test_exact_counts_and_registry_gap(self):
        r=self.report()
        self.assertEqual(r["counts"],{"verified":1,"greenhouse_provider_cooldown":1,"workday_scheduled_deferred":1,
                                       "payabl_scheduled_deferred":1,"unresolved_unverified":1})
        self.assertEqual(r["not_in_snapshot"],["new"])
        self.assertEqual(r["snapshot_age_minutes"],60)
        self.assertEqual(r["network_requests"],0)
    def test_expired_pause_still_historical(self):
        self.assertEqual(self.report()["counts"]["greenhouse_provider_cooldown"],1)
    def test_summary_disagreement(self):
        self.d["sources_complete"]=2
        with self.assertRaises(ValueError):self.report()
    def test_duplicate_roster(self):
        self.d["sources"][0]["id"]="bad"
        with self.assertRaises(ValueError):self.report()
    def test_unknown_roster(self):
        self.c.remove("bad")
        with self.assertRaises(ValueError):self.report()
    def test_unknown_status(self):
        self.d["sources"][4]["status"]="unknown"
        with self.assertRaises(ValueError):self.report()
    def test_contradictory_deferral(self):
        self.d["sources"][1]["reason"]="listing_failed"
        with self.assertRaises(ValueError):self.report()
    def test_unmatched_deferral_is_unresolved(self):
        self.d["sources"][4]["reason"]="greenhouse_provider_cooldown"
        self.assertEqual(self.report()["sources"]["bad"]["category"],"unresolved_unverified")
    def test_future_plan(self):
        self.both("greenhouse_schedule","created_at","2026-12-12T00:01:00+00:00")
        with self.assertRaises(ValueError):self.report()
    def test_overlapping_provider_plan(self):
        self.both("workday_schedule","source_hosts",{"wd":"x.wd1.myworkdayjobs.com","gh":"x.wd1.myworkdayjobs.com"})
        self.both("workday_schedule","deferred_sources",{"wd":"workday_scheduled_deferred","gh":"workday_scheduled_deferred"})
        with self.assertRaises(ValueError):self.report()
    def test_pause_no_reservation(self):
        self.both("greenhouse_schedule","allowed_sources",["gh"])
        self.both("greenhouse_schedule","deferred_sources",{})
        with self.assertRaises(ValueError):self.report()
    def test_suspended_workday_no_reservation(self):
        self.both("workday_schedule","allowed_sources",{"wd":"x.wd1.myworkdayjobs.com"})
        self.both("workday_schedule","deferred_sources",{})
        with self.assertRaises(ValueError):self.report()
    def test_job_from_failed_source(self):
        self.d["jobs"].append({"employer_id":"gh"})
        with self.assertRaises(ValueError):self.report()
    def test_verified_reason_conflict(self):
        self.d["sources"][0]["reason"]="listing_failed"
        with self.assertRaises(ValueError):self.report()
    def test_greenhouse_rotation_without_pause(self):
        self.both("greenhouse_schedule","provider_pause_until",None)
        self.both("greenhouse_schedule","deferred_sources",{"gh":"greenhouse_scheduled_deferred"})
        self.d["sources"][1]["reason"]="greenhouse_scheduled_deferred"
        self.assertEqual(self.report()["counts"]["greenhouse_scheduled_deferred"],1)

if __name__=="__main__":
    unittest.main()
