import datetime as dt
import unittest
from scripts.aml339_schedule_watchdog import decide, TARGETS

NOW=dt.datetime(2026,11,25,1,20,tzinfo=dt.timezone.utc)
def run(mins,status="completed",branch="main",event="schedule"):
    return {"created_at":(NOW-dt.timedelta(minutes=mins)).isoformat(),"status":status,"head_branch":branch,"event":event}
class ScheduleWatchdogTests(unittest.TestCase):
    def test_growth_frozen(self):
        self.assertEqual(set(TARGETS), {"aml339_main18.yml"})
    def test_stale_and_missing(self):
        self.assertEqual(decide([run(300)],NOW,60),"dispatch")
        self.assertEqual(decide([],NOW,15),"dispatch")
    def test_active_run_never_duplicated(self):
        for s in ("queued","in_progress","requested","waiting","pending"):
            self.assertEqual(decide([run(90,s)],NOW,60),"in_flight")
    def test_recent_failed_attempt_throttled(self):
        self.assertEqual(decide([run(20)],NOW,60),"recent_attempt")
    def test_pr_cannot_suppress_recovery(self):
        self.assertEqual(decide([run(1,"in_progress","feature","pull_request")],NOW,60),"dispatch")
    def test_recent_publication_prevents_duplicate(self):
        self.assertEqual(decide([],NOW,60,(NOW-dt.timedelta(minutes=5)).isoformat()),"fresh_report")
    def test_reject_invalid_response(self):
        with self.assertRaises(ValueError):decide(None,NOW,60)

class DurableRecoveryTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.patch=patch
        self.name="aml339_main18.yml"
        self.revision="a"*40

    def test_historical_near_miss_uses_actual_reservation(self):
        from scripts.aml339_schedule_watchdog import durable_decision, timestamp
        now=timestamp("2026-12-17T09:37:38.589886+00:00")
        deadline=timestamp("2026-12-17T09:38:16.625954+00:00")
        latest={"head_branch":"main","event":"workflow_dispatch","status":"completed","created_at":"2026-12-17T08:37:48Z"}
        self.assertEqual(durable_decision([latest],now,60,deadline),("near_due",deadline))
        self.assertEqual(durable_decision([latest],deadline,60,deadline),("dispatch",deadline))

    def test_noop_scheduled_attempt_still_throttled(self):
        from scripts.aml339_schedule_watchdog import durable_decision, timestamp
        now=timestamp("2026-12-17T11:37:43.210497+00:00")
        deadline=timestamp("2026-12-17T11:36:50.507686+00:00")
        latest={"head_branch":"main","event":"schedule","status":"completed","created_at":"2026-12-17T10:37:51Z"}
        due=timestamp("2026-12-17T11:37:51Z")
        self.assertEqual(durable_decision([latest],now,60,deadline),("near_due",due))
        self.assertEqual(durable_decision([latest],due,60,deadline),("dispatch",due))

    def test_failed_attempt_does_not_get_earlier_retry(self):
        from scripts.aml339_schedule_watchdog import durable_decision
        self.assertEqual(durable_decision([run(20)],NOW,60,NOW-dt.timedelta(minutes=1))[0],"recent_attempt")
        self.assertNotEqual(durable_decision([run(90)],NOW,60,NOW+dt.timedelta(seconds=91))[0],"dispatch")

    def test_bounded_wait_rechecks_and_does_not_require_publication_age(self):
        from scripts.aml339_schedule_watchdog import recover
        from unittest.mock import Mock
        due=NOW+dt.timedelta(seconds=38)
        latest=[run(61)]
        sleep=Mock()
        clock=Mock(side_effect=[NOW,due])
        with self.patch("scripts.aml339_schedule_watchdog.api",side_effect=[{"workflow_runs":latest},{"workflow_runs":latest},None]) as api, self.patch("scripts.aml339_schedule_watchdog.repository_api",return_value={"object":{"sha":self.revision}}):
            r=recover(self.name,60,(NOW-dt.timedelta(minutes=53)).isoformat(),due,self.revision,"token",clock=clock,sleep=sleep)
        sleep.assert_called_once_with(38.0)
        self.assertEqual(r["decision"],"dispatch_accepted")
        self.assertEqual(api.call_count,3)
        api.assert_called_with(self.name+"/dispatches","token",{"ref":"main"})

    def test_fresh_inflight_or_revision_change_suppresses_dispatch(self):
        from scripts.aml339_schedule_watchdog import recover
        from unittest.mock import Mock
        due=NOW+dt.timedelta(seconds=30)
        for refreshed,revision,expected in (([run(1,"queued")],self.revision,"in_flight"),([run(61)],"b"*40,"main_changed_no_dispatch"),([run(1)],self.revision,"recent_attempt")):
            with self.subTest(expected=expected), self.patch("scripts.aml339_schedule_watchdog.api",side_effect=[{"workflow_runs":[run(61)]},{"workflow_runs":refreshed}]) as api, self.patch("scripts.aml339_schedule_watchdog.repository_api",return_value={"object":{"sha":revision}}):
                result=recover(self.name,60,None,due,self.revision,"token",clock=Mock(side_effect=[NOW,due]),sleep=Mock())
                self.assertEqual(result["decision"],expected)
                self.assertEqual(api.call_count,2)

    def test_no_wait_beyond_bound_or_early_wakeup(self):
        from scripts.aml339_schedule_watchdog import recover
        from unittest.mock import Mock
        for seconds,clock,expected,calls in ((91,[NOW],"durable_interval",1),(30,[NOW,NOW+dt.timedelta(seconds=1)],"near_due",2)):
            with self.subTest(seconds=seconds), self.patch("scripts.aml339_schedule_watchdog.api",return_value={"workflow_runs":[run(90)]}) as api:
                sleep=Mock()
                result=recover(self.name,60,None,NOW+dt.timedelta(seconds=seconds),self.revision,"token",clock=Mock(side_effect=clock),sleep=sleep)
                self.assertEqual(result["decision"],expected)
                self.assertEqual(api.call_count,calls)
                self.assertEqual(sleep.call_count,int(seconds<=90))

    def test_actual_durable_deadline_matches_production_gate(self):
        from scripts.aml339_schedule_watchdog import durable_deadline
        from scripts.aml339_scan_cadence import decide as admission
        from pathlib import Path
        import json
        now=dt.datetime.now(dt.timezone.utc)
        read=lambda p:json.loads(Path(p).read_text())
        d,_=admission(read("data/aml339_scan_cadence.json"),read("public/aml339/desktop.json"),read("data/aml339_greenhouse_schedule.json"),read("data/aml339_workday_schedule.json"),now,"1")
        self.assertEqual(durable_deadline(now).isoformat(),d["next_allowed_at"])
