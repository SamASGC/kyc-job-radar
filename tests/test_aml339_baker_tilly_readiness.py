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

    def test_existing_observer_qualifies_once_and_keeps_scope(self):
        import tempfile
        from unittest.mock import patch
        from scripts import aml339_manual_discovery as discovery
        from scripts.aml339_shared_qualification import save_receipt
        self.doc["entries"]=[]
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);source=p/"input.json";shared=p/"shared.json";local=p/"local.json";evidence=p/"evidence"
            source.write_text(json.dumps(self.doc))
            shared.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            at=stamp("2026-12-16T15:06:33+00:00")
            seen=[]
            def fetch(employer,prior,receipt,parser,when,**kw):
                seen.append(kw)
                scope=kw.get("scope_diagnostics")
                if scope is not None:scope.update(blocker="independent_inventory_and_application_proof")
                if "qualification" not in kw:return [],2
                self.assertEqual(kw["qualification"]["id"],"external-baker-tilly-malta")
                proof={"schema":"aml339_shared_qualification_v1","source_id":"external-baker-tilly-malta",
                       "checked_at_utc":when.isoformat(),"verified":True,"admitted":False,
                       "manual_listed":2,"extra_gets":8,"access_review_required":False,"error":None,"evidence":{}}
                return [],2,save_receipt(evidence,proof)
            with patch.object(discovery,"PARSERS",((self.name,discovery.baker_tilly),)),patch("scripts.aml339_research_preflight.build",return_value=(self.index,{})),patch.object(discovery,"fetch_board",side_effect=fetch),patch.object(discovery,"now",return_value=at):
                result=discovery.refresh(source,shared,local,qualification_dir=evidence)
                self.assertTrue(result["source_status"][self.name]["qualification"]["verified"])
                self.assertIn("scope_evidence",result["source_status"][self.name])
                discovery.refresh(source,shared,local,qualification_dir=evidence)
                self.assertEqual(len(seen),1)
            with patch.object(discovery,"PARSERS",((self.name,discovery.baker_tilly),)),patch("scripts.aml339_research_preflight.build",return_value=(self.index,{})),patch.object(discovery,"fetch_board",side_effect=fetch),patch.object(discovery,"now",return_value=at+dt.timedelta(hours=25)):
                later=discovery.refresh(source,shared,local,qualification_dir=evidence)
            self.assertEqual(len(seen),2)
            self.assertNotIn("qualification",seen[-1])
            self.assertEqual(later["source_status"][self.name]["qualification"],result["source_status"][self.name]["qualification"])

    def test_prequalification_failure_creates_durable_receipt(self):
        import tempfile
        from unittest.mock import patch
        from scripts import aml339_manual_discovery as discovery
        self.doc["entries"]=[]
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);source=p/"input.json";shared=p/"shared.json";local=p/"local.json";evidence=p/"evidence"
            source.write_text(json.dumps(self.doc))
            shared.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            at=stamp("2026-12-16T15:06:33+00:00")
            with patch.object(discovery,"PARSERS",((self.name,discovery.baker_tilly),)),patch("scripts.aml339_research_preflight.build",return_value=(self.index,{})),patch.object(discovery,"fetch_board",side_effect=PermissionError("robots disallows")),patch.object(discovery,"now",return_value=at):
                result=discovery.refresh(source,shared,local,qualification_dir=evidence)
            state=result["source_status"][self.name]
            self.assertEqual(state["state"],"access_review_required")
            self.assertFalse(state["qualification"]["verified"])
            self.assertTrue(state["qualification"]["access_review_required"])
            self.assertTrue((evidence/"external-baker-tilly-malta.json").is_file())
            with patch.object(discovery,"PARSERS",((self.name,discovery.baker_tilly),)),patch("scripts.aml339_research_preflight.build",return_value=(self.index,{})),patch.object(discovery,"fetch_board") as fetch,patch.object(discovery,"now",return_value=at+dt.timedelta(hours=25)):
                discovery.refresh(source,shared,local,qualification_dir=evidence)
                fetch.assert_not_called()
