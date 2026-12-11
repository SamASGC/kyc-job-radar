"""Provider deferrals are NOT complete audits, closures, or a novelty reset."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from scripts.aml339_source_manifest import (
    CORE, STRICT_CORE, GREENHOUSE_CORE, GREENHOUSE_HOST, GREENHOUSE_REASON,
    collect, core_manifest_valid, greenhouse_deferral
)
from scripts.aml339_site import build
from alert_history import blank_history, read_evidence, select_and_merge
from test_aml339_payabl_quarantine import source

STAMP="2026-12-11T12:16:24+00:00"
PAUSES={GREENHOUSE_HOST:{"status":429,"until":"2026-12-12T00:49:37.583208+00:00"}}
def blocked(sid):
    doc=source(sid,failed=True)
    doc["checked_at_utc"]=STAMP
    doc["sources"][0]["errors"]=["PausedHost: Provider cooldown active: "+GREENHOUSE_HOST]
    return doc

class GreenhouseContinuity(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.core=self.root/"core";self.extra=self.root/"extra"
        self.core.mkdir();self.extra.mkdir()
        for sid in CORE:self.put(sid,source(sid))
    def put(self,sid,doc):
        (self.core/f"source_{sid}.json").write_text(json.dumps(doc))
    def pause_three(self):
        for sid in GREENHOUSE_CORE:self.put(sid,blocked(sid))
    def test_scoped_publish_and_persistent_history(self):
        self.pause_three()
        paths,ids,m=collect(self.core,self.extra,prior_pauses=PAUSES)
        self.assertEqual(len(ids),15)
        self.assertEqual(m["strict_core_verified"],13)
        self.assertEqual(m["strict_core_expected"],16)
        self.assertEqual(m["missing_or_failed_core"],dict.fromkeys(GREENHOUSE_CORE,GREENHOUSE_REASON))
        self.assertTrue(core_manifest_valid(m))
        old=blank_history()
        old["novelty"]={"baselined_sources":list(GREENHOUSE_CORE),"observed_listing_keys":["a"*24],"last_verified_at":STAMP}
        state,report=select_and_merge(read_evidence(paths),old,configured_sources=ids,strict_novelty=True,listing_keys={sid:[] for sid in ids})
        self.assertTrue(set(GREENHOUSE_CORE)<=set(state["novelty"]["baselined_sources"]))
        self.assertIn("a"*24,state["novelty"]["observed_listing_keys"])
        self.assertEqual(report["new_counts"],{"confirmed_recent":0,"promising_date_unconfirmed":0})
        dest=self.root/"site"
        build(paths,state,report,dest,m)
        desktop=json.loads((dest/"desktop.json").read_text())
        self.assertEqual(desktop["sources_complete"],15)
        rows={r["id"]:r for r in desktop["sources"]}
        for sid in GREENHOUSE_CORE:
            self.assertEqual(rows[sid]["status"],"failed")
            self.assertEqual(rows[sid]["reason"],GREENHOUSE_REASON)
        self.assertFalse(any(j["employer_id"] in GREENHOUSE_CORE for j in desktop["jobs"]))
        self.assertEqual(set(desktop["provider_deferred_core"]),set(GREENHOUSE_CORE))
    def test_no_ledger_rejected(self):
        self.put("n26",blocked("n26"))
        with self.assertRaises(ValueError):collect(self.core,self.extra)
    def test_expired_at_observation_rejected(self):
        self.put("n26",blocked("n26"))
        with self.assertRaises(ValueError):collect(self.core,self.extra,prior_pauses={GREENHOUSE_HOST:{"status":429,"until":STAMP}})
    def test_unrelated_error_rejected(self):
        self.put("n26",source("n26",failed=True))
        with self.assertRaises(ValueError):collect(self.core,self.extra,prior_pauses=PAUSES)
    def test_missing_artifact_rejected(self):
        (self.core/"source_n26.json").unlink()
        with self.assertRaises(ValueError):collect(self.core,self.extra,prior_pauses=PAUSES)
    def test_other_mandatory_failure_rejected(self):
        self.put("wise",blocked("wise"))
        with self.assertRaises(ValueError):collect(self.core,self.extra,prior_pauses=PAUSES)
    def test_bad_identity_rejected(self):
        self.put("n26",blocked("bvnk"))
        with self.assertRaises(ValueError):collect(self.core,self.extra,prior_pauses=PAUSES)
    def test_manifest_no_proof_rejected(self):
        self.pause_three()
        _,_,m=collect(self.core,self.extra,prior_pauses=PAUSES)
        m["provider_deferred_core"].pop("n26")
        self.assertFalse(core_manifest_valid(m))
    def test_manifest_false_verified_count_rejected(self):
        self.pause_three()
        _,_,m=collect(self.core,self.extra,prior_pauses=PAUSES)
        m["strict_core_verified"]=16
        self.assertFalse(core_manifest_valid(m))
    def test_recovery_full_scan(self):
        paths,ids,m=collect(self.core,self.extra,prior_pauses=PAUSES)
        self.assertEqual(ids,CORE)
        self.assertEqual(m["strict_core_verified"],16)
        self.assertEqual(m["provider_deferred_core"],{})
    def test_nonempty_failed_listing_rejected(self):
        doc=blocked("n26");doc["sources"][0]["total_listed"]=5
        self.put("n26",doc)
        with self.assertRaises(ValueError):collect(self.core,self.extra,prior_pauses=PAUSES)
