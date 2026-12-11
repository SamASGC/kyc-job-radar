import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.aml339_greenhouse_schedule import inventory,make_plan,SCHEMA
from scripts.aml339_source_manifest import CORE,GREENHOUSE_CORE,collect,core_manifest_valid
from hourly_http_guard import Guard,PausedHost,is_greenhouse

from test_aml339_payabl_quarantine import source
STAMP=dt.datetime(2026,12,11,13,35,tzinfo=dt.timezone.utc)
HOST="boards-api.greenhouse.io"
PAUSE={HOST:{"status":429,"until":"2026-12-12T00:49:37.583208+00:00"}}
def initial():return {"schema":SCHEMA,"last_reserved":{},"next_slot":0}
class GreenhouseBudget(unittest.TestCase):
    def test_inventory(self):
        inv=inventory()
        self.assertEqual(set(inv)&set(CORE),set(GREENHOUSE_CORE))
        self.assertIn("emi-trumia-mt",inv)
        self.assertNotIn("truelayer",inv)
        self.assertTrue(all(is_greenhouse(h) for h in inv.values()))
    def test_active_pause_zero(self):
        p,h=make_plan(inventory(),initial(),PAUSE,STAMP)
        self.assertEqual(p["allowed_sources"],[])
        self.assertEqual(h,initial())
        self.assertTrue(all(v=="greenhouse_provider_cooldown" for v in p["deferred_sources"].values()))
    def test_rotation(self):
        inv=inventory();h=initial();seen=[];time=STAMP
        for i in range(2*len(inv)):
            p,h=make_plan(inv,h,{},time)
            self.assertEqual(len(p["allowed_sources"]),1)
            seen.extend(p["allowed_sources"])
            p2,h2=make_plan(inv,h,{},time+dt.timedelta(minutes=59))
            self.assertEqual(p2["allowed_sources"],[])
            self.assertEqual(h2,h)
            time+=dt.timedelta(hours=1)
        self.assertEqual(set(seen),set(inv))
        self.assertEqual(seen[:4],["n26","emi-trumia-mt","fourthline","ebury"])
        self.assertTrue(all(s in GREENHOUSE_CORE for s in seen[::4]))
        self.assertTrue(all(s not in GREENHOUSE_CORE for i,s in enumerate(seen) if i%4))
        self.assertLessEqual(next(i+1 for i in range(len(seen)) if len(set(seen[:i+1]))==len(inv)),88)
    def test_family_block_all_hosts(self):
        with tempfile.TemporaryDirectory() as tmp:
            g=Guard(PAUSE,Path(tmp)/"r.json",allowed_greenhouse=True)
            with patch("hourly_http_guard.now",return_value=STAMP):
                with self.assertRaises(PausedHost):g.request(lambda *a: self.fail(),"https://boards-api.eu.greenhouse.io/v1/boards/a/jobs")
    def test_unreserved_no_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            g=Guard({},Path(tmp)/"r.json",allowed_greenhouse=False)
            with self.assertRaises(PausedHost):g.request(lambda *a:self.fail(),"https://boards-api.greenhouse.io/v1/boards/a/jobs")
            self.assertEqual(g.request(lambda *a:42,"https://other.example/"),42)
    def test_first_429_blocks_other_family_host(self):
        from urllib.error import HTTPError
        with tempfile.TemporaryDirectory() as tmp:
            g=Guard({},Path(tmp)/"r.json",allowed_greenhouse=True)
            def fail(u):raise HTTPError(u,429,"Too Many Requests",{"Retry-After":"1200"},None)
            with patch("hourly_http_guard.now",return_value=STAMP):
                with self.assertRaises(PausedHost):g.request(fail,"https://boards-api.greenhouse.io/jobs")
                with self.assertRaises(PausedHost):g.request(lambda *a:self.fail(),"https://job-boards.eu.greenhouse.io/jobs")
    def test_pacing_actual_opener(self):
        with tempfile.TemporaryDirectory() as tmp:
            g=Guard({},Path(tmp)/"r.json",allowed_greenhouse=True)
            with patch("hourly_http_guard.time.monotonic",side_effect=[10.0,10.0,10.5,12.0]),patch("hourly_http_guard.time.sleep") as sleep:
                for _ in range(2):g.request(lambda *a:42,"https://boards-api.greenhouse.io/jobs",_pace=True)
                sleep.assert_called_once_with(1.5)
    def test_schedule_receipts_and_no_false_coverage(self):
        inv=inventory();p,_=make_plan(inv,initial(),PAUSE,STAMP)
        with tempfile.TemporaryDirectory() as tmp:
            core=Path(tmp)/"core";core.mkdir()
            extra=Path(tmp)/"extra";extra.mkdir()
            for sid in CORE:
                doc=source(sid)
                if sid in GREENHOUSE_CORE:
                    doc["checked_at_utc"]=STAMP.isoformat()
                    doc["sources_requested"]=[sid]
                    doc["sources"]=[{"source_id":sid,"state":"scheduled_deferred","list_complete":False,"total_listed":None,"relevant_leads":None,"audited":[],"unverified_in_scope":0,"errors":[],"greenhouse_deferral":p["deferred_sources"][sid],"plan_created_at":p["created_at"]}]
                (core/f"source_{sid}.json").write_text(json.dumps(doc))
            paths,ids,m=collect(core,extra,prior_pauses=PAUSE,greenhouse_plan=p)
            self.assertTrue(core_manifest_valid(m))
            self.assertEqual(m["core_verified"],15)
            self.assertEqual(set(m["provider_deferred_core"]),set(GREENHOUSE_CORE))
            self.assertEqual(set(ids)&set(inv),set())
            for sid in set(inv)-set(CORE):self.assertEqual(m["missing_or_failed_expansion"][sid],"greenhouse_provider_cooldown")
            with self.assertRaises(ValueError):collect(core,extra,prior_pauses={},greenhouse_plan=p)
            (core/"source_n26.json").unlink()
            with self.assertRaises(ValueError):collect(core,extra,prior_pauses=PAUSE,greenhouse_plan=p)
