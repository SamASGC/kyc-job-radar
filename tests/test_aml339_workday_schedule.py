"""Offline contract: provider-wide pause, bounded fair rotation, no stale evidence."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from scripts.aml339_workday_schedule import inventory,make_plan,SCHEMA
from hourly_http_guard import Guard,PausedHost,load
STAMP=dt.datetime(2026,12,2,12,tzinfo=dt.timezone.utc)
def host(i):return f"tenant{i}.wd1.myworkdayjobs.com"
def state():return {"schema":SCHEMA,"last_reserved":{},"last_source_reserved":{}}
class WorkdayBudgetTests(unittest.TestCase):
    def test_inventory_contains_incident_hosts_and_no_strict_core(self):
        rows=inventory()
        self.assertGreaterEqual(len(rows),55)
        self.assertEqual(rows["corpay"],"corpay.wd103.myworkdayjobs.com")
        self.assertEqual(rows["external-cibc"],"cibc.wd3.myworkdayjobs.com")
        for h in load(Path("data/aml339_http_cooldowns.json")):
            if h.endswith(".myworkdayjobs.com"):self.assertIn(h,rows.values())
    def test_rotation_budget_and_no_repeated_tenant_within_24h(self):
        rows={str(i):host(i) for i in range(10)}
        p,s=make_plan(rows,state(),{},STAMP)
        self.assertEqual(len(p["allowed_hosts"]),4)
        q,t=make_plan(rows,s,{},STAMP+dt.timedelta(minutes=89))
        self.assertFalse(q["allowed_hosts"])
        q,t=make_plan(rows,s,{},STAMP+dt.timedelta(hours=2))
        self.assertEqual(len(q["allowed_hosts"]),4)
        self.assertFalse(set(q["allowed_hosts"])&set(p["allowed_hosts"]))
        z,u=make_plan(rows,t,{},STAMP+dt.timedelta(hours=4))
        self.assertEqual(len(z["allowed_hosts"]),2)
        self.assertEqual(len(u["last_reserved"]),10)
        z,u=make_plan(rows,u,{},STAMP+dt.timedelta(hours=24))
        self.assertEqual(set(z["allowed_hosts"]),set(p["allowed_hosts"]))
    def test_shared_tenant_sites_rotate_instead_of_parallel_requests(self):
        rows={"one":host(1),"two":host(1),"three":host(2)}
        p,s=make_plan(rows,state(),{},STAMP)
        self.assertEqual(p["allowed_sources"],{"one":host(1),"three":host(2)})
        self.assertIn("two",p["deferred_sources"])
        q,t=make_plan(rows,s,{},STAMP+dt.timedelta(hours=24))
        self.assertEqual(q["allowed_sources"],{"two":host(1),"three":host(2)})
        self.assertIn("one",q["deferred_sources"])
    def test_production_hold_does_not_reactivate_after_expiry(self):
        rows={"one":host(1),"two":host(2)}
        pauses={host(1):{"status":429,"until":(STAMP-dt.timedelta(seconds=1)).isoformat()}}
        p,s=make_plan(rows,state(),pauses,STAMP,direct_polling_enabled=False)
        self.assertEqual(p["allowed_hosts"],[])
        self.assertEqual(p["allowed_sources"],{})
        self.assertEqual(set(p["deferred_sources"]),set(rows))
        self.assertTrue(p["access_review_required"])
        self.assertFalse(p["direct_polling_enabled"])
        self.assertIsNone(p["provider_pause_until"])
        self.assertEqual(s,state())
        p,s=make_plan(rows,state(),{},STAMP,direct_polling_enabled=False)
        self.assertEqual(p["allowed_hosts"],[])
        self.assertEqual(s,state())
    def test_family_pause_honors_longest_deadline(self):
        rows={"a":host(1),"b":host(2)}
        pauses={host(1):{"status":429,"until":(STAMP+dt.timedelta(hours=2)).isoformat()},
                host(2):{"status":429,"until":(STAMP+dt.timedelta(hours=3)).isoformat()}}
        p,s=make_plan(rows,state(),pauses,STAMP)
        self.assertFalse(p["allowed_hosts"])
        self.assertEqual(set(p["deferred_sources"].values()),{"workday_provider_cooldown"})
        self.assertEqual(p["provider_pause_until"],pauses[host(2)]["until"])
        self.assertEqual(s,state())
    def test_guard_does_not_contact_deferred_or_other_workday_after_429(self):
        with tempfile.TemporaryDirectory() as tmp,patch("hourly_http_guard.now",return_value=STAMP):
            out=Path(tmp)/"receipt.json";g=Guard({},out,{host(1),host(2)})
            calls=[]
            def blocked(url):
                calls.append(url);raise HTTPError(url,429,"rate limited",{},None)
            with self.assertRaises(PausedHost):g.request(blocked,"https://"+host(3)+"/jobs")
            with self.assertRaises(PausedHost):g.request(blocked,"https://"+host(1)+"/jobs")
            with self.assertRaises(PausedHost):g.request(blocked,"https://"+host(2)+"/jobs")
            self.assertEqual(len(calls),1)
            g2=Guard(load(out),out,{host(2)})
            with self.assertRaises(PausedHost):g2.request(blocked,"https://"+host(2)+"/jobs")
            self.assertEqual(len(calls),1)
            self.assertEqual(g2.request(lambda u:"ok","https://example.org/jobs"),"ok")
    def test_production_plan_wired_into_persist_and_publication(self):
        s=Path(".github/workflows/aml339_main18.yml").read_text()
        for value in ('AML339_WORKDAY_PLAN_REQUIRED: "1"','scripts/aml339_workday_schedule.py','workday_next.json','--workday-plan source-plan/workday_plan.json'):
            self.assertIn(value,s)
