"""Replay APS title drift, preserve listing and historical keys and date gates."""
import unittest
from alert_history import blank_history, select_and_merge, check_history
from two_lane_alert_preview import role_template, listing_identity, key
from scripts.aml339_site import live_roles

SOURCE="aps-bank"
URL="https://apsbank.hire.trakstar.com/jobs/fk0z4zz"
def aps(day):
    return role_template(url=URL,title=f"APS.106.26 - Account Activity Analyst\nBirkirkara\nDec. {day}, 2026\nTransaction Monitoring\nFull-time | Hybrid",
                         location="Birkirkara, Malta",evaluation={"functions":["TM"],"explicit_duties":["TM"]})

def run(rows,state=None,strict=True):
    state=state if state is not None else blank_history()
    ids=sorted({listing_identity(SOURCE,row) for row in rows})
    return select_and_merge([(SOURCE,row) for row in rows],state,configured_sources=[SOURCE],
                            strict_novelty=strict,listing_keys={SOURCE:ids} if strict else None)

def baselined():
    s=blank_history()
    s["novelty"]={"baselined_sources":[SOURCE],"observed_listing_keys":[]}
    return s

class NoveltyIdentityTests(unittest.TestCase):
    def test_aps_deadline_aliases_share_listing_not_legacy_role_key(self):
        a,b=aps(24),aps(31)
        self.assertNotEqual(key(SOURCE,a),key(SOURCE,b))
        self.assertEqual(listing_identity(SOURCE,a),listing_identity(SOURCE,b))
        s,r=run([a,b],baselined())
        self.assertEqual(r["qualifying_distinct_roles"],1)
        self.assertEqual(r["new_counts"]["promising_date_unconfirmed"],1)
        self.assertEqual(r["suppressed_reasons"]["duplicate_within_current_run"],1)
        self.assertEqual(len(s["records"]),1)
        self.assertEqual(len(live_roles([(SOURCE,a),(SOURCE,b)],strict_novelty=True)),1)

    def test_existing_legacy_records_not_deleted_or_realerted(self):
        a,b=aps(24),aps(31)
        old,_=run([a],baselined())
        old,report=run([b],old)
        self.assertEqual(report["new_counts"]["promising_date_unconfirmed"],0)
        self.assertEqual(len(old["records"]),2)
        new,report=run([a,b],old)
        self.assertEqual(report["qualifying_distinct_roles"],1)
        self.assertEqual(sum(report["new_counts"].values()),0)
        self.assertEqual(set(new["records"]),set(old["records"]))
        self.assertEqual(new["novelty"]["observed_listing_keys"],old["novelty"]["observed_listing_keys"])
        check_history(new)

    def test_same_title_distinct_requisition_ids_remain_distinct(self):
        a=role_template(title="Compliance Expert (m/f/d)",url="https://jobs.smartrecruiters.com/Bertelsmann-Jobs/744000152846260")
        b=role_template(title=a["title"],url="https://jobs.smartrecruiters.com/Bertelsmann-Jobs/744000152847009")
        s,r=run([a,b],baselined())
        self.assertEqual(r["qualifying_distinct_roles"],2)
        self.assertEqual(r["new_counts"]["promising_date_unconfirmed"],2)
        self.assertEqual(len(live_roles([(SOURCE,a),(SOURCE,b)],strict_novelty=True)),2)

    def test_shared_careers_page_does_not_merge_different_titles(self):
        a=role_template(title="AML Analyst",url="https://careers.example.org/careers")
        b=role_template(title="KYC Analyst",url=a["url"])
        self.assertNotEqual(listing_identity(SOURCE,a),listing_identity(SOURCE,b))
        self.assertEqual(run([a,b],baselined())[1]["qualifying_distinct_roles"],2)

    def test_prefer_confirmed_representation_but_preserve_novelty(self):
        a,b=aps(24),aps(31)
        b["evaluation"].update({"class":"possible_match_confirmed_recent","publication_status":"fresh",
                               "date_field":"JSON-LD.datePosted","original_posting_date":"2026-12-14",
                               "uncertainties":[]})
        for rows in ([a,b],[b,a]):
            s,r=run(rows,baselined())
            self.assertEqual(r["new_counts"],{"confirmed_recent":1,"promising_date_unconfirmed":0})
            self.assertEqual(r["suppressed_reasons"]["duplicate_within_current_run"],1)
            live=live_roles([(SOURCE,x) for x in rows],strict_novelty=True)
            self.assertEqual(live[0]["role_key"],r["new_alert_previews"]["confirmed_recent"][0]["role_key"])
            self.assertIn(live[0]["role_key"],s["records"])
        seen,_=run([a],baselined())
        _,r=run([b],seen)
        self.assertEqual(sum(r["new_counts"].values()),0)
        self.assertEqual(r["suppressed_reasons"]["previously_listed_not_a_new_vacancy"],1)

    def test_first_scan_and_republication_without_original_date_unchanged(self):
        a,b=aps(24),aps(31)
        s,r=run([a,b])
        self.assertEqual(sum(r["new_counts"].values()),0)
        self.assertEqual(r["qualifying_distinct_roles"],1)
        b["evaluation"].update({"class":"manual_review","publication_status":"fresh","date_field":"Ashby.publishedAt",
                               "original_posting_date":"2026-12-14"})
        _,r=run([b],s)
        self.assertEqual(sum(r["new_counts"].values()),0)
        self.assertEqual(r["quality_diagnostics"]["fresh_untrusted_date_review_rows"],1)

    def test_non_strict_legacy_behavior_unchanged(self):
        a,b=aps(24),aps(31)
        _,r=run([a,b],strict=False)
        self.assertEqual(r["qualifying_distinct_roles"],2)
        self.assertEqual(len(live_roles([(SOURCE,a),(SOURCE,b)])),2)
