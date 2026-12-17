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

class ProvenNoopRecoveryTests(unittest.TestCase):
    def setUp(self):
        from scripts.aml339_schedule_watchdog import NOOP_JOBS,WORKFLOW_PATH,timestamp
        self.now=timestamp("2026-12-17T20:37:42.245469+00:00")
        self.deadline=timestamp("2026-12-17T20:17:49.937866+00:00")
        self.latest={"id":50142584069,"head_branch":"main","event":"schedule",
            "status":"completed","conclusion":"success","run_attempt":1,"path":WORKFLOW_PATH,
            "created_at":"2026-12-17T19:49:05Z","head_sha":"d2c049cbcd6fd3c311d5c17d9194d08f05c73d1f"}
        self.prior={"id":50136274443,"head_branch":"main","event":"workflow_dispatch",
            "status":"completed","conclusion":"success","created_at":"2026-12-17T19:17:29Z"}
        self.jobs={"total_count":12,"jobs":[
            {"id":i+1,"run_id":self.latest["id"],"run_attempt":1,"head_sha":self.latest["head_sha"],
             "name":name,"status":"completed","conclusion":"skipped","steps":[]}
            for i,name in enumerate(sorted(NOOP_JOBS))]}
        prepare=next(j for j in self.jobs["jobs"] if j["name"]=="prepare_cooldowns")
        prepare.update(conclusion="success",steps=[
            {"name":name,"status":"completed","conclusion":conclusion}
            for name,conclusion in (
                ("Set up job","success"),
                ("Confirm scan contract still matches the triggering revision","success"),
                ("Admit and durably reserve one full scan before any source worker","success"),
                ("Run actions/upload-artifact@v4","skipped"),
                ("Complete job","success"))])

    def test_exact_proof_and_adversarial_fail_closed(self):
        from scripts.aml339_schedule_watchdog import prove_noop
        from copy import deepcopy
        self.assertTrue(prove_noop(self.latest,self.jobs,True))
        self.assertFalse(prove_noop(self.latest,self.jobs,False))
        for field,value in (("conclusion","failure"),("run_attempt",2),("event","workflow_dispatch"),("head_branch","feature")):
            self.assertFalse(prove_noop(dict(self.latest,**{field:value}),self.jobs,True))
        for change in ("worker_ran","upload_ran","partial","wrong_run","duplicate","missing_gate","unknown_step"):
            d=deepcopy(self.jobs)
            p=next(j for j in d["jobs"] if j["name"]=="prepare_cooldowns")
            worker=next(j for j in d["jobs"] if j["name"]!="prepare_cooldowns")
            if change=="worker_ran":worker["conclusion"]="success"
            elif change=="upload_ran":next(s for s in p["steps"] if s["name"]=="Run actions/upload-artifact@v4")["conclusion"]="success"
            elif change=="partial":d["jobs"].pop()
            elif change=="wrong_run":worker["run_id"]=99
            elif change=="duplicate":worker["id"]=p["id"]
            elif change=="missing_gate":p["steps"].pop(2)
            else:p["steps"].append({"name":"unexpected","status":"completed","conclusion":"skipped"})
            with self.subTest(change=change):
                self.assertFalse(prove_noop(self.latest,d,True))

    def test_observed_case_discount_only_one_and_preserve_durable_gate(self):
        from unittest.mock import patch
        from scripts.aml339_schedule_watchdog import ignore_proven_noop,durable_decision,WORKFLOW_PATH
        runs=[self.latest,self.prior]
        self.assertEqual(durable_decision(runs,self.now,60,self.deadline)[0],"recent_attempt")
        with patch("scripts.aml339_schedule_watchdog.subprocess.check_output",return_value="blob\n"),patch("scripts.aml339_schedule_watchdog.repository_api",side_effect=[{"sha":"blob","type":"file","path":WORKFLOW_PATH},self.jobs]):
            effective,ignored=ignore_proven_noop(runs,self.now,60,self.deadline,"token")
        self.assertEqual(ignored,self.latest["id"])
        self.assertEqual(effective,[self.prior])
        self.assertEqual(durable_decision(effective,self.now,60,self.deadline)[0],"dispatch")
        self.assertEqual(durable_decision(effective,self.deadline-dt.timedelta(seconds=1),60,self.deadline)[0],"near_due")
        self.assertEqual(durable_decision([dict(self.prior,created_at=self.latest["created_at"])],self.now,60,self.deadline)[0],"recent_attempt")

    def test_unavailable_evidence_or_busy_run_keeps_throttle(self):
        from unittest.mock import patch
        from scripts.aml339_schedule_watchdog import ignore_proven_noop
        runs=[self.latest,self.prior]
        with patch("scripts.aml339_schedule_watchdog.subprocess.check_output",return_value="blob"),patch("scripts.aml339_schedule_watchdog.repository_api",side_effect=RuntimeError("offline")):
            self.assertEqual(ignore_proven_noop(runs,self.now,60,self.deadline,"token"),(runs,None))
        busy=runs+[dict(self.latest,id=3,status="queued")]
        with patch("scripts.aml339_schedule_watchdog.repository_api") as api:
            self.assertEqual(ignore_proven_noop(busy,self.now,60,self.deadline,"token"),(busy,None))
            api.assert_not_called()
