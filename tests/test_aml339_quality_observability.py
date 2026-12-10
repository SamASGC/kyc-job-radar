"""Regression for date-provenance routing and quality-only diagnostics."""
import unittest
from alert_history import blank_history,select_and_merge
from two_lane_alert_preview import triage,role_template,listing_identity
from scripts.aml339_site import render_html

class QualityObservabilityTests(unittest.TestCase):
    def fresh(self,field="ATS.updated_at",**changes):
        e={"class":"possible_match_confirmed_recent","publication_status":"fresh",
           "original_posting_date":"2026-12-10T00:00:00Z","date_field":field,"uncertainties":[]}
        e.update(changes)
        return role_template(evaluation=e)
    def test_untrusted_fresh_date_goes_to_review_not_confirmed(self):
        for field in ("ATS.updated_at","Ashby.publishedAt",""):
            item,error=triage("sample",self.fresh(field))
            self.assertIsNone(error)
            self.assertEqual(item["lane"],"promising_date_unconfirmed")
            self.assertTrue(item["limitations"])
        self.assertEqual(triage("sample",self.fresh("Greenhouse.first_published"))[0]["lane"],"confirmed_recent")
    def test_provenance_fix_does_not_weaken_other_gates(self):
        for changes in ({"application_verified":False},{"barriers":["Mandatory language"]},
                        {"geography":"outside_scope"},{"explicit_duties":[]},
                        {"publication_status":"old"},{"publication_status":"future"}):
            self.assertIsNone(triage("sample",self.fresh(**changes))[0],changes)
        self.assertIsNone(triage("sample",self.fresh("Greenhouse.first_published",**{"class":"manual_review","uncertainties":["Degree"]}))[0])
    def test_existing_listing_never_becomes_new_due_to_date_fix(self):
        role=self.fresh()
        k=listing_identity("sample",role)
        prior=blank_history();prior["novelty"]={"baselined_sources":["sample"],"observed_listing_keys":[k]}
        state,report=select_and_merge([("sample",role)],prior,configured_sources=["sample"],
                strict_novelty=True,listing_keys={"sample":[k]})
        self.assertEqual(report["qualifying_distinct_roles"],1)
        self.assertEqual(report["new_counts"],{"confirmed_recent":0,"promising_date_unconfirmed":0})
        self.assertIn(k,state["novelty"]["observed_listing_keys"])
    def test_quality_counts_separate_from_duplicate_suppression(self):
        role=self.fresh()
        rejected=self.fresh(application_verified=False)
        uncertain=self.fresh("Greenhouse.first_published",**{"class":"manual_review","uncertainties":["Degree"]})
        records=[("sample",role),("sample",role),("sample",rejected),("sample",uncertain)]
        state,report=select_and_merge(records,blank_history())
        d=report["quality_diagnostics"]
        self.assertEqual(d["evaluated_rows"],4)
        self.assertEqual(d["qualified_rows_by_lane"],{"promising_date_unconfirmed":2})
        self.assertEqual(d["rejected_rows_by_reason"],{"application_unverified":1,"not_eligible_for_either_lane":1})
        self.assertEqual(d["fresh_untrusted_date_review_rows"],2)
        self.assertEqual(d["fresh_known_date_uncertain_rejected_rows"],1)
        self.assertEqual(report["qualifying_distinct_roles"],1)
        self.assertEqual(report["suppressed_reasons"]["duplicate_within_current_run"],1)
        _,again=select_and_merge(records,state)
        self.assertEqual(again["quality_diagnostics"],d)
        self.assertEqual(sum(again["new_counts"].values()),0)
    def test_coverage_warning_and_diagnostics_are_visible(self):
        state,report=select_and_merge([("sample",self.fresh())],blank_history())
        page=render_html([],state,report,{"workday_schedule":{"direct_polling_enabled":False,"deferred_sources":{"sample2":"workday_scheduled_deferred"}}})
        self.assertIn("consulta directa suspendida",page)
        self.assertIn("Diagnóstico de selección",page)
        self.assertIn("1 fichas pasan",page)
