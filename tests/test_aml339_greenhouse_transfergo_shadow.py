"""Offline exact original-parser comparison of the TransferGo pilot."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from test_aml339_greenhouse_original_replay import entries,payload,response

class TransferGoShadowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            z.extractall(cls.tmp.name)
            cls.sources={x["id"]:x for x in json.loads(z.read("fuentes.json"))["sources"] if x["id"] in {"transfergo","n26","bvnk"}}
            cls.source=cls.sources["transfergo"]
        cls.paths=[str(Path("experiments/aml339").resolve()),cls.tmp.name]
        sys.path[:0]=cls.paths
    @classmethod
    def tearDownClass(cls):
        for p in cls.paths:sys.path.remove(p)
        cls.tmp.cleanup()

    def run_audit(self,shadow,*,bad_count=False,bad_content=False,source=None,detail_language=None):
        source=source or self.source
        import live_e2e18_full as audit
        _,host,token=source["route"]
        region=".eu" if ".eu.greenhouse.io" in host else ""
        endpoint=f"https://{host}/v1/boards/{token}/jobs"
        expanded=payload()
        for row in expanded["jobs"]:
            row["absolute_url"]=f"https://job-boards{region}.greenhouse.io/{token}/jobs/{row['id']}"
        if bad_count:expanded["meta"]["total"]+=1
        if bad_content:expanded["jobs"][0].pop("content")
        basic={"meta":expanded["meta"],"jobs":[{k:v for k,v in j.items() if k!="content"} for j in expanded["jobs"]]}
        pages={endpoint+"?content=false":json.dumps(basic),endpoint+"?content=true":json.dumps(expanded)}
        date=dt.datetime.now(dt.timezone.utc).date().isoformat()
        for n,title,loc,body in entries():
            if n==42 and detail_language is not None:
                body=body.replace("Fluent Maltese required.",detail_language)
            pages[f"https://{host}/v1/boards/{token}/jobs/{n}?questions=true"]=json.dumps(
                {"id":n,"title":title,"content":body,"first_published":date,
                 "company_name":"TransferGo","questions":[{"label":"Resume"}]})
            pages[f"https://job-boards{region}.greenhouse.io/{token}/jobs/{n}"]=f"<html><body><h1>{title}</h1><form><input type='email'><input type='file'></form></body></html>"
        calls=[]
        def opener(req,**kw):
            url=req.full_url;calls.append(url)
            if url not in pages:raise AssertionError("Unexpected simulated request: "+url)
            return response(url,pages[url])
        with patch("amlradar.net.ur.urlopen",side_effect=opener),patch("amlradar.net.time.sleep"):
            result=audit.audit_one(source,greenhouse_shadow=shadow)
        return result,calls

    def test_replaces_exactly_one_request_and_keeps_real_checks(self):
        old,old_calls=self.run_audit(False)
        new,calls=self.run_audit(True)
        self.assertEqual(len(old_calls),5,old)
        self.assertEqual(len(calls),5,new)
        self.assertTrue(old_calls[0].endswith("content=false"))
        self.assertTrue(calls[0].endswith("content=true"))
        self.assertEqual(old_calls[1:],calls[1:])
        for field in ("state","list_complete","total_listed","relevant_leads","unverified_in_scope",
                      "listing_role_keys","attempted_in_scope_details","audited","selection_diagnostics"):
            self.assertEqual(old[field],new[field],field)
        self.assertEqual(new["state"],"listing_extracted")
        self.assertEqual(new["unverified_in_scope"],0)
        proof=new["greenhouse_shadow"]
        self.assertEqual(proof["status"],"shadow_computed",proof)
        self.assertEqual(proof["production_skips"],0)
        self.assertEqual(proof["additional_listing_requests"],0)
        self.assertEqual(proof["detail_comparison"],{"detail_language_barrier_present":1})
        self.assertEqual(proof["exact_clause_comparison"],{"exact_clause_match":1})
        self.assertEqual(proof["expanded_only_possible_geo"],1)
        print("WAVE131_REPLAY",json.dumps({"before":len(old_calls),"after":len(calls),"unchanged_audit":True,"shadow":proof},sort_keys=True),flush=True)

    def test_bad_inventory_fails_without_fallback(self):
        result,calls=self.run_audit(True,bad_count=True)
        self.assertEqual(result["state"],"listing_failed")
        self.assertEqual(len(calls),1)
        self.assertTrue(calls[0].endswith("content=true"))
        self.assertNotIn("greenhouse_shadow",result)

    def test_missing_shadow_description_keeps_ordinary_checks(self):
        result,calls=self.run_audit(True,bad_content=True)
        self.assertEqual(len(calls),5)
        self.assertEqual(result["state"],"listing_extracted")
        self.assertEqual(result["unverified_in_scope"],0)
        self.assertEqual(result["greenhouse_shadow"]["status"],"shadow_contract_unproved")
        self.assertEqual(result["greenhouse_shadow"]["detail_comparison"],{})
        self.assertEqual(result["greenhouse_shadow"]["exact_clause_comparison"],{})

    def test_unreviewed_identity_never_calls_original(self):
        from greenhouse_transfergo_shadow import listing
        from unittest.mock import Mock
        board=Mock()
        with self.assertRaises(ValueError):
            listing(board,dict(self.source,id="other"),candidate=Mock(),evaluate=Mock(),
                    geography=Mock(),sections=Mock(),plain=Mock())
        board.js.assert_not_called()
        board.listing.assert_not_called()

    def test_all_three_pinned_core_routes(self):
        for sid,source in self.sources.items():
            with self.subTest(sid=sid):
                old,before=self.run_audit(False,source=source)
                new,after=self.run_audit(True,source=source)
                self.assertEqual(len(before),5,old)
                self.assertEqual(len(after),5,new)
                self.assertEqual(before[1:],after[1:])
                self.assertEqual(new["state"],"listing_extracted",new)
                self.assertEqual(old["audited"],new["audited"])
                self.assertEqual(old["listing_role_keys"],new["listing_role_keys"])
                self.assertEqual(new["greenhouse_shadow"]["status"],"shadow_computed",new)
                self.assertEqual(new["greenhouse_shadow"]["production_skips"],0)
                self.assertEqual(new["greenhouse_shadow"]["detail_comparison"],{"detail_language_barrier_present":1})
                print("WAVE132_REPLAY",json.dumps({"source":sid,"route":source["route"],"before":len(before),"after":len(after),"unchanged_audit":True}),flush=True)
        self.assertEqual(set(self.sources),{"transfergo","n26","bvnk"})

    def test_exact_clause_disagreement_even_when_same_barrier(self):
        for changed,expected in (("Fluent German required.","exact_clause_different"),
                                 ("Maltese is an advantage.","exact_clause_absent")):
            with self.subTest(changed=changed):
                result,calls=self.run_audit(True,detail_language=changed)
                self.assertEqual(len(calls),5)
                self.assertEqual(result["state"],"listing_extracted")
                self.assertEqual(result["unverified_in_scope"],0)
                proof=result["greenhouse_shadow"]
                self.assertEqual(proof["exact_clause_comparison"],{expected:1})
                self.assertEqual(proof["production_skips"],0)
                self.assertNotIn(changed,json.dumps(proof))

    def test_description_only_review_is_not_an_audited_role(self):
        from two_lane_alert_preview import triage
        old,before=self.run_audit(False)
        new,after=self.run_audit(True)
        self.assertEqual(len(before),len(after))
        self.assertEqual(old["audited"],new["audited"])
        self.assertEqual(old["listing_role_keys"],new["listing_role_keys"])
        leads=new["greenhouse_listing_only_review"]
        self.assertEqual(len(leads),1,new)
        lead=leads[0]
        self.assertIn(lead["listing_key"],new["listing_role_keys"])
        self.assertTrue(lead["url"].endswith("/45"))
        self.assertTrue(lead["listing_duty_signals"])
        self.assertIs(lead["application_verified"],False)
        self.assertIsNone(lead["original_posting_date"])
        self.assertIs(lead["new_vacancy_verified"],False)
        self.assertIsNone(triage("transfergo",lead)[0])
        self.assertNotIn(lead["url"],[x["url"] for x in new["audited"]])
        self.assertNotIn(lead["url"],json.dumps(new["greenhouse_shadow"]))
        self.assertEqual(new["greenhouse_shadow"]["review_retained"],1)

    def test_unproved_shadow_never_retains_review_leads(self):
        new,after=self.run_audit(True,bad_content=True)
        self.assertEqual(new["greenhouse_listing_only_review"],[])
        self.assertEqual(new["greenhouse_shadow"]["review_retained"],0)
