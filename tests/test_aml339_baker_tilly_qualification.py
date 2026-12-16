"""Offline reconstructed public role cards, not archived HTML."""
import importlib,sys,tempfile,unittest
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import Mock,patch
from types import SimpleNamespace
from experiments.aml339 import baker_tilly_proof as b
from scripts import aml339_shared_qualification as q

TITLES=dict(b.CDD)
for slug,title in [("corporate-services-receptionist","Corporate Services Receptionist"),("accounting-associate","Accounting Associate"),("accounting-senior-associate","Accounting Senior Associate"),("accounting-manager","Accounting Manager"),("audit-senior-associate","Audit Senior Associate"),("audit-supervisor","Audit Supervisor"),("tax-associate","Tax Associate"),("tax-senior-associate","Tax Senior Associate")]:
    TITLES["/careers/vacancies/"+slug]=title
def listing(rows=TITLES):
    return "<h1>Vacancies</h1>"+"".join(f'<h2>{title}</h2><p>CDD • Pietà, Malta</p><a rel href="{k}/">Details and application</a>' for k,title in rows.items())+"<h2>Services</h2><p>Audit &amp; Assurance</p><h2>Legal</h2>"
def detail(title):
    return f"""<html><body><main><h1>{title}</h1><p>CDD • Pietà, Malta</p>
    <h2>Role responsibilities</h2><p>Perform due diligence and screening, review documentation and customer risk assessments, maintain records, and provide appropriate escalations for relevant cases.</p>
    <h2>Educational and skill requirements</h2><p>English, with proficiency in Maltese considered an asset. Candidates ideally possess AML knowledge.</p>
    <h2>Job location</h2><p>Baker Tilly Malta - Pieta’ (Malta)</p><h2>Job type</h2><p>Permanent, Full-time</p>
    <h2>Join our team</h2><p>Apply now (apply@bakertilly.mt)</p></main></body></html>"""
def row():
    return {"id":b.SOURCE,"name":b.NAME,"manual_name":b.NAME,"careers_url":b.BOARD,"route":["site_jobs",b.HOST,b.PATTERN],"job_pattern":b.PATTERN}

class BakerTillyQualificationTests(unittest.TestCase):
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

    def test_exact_ten_cards(self):
        self.assertEqual(b.inventory(listing()),TITLES)
    def test_unknown_missing_conflicting_or_paginated_cards(self):
        for html in (listing().replace("Details and application","Read more",1),
                     listing()+"<a href='?page=2'>Next</a>",
                     listing().replace("Pietà, Malta","Barcelona, Spain",1),
                     listing()+"<a href='/careers/vacancies/unreviewed/'>Other role</a>",
                     listing().replace("<h2>Services</h2>","<h2>Unknown vacancy</h2>"),
                     listing().replace("Customer Due Diligence (CDD) Associate","Another role"),
                     listing()+listing()):
            with self.subTest(html=html[:100]):
                with self.assertRaises(ValueError):b.inventory(html)
    def make_job(self,**changes):
        k=next(iter(b.CDD));title=b.CDD[k];url="https://"+b.HOST+k+"/"
        visible= "Role responsibilities Perform due diligence. Job location Baker Tilly Malta - Pieta’ (Malta) Join our team Apply now (apply@bakertilly.mt)"
        return dict({"title":title,"url":url,"location":"","description":"Perform due diligence and screening and maintain detailed records. "*4,
                     "_page":{"final_url":url},"_parser":SimpleNamespace(h1=[title],visible=lambda:visible)},**changes)
    def test_explicit_same_job_email_only(self):
        j=self.make_job();b.verify_email(j,TITLES)
        self.assertEqual(j["apply_url"],j["url"])
        self.assertEqual(j["location"],"Pietà, Malta")
        self.assertIn("no delivery tested",j["application_evidence"])
    def test_no_contact_only_wrong_role_closed_or_conflicting_location(self):
        for change in ({"location":"Barcelona, Spain"},{"can_apply":False},{"remote":True},
                       {"title":"Wrong job"},{"_page":{"final_url":b.BOARD}}):
            with self.assertRaises(ValueError):b.verify_email(self.make_job(**change),TITLES)
        j=self.make_job()
        for text in ("Contact apply@bakertilly.mt",j["_parser"].visible()+" Applications closed",
                     j["_parser"].visible().replace("apply@bakertilly.mt","someone@example.com")):
            j["_parser"]=SimpleNamespace(h1=[j["title"]],visible=lambda:text)
            with self.assertRaises(ValueError):b.verify_email(j,TITLES)
    def test_scoped_count_not_total_count_and_exact_scope(self):
        with self.assertRaises(ValueError):b.audit_baker(row(),Mock(return_value=listing()),10)
        with self.assertRaises(ValueError):q.qualify(dict(row(),job_pattern=".*"),Mock(),{},2)
    def test_end_to_end_original_parser_on_reconstructed_public_cards(self):
        robots="User-agent: *\nAllow: /\n"
        pages={b.BOARD:listing(),"https://"+b.HOST+"/robots.txt":robots}
        pages.update({"https://"+b.HOST+k+"/":detail(title) for k,title in TITLES.items()})
        cached={b.BOARD:pages[b.BOARD],"https://"+b.HOST+"/robots.txt":robots}
        cached.update({"https://"+b.HOST+k+"/":pages["https://"+b.HOST+k+"/"] for k in b.CDD})
        fetch=Mock(side_effect=lambda url:pages[url])
        receipt=q.qualify(row(),fetch,cached,2)
        self.assertTrue(receipt["verified"],receipt)
        self.assertEqual(receipt["evidence"]["total_listed"],10)
        self.assertEqual(len(receipt["evidence"]["audited"]),10)
        self.assertEqual(receipt["extra_gets"],8)
        self.assertEqual(fetch.call_count,8)
        self.assertFalse(receipt["admitted"])
        self.assertTrue(all(j["evaluation"]["application_verified"] for j in receipt["evidence"]["audited"]))
