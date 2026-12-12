"""Offline regression for one reviewed Nasdaq reconciliation attempt."""
import datetime as dt
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
from scripts.aml339_greenhouse_schedule import inventory,make_plan,SCHEMA,NASDAQ_REVIEWED_RESERVATION

def load_adapter():
    spec=importlib.util.spec_from_file_location("nasdaq_inventory_adapter_test",Path("experiments/aml339/live_external_generic.py"))
    m=importlib.util.module_from_spec(spec)
    deps={
        "live_external50_wave02":types.SimpleNamespace(Anchors=Mock(),read_page=Mock(),candidate=Mock()),
        "live_e2e18_full":types.SimpleNamespace(audit_one=Mock()),
        "amlradar.sources":types.SimpleNamespace(Board=object),
    }
    with patch.dict(sys.modules,deps):spec.loader.exec_module(m)
    return m
M=load_adapter()

def payload(*pairs):
    return {"jobs":[{"id":i,"internal_job_id":j} for i,j in pairs],"meta":{"total":len(pairs)}}

class NasdaqInventoryTests(unittest.TestCase):
    def test_exact_documented_prospect_exclusion(self):
        d={}
        real=M.reconcile_nasdaq_inventory(payload((1,90),(2,None),(3,91)),{"1":"AML Analyst","2":"Future roles","3":"Engineer"},["1","3"],d)
        self.assertEqual(real,{"1","3"})
        self.assertEqual(d["visible_prospect_ids"],["2"])
        self.assertEqual(d["actual_job_total"],2)

    def test_invisible_prospect_is_not_an_actual_job(self):
        self.assertEqual(M.reconcile_nasdaq_inventory(payload((1,90),(2,None)),{"1":"AML Analyst"},["1"],{}),{"1"})

    def test_real_missing_or_extra_jobs_fail_closed(self):
        for expected,parsed in [({"1":"AML"},["1","3"]),({"1":"AML","3":"Engineer","9":"Unknown"},["1","3"]),({"1":"AML","3":"Engineer"},["1"]),({"1":"AML","3":"Engineer"},["1","3","3"])]:
            d={}
            with self.assertRaises(ValueError):M.reconcile_nasdaq_inventory(payload((1,90),(3,91)),expected,parsed,d)
            self.assertEqual(d["actual_job_total"],2)

    def test_wrong_metadata_and_missing_ids_never_excluded(self):
        malformed=[{"jobs":[{"id":1}],"meta":{"total":1}},{"jobs":[{"id":1,"internal_job_id":None}],"meta":{"total":2}},payload((1,90),(1,None)),payload((1,False)),payload((1,None))]
        for p in malformed:
            with self.assertRaises(ValueError):M.reconcile_nasdaq_inventory(p,{"1":"AML"},["1"],{})

    def test_one_reviewed_retry_no_early_or_core_displacement(self):
        t=dt.datetime.fromisoformat(NASDAQ_REVIEWED_RESERVATION)
        state={"schema":SCHEMA,"last_reserved":{"nasdaq":NASDAQ_REVIEWED_RESERVATION},"next_slot":2}
        inv=inventory()
        p,_=make_plan(inv,state,{},t+dt.timedelta(hours=23,minutes=59))
        self.assertNotIn("nasdaq",p["allowed_sources"])
        p,n=make_plan(inv,state,{},t+dt.timedelta(hours=24))
        self.assertEqual(p["allowed_sources"],["nasdaq"])
        p,_=make_plan(inv,n,{},t+dt.timedelta(days=3))
        self.assertNotIn("nasdaq",p["allowed_sources"])
        p,_=make_plan(inv,dict(state,next_slot=0),{},t+dt.timedelta(hours=24))
        self.assertNotIn("nasdaq",p["allowed_sources"])

    def test_active_family_pause_still_blocks_retry(self):
        t=dt.datetime.fromisoformat(NASDAQ_REVIEWED_RESERVATION)
        state={"schema":SCHEMA,"last_reserved":{"nasdaq":NASDAQ_REVIEWED_RESERVATION},"next_slot":2}
        p,n=make_plan(inventory(),state,{"boards-api.greenhouse.io":{"status":429,"until":(t+dt.timedelta(days=2)).isoformat()}},t+dt.timedelta(days=1))
        self.assertEqual(p["allowed_sources"],[])
        self.assertEqual(n,state)
