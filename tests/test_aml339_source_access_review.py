import copy
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from source_access_review import HOLDS,REASON,validate
from scripts.aml339_source_manifest import CORE,collect
from scripts.aml339_site import build
from alert_history import blank_history,read_evidence,select_and_merge
from test_aml339_payabl_quarantine import source

NOW=dt.datetime(2026,12,16,3,tzinfo=dt.timezone.utc)

class AccessReviewTests(unittest.TestCase):
    def test_exact_record_rejects_tampering(self):
        self.assertEqual(validate(HOLDS,{"bigbank"},NOW),HOLDS)
        for change in ({"automatic_retry":True},{"http_status":429},{"artifact_sha256":"bad"},{"checked_at_utc":"2026-12-17T00:00:00+00:00"}):
            bad={"bigbank":dict(HOLDS["bigbank"],**change)}
            with self.assertRaises(ValueError):validate(bad,{"bigbank"},NOW)
        with self.assertRaises(ValueError):validate(HOLDS,set(),NOW)

    def test_guard_does_not_execute_held_worker(self):
        guard=Path("experiments/aml339/hourly_http_guard.py").resolve()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);prior=root/"prior.json";receipt=root/"receipt.json";out=root/"candidate_bigbank.json"
            prior.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            script=root/"live_batch50_probe.py";script.write_text("raise AssertionError('Held worker executed')")
            env=dict(os.environ);env.pop("PYTHONPATH",None)
            result=subprocess.run([sys.executable,str(guard),"run","--prior",str(prior),"--receipt",str(receipt),str(script),"--source","bigbank","--out",str(out)],env=env,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn("SOURCE_ACCESS_REVIEW_REQUIRED bigbank",result.stdout)
            self.assertFalse(out.exists())
            self.assertEqual(json.loads(receipt.read_text())["hosts"],{})

    def test_manifest_no_roles_and_explicit_review_in_site(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);c=root/"core";e=root/"extras";c.mkdir();e.mkdir()
            for sid in CORE:(c/f"source_{sid}.json").write_text(json.dumps(source(sid)))
            paths,ids,m=collect(c,e,source_access_review=HOLDS)
            self.assertEqual(m["missing_or_failed_expansion"]["bigbank"],REASON)
            self.assertNotIn("bigbank",ids)
            self.assertEqual(m["source_access_review"],HOLDS)
            state,report=select_and_merge(read_evidence(paths),blank_history(),configured_sources=ids,strict_novelty=True,listing_keys={sid:[] for sid in ids})
            dest=root/"site";build(paths,state,report,dest,m)
            summary=json.loads((dest/"summary.json").read_text())
            desktop=json.loads((dest/"desktop.json").read_text())
            self.assertEqual(summary["source_access_review"],HOLDS)
            self.assertEqual(desktop["source_access_review"],HOLDS)
            self.assertEqual(next(r for r in desktop["sources"] if r["id"]=="bigbank")["reason"],REASON)
            self.assertIn("sin reintentos automáticos",(dest/"index.html").read_text())
            (e/"candidate_bigbank.json").write_text(json.dumps(source("bigbank")))
            with self.assertRaisesRegex(ValueError,"Source under access review"):
                collect(c,e,source_access_review=HOLDS)
