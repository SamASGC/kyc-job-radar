"""Offline regression: backup triggers cannot cause duplicate source scans."""
import datetime as dt
import json
import re
import unittest
from pathlib import Path
from scripts.aml339_scan_cadence import decide,SCHEMA,validate_trigger,admission_receipt,validate_admission

UTC=dt.timezone.utc
T=dt.datetime(2026,12,12,20,0,tzinfo=UTC)
def state(at=None,run=None):
    return {"schema":SCHEMA,"last_started_at":at.isoformat() if at else None,"last_run_id":run,"last_payabl_started_at":(T-dt.timedelta(days=2)).isoformat()}
def desktop(at=T):
    return {"schema":"aml339_desktop_v1","checked_at_utc":at.isoformat(),"novelty_guard_enabled":True}
def greenhouse(at=None):
    return {"schema":"aml339_greenhouse_schedule_v1","last_reserved":{"n26":at.isoformat()} if at else {},"next_slot":1}
def workday(at=None):
    return {"schema":"aml339_workday_schedule_v1","last_reserved":{"tenant":at.isoformat()} if at else {},"last_source_reserved":{}}

class ScanCadenceTests(unittest.TestCase):
    def admit(self,prior,now,run="12",gh=None,wd=None,pub=T,schedule=""):
        return decide(prior,desktop(pub),greenhouse(gh),workday(wd),now,run,schedule)
    def test_bootstrap_from_previous_publication(self):
        d,n=self.admit(state(),T+dt.timedelta(minutes=59))
        self.assertFalse(d["due"]);self.assertIsNone(n)
        d,n=self.admit(state(),T+dt.timedelta(hours=1))
        self.assertTrue(d["due"]);self.assertEqual(n["last_run_id"],"12")
    def test_backup_cannot_duplicate_recent_attempt(self):
        p=state(T,"11")
        for minutes in (1,30,59):
            d,n=self.admit(p,T+dt.timedelta(minutes=minutes))
            self.assertFalse(d["due"]);self.assertIsNone(n)
        d,n=self.admit(p,T+dt.timedelta(minutes=60))
        self.assertTrue(d["due"])
    def test_failed_attempt_does_not_release_reserved_slot(self):
        # No new desktop publication: still enforce the durable attempt.
        p=state(T+dt.timedelta(hours=2),"11")
        self.assertFalse(self.admit(p,T+dt.timedelta(hours=2,minutes=30))[0]["due"])
        self.assertTrue(self.admit(p,T+dt.timedelta(hours=3))[0]["due"])
    def test_same_run_never_reserved_again(self):
        d,n=self.admit(state(T,"12"),T+dt.timedelta(days=1),"12")
        self.assertEqual(d["reason"],"already_reserved_run")
        self.assertFalse(d["due"]);self.assertIsNone(n)
    def test_provider_reservations_cannot_be_shortened(self):
        p=state(T,"11")
        d,n=self.admit(p,T+dt.timedelta(minutes=65),gh=T+dt.timedelta(minutes=10))
        self.assertFalse(d["due"]);self.assertIsNone(n)
        d,n=self.admit(p,T+dt.timedelta(minutes=65),wd=T+dt.timedelta(minutes=15))
        self.assertFalse(d["due"]);self.assertIsNone(n)
    def test_missing_or_future_state_fails_closed(self):
        now=T+dt.timedelta(hours=1)
        for p in ({"schema":SCHEMA},state(T+dt.timedelta(days=1),"11"),state(T,None),state(None,"11"),state(T,"invalid")):
            with self.assertRaises(ValueError):self.admit(p,now)
        with self.assertRaises(ValueError):self.admit(state(T,"11"),now,gh=now+dt.timedelta(seconds=1))
        with self.assertRaises(ValueError):decide(state(T,"11"),desktop(),{},workday(),now,"12")
    def test_staggered_schedule_simulation(self):
        # A primary activation was missed. A backup can fill it, but a
        # subsequent primary or external activation cannot duplicate it.
        p=state(T-dt.timedelta(hours=1),"1")
        events=[23,37,53,83,97,113,143,173,203,233]
        accepted=[]
        for i,m in enumerate(events,2):
            now=T+dt.timedelta(minutes=m)
            d,n=self.admit(p,now,str(i))
            if d["due"]:accepted.append(m);p=n
        self.assertEqual(accepted,[23,83,143,203])
        self.assertTrue(all(b-a>=60 for a,b in zip(accepted,accepted[1:])))
    def test_payabl_daily_backup_is_scheduled_only_and_at_least_24_hours(self):
        morning=T.replace(hour=7,minute=53)+dt.timedelta(days=1)
        p=state(morning-dt.timedelta(hours=2),"11")
        d,n=self.admit(p,morning,schedule="53 * * * *")
        self.assertTrue(d["payabl_due"])
        self.assertEqual(n["last_payabl_started_at"],morning.isoformat())
        d,n2=self.admit(n,morning+dt.timedelta(hours=1),"13",schedule="23 7 * * *")
        self.assertTrue(d["due"])
        self.assertFalse(d["payabl_due"])
        self.assertEqual(n2["last_payabl_started_at"],n["last_payabl_started_at"])
        d,_=self.admit(n2,morning+dt.timedelta(days=1),"14",schedule="")
        self.assertFalse(d["payabl_due"])
        d,_=self.admit(n2,morning+dt.timedelta(days=1),"14",schedule="53 * * * *")
        self.assertTrue(d["payabl_due"])
        d,_=self.admit(n2,morning+dt.timedelta(days=1, hours=4),"14",schedule="53 * * * *")
        self.assertFalse(d["payabl_due"])
    def test_payabl_not_reserved_when_full_scan_skipped(self):
        morning=T.replace(hour=7)+dt.timedelta(days=1)
        p=state(morning-dt.timedelta(minutes=5),"11")
        d,n=self.admit(p,morning,schedule="23 7 * * *")
        self.assertFalse(d["due"])
        self.assertFalse(d["payabl_due"])
        self.assertIsNone(n)
    def test_workflow_gates_every_worker_and_preserves_payabl(self):
        y=Path(".github/workflows/aml339_main18.yml").read_text()
        self.assertIn('cron: "53 * * * *"',y)
        self.assertIn('cron: "23 7 * * *"',y)
        self.assertIn('"$SOURCE" == "payabl" && "$PAYABL_DUE" != "true"',y)
        self.assertIn("cancel-in-progress: false",y)
        sections=dict((m.group(1),m.group(2)) for m in re.finditer(r"(?ms)^  ([a-z0-9_]+):\n(.*?)(?=^  [a-z0-9_]+:\n|\Z)",y[y.index("jobs:\n"):]))
        gate=sections["prepare_cooldowns"]
        self.assertIn("github.run_attempt == 1",gate)
        self.assertIn("github.ref == 'refs/heads/main'",gate)
        self.assertIn("scan_due: ${{ steps.admission.outputs.scan_due }}",gate)
        self.assertLess(gate.index("git push origin HEAD:main"),gate.index('echo "scan_due=true"'))
        self.assertLess(gate.index("cp cooldown/greenhouse_next.json"),gate.index("git push origin HEAD:main"))
        self.assertLess(gate.index("cp cooldown/workday_next.json"),gate.index("git push origin HEAD:main"))
        self.assertIn("if: steps.admission.outputs.scan_due == 'true'",gate)
        for j in ("scan","expansion","regulated","wave50","growth50","regulator50","reg100_live","prepare_external","external50_live","persist_cooldowns"):
            self.assertIn("needs.prepare_cooldowns.outputs.scan_due == 'true'",sections[j],j)
            self.assertIn("github.run_attempt == 1",sections[j],j)
        self.assertIn("needs.persist_cooldowns.result == 'success'",sections["publish"])
        self.assertIn("needs.prepare_cooldowns.outputs.payabl_due",sections["scan"])
        self.assertIn("needs.prepare_cooldowns.outputs.payabl_due",sections["publish"])
        self.assertIn("github.run_attempt == 1",sections["publish"])

    def test_explicit_trigger_provenance(self):
        for event,schedule in (("schedule",""),("workflow_dispatch","23 7 * * *"),("push",""),("schedule","unknown")):
            with self.assertRaises(ValueError):validate_trigger(event,schedule)
        validate_trigger("schedule","23 7 * * *")
        validate_trigger("workflow_dispatch","")

    def test_receipt_all_payabl_deferral_reasons_and_tampering(self):
        morning=T.replace(hour=7,minute=38)+dt.timedelta(days=1)
        p=state(morning-dt.timedelta(hours=2),"11")
        for now,event,schedule,reason in (
            (morning,"workflow_dispatch","","manual_dispatch"),
            (morning,"schedule","53 * * * *","reserved"),
            (morning+dt.timedelta(hours=4),"schedule","53 * * * *","outside_daily_window")):
            d,n=self.admit(p,now,schedule=schedule)
            r=admission_receipt(event,schedule,d,p,n)
            self.assertEqual(r["payabl_reason"],reason)
            self.assertIs(validate_admission(r,n,event,schedule,"12",d["payabl_due"]),r)
            for changed in (dict(r,run_id="99"),dict(r,payabl_reason="reserved" if reason!="reserved" else "manual_dispatch"),
                            dict(r,payabl_reserved=not d["payabl_due"]),dict(r,minimum_payabl_hours=1)):
                with self.assertRaises(ValueError):validate_admission(changed,n,event,schedule,"12",d["payabl_due"])
            with self.assertRaises(ValueError):validate_admission(r,dict(n,last_started_at=T.isoformat()),event,schedule,"12",d["payabl_due"])
        p["last_payabl_started_at"]=(morning-dt.timedelta(hours=23)).isoformat()
        d,n=self.admit(p,morning,schedule="23 7 * * *")
        self.assertEqual(admission_receipt("schedule","23 7 * * *",d,p,n)["payabl_reason"],"minimum_24h_interval")
        d,n=self.admit(state(morning,"11"),morning+dt.timedelta(minutes=1))
        with self.assertRaises(ValueError):admission_receipt("workflow_dispatch","",d,p,n)

    def test_workflow_binds_receipt_to_trigger_and_publication(self):
        y=Path(".github/workflows/aml339_main18.yml").read_text()
        self.assertIn('--event "$EVENT_KIND"',y)
        self.assertIn('EVENT_KIND: ${{ github.event_name }}',y)
        self.assertIn('read("source-plan/scan_admission.json")',y)
        self.assertIn('os.environ["GITHUB_EVENT_NAME"]',y)
        self.assertIn('Payabl manifest contradicts reserved admission',y)
        self.assertIn('manifest["scan_admission"]=receipt',y)
