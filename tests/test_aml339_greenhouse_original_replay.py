"""Measure the original pinned extractor against reconstructed responses only."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from collections import Counter

from greenhouse_shadow_screen import shadow_screen

HOST="boards-api.greenhouse.io"
BOARD="example"
LIST=f"https://{HOST}/v1/boards/{BOARD}/jobs?content=false"
SOURCE={"id":"example","name":"Example","route":["greenhouse",HOST,BOARD],"careers_url":"https://job-boards.greenhouse.io/example"}
DUTIES="Responsibilities\nPerform PEP screening, conduct sanctions screening and investigate adverse media alerts for customers. Review evidence, document decisions and escalate discrepancies to the financial crime team.\nRequirements\nFluent English required."
def entries():
    return [
        (42,"AML Analyst","Malta",DUTIES+"\nFluent Maltese required."),
        (43,"KYC Analyst","Madrid, Spain",DUTIES),
        (44,"AML Analyst","United States",DUTIES),
        (45,"Operations Support Specialist","Lithuania",DUTIES),
        (46,"Software Engineer","Malta","Develop software and maintain systems."),
    ]
def payload():
    return {"meta":{"total":len(entries())},"jobs":[
        {"id":n,"internal_job_id":n+100,"title":title,"location":{"name":loc},
         "absolute_url":f"https://job-boards.greenhouse.io/{BOARD}/jobs/{n}",
         "updated_at":"2026-12-16T12:00:00Z","content":body}
        for n,title,loc,body in entries()]}
def response(url,body):
    class Response:
        status=200
        headers=type("Headers",(),{"get_content_charset":lambda self:"utf-8"})()
        def __init__(self):self.url=url
        def read(self,*args):return body.encode()
        def __enter__(self):return self
        def __exit__(self,*args):return False
    return Response()

class GreenhouseOriginalReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            z.extractall(cls.tmp.name)
        cls.paths=[str(Path("experiments/aml339").resolve()),cls.tmp.name]
        sys.path[:0]=cls.paths
    @classmethod
    def tearDownClass(cls):
        for p in cls.paths:sys.path.remove(p)
        cls.tmp.cleanup()

    def test_pinned_original_request_path_and_shadow_cost(self):
        from amlradar.net import Client
        from amlradar.sources import Board
        from amlradar.model import plain
        import live_e2e18_full as audit
        import quality_audit as qa
        calls=[]
        date=dt.datetime.now(dt.timezone.utc).isoformat()
        expanded=payload()
        basic={"meta":expanded["meta"],"jobs":[{k:v for k,v in j.items() if k!="content"} for j in expanded["jobs"]]}
        pages={LIST:json.dumps(basic)}
        for n,title,loc,body in entries():
            pages[f"https://{HOST}/v1/boards/{BOARD}/jobs/{n}?questions=true"]=json.dumps(
                {"id":n,"title":title,"content":body,"first_published":date,
                 "company_name":"Example","questions":[{"label":"Resume"}]})
            pages[f"https://job-boards.greenhouse.io/{BOARD}/jobs/{n}"]=f"<html><body><h1>{title}</h1><form><input type='email'><input type='file'></form></body></html>"
        def open_mock(req,**kw):
            url=req.full_url
            calls.append(url)
            if url not in pages:raise AssertionError("Unexpected simulated request: "+url)
            return response(url,pages[url])
        with patch("amlradar.net.ur.urlopen",side_effect=open_mock),patch("amlradar.net.time.sleep"):
            result=audit.audit_one(SOURCE)
        self.assertEqual(result["state"],"listing_extracted",result)
        self.assertEqual(result["unverified_in_scope"],0,result)
        self.assertEqual(len(calls),len(set(calls)),calls)
        self.assertEqual(len(calls),5,calls)
        self.assertEqual(result["attempted_in_scope_details"],2)
        self.assertEqual(result["skipped_details_outside_geo"],1)
        # Feed the exact same expanded snapshot to the original listing parser,
        # not a second live request. Its output still omits listing descriptions.
        with patch.object(Client,"json",return_value=expanded) as read:
            jobs=Board(SOURCE,Client()).listing()
        read.assert_called_once_with(LIST,None)
        self.assertTrue(all(not j.get("description") for j in jobs))
        report=shadow_screen(expanded,BOARD,jobs,candidate=qa.candidate,evaluate=qa.evaluate,
                             geography=qa.role_geography,sections=qa.sections,plain=plain)
        self.assertEqual(report["baseline_minimum_distinct_requests"],len(calls))
        self.assertEqual(report["exact_mandatory_language_shadow"],1)
        self.assertEqual(report["hypothetical_requests_avoided_if_independently_approved"],2)
        self.assertEqual(report["expanded_only_possible_geo"],1)
        self.assertEqual(report["production_skips"],0)
        self.assertFalse(report["production_verified"])
        print("GH_REPLAY",json.dumps({"simulated_original_opener_calls":len(calls),"unique_calls":len(set(calls)),"shadow":report},sort_keys=True),flush=True)

    def test_optional_language_and_mismatched_inventory_never_shadow_skip(self):
        from amlradar.net import Client
        from amlradar.sources import Board
        from amlradar.model import plain
        import quality_audit as qa
        expanded=payload()
        expanded["jobs"][0]["content"]=DUTIES+"\nMaltese is an advantage."
        with patch.object(Client,"json",return_value=expanded):
            jobs=Board(SOURCE,Client()).listing()
        kwargs=dict(candidate=qa.candidate,evaluate=qa.evaluate,geography=qa.role_geography,sections=qa.sections,plain=plain)
        self.assertEqual(shadow_screen(expanded,BOARD,jobs,**kwargs)["exact_mandatory_language_shadow"],0)
        with self.assertRaises(ValueError):shadow_screen(expanded,BOARD,jobs[:-1],**kwargs)
        jobs[0]["title"]="Different role"
        with self.assertRaises(ValueError):shadow_screen(expanded,BOARD,jobs,**kwargs)
