"""Regulator50 current inventories and manifest agreement; offline only."""
import copy
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

from scripts.aml339_source_manifest import CORE,collect
from regulator50_inventory import inventory_proof,reconciled,envelope_verified,mifinity_open_roles
from test_aml339_payabl_quarantine import source

DOC=Path("docs/aml339/production_reconciliation_wave102_20261214.json")
NOMU="reg50-nomupay-europe"
MIFI="reg50-mifinity-malta"
def receipt(sid,urls,keys=None):
    proof=inventory_proof(sid,urls)
    return {"source_id":sid,"state":"listing_extracted","list_complete":True,
            "total_listed":proof["expected_count"],"listing_role_keys":proof["expected_listing_role_keys"] if keys is None else keys,
            "listing_untrackable_count":0,"relevant_leads":0,"audited":[],
            "unverified_in_scope":0,"errors":[],"inventory_reconciliation":proof}

def envelope(sid,r,verified=True):
    return {"mode":"READ_ONLY_ISOLATED_NO_PRODUCTION_DATA","total_configured_sources":339,
            "source_registry":"regulated_employer_sidecar_v2","original_catalog_sources":339,
            "sources_requested":[sid],"verified":verified,"sources":[r]}

def worker():
    spec=importlib.util.spec_from_file_location("regulator50_worker_test",Path("experiments/aml339/live_regulator50_canary.py"))
    m=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{"live_external_generic":types.SimpleNamespace(audit_config=Mock())}):
        spec.loader.exec_module(m)
    return m

class DynamicRegulator50Tests(unittest.TestCase):
    def setUp(self):
        self.rows=json.loads(DOC.read_text())["observations"]
    def test_exact_five_archived_identities_and_dynamic_smaller_board(self):
        # Reconstruct the historical comparison, not new verified evidence.
        for r in self.rows:
            sid=r["source_id"]
            role=receipt(sid,r["public_observed_urls"],r["listing_role_keys"])
            self.assertTrue(reconciled(sid,role))
            self.assertTrue(envelope_verified(sid,envelope(sid,role)))
            self.assertTrue(reconciled(sid,receipt(sid,r["public_observed_urls"][:1])))
            self.assertEqual(len(role["listing_role_keys"]),r["listed"])
    def test_negative_evidence_and_count_only_cannot_verify(self):
        r=receipt(NOMU,self.rows[0]["public_observed_urls"])
        for bad in (dict(r,listing_role_keys=["0"*24]*2),dict(r,total_listed=1),
                    dict(r,listing_untrackable_count=1),dict(r,unverified_in_scope=1),
                    dict(r,relevant_leads=1),dict(r,errors=["incomplete"]),dict(r,list_complete=False)):
            self.assertFalse(reconciled(NOMU,bad))
        r2=copy.deepcopy(r);r2.pop("inventory_reconciliation")
        self.assertFalse(reconciled(NOMU,r2))
        r2=copy.deepcopy(r);r2["inventory_reconciliation"]["method"]="other"
        self.assertFalse(reconciled(NOMU,r2))
        self.assertFalse(envelope_verified(NOMU,envelope(NOMU,r,False)))
        for urls in ([],["https://other.example/job/1"],["https://nomupay.jobs.personio.com/job/1?language=en"],
                     ["https://nomupay.jobs.personio.com/job/1","https://nomupay.jobs.personio.com/job/1/"]):
            with self.assertRaises(ValueError):inventory_proof(NOMU,urls)

    def test_actual_mifinity_section_and_distinct_same_title(self):
        urls=self.rows[1]["public_observed_urls"]
        html=('<a href="#open-roles">Open roles</a><h2>Open roles</h2><h2>Your next adventure with MiFinity</h2>'
              +''.join('<h2><a href="'+u+'">'+t+'</a></h2>' for u,t in zip(urls,["QA Engineer","Marketing Lead","Marketing Lead"]))
              +'<h2>Benefits That Support Your Life</h2>')
        rows=mifinity_open_roles(html)
        self.assertEqual(len(rows),3)
        self.assertEqual(list(rows.values()).count("Marketing Lead"),2)
        self.assertEqual(set(rows),{u.split("mifinity.com")[1].rstrip("/") for u in urls})
        for bad in (html.replace("<h2>Open roles</h2>",""),html.replace("<h2>Benefits That Support Your Life</h2>",""),
                    html.replace("<h2>Benefits",'<button>Load more</button><h2>Benefits'),
                    html+'<a href="/career/other-job/">Other job</a>',
                    html.replace("Marketing Lead</a>","</a>")):
            with self.assertRaises(ValueError):mifinity_open_roles(bad)

    def test_worker_failure_is_never_complete_looking(self):
        m=worker();r=receipt(NOMU,self.rows[0]["public_observed_urls"])
        m.audit_config.return_value=(r,True)
        actual,ok=m.audit_current(m.SOURCES[NOMU])
        self.assertTrue(ok)
        self.assertTrue(reconciled(NOMU,actual))
        for bad,flag in ((r,False),(dict(r,total_listed=1),True),(dict(r,source_id=MIFI),True)):
            m.audit_config.return_value=(bad,flag)
            actual,ok=m.audit_current(m.SOURCES[NOMU])
            self.assertFalse(ok);self.assertFalse(actual["list_complete"])
            self.assertEqual(actual["state"],"listing_failed")
            self.assertEqual(actual["source_id"],NOMU)
        m.audit_config.side_effect=PermissionError("robots requires review")
        actual,ok=m.audit_current(m.SOURCES[NOMU])
        self.assertFalse(ok);self.assertFalse(actual["list_complete"])
        self.assertIn("robots requires review",actual["errors"][0])

    def test_manifest_exact_agreement_and_legacy_receipt_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            core=Path(tmp)/"core";core.mkdir()
            extra=Path(tmp)/"extra";extra.mkdir()
            for sid in CORE:(core/f"source_{sid}.json").write_text(json.dumps(source(sid)))
            for row in self.rows:
                sid=row["source_id"];r=receipt(sid,row["public_observed_urls"],row["listing_role_keys"])
                (extra/f"candidate_{sid}.json").write_text(json.dumps(envelope(sid,r)))
            _,ids,m=collect(core,extra)
            self.assertEqual(m["regulator50_live_verified"],2)
            self.assertIn(NOMU,ids);self.assertIn(MIFI,ids)
            p=extra/f"candidate_{NOMU}.json";d=json.loads(p.read_text());d.pop("verified");d["sources"][0].pop("inventory_reconciliation");p.write_text(json.dumps(d))
            p=extra/f"candidate_{MIFI}.json";d=json.loads(p.read_text());d["verified"]=False;p.write_text(json.dumps(d))
            _,ids,m=collect(core,extra)
            self.assertEqual(m["regulator50_live_verified"],0)
            for sid in (NOMU,MIFI):
                self.assertNotIn(sid,ids)
                self.assertEqual(m["missing_or_failed_expansion"][sid],"partial_or_failed_listing")
            self.assertEqual(m["core_verified"],len(CORE))
