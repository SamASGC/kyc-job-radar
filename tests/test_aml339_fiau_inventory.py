"""Reconstructed nine-card public FIAU snapshot; no live qualification."""
import json,unittest
from pathlib import Path
from html import escape
from scripts.aml339_research_preflight import ROOT
from experiments.aml339.fiau_peoplehr_inventory import inventory,requisition,HOST,PATH

class FIAUInventoryTests(unittest.TestCase):
    def setUp(self):
        d=json.loads((ROOT/"docs/aml339/research_ledger_wave104_20261214.json").read_text())
        self.rows=d["reviews"][0]["observed_jobs"]
        parts=[];department=None
        for row in self.rows:
            if department!=row["department"]:
                department=row["department"]
                parts.append("<h4>"+escape(department)+"</h4>")
            parts.append("<h4>"+escape(row["title"])+"</h4><div>Jobsplus Permit No. "+row["permit"]+
                         ' Full Time Birkirkara</div><a href="'+escape(row["url"],quote=True)+'">Read more</a>')
        self.html="".join(parts)+"<h6>Useful Links</h6>"
    def test_nine_distinct_requisitions_not_shared_path_or_permit_date(self):
        actual=inventory(self.html)
        self.assertEqual(set(actual),{r["guid"] for r in self.rows})
        self.assertEqual(len(actual),9)
        for row in self.rows:
            item=actual[row["guid"]]
            self.assertEqual(item["title"],row["title"])
            self.assertEqual(item["permit"],row["permit"])
            self.assertEqual(item["department"],row["department"])
            self.assertNotIn("original_posting_date",item)
            self.assertNotIn("application_verified",item)
    def test_exact_requisition_query_and_host(self):
        url=self.rows[0]["url"]
        self.assertEqual(requisition(url),self.rows[0]["guid"])
        for bad in (url+"&v="+self.rows[1]["guid"],url+"&source=x",url+"#apply",
                    url.replace(HOST,"other.peoplehr.net"),url.replace("https:","http:"),
                    url.replace(PATH,"/other"),"https://"+HOST+PATH):
            self.assertIsNone(requisition(bad))
    def test_incomplete_card_and_duplicate_and_boundary_fail_closed(self):
        for bad in (self.html.replace("<h6>Useful Links</h6>",""),
                    self.html.replace("Jobsplus Permit No. 812/2026",""),
                    self.html.replace(self.rows[1]["url"],self.rows[0]["url"]),
                    self.html.replace(self.rows[0]["url"],"https://other.example/job/1"),
                    self.html.replace("<h4>Supervision</h4>","<h4>Other</h4>")):
            with self.assertRaises(ValueError):inventory(bad)
    def test_hidden_fake_vacancy_does_not_count(self):
        self.assertEqual(inventory('<script><h4>Fake</h4><a href="'+self.rows[0]["url"]+'">Read more</a></script>'+self.html),inventory(self.html))
