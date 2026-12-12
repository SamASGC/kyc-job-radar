import datetime as dt
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
from urllib.error import HTTPError

from scripts import aml339_shared_qualification as q
from scripts import aml339_manual_discovery as discovery
from scripts.aml339_promotion_readiness import CANDIDATES

def row(sid="external-vcfc"):
    name,url,route=CANDIDATES[sid]
    return {"id":sid,"name":name,"manual_name":name,"careers_url":url,"route":route}

class SharedQualificationTests(unittest.TestCase):
    def test_shared_cache_and_no_post(self):
        fetch=Mock(return_value='{"jobs":[]}')
        read=q.SharedRead(fetch,{"https://example.test/":"board"})
        client=q.SharedClient(read)
        self.assertEqual(client.page("https://example.test/")["body"],"board")
        self.assertEqual(client.json("https://example.test/api"),{"jobs":[]})
        self.assertEqual(client.json("https://example.test/api"),{"jobs":[]})
        self.assertEqual(fetch.call_count,1)
        with self.assertRaises(PermissionError):client.get("https://example.test/api",{"x":1})
        self.assertEqual(fetch.call_count,1)

    def test_never_retry_on_provider_error(self):
        error=HTTPError("https://example.test/",429,"Limit",{},None)
        fetch=Mock(side_effect=error)
        read=q.SharedRead(fetch,{})
        for url in ("https://example.test/","https://example.test/other"):
            with self.assertRaises(HTTPError):read(url)
        self.assertEqual(fetch.call_count,1)
        self.assertIs(read.failure,error)

    def test_extra_request_budget(self):
        fetch=Mock(return_value="ok")
        read=q.SharedRead(fetch,{})
        for i in range(q.MAX_EXTRA_GETS):read("https://example.test/"+str(i))
        with self.assertRaises(ValueError):read("https://example.test/extra")
        self.assertEqual(fetch.call_count,q.MAX_EXTRA_GETS)

    def test_adapter_reuses_fetch_and_checks_count(self):
        audit=types.SimpleNamespace(Client=object)
        generic=types.SimpleNamespace(read_page=None)
        r=row()
        board=r["careers_url"]
        def audit_config(x):
            self.assertEqual(x,r)
            self.assertEqual(generic.read_page(board),"board")
            self.assertEqual(audit.Client(timeout=12).page(board)["body"],"board")
            self.assertEqual(audit.Client(timeout=12).json(board+"api/offers/"),{"offers":[]})
            return {"total_listed":6},True
        generic.audit_config=audit_config
        fetch=Mock(return_value='{"offers":[]}')
        with patch.dict("sys.modules",{"live_external_generic":generic,"live_e2e18_full":audit}):
            receipt=q.qualify(r,fetch,{board:"board"},6)
            self.assertTrue(receipt["verified"])
            self.assertFalse(receipt["admitted"])
            self.assertEqual(fetch.call_count,1)
            other=q.qualify(r,fetch,{board:"board"},7)
            self.assertFalse(other["verified"])
            self.assertEqual(other["error"],"Manual and complete inventory disagree or request failed")
        self.assertIsNone(generic.read_page)
        self.assertIs(audit.Client,object)

    def test_forbidden_application_does_not_promote(self):
        audit=types.SimpleNamespace(Client=object)
        generic=types.SimpleNamespace(read_page=None)
        r=row()
        def adapter(x):
            generic.read_page(x["careers_url"]+"api/offers/")
        generic.audit_config=adapter
        with patch.dict("sys.modules",{"live_external_generic":generic,"live_e2e18_full":audit}):
            receipt=q.qualify(r,Mock(side_effect=HTTPError(r["careers_url"],403,"Forbidden",{},None)),{},6)
        self.assertFalse(receipt["verified"])
        self.assertTrue(receipt["access_review_required"])

    def test_changed_route_and_forced_run_rejected(self):
        with self.assertRaises(ValueError):q.qualify(dict(row(),route=["recruitee","other.example","other"]),Mock(),{},1)
        with self.assertRaises(ValueError):discovery.refresh(Path("not-used"),Path("not-used"),Path("not-used"),force=True,qualification_dir=Path("not-used"))

    def test_receipt_keeps_full_evidence_out_of_public_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt={"schema":"aml339_shared_qualification_v1","source_id":"external-vcfc","checked_at_utc":"2026-12-12T10:00:00+00:00","verified":True,"admitted":False,"manual_listed":6,"extra_gets":2,"access_review_required":False,"error":None,"evidence":{"audited":[{"title":"Test"}]}}
            result=q.save_receipt(Path(tmp),receipt)
            self.assertNotIn("evidence",result)
            self.assertEqual(json.loads((Path(tmp)/"external-vcfc.json").read_text()),receipt)
