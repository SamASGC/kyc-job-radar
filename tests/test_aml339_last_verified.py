import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from scripts.aml339_last_verified import merge,render,desktop,full_detail_sources,SCHEMA
T=dt.datetime(2026,12,11,0,57,tzinfo=dt.timezone.utc)
def job(sid,key="a"):
    return {"role_key":key*24,"employer_id":sid,"title":"AML Specialist <test>",
            "url":"https://careers.example.com/jobs/1","location":"Madrid","lane":"confirmed_recent",
            "original_date":"2026-12-10","confirmed_job_duties":["PEP"],"geography":"target",
            "first_seen":T.isoformat(),"new_in_scan":True}
def desk(at,verified,jobs,ids=("n26","bvnk","wise")):
    return {"schema":"aml339_desktop_v1","checked_at_utc":at.isoformat(),"novelty_guard_enabled":True,
            "sources_expected":len(ids),"sources_complete":len(verified),
            "sources":[{"id":s,"status":"verified" if s in verified else "failed",
                        "reason":None if s in verified else "greenhouse_scheduled_deferred"} for s in ids],
            "jobs":jobs}
class LastVerified(unittest.TestCase):
    def setUp(self):
        self.prev=desk(T,{"n26","wise"},[job("n26"),job("wise","b")])
        self.cur=desk(T+dt.timedelta(hours=1),{"wise"},[job("wise","b")])
    def test_seed_and_separation(self):
        doc=merge(self.cur,self.prev,None,{"wise"})
        self.assertEqual(doc["historical_only_count"],1)
        j=doc["historical_jobs"][0]
        self.assertEqual(j["employer_id"],"n26")
        self.assertFalse(j["new_in_scan"])
        self.assertEqual(j["status"],"historical_not_reverified")
        self.assertEqual(j["last_verified_at"],T.isoformat())
        self.assertEqual(j["observation_basis"],"previous_published_desktop")
        self.assertEqual(doc["snapshots"]["wise"]["basis"],"complete_source_audit")
        self.assertIn("&lt;test&gt;",render(doc))
        self.assertNotIn("Nueva en este seguimiento",render(doc))
    def test_verified_zero_replaces(self):
        doc=merge(self.cur,self.prev,None,{"wise"})
        later=desk(T+dt.timedelta(hours=2),{"n26","wise"},[])
        d=merge(later,self.cur,doc,{"n26","wise"})
        self.assertEqual(d["snapshots"],{})
        self.assertEqual(d["historical_jobs"],[])
    def test_partial_does_not_remove_historical(self):
        cur=desk(T+dt.timedelta(hours=1),{"n26","wise"},[])
        doc=merge(cur,self.prev,None,{"wise"})
        self.assertEqual(doc["historical_jobs"][0]["source_reason"],"detail_coverage_incomplete")
    def test_current_duplicate_suppressed(self):
        cur=desk(T+dt.timedelta(hours=1),{"n26","wise"},[job("n26")])
        doc=merge(cur,self.prev,None,{"wise"})
        self.assertEqual(doc["historical_jobs"],[])
        self.assertEqual(doc["snapshots"]["n26"]["observed_at"],T.isoformat())
    def test_expiry_does_not_reset_time(self):
        d=merge(self.cur,self.prev,None,{"wise"})
        later=desk(T+dt.timedelta(days=7,seconds=1),{"wise"},[])
        r=merge(later,self.cur,d,{"wise"})
        self.assertEqual(r["snapshots"],{})
    def test_removed_source_not_retained(self):
        cur=desk(T+dt.timedelta(hours=1),{"wise"},[],ids=("wise",))
        self.assertFalse(merge(cur,self.prev,None,{"wise"})["snapshots"])
    def test_invalid_prior(self):
        old=merge(self.cur,self.prev,None,{"wise"})
        old["snapshots"]["n26"]["observed_at"]=(T+dt.timedelta(days=3)).isoformat()
        with self.assertRaises(ValueError):merge(self.cur,self.prev,old,{"wise"})
    def test_no_claim_from_unverified_source(self):
        with self.assertRaises(ValueError):merge(self.cur,self.prev,None,{"n26"})
    def test_unsafe_url(self):
        self.prev["jobs"][0]["url"]="javascript:alert(1)"
        with self.assertRaises(ValueError):merge(self.cur,self.prev,None,{"wise"})
    def test_invalid_source_count(self):
        self.cur["sources_complete"]=3
        with self.assertRaises(ValueError):desktop(self.cur)
    def test_full_detail_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source_wise.json"
            row={"source_id":"wise","state":"listing_extracted","list_complete":True,
                 "unverified_in_scope":0,"listing_untrackable_count":0,"relevant_leads":0,"audited":[]}
            doc={"mode":"READ_ONLY_ISOLATED_NO_PRODUCTION_DATA","total_configured_sources":339,"sources":[row]}
            p.write_text(json.dumps(doc))
            self.assertEqual(full_detail_sources([p],{"wise"}),{"wise"})
            row["unverified_in_scope"]=1;p.write_text(json.dumps(doc))
            self.assertEqual(full_detail_sources([p],{"wise"}),set())
            with self.assertRaises(ValueError):full_detail_sources([p],{"wise","n26"})
    def test_actual_production_seed(self):
        p=Path("public/aml339/desktop.json")
        doc=json.loads(p.read_text())
        at,by,verified,jobs=desktop(doc)
        result=merge(doc,doc,None,verified)
        self.assertEqual(result["historical_only_count"],0)
        self.assertEqual(sum(len(x["jobs"]) for x in result["snapshots"].values()),len(doc["jobs"]))
