import json,unittest
from unittest.mock import patch
import live_external_generic as g

HOST="novicap.jobs.personio.com"
BASE="https://"+HOST+"/"
FEED="<workzag-jobs><position><id>123</id><name>AML Analyst</name></position><position><id>456</id><name>Operations Specialist</name></position></workzag-jobs>"
PAGE='<a href="/job/123?language=es">AML</a><a href="/job/456">Operations</a>'
ROW={"id":"external-novicap","name":"Novicap","careers_url":BASE,"route":["personio",HOST,""]}
class PersonioTests(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(g.personio_xml_inventory(FEED),{"123":"AML Analyst","456":"Operations Specialist"})
    def test_bad_inventory(self):
        for raw in ("<html/>","<workzag-jobs/>",FEED.replace("456","123"),FEED.replace("<id>123</id>","<id>123</id><id>999</id>"),FEED.replace("AML Analyst",""),FEED.replace("<id>123","<id>0"),"<!DOCTYPE x>"+FEED):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):g.personio_xml_inventory(raw)
    def test_exact_urls(self):
        self.assertEqual(g.personio_key(BASE+"job/123?language=en",HOST),"123")
        for u in (BASE+"job/123?apply",BASE+"job/123#x","https://other.jobs.personio.com/job/123",BASE+"job/123/extra",BASE+"job/0123"):
            self.assertIsNone(g.personio_key(u,HOST))
    def test_visible(self):
        self.assertEqual(g.personio_html_keys(PAGE+'<script><a href="/job/999">X</a></script><template><a href="/job/888">X</a></template>',HOST),{"123","456"})
    def test_exact_reconcile(self):
        jobs=[{"url":BASE+"job/123","title":"View"},{"url":BASE+"job/456","title":"Operations Specialist"}]
        out=g.personio_reconcile(jobs,g.personio_xml_inventory(FEED),HOST)
        self.assertEqual(out[0]["title"],"AML Analyst")
        self.assertNotIn("date",out[0])
    def test_partial_and_duplicate(self):
        for jobs in ([{"url":BASE+"job/123"}],[{"url":BASE+"job/123"},{"url":BASE+"job/123"}],[{"url":BASE+"job/123"},{"url":BASE+"job/999"}]):
            with self.assertRaises(ValueError):g.personio_reconcile(jobs,g.personio_xml_inventory(FEED),HOST)
    def test_wrong_tenant_no_network(self):
        with patch.object(g,"read_page") as fetch:
            with self.assertRaises(ValueError):g.audit_personio(dict(ROW,careers_url="https://other.jobs.personio.com/"))
            fetch.assert_not_called()
    def test_robots_gate(self):
        with patch.object(g,"read_page",return_value="User-agent: *\nDisallow: /xml") as fetch:
            with self.assertRaises(PermissionError):g.audit_personio(ROW)
            self.assertEqual(fetch.call_count,1)
    def test_inventory_mismatch(self):
        with patch.object(g,"read_page",side_effect=["User-agent: *\nAllow: /",FEED,'<a href="/job/123">AML</a>']),patch.object(g,"audit_one") as audit:
            with self.assertRaises(ValueError):g.audit_personio(ROW)
            audit.assert_not_called()
    def test_detail_gate(self):
        result={"state":"listing_extracted","list_complete":True,"total_listed":2,"listing_role_keys":["one","two"],"relevant_leads":2,"audited":[{},{}],"unverified_in_scope":1,"listing_untrackable_count":0}
        with patch.object(g,"read_page",side_effect=["User-agent: *\nAllow: /",FEED,PAGE]),patch.object(g,"audit_one",return_value=result):
            self.assertFalse(g.audit_personio(ROW)[1])
    def test_success_and_restore_selector(self):
        previous=g.audit.candidate
        result={"state":"listing_extracted","list_complete":True,"total_listed":2,"listing_role_keys":["one","two"],"relevant_leads":2,"audited":[{},{}],"unverified_in_scope":0,"listing_untrackable_count":0}
        def verify(*a,**k):
            self.assertTrue(g.audit.candidate({"title":"Operations Specialist"}))
            return result
        with patch.object(g,"read_page",side_effect=["User-agent: *\nAllow: /",FEED,PAGE]),patch.object(g,"audit_one",side_effect=verify):
            self.assertTrue(g.audit_personio(ROW)[1])
        self.assertIs(g.audit.candidate,previous)
if __name__=="__main__":unittest.main()
