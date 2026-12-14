"""Verify productivity metrics do not turn repeated observations into openings."""
import unittest
from scripts.aml339_source_productivity import analyse

def source(id,status="verified",listed=2,reason=None):
    return {"id":id,"status":status,"listed":listed,"relevant":1,"reason":reason}
def job(id,title,url,duties,key="one",new=False,lane="promising_date_unconfirmed"):
    return {"employer_id":id,"title":title,"url":url,"confirmed_job_duties":duties,
            "role_key":key,"new_in_scan":new,"lane":lane}
def snap(day,sources,jobs=(),hour=12):
    return ("revision"+str(day)+str(hour),{"schema":"aml339_desktop_v1",
             "checked_at_utc":f"2026-12-{day:02d}T{hour:02d}:00:00+00:00",
             "sources":sources,"sources_expected":len(sources),
             "sources_complete":sum(s["status"]=="verified" for s in sources),"jobs":list(jobs)})

class SourceProductivityTests(unittest.TestCase):
    def test_title_edits_and_repeated_rows_are_one_listing(self):
        a=job("bank","Account Analyst deadline 24","https://example.org/jobs/123456",["SoF"],"one")
        b=job("bank","Account Analyst deadline 31","https://example.org/jobs/123456/",["SoF","SoW"],"two",True)
        d=analyse([snap(10,[source("bank")],[a]),snap(11,[source("bank")],[b,b])])
        self.assertEqual(d["distinct_published_roles"],1)
        self.assertEqual(d["distinct_by_priority"]["A"],1)
        self.assertEqual(d["roles"][0]["publication_appearances"],2)
        self.assertEqual(d["roles"][0]["role_keys"],["one","two"])
        self.assertEqual(d["distinct_ever_new"],1)

    def test_shared_careers_page_different_titles_remain_distinct(self):
        a=job("bank","AML Analyst","https://example.org/careers",["TM"])
        b=job("bank","KYC Analyst","https://example.org/careers",["CDD/EDD/KYB"],"two")
        d=analyse([snap(10,[source("bank")],[a,b])])
        self.assertEqual(d["distinct_published_roles"],2)
        self.assertEqual(d["distinct_by_priority"],{"A":0,"B":1,"C":1,"unknown":0})

    def test_coverage_exposure_and_rotation_separate(self):
        d=analyse([snap(10,[source("bank"),source("unseen","failed",reason="workday_scheduled_deferred")]),
                   snap(11,[source("bank"),source("unseen","failed",reason="workday_scheduled_deferred"),
                            source("new","failed",reason="greenhouse_scheduled_deferred")]),
                   snap(12,[source("bank"),source("unseen","failed",reason="workday_scheduled_deferred"),source("new")])])
        self.assertEqual(d["never_verified"],1)
        self.assertEqual(d["verified_any"],2)
        self.assertEqual(d["always_verified_no_published_roles"],1)
        self.assertEqual(d["verified_in_last_24h"],2)
        n=next(s for s in d["sources"] if s["source"]=="new")
        self.assertEqual(n["configured_scans"],2)
        self.assertEqual(n["verified_scans"],1)

    def test_best_historical_priority_is_not_latest_eligibility(self):
        a=job("bank","AML Analyst","https://example.org/jobs/123456",["SoF"])
        b={**a,"confirmed_job_duties":["TM"]}
        d=analyse([snap(10,[source("bank")],[a]),snap(11,[source("bank")],[b]),
                   snap(12,[source("bank")])])
        self.assertEqual(d["roles"][0]["historical_priorities"],["A","B"])
        self.assertEqual(d["roles"][0]["last_observed"],"2026-12-11T12:00:00+00:00")
        self.assertEqual(d["distinct_by_priority"]["A"],1)

    def test_invalid_source_or_duplicate_publication_fails(self):
        with self.assertRaises(ValueError):
            analyse([snap(10,[source("bank","failed")],[job("bank","AML","https://example.org/jobs/123456",["PEP"])])])
        with self.assertRaises(ValueError):
            analyse([snap(10,[source("bank")]),snap(10,[source("bank")])])
        with self.assertRaises(ValueError):
            analyse([snap(10,[source("bank"),source("bank")])])
