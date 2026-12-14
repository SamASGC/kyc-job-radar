"""Pre-detail recall diagnostics: original decisions and access are unchanged."""
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

class SelectionAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            assert set(z.namelist())=={"amlradar/__init__.py","amlradar/model.py","amlradar/net.py","amlradar/employer_links.py","amlradar/sources.py","fuentes.json","VALIDAR_REAL_SIN_TOCAR_DATOS.py"}
            z.extractall(cls.temp.name)
        cls.paths=[str(Path("experiments/aml339").resolve()),cls.temp.name]
        sys.path[:0]=cls.paths
        cls.audit=importlib.import_module("live_e2e18_full")
    @classmethod
    def tearDownClass(cls):
        for p in cls.paths:sys.path.remove(p)
        cls.temp.cleanup()

    def row(self,i,title="Client Acceptance Officer",location="Malta",description=""):
        return dict(title=title,url=f"https://careers.example.org/jobs/{100000+i}",
                    location=location,description=description)

    def test_exact_selector_once_and_reconciled_counts(self):
        rows=[self.row(1,"AML Analyst"),self.row(2),
              self.row(3,"Client Lifecycle Analyst","Madrid","Listing description"),
              self.row(4,"Merchant Risk Specialist","London, UK"),
              self.row(5,"Sales Assistant","Malta")]
        selector=Mock(side_effect=lambda j:j is rows[0])
        selected,d=self.audit.select_with_diagnostics("sample",rows,selector)
        self.assertEqual(selected,[rows[0]])
        self.assertEqual(selector.call_count,len(rows))
        self.assertEqual([x.args[0] for x in selector.call_args_list],rows)
        self.assertEqual((d["listing_rows"],d["selected_rows"],d["rejected_rows"]),(5,1,4))
        self.assertEqual(sum(d["rejected_by_geography"].values()),4)
        self.assertEqual(d["rejected_with_listing_description"],1)
        self.assertEqual(d["rejected_title_family_rows"],{"client_acceptance":1,"client_lifecycle":1,"merchant_risk":1})
        self.assertEqual({x["title"] for x in d["review_sample"]},{"Client Acceptance Officer","Client Lifecycle Analyst"})
        self.assertFalse(any("description" in x or "application_verified" in x for x in d["review_sample"]))

    def test_bound_and_order_and_distinct_listing_identity(self):
        rows=[self.row(i,location="Malta" if i%2 else "") for i in range(1,21)]
        rows.append(dict(rows[0]))
        selected,d=self.audit.select_with_diagnostics("sample",rows,lambda j:False)
        self.assertEqual(selected,[])
        self.assertEqual(d["review_sample_candidate_rows"],21)
        self.assertEqual(d["review_sample_distinct_identities"],20)
        self.assertEqual(len(d["review_sample"]),12)
        self.assertTrue(all(x["geography"]=="target" for x in d["review_sample"][:10]))
        self.assertEqual(d,self.audit.select_with_diagnostics("sample",list(reversed(rows)),lambda j:False)[1])

    def test_unknown_geography_and_general_interest_remain_diagnostic(self):
        rows=[self.row(1,"Investor Services Officer",""),
              self.row(2,"Customer Risk Analyst","Barcelona, Spain"),
              dict(self.row(3),_general_interest_only=True),
              dict(self.row(4),url="http://careers.example.org/jobs/123456"),
              dict(self.row(5),url="https://person:secret@careers.example.org/jobs/123456")]
        _,d=self.audit.select_with_diagnostics("sample",rows,lambda j:False)
        self.assertEqual(d["rejected_rows"],5)
        self.assertEqual(len(d["review_sample"]),1)
        self.assertEqual(d["review_sample"][0]["geography"],"unknown")
        self.assertEqual(d["review_sample"][0]["title"],"Investor Services Officer")

    def test_audit_one_does_not_hydrate_shadow_rows(self):
        accepted=self.row(1,"AML Analyst")
        rejected=self.row(2,"Client Acceptance Officer",description="Existing listing information")
        fake=Mock()
        fake.listing.return_value=[accepted,rejected]
        fake.complete=True
        fake.warnings=[]
        def hydrate(job):
            job["_page"]={}
        fake.hydrate.side_effect=hydrate
        with patch.object(self.audit,"Client"),patch.object(self.audit,"Board",return_value=fake), \
             patch.object(self.audit,"candidate",side_effect=lambda j:j is accepted), \
             patch.object(self.audit,"evaluate",return_value={"application_verified":True}):
            result=self.audit.audit_one({"id":"sample","name":"Sample"})
        self.assertTrue(result["list_complete"])
        self.assertEqual(result["relevant_leads"],1)
        self.assertEqual(len(result["audited"]),1)
        self.assertEqual(result["selection_diagnostics"]["rejected_rows"],1)
        fake.hydrate.assert_called_once_with(accepted)
        fake.verify.assert_called_once_with(accepted)
        fake.read_post.assert_not_called()
        self.assertEqual(len(result["listing_role_keys"]),2)

    def test_empty_inventory_reports_zero_without_new_behavior(self):
        selected,d=self.audit.select_with_diagnostics("sample",[],Mock())
        self.assertEqual(selected,[])
        self.assertEqual(d["listing_rows"],0)
        self.assertEqual(d["rejected_rows"],0)
        self.assertEqual(d["review_sample"],[])
