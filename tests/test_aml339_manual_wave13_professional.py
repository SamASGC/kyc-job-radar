import datetime as dt
import unittest
from scripts import aml339_manual_discovery as d
from scripts import aml339_manual_review as m
from experiments.aml339.talexio_inventory_proof import page_ids,complete_inventory

NOW=dt.datetime(2026,12,10,tzinfo=dt.timezone.utc)
SLUGS=list(d.BAKER_ROLES)
BASE=m.SOURCE_URLS["Baker Tilly Malta"]
def listing(slugs=SLUGS):
    return "<h1>Vacancies</h1>"+"".join(f'<h2>{d.BAKER_ROLES[s]}</h2><a href="{BASE}{s}/">Details and application</a>' for s in slugs)
def detail(slug,extra="",duties="Perform due diligence and screening."):
    return f"<h1>{d.BAKER_ROLES[slug]}</h1><h2>Role responsibilities</h2><p>{duties}</p><h2>Educational and skill requirements</h2><p>English, with proficiency in Maltese considered an asset. {extra}</p><h2>Job location</h2><p>Pietà, Malta</p><h2>Join our team</h2>"
def fetch(url):
    return detail(url.rstrip("/").rsplit("/",1)[1])

class BakerTillyTests(unittest.TestCase):
    def test_two_manual_only(self):
        rows,n=d.baker_tilly(listing(),NOW,fetch)
        self.assertEqual((len(rows),n),(2,2))
        doc=m.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)
        self.assertTrue(all(not r["application_verified"] and r["original_date"] is None for r in doc["entries"]))
        self.assertEqual(m.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW+dt.timedelta(hours=72))["entries"],[])
    def test_disappeared_role(self):
        rows,n=d.baker_tilly(listing(SLUGS[:1]),NOW,fetch)
        self.assertEqual((len(rows),n),(1,1))
    def test_unrelated_board_link(self):
        self.assertEqual(d.baker_tilly('<h1>Vacancies</h1><a href="https://evil.example/careers/vacancies/customer-due-diligence-cdd-associate/">Details</a>',NOW,fetch),([],0))
    def test_mandatory_language(self):
        rows,n=d.baker_tilly(listing(),NOW,lambda u:detail(u.rstrip("/").rsplit("/",1)[1],"Fluent Maltese required."))
        self.assertEqual(rows,[])
    def test_experience_barrier(self):
        rows,n=d.baker_tilly(listing(),NOW,lambda u:detail(u.rstrip("/").rsplit("/",1)[1],"At least 5 years experience."))
        self.assertEqual(rows,[])
    def test_missing_screening(self):
        with self.assertRaises(ValueError):d.baker_tilly(listing(),NOW,lambda u:detail(u.rstrip("/").rsplit("/",1)[1],duties="File documents."))
    def test_wrong_role(self):
        with self.assertRaises(ValueError):d.baker_tilly(listing(),NOW,lambda u:"<h1>Other role</h1>")
    def test_closed(self):
        rows,n=d.baker_tilly(listing(),NOW,lambda u:detail(u.rstrip("/").rsplit("/",1)[1],"Applications closed."))
        self.assertEqual(rows,[])
    def test_unknown_link_rejected(self):
        rows,_=d.baker_tilly(listing(),NOW,fetch)
        rows[0]["review_url"]=BASE+"tax-associate/"
        with self.assertRaises(ValueError):m.validate(rows[0])
    def test_board_pagination_rejected(self):
        with self.assertRaises(ValueError):d.baker_tilly(listing()+"<p>Load more</p>",NOW,fetch)

class TalexioProofTests(unittest.TestCase):
    origin="https://rsm-malta-careers.talexio.com/jobs"
    def page(self,first,last,total,ids=None):
        ids=range(first,last+1) if ids is None else ids
        return page_ids(self.origin,[f"/jobs/{i}/role-{i}" for i in ids],f"{first}–{last} of {total}")
    def test_known_partial_rejected(self):
        with self.assertRaises(ValueError):complete_inventory([self.page(1,10,15)])
    def test_complete(self):
        self.assertEqual(len(complete_inventory([self.page(1,10,15),self.page(11,15,15)])),15)
    def test_count_mismatch(self):
        with self.assertRaises(ValueError):self.page(1,10,15,range(1,10))
    def test_duplicate_across_pages(self):
        with self.assertRaises(ValueError):complete_inventory([self.page(1,10,15),self.page(11,15,15,[10,11,12,13,14])])
    def test_changing_total(self):
        with self.assertRaises(ValueError):complete_inventory([self.page(1,10,15),self.page(11,16,16)])
    def test_conflicting_alias(self):
        with self.assertRaises(ValueError):page_ids(self.origin,["/jobs/1/a","/jobs/1/b"],"1–1 of 1")
    def test_gap(self):
        with self.assertRaises(ValueError):complete_inventory([self.page(1,10,15),self.page(12,15,15)])
