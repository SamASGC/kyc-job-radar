"""Offline readiness tests for the one reviewed Baker Tilly retry."""
import datetime as dt
import json
import unittest
from pathlib import Path
from copy import deepcopy
from scripts.aml339_promotion_readiness import BAKER_REVIEW,baker_plan,stamp
from scripts.aml339_research_preflight import Index

class BakerReadinessTests(unittest.TestCase):
    def setUp(self):
        self.review=json.loads(Path(BAKER_REVIEW).read_text())
        self.name="Baker Tilly Malta"
        self.url=self.review["careers_url"]
        self.index=Index()
        self.index.add({"name":self.name,"careers_url":self.url},"manual","manual registry")
        self.doc={"schema":"aml339_manual_review_input_v1","source_status":{
            self.name:{"attempted_at":"2026-12-15T15:06:33+00:00","state":"listing_observed",
                       "scope_evidence":{"blocker":"independent_inventory_and_application_proof"}}}}
    def readiness(self,when="2026-12-16T15:06:33+00:00",pauses=None,urls=None):
        return baker_plan(self.review,self.doc,pauses or {},self.index,stamp(when),
                          {self.name:self.url} if urls is None else urls)
    def test_exact_24h_and_not_reservation(self):
        self.assertEqual(self.readiness("2026-12-16T15:06:32+00:00")["status"],"minimum_24h_interval")
        r=self.readiness()
        self.assertEqual(r["status"],"requires_fresh_live_qualification")
        self.assertFalse(r["network_authorised"])
        self.assertFalse(r["admitted"])
    def test_current_pause_and_access_state(self):
        self.assertEqual(self.readiness(pauses={"www.bakertilly.mt":{"until":"2026-12-17T00:00:00+00:00"}})["status"],"active_host_pause")
        self.doc["source_status"][self.name]["state"]="access_review_required"
        self.assertEqual(self.readiness()["status"],"observer_access_review_required")
    def test_existing_receipts_never_retry(self):
        for receipt in ({},{"verified":False},{"verified":True}):
            self.doc["source_status"][self.name]["qualification"]=receipt
            self.assertEqual(self.readiness()["status"],"qualification_receipt_review_required")
    def test_new_hold_and_active_duplicate(self):
        self.index.add({"name":self.name,"decision":"hold_new_access_issue"},"research","later evidence")
        self.assertEqual(self.readiness()["status"],"new_historical_hold_review_required")
        self.index.add({"id":"external-baker-tilly-malta"},"active","registry")
        self.assertEqual(self.readiness()["status"],"already_primary")
    def test_unknown_scope_and_missing_identity(self):
        self.assertEqual(self.readiness(urls={})["status"],"complementary_identity_not_established")
        self.doc["source_status"][self.name]["scope_evidence"]={}
        self.assertEqual(self.readiness()["status"],"scope_evidence_review_required")
    def test_tampered_old_receipt(self):
        self.review["historical"]["verification_errors"]=["HTTP 403"]*2
        with self.assertRaises(ValueError):self.readiness()
    def test_tampered_route_or_budget(self):
        for field,value in (("job_pattern",".*"),("constraints",{})):
            prior=deepcopy(self.review)
            self.review[field]=value
            with self.assertRaises(ValueError):self.readiness()
            self.review=prior
