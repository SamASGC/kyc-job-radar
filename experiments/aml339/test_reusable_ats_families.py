"""Offline family qualification tests. No network or production state writes."""
import copy
import unittest
from unittest.mock import patch
import live_external_generic as g

HOST="vcfc.recruitee.com"
BASE="https://"+HOST+"/"
def offer(slug="aml-analyst",ident=1,title="AML Analyst"):
    return {"id":ident,"slug":slug,"status":"published","title":title,"careers_url":BASE+"o/"+slug}
def payload():
    return {"offers":[offer(),offer("operations",2,"Operations")]}
def jobs():
    return [{"url":BASE+"o/aml-analyst","title":"View job"},{"url":BASE+"o/operations","title":"View job"}]

class RecruiteeTests(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(g.recruitee_inventory(payload(),HOST),{"aml-analyst":"AML Analyst","operations":"Operations"})
    def test_empty(self):
        with self.assertRaises(ValueError):g.recruitee_inventory({"offers":[]},HOST)
    def test_pagination(self):
        with self.assertRaises(ValueError):g.recruitee_inventory(dict(payload(),next="x"),HOST)
    def test_duplicate_slug(self):
        d=payload();d["offers"].append(offer(ident=3))
        with self.assertRaises(ValueError):g.recruitee_inventory(d,HOST)
    def test_duplicate_id(self):
        d=payload();d["offers"][1]["id"]=1
        with self.assertRaises(ValueError):g.recruitee_inventory(d,HOST)
    def test_unpublished(self):
        d=payload();d["offers"][0]["status"]="draft"
        with self.assertRaises(ValueError):g.recruitee_inventory(d,HOST)
    def test_mismatched_slug(self):
        d=payload();d["offers"][0]["slug"]="other"
        with self.assertRaises(ValueError):g.recruitee_inventory(d,HOST)
    def test_foreign_host(self):
        d=payload();d["offers"][0]["careers_url"]="https://other.recruitee.com/o/aml-analyst"
        with self.assertRaises(ValueError):g.recruitee_inventory(d,HOST)
    def test_credentials_and_ports(self):
        for url in ("https://user@"+HOST+"/o/aml-analyst","https://"+HOST+":443/o/aml-analyst"):
            self.assertIsNone(g.recruitee_key(url,HOST))
    def test_application_links_not_listing(self):
        self.assertIsNone(g.recruitee_key(BASE+"o/aml-analyst/c/new",HOST))
    def test_hidden_and_duplicate_html(self):
        page='<a href="/o/aml-analyst">AML</a><a href="/o/aml-analyst">View</a><template><a href="/o/ghost">Ghost</a></template><a href="https://other.recruitee.com/o/alien">Foreign</a>'
        self.assertEqual(g.recruitee_visible_keys(page,HOST),{"aml-analyst"})
    def test_exact_reconciliation(self):
        out=g.recruitee_reconcile(jobs(),g.recruitee_inventory(payload(),HOST),HOST)
        self.assertEqual([x["title"] for x in out],["AML Analyst","Operations"])
    def test_missing_and_extra(self):
        for arr in (jobs()[:1],jobs()+[{"url":BASE+"o/extra"}],jobs()+jobs()[:1]):
            with self.assertRaises(ValueError):g.recruitee_reconcile(arr,g.recruitee_inventory(payload(),HOST),HOST)
    def test_wrong_route_no_http(self):
        with patch.object(g,"read_page") as fetch:
            with self.assertRaises(ValueError):g.audit_recruitee({"id":"unknown","careers_url":BASE,"route":["recruitee",HOST,"vcfc"]})
            with self.assertRaises(ValueError):g.audit_recruitee({"id":"external-vcfc","careers_url":BASE,"route":["recruitee",HOST,"wrong"]})
            fetch.assert_not_called()
    def test_guarded_full_audit_rejects_unverified_detail(self):
        row={"id":"external-vcfc","name":"VCFC","careers_url":BASE,"route":["recruitee",HOST,"vcfc"]}
        page='<a href="/o/aml-analyst">AML</a><a href="/o/operations">Ops</a>'
        import json
        evidence={"state":"listing_extracted","list_complete":True,"total_listed":2,"listing_role_keys":["one","two"],"relevant_leads":1,"audited":[{}],"unverified_in_scope":1,"listing_untrackable_count":0}
        with patch.object(g,"read_page",side_effect=["User-agent: *\nAllow: /",json.dumps(payload()),page]),patch.object(g,"audit_one",return_value=evidence):
            self.assertFalse(g.audit_recruitee(row)[1])
    def test_robots_refusal(self):
        row={"id":"external-vcfc","name":"VCFC","careers_url":BASE,"route":["recruitee",HOST,"vcfc"]}
        with patch.object(g,"read_page",return_value="User-agent: *\nDisallow: /api/") as fetch:
            with self.assertRaises(PermissionError):g.audit_recruitee(row)
            self.assertEqual(fetch.call_count,1)

class TeamtailorTests(unittest.TestCase):
    def test_shared_parser(self):
        for host in g.TEAMTAILOR_REVIEWED.values():
            page="<h2>2 jobs</h2><a href='/jobs/100-a'>One</a>"
            sitemap="<h2>Job openings</h2><a href='/jobs/100-a'>A</a><a href='/jobs/101-b'>B</a>"
            keys,key=g.teamtailor_inventory(page,sitemap,host)
            self.assertEqual(keys,{"100","101"})
            self.assertIsNone(key("https://other.example/jobs/100-a"))
    def test_missing_id(self):
        with self.assertRaises(ValueError):g.teamtailor_inventory("<h2>2 jobs</h2><a href='/jobs/100-a'>A</a>","<h2>Job openings</h2><a href='/jobs/100-a'>A</a>","careers.iute.com")
    def test_unknown_employer(self):
        with patch.object(g,"read_page") as fetch:
            with self.assertRaises(ValueError):g.audit_teamtailor_reviewed({"id":"unknown"})
            fetch.assert_not_called()
    def test_old_shine_entrypoint(self):
        page="<h2>1 jobs</h2><a href='/jobs/100-a'>A</a>"
        sitemap="<h2>Job openings</h2><a href='/jobs/100-a'>A</a>"
        self.assertEqual(g.shine_inventory(page,sitemap)[0],{"100"})
    def test_wrong_host(self):
        with patch.object(g,"read_page") as fetch:
            with self.assertRaises(ValueError):g.audit_teamtailor_reviewed({"id":"external-iute-group","careers_url":"https://careers.nordplay.com/jobs","route":["teamtailor","careers.nordplay.com",""]})
            fetch.assert_not_called()


class OneLifeTests(unittest.TestCase):
    url="https://www.onelife.com/en/join-us"
    key="/en/join-us/customer-services-associate-client-review-team"
    title="Customer Services Associate - Client Review Team"
    def test_exact_card(self):
        pattern=g.SCALE_DIRECT["external-onelife"][1]
        html='<h2>Current career opportunities with OneLife</h2><h3>'+self.title+'</h3><a href="'+self.key+'">See the offer</a>'
        self.assertEqual(g.onelife_cards(html,self.url,pattern),{self.key:self.title})
        with self.assertRaises(ValueError):g.onelife_cards(html+'<h3>Missing detail</h3>',self.url,pattern)
        with self.assertRaises(ValueError):g.onelife_cards(html.replace(self.key,"https://other.example/job"),self.url,pattern)
    def test_explicit_email_and_identity(self):
        from types import SimpleNamespace
        job={"title":self.title,"url":"https://www.onelife.com"+self.key,
             "description":"Review and analyse client documentation for financial crime. "*8}
        job["_page"]={"final_url":job["url"]}
        wording="Interested candidates should submit their application, only your CV, to the following email address: hr@onelife.com"
        job["_parser"]=SimpleNamespace(h1=[self.title],visible=lambda:wording)
        self.assertEqual(g.onelife_verify_email(job,{self.key:self.title})["apply_url"],job["url"])
        for bad in ("Contact us hr@onelife.com",wording+" This job is no longer available"):
            job["_parser"].visible=lambda:bad
            with self.assertRaises(ValueError):g.onelife_verify_email(job,{self.key:self.title})
        job["_parser"].visible=lambda:wording
        job["_page"]["final_url"]="https://www.onelife.com/en/join-us/other"
        with self.assertRaises(ValueError):g.onelife_verify_email(job,{self.key:self.title})

if __name__=="__main__":unittest.main()
