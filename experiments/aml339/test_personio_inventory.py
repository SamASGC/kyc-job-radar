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

class PersonioLocalizationTests(unittest.TestCase):
    def test_localized_description_preserves_identity_and_date(self):
        value="Revisar documentación de clientes y realizar comprobaciones KYC. "*5
        raw="<workzag-jobs><position><id>123</id><name>Operations Specialist</name><jobDescriptions><jobDescription><name>Tus tareas</name><value><![CDATA[<p>"+value+"</p>]]></value></jobDescription></jobDescriptions></position></workzag-jobs>"
        desc=g.personio_xml_descriptions(raw)
        jobs=[{"url":BASE+"job/123?language=en","title":"Operations Specialist","description":"","date":None}]
        out=g.personio_localize_jobs(jobs,{"123":"Operations Specialist"},desc,HOST,"es","external-novicap")[0]
        self.assertIn("Tus tareas",out["description"])
        self.assertEqual(out["url"],BASE+"job/123?language=es")
        self.assertIsNone(out["date"])
    def test_general_interest_is_not_a_vacancy(self):
        jobs=[{"url":BASE+"job/2516722?language=en","title":"Talent Pool","description":""}]
        self.assertTrue(g.personio_localize_jobs(jobs,{"2516722":"Talent Pool"},{"2516722":""},HOST,"es","external-novicap")[0]["_general_interest_only"])
        with self.assertRaises(ValueError):
            g.personio_localize_jobs(jobs,{"2516722":"Talent Pool"},{"2516722":"New actual duties"},HOST,"es","external-novicap")
    def test_same_requisition_application_only(self):
        from types import SimpleNamespace
        job={"title":"Operations Specialist","_page":{"final_url":BASE+"job/123?language=es"},"_parser":SimpleNamespace(h1=["Operations Specialist"],links=[{"url":BASE+"job/999/apply?language=es"},{"url":BASE+"job/123/apply?language=es"}])}
        g.personio_confirm_detail(job,HOST,"123","Operations Specialist")
        self.assertEqual(job["apply_url"],BASE+"job/123/apply?language=es")
        with self.assertRaises(ValueError):g.personio_confirm_detail(job,HOST,"999","Operations Specialist")
        job["_parser"].links=[{"url":BASE+"job/999/apply?language=es"}]
        with self.assertRaises(ValueError):g.personio_confirm_detail(job,HOST,"123","Operations Specialist")

class Regulator50AdapterTests(unittest.TestCase):
    def test_nomupay_exact_html_xml_current_identities(self):
        from regulator50_inventory import inventory_proof
        sid="reg50-nomupay-europe";base="https://nomupay.jobs.personio.com/"
        row={"id":sid,"name":"NomuPay","careers_url":base,"route":["personio","nomupay.jobs.personio.com",""]}
        urls=[base+"job/2867287",base+"job/2888667"]
        titles=["Head of Relationship Management","Senior Analyst / Assistant Manager - General Ledger"]
        feed="<workzag-jobs>"+''.join("<position><id>"+u.split("/")[-1]+"</id><name>"+t+"</name></position>" for u,t in zip(urls,titles))+"</workzag-jobs>"
        html=''.join('<a href="'+u+'">'+t+'</a>' for u,t in zip(urls,titles))
        jobs=[{"url":u,"title":t} for u,t in zip(urls,titles)]
        expected=inventory_proof(sid,urls)
        def run(*a,**k):
            parsed=g.Board.listing(object())
            self.assertEqual(len(parsed),2)
            return {"source_id":sid,"state":"listing_extracted","list_complete":True,
                    "total_listed":2,"listing_role_keys":expected["expected_listing_role_keys"],
                    "relevant_leads":0,"audited":[],"unverified_in_scope":0,
                    "listing_untrackable_count":0,"errors":[]}
        with patch.object(g,"read_page",side_effect=["User-agent: *\nAllow: /",feed,html]),patch.object(g.Board,"listing",return_value=jobs),patch.object(g,"audit_one",side_effect=run):
            role,ok=g.audit_config(row)
        self.assertTrue(ok)
        self.assertEqual(role["inventory_reconciliation"],expected)
        with patch.object(g,"read_page",side_effect=["User-agent: *\nAllow: /",feed,html.replace(urls[0],base+"job/999")]),patch.object(g,"audit_one") as audit:
            with self.assertRaises(ValueError):g.audit_config(row)
            audit.assert_not_called()

    def test_mifinity_exact_section_and_board_identity(self):
        from regulator50_inventory import inventory_proof
        sid="reg50-mifinity-malta";base="https://mifinity.com"
        pattern=r"^/career/[a-z0-9-]+/?$"
        row={"id":sid,"name":"MiFinity","careers_url":base+"/careers/","route":["site_jobs","mifinity.com",pattern],"job_pattern":pattern}
        urls=[base+"/career/qa-engineer/",base+"/career/marketing-lead-belfast/",base+"/career/marketing-lead-dublin/"]
        titles=["QA Engineer","Marketing Lead","Marketing Lead"]
        html="<h2>Open roles</h2>"+''.join('<h2><a href="'+u+'">'+t+'</a></h2>' for u,t in zip(urls,titles))+"<h2>Benefits That Support Your Life</h2>"
        jobs=[{"url":u,"title":t} for u,t in zip(urls,titles)]
        expected=inventory_proof(sid,urls)
        def run(*a,**k):
            self.assertEqual(len(g.Board.listing(object())),3)
            return {"source_id":sid,"state":"listing_extracted","list_complete":True,
                    "total_listed":3,"listing_role_keys":expected["expected_listing_role_keys"],
                    "relevant_leads":0,"audited":[],"unverified_in_scope":0,
                    "listing_untrackable_count":0,"errors":[]}
        with patch.object(g,"read_page",side_effect=["User-agent: *\nAllow: /",html]),patch.object(g.Board,"listing",return_value=jobs),patch.object(g,"audit_one",side_effect=run):
            role,ok=g.audit_config(row)
        self.assertTrue(ok)
        self.assertEqual(role["inventory_reconciliation"],expected)
        with patch.object(g,"read_page",side_effect=["User-agent: *\nAllow: /",html]),patch.object(g.Board,"listing",return_value=jobs[:2]),patch.object(g,"audit_one",side_effect=lambda *a,**k:g.Board.listing(object())):
            with self.assertRaises(ValueError):g.audit_config(row)

if __name__=="__main__":unittest.main()
