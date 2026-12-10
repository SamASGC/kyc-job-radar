import datetime as dt
import unittest
from xml.sax.saxutils import escape
from scripts import aml339_teamtailor_manual as tt, aml339_manual_review as manual

NOW=dt.datetime(2026,12,10,12,tzinfo=dt.timezone.utc)
E="iTalent PLUS (agencia)"
SOURCE=manual.TEAMTAILOR_SOURCES[E]
ORIGIN=SOURCE.rsplit("/",1)[0]
URL=ORIGIN+"/jobs/123-compliance-analyst"
def fixture(title="Compliance Analyst",req="Minimum 2 years of AML experience; excellent English",city="Malta",country="Malta",url=URL):
    body="<p>Conduct AML and KYC reviews.</p><h2>Requirements</h2><p>"+req+"</p><h2>What we offer</h2>"
    return "<rss xmlns:tt='https://teamtailor.com/locations'><channel><item><title>"+escape(title)+"</title><link>"+url+"</link><guid>abc</guid><pubDate>Wed, 09 Dec 2026 10:00:00 +0000</pubDate><description>"+escape(body)+"</description><tt:locations><tt:location><tt:city>"+city+"</tt:city><tt:country>"+country+"</tt:country></tt:location></tt:locations></item></channel></rss>"
def parse(rss,detail=None,page=None):
    if page is None:page='<h2>1 jobs</h2><a href="'+URL+'">Compliance Analyst</a>'
    if detail is None:detail='<h1>Compliance Analyst</h1><p>Conduct AML reviews</p><h2>Requirements</h2><p>2 years of AML experience, English</p>'
    return tt.parse_board(E,page,NOW,lambda url:rss if url.endswith(".rss") else detail)
class TeamtailorManualTests(unittest.TestCase):
    def test_agency_and_exact_identity(self):
        rows,n=parse(fixture())
        self.assertEqual(n,1);self.assertEqual(len(rows),1)
        self.assertIn("agencia",rows[0]["reason"])
        self.assertEqual(manual.validate(rows[0]),NOW)
        result=manual.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)["entries"][0]
        self.assertFalse(result["application_verified"]);self.assertIsNone(result["original_date"])
        for url in ("https://other.example/jobs/123-compliance-analyst",SOURCE,URL+"?next=1"):
            with self.assertRaises(ValueError):manual.validate(dict(rows[0],review_url=url))
    def test_filters(self):
        for req in ("Professional written and spoken Lithuanian and English","5 years of experience","Titulación universitaria","Experiencia específica en AML Screening"):
            self.assertEqual(parse(fixture(req=req))[0],[])
        self.assertEqual(parse(fixture(title="Compliance Manager - German speaking"))[0],[])
        self.assertEqual(parse(fixture(city="Barcelona",country="Spain"))[0],[])
        self.assertEqual(parse(fixture(city="London",country="United Kingdom"))[0],[])
        self.assertEqual(len(parse(fixture(req="Good knowledge of Maltese AML regulations; excellent English"))[0]),1)
    def test_fail_closed(self):
        with self.assertRaises(ValueError):parse(fixture(),detail="<h1>Different role</h1>")
        with self.assertRaises(ValueError):parse(fixture(),page='<h2>2 jobs</h2><a href="'+URL+'">Compliance Analyst</a>')
        with self.assertRaises(ValueError):parse(fixture().replace("<rss","<!DOCTYPE rss><rss",1))
        with self.assertRaises(ValueError):parse("<rss")
        with self.assertRaises(ValueError):parse(fixture().replace("</item>","</item><item>"+fixture().split("<item>")[1].split("</channel>")[0]))
    def test_hidden_title_duties_and_language(self):
        title="Customer Operations Specialist"
        rows,_=parse(fixture(title=title),detail="<h1>"+title+"</h1><p>Perform KYC reviews</p><h2>Requirements</h2><p>English and 2 years AML experience</p>")
        self.assertEqual(len(rows),1)
        self.assertTrue(tt.incompatible("Transaction Monitoring Specialist",["Professional written and spoken Lithuanian and English."]))
    def test_requirements_detail_can_disqualify(self):
        self.assertEqual(parse(fixture(),detail="<h1>Compliance Analyst</h1><p>AML reviews</p><h2>Requirements</h2><p>Fluent Lithuanian and English</p>")[0],[])

    def test_agency_requirements_headings_and_hard_local_experience(self):
        for req in ("2+ years' work experience in Compliance & AML in Malta",
                    "iGaming industry experience",
                    "Bachelor (MQF Level 6) in Law",
                    "Fluency in Maltese and English at a native level"):
            with self.subTest(req=req):
                self.assertEqual(parse(fixture(req=req).replace("Requirements","Education, Skills &amp; Experience"))[0],[])
        self.assertEqual(parse(fixture(title="Compliance Analyst (Advocate)"))[0],[])
        self.assertEqual(parse(fixture(title="Associate (Lawyer) Corporate & Commercial"))[0],[])
        self.assertFalse(tt.incompatible("KYC Analyst",["Degree in banking is a plus","English"]))
        self.assertEqual(len(parse(fixture(),detail="<h1>Compliance Analyst</h1><p>AML review</p><h2>Education, Skills &amp; Experience</h2><p>English</p><h1>Compliance Analyst</h1>")[0]),1)
    def test_rss_and_detail_requirements_both_apply(self):
        self.assertEqual(parse(fixture(),detail="<h1>Compliance Analyst</h1><p>AML reviews</p><h2>Education, Skills &amp; Experience</h2><p>2 years AML experience in Malta</p>")[0],[])
        with self.assertRaisesRegex(ValueError,"Detail title mismatch for 123"):
            parse(fixture(),detail="<h1>Other role</h1>")
