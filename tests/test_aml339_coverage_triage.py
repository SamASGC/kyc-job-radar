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

    def test_nasdaq_qualification_is_not_second_production_source(self):
        self.both("greenhouse_schedule","provider_pause_until",None)
        self.both("greenhouse_schedule","source_hosts",{"gh":"boards-api.greenhouse.io","nasdaq":"boards-api.greenhouse.io"})
        self.both("greenhouse_schedule","allowed_sources",["nasdaq"])
        self.both("greenhouse_schedule","deferred_sources",{"gh":"greenhouse_scheduled_deferred"})
        self.both("greenhouse_schedule","qualification_only_sources",["nasdaq"])
        self.both("workday_schedule","source_hosts",{"wd":"x.wd1.myworkdayjobs.com","nasdaq":"nasdaq.wd1.myworkdayjobs.com"})
        self.both("workday_schedule","deferred_sources",{"wd":"workday_scheduled_deferred","nasdaq":"workday_scheduled_deferred"})
        self.d["sources"][1]["reason"]="greenhouse_scheduled_deferred"
        self.d["sources"].append({"id":"nasdaq","status":"failed","reason":"workday_scheduled_deferred"})
        self.s["sources_expected"]=self.d["sources_expected"]=6
        self.c.add("nasdaq")
        r=self.report()
        self.assertEqual(r["greenhouse_inventory"],1)
        self.assertEqual(r["greenhouse_qualification_only"],["nasdaq"])
        self.assertEqual(r["counts"]["workday_scheduled_deferred"],2)

    def test_historical_daily_label_without_plan_is_not_proof(self):
        self.d["sources"][4]["reason"]="promoted_scheduled_deferred"
        r=self.report()
        self.assertFalse(r["daily_reservation_plan_published"])
        self.assertEqual(r["counts"]["daily_deferral_without_published_plan"],1)

    def test_daily_plan_partition_and_cadence(self):
        plan={"schema":"aml339_promoted_plan_v1","created_at":CREATED,"run_id":"123",
              "previous_reserved":{"bad":"2026-12-11T12:00:00+00:00"},
              "allowed_sources":[],"deferred_sources":{"bad":"promoted_scheduled_deferred"},
              "minimum_interval_hours":24}
        self.s["promoted_schedule"]=copy.deepcopy(plan)
        self.d["promoted_schedule"]=copy.deepcopy(plan)
        self.d["sources"][4]["reason"]="promoted_scheduled_deferred"
        self.assertEqual(self.report()["counts"]["promoted_scheduled_deferred"],1)
        for obj in (self.s,self.d):
            obj["promoted_schedule"]["previous_reserved"]["bad"]="2026-12-10T12:00:00+00:00"
        with self.assertRaises(ValueError):self.report()

    def admission_fixture(self,event="workflow_dispatch",schedule="",reserved=False):
        admitted="2026-12-11T23:58:00+00:00"
        plan={"schema":"aml339_promoted_plan_v1","created_at":CREATED,"run_id":"123",
              "previous_reserved":{},"allowed_sources":[],"deferred_sources":{},
              "minimum_interval_hours":24}
        receipt={"schema":"aml339_scan_admission_v1","event":event,"schedule":schedule,
                 "run_id":"123","admitted_at":admitted,
                 "next_allowed_at_before_admission":"2026-12-11T22:58:00+00:00",
                 "last_payabl_reserved_before":"2026-12-09T00:00:00+00:00",
                 "payabl_reserved":reserved,"payabl_reason":"reserved" if reserved else "manual_dispatch",
                 "minimum_full_scan_minutes":60,"minimum_payabl_hours":24}
        for obj in (self.s,self.d):
            obj["promoted_schedule"]=copy.deepcopy(plan)
            obj["scan_admission"]=copy.deepcopy(receipt)
        return receipt

    def test_published_manual_admission_matches_payabl(self):
        self.admission_fixture()
        r=self.report()
        self.assertTrue(r["scan_admission_published"])
        self.assertEqual(r["payabl_reservation_reason"],"manual_dispatch")
        self.d["sources"][3]["reason"]="listing_failed"
        with self.assertRaises(ValueError):self.report()

    def test_published_daily_reservation_does_not_prove_access(self):
        self.admission_fixture("schedule","23 7 * * *",True)
        self.d["sources"][3]["reason"]="incomplete_or_rate_limited_source"
        r=self.report()
        self.assertEqual(r["payabl_reservation_reason"],"reserved")
        self.assertEqual(r["sources"]["payabl"]["category"],"unresolved_unverified")

    def test_admission_summary_and_daily_plan_binding(self):
        self.admission_fixture()
        self.d["scan_admission"]["run_id"]="999"
        with self.assertRaises(ValueError):self.report()
        self.s["scan_admission"]["run_id"]="999"
        with self.assertRaises(ValueError):self.report()
        self.s["scan_admission"]["run_id"]=self.d["scan_admission"]["run_id"]="123"
        self.s["scan_admission"]["admitted_at"]=self.d["scan_admission"]["admitted_at"]=STAMP
        with self.assertRaises(ValueError):self.report()

    def test_missing_historical_admission_remains_unknown(self):
        r=self.report()
        self.assertFalse(r["scan_admission_published"])
        self.assertIsNone(r["payabl_reservation_reason"])

if __name__=="__main__":
    unittest.main()
