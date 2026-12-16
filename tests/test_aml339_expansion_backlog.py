import copy
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from scripts.aml339_expansion_backlog import backlog,classify,previous_matches
from scripts.aml339_research_preflight import ROOT,Index,build,combined_pauses,legacy_qualification_rows

NOW=dt.datetime(2026,12,16,3,tzinfo=dt.timezone.utc)

class ExpansionBacklogTests(unittest.TestCase):
    def test_self_match_never_creates_false_prior_review(self):
        row={"id":"x-new","legal_name":"Example Ltd","country":"MT","careers_url":"https://example.org/careers"}
        idx=Index();idx.add(row,"research","queue")
        self.assertEqual(classify(row,"queue",idx,{},NOW)["status"],"review_official_board_route")
        self.assertEqual(previous_matches(row,"queue",idx),[])
        idx.add(row,"active","queue (configured identity only)")
        self.assertEqual(classify(row,"queue",idx,{},NOW)["status"],"already_primary")
    def test_holds_and_other_reviews_remain_visible(self):
        row={"id":"x-new","name":"Example","country":"LT","careers_url":"https://example.org/jobs","route":["site_jobs","example.org","/jobs/"]}
        i=Index();i.add(dict(row,decision="HOLD_ROBOTS_HTTP_404"),"research","prior")
        self.assertEqual(classify(row,"current",i,{},NOW)["status"],"prior_hold_review_required")
        self.assertEqual(classify(row,"current",Index(),{"example.org":{"until":"2026-12-17T00:00:00+00:00"}},NOW)["status"],"provider_or_host_hold")
        self.assertEqual(classify(dict(row,decision="hold_current_board"),"current",Index(),{},NOW)["status"],"current_review_hold")
        self.assertFalse(classify(row,"current",i,{},NOW)["network_authorised"])
    def test_backlog_keeps_records_not_claimed_unique_entities(self):
        row={"id":"queue-1","name":"Example","country":"MT"}
        other={"id":"queue-2","name":"Example","country":"LT"}
        i=Index();i.add(row,"research","q1");i.add(other,"research","q2")
        r=backlog([(row,"q1"),(other,"q2")],i,{},NOW)
        self.assertEqual(r["records"],2)
        self.assertEqual(r["dispositions"],{"prior_research_review_required":2})
        self.assertEqual(r["admissions"],0)
        with self.assertRaises(ValueError):backlog([(row,"q1"),(row,"q1")],i,{},NOW)
    def test_actual_legacy_hold_evidence(self):
        idx,stats=build(ROOT)
        self.assertEqual(stats["legacy_qualification_records"],7)
        self.assertEqual(len(list(legacy_qualification_rows(ROOT))),7)
        for name,decision in (("American Express","HOLD_ROBOTS_HTTP_302"),("BDO Malta","HOLD_UNRECONCILED_IDENTITIES"),("Davies","HOLD_RESPONSE_LIMIT_2MB")):
            r=classify({"id":"candidate-"+name.lower().replace(" ","-"),"name":name},"new",idx,{},NOW)
            self.assertTrue(any(x["decision"]==decision for x in r["historical_holds"]))
            self.assertFalse(r["network_authorised"])
    def test_both_pause_ledgers_preserve_longest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"data").mkdir()
            for filename,until in (("aml339_http_cooldowns.json","2026-12-16T04:00:00+00:00"),("aml339_manual_review_pauses.json","2026-12-17T00:00:00+00:00")):
                (root/"data"/filename).write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{"example.org":{"until":until,"status":429}}}))
            self.assertEqual(combined_pauses(root)["example.org"]["until"],"2026-12-17T00:00:00+00:00")

    def test_pinned_discovery_without_decision_is_not_prior_audit(self):
        origin="experiments/aml339/regulator100_discovery_queue.json"
        row={"id":"example","legal_name":"Example Ltd","country":"LT"}
        idx=Index();idx.add(row,"research",origin)
        candidate=dict(row,careers_url="https://example.org/jobs",route=["site_jobs","example.org","/jobs/"])
        r=classify(candidate,"new_review",idx,{},NOW)
        self.assertEqual(r["status"],"review_board_and_identity")
        self.assertEqual(len(r["discovery_matches"]),1)
        self.assertEqual(r["matches"],r["discovery_matches"])
        self.assertEqual(r["prior_research_matches"],[])
        self.assertFalse(r["network_authorised"])
        self.assertFalse(r["qualification_verified"])
        self.assertFalse(r["admitted"])

    def test_discovery_with_decision_is_not_downgraded(self):
        origin="experiments/aml339/regulator100_discovery_queue.json"
        row={"id":"example","name":"Example","country":"MT","careers_url":"https://example.org/careers"}
        idx=Index();idx.add(dict(row,decision="HOLD_ROBOTS"),"research",origin)
        r=classify(row,"new_review",idx,{},NOW)
        self.assertEqual(r["status"],"prior_hold_review_required")
        self.assertEqual(len(r["historical_holds"]),1)
        self.assertEqual(r["discovery_matches"],[])

    def test_current_suspensions_are_holds_even_without_hold_prefix(self):
        row={"id":"example","name":"Example","country":"MT","decision":"provider_suspended"}
        self.assertEqual(classify(row,"review",Index(),{},NOW)["status"],"current_review_hold")

    def test_pinned_discovery_does_not_hide_real_prior_review_or_active_source(self):
        origin="experiments/aml339/regulator50_external_candidates.json"
        row={"id":"example","name":"Example","country":"ES","careers_url":"https://example.org/jobs"}
        idx=Index();idx.add(row,"research",origin)
        idx.add(dict(row,decision="review_inventory"),"research","prior ledger")
        r=classify(row,"new_review",idx,{},NOW)
        self.assertEqual(r["status"],"prior_research_review_required")
        self.assertEqual(len(r["prior_research_matches"]),1)
        idx.add(row,"active","registry")
        self.assertEqual(classify(row,"new_review",idx,{},NOW)["status"],"already_primary")

    def test_actual_discovery_and_historical_hold_are_distinct(self):
        idx,_=build(ROOT)
        p="docs/aml339/research_ledger_wave117_20261216.json"
        rows=json.loads((ROOT/p).read_text())["reviews"]
        by={x["id"]:classify(x,p,idx,{},NOW) for x in rows}
        for sid in ("reg50-wallter","reg50-kontomatik","reg100-es-getnet-emoney-ede-s-l"):
            self.assertTrue(by[sid]["discovery_matches"])
        self.assertTrue(any(x["decision"]=="hold_empty_board" for x in by["reg100-lt-uab-monavate"]["historical_holds"]))
        self.assertEqual(by["reg50-nomupay-europe"]["status"],"already_primary")
