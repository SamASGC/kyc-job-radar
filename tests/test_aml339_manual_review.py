"""Manual leads must never enter verified counts, feeds or alert history."""
import copy
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from scripts import aml339_site, aml339_manual_review as manual
from alert_history import blank_history, select_and_merge
from two_lane_alert_preview import role_template

NOW=dt.datetime(2026,12,9,20,tzinfo=dt.timezone.utc)
def seed(now=NOW):
    return {"schema":"aml339_manual_review_input_v1","entries":[{
        "id":"paystrax-odd-4489947951","employer":"PAYSTRAX",
        "title":"Ongoing Due Diligence Analyst","location":"Vilnius, Lithuania",
        "source_url":"https://paystrax.com/career/",
        "review_url":"https://www.linkedin.com/jobs/view/4489947951/",
        "observed_at":now.isoformat(),"requirements_status":"reviewed_with_gaps",
        "reason":"Check requirements <script> and application."
    }]}

class ManualReviewTests(unittest.TestCase):
    def test_expiry_is_observation_not_original_publication(self):
        item=manual.select(seed(),now=NOW)["entries"][0]
        self.assertEqual(item["status"],"manual_verification_required")
        self.assertFalse(item["application_verified"])
        self.assertIsNone(item["original_date"])
        self.assertNotIn("role_key",item)
        self.assertNotIn("lane",item)
        self.assertEqual(item["expires_at"],(NOW+dt.timedelta(hours=72)).isoformat())
        self.assertEqual(manual.select(seed(),now=NOW+dt.timedelta(hours=72))["entries"],[])
        with self.assertRaises(ValueError):
            manual.select(seed(NOW+dt.timedelta(seconds=1)),now=NOW)

    def test_reject_duplicate_invalid_url_geography_and_verified_fields(self):
        for key,value in (
            ("review_url","javascript:alert(1)"),
            ("review_url","https://www.linkedin.com.evil.example/jobs/view/123/"),
            ("location","Barcelona, Spain"),
            ("source_url","https://example.org/career"),
            ("requirements_status","confirmed"),
            ("lane","confirmed_recent"),
        ):
            doc=seed();doc["entries"][0][key]=value
            with self.assertRaises(ValueError):manual.select(doc,now=NOW)
        doc=seed();doc["entries"].append(dict(doc["entries"][0],id="duplicate-title"))
        with self.assertRaises(ValueError):manual.select(doc,now=NOW)

    def test_suppress_manual_duplicate_of_verified_role(self):
        roles=[{"employer_id":"lt-paystrax-official-external","title":"ONGOING Due Diligence Analyst"}]
        self.assertEqual(manual.select(seed(),roles,now=NOW)["entries"],[])

    def test_build_keeps_confirmed_feeds_counts_and_history_identical(self):
        roles=[("sample-source",role_template(title="Verified role"))]
        history,report=select_and_merge(roles,blank_history(),"manual-test",
                                        configured_sources=[f"source-{i}" for i in range(18)])
        before=copy.deepcopy(history)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);evidence=root/"evidence.json";input_file=root/"manual.json"
            evidence.write_text(json.dumps({"total_configured_sources":339,
                "sources":[{"source_id":"sample-source","audited":[roles[0][1]]}]}))
            input_file.write_text(json.dumps(seed(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=1))))
            aml339_site.build([evidence],history,report,root/"old")
            aml339_site.build([evidence],history,report,root/"new",manual_review_file=input_file)
            self.assertEqual(history,before)
            for filename in ("summary.json","confirmed.xml","review.xml"):
                old=(root/"old"/filename).read_text();new=(root/"new"/filename).read_text()
                if filename.endswith(".xml"):
                    def items(s):return [ET.tostring(x) for x in ET.fromstring(s).findall("./channel/item")]
                    self.assertEqual(items(old),items(new))
                else:self.assertEqual(json.loads(old),json.loads(new))
                self.assertNotIn("PAYSTRAX",new)
            web=(root/"new"/"index.html").read_text()
            self.assertIn("id='manual-review'",web)
            self.assertIn("PAYSTRAX",web)
            self.assertIn("&lt;script&gt;",web)
            self.assertNotIn("<script>",web)
            self.assertEqual(len(json.loads((root/"new"/"manual-review.json").read_text())["entries"]),1)
            input_file.write_text("invalid json")
            aml339_site.build([evidence],history,report,root/"failed",manual_review_file=input_file)
            result=json.loads((root/"failed"/"manual-review.json").read_text())
            self.assertEqual(result["status"],"unavailable")
            self.assertEqual(result["entries"],[])
            self.assertEqual(history,before)

    def test_scoped_counts_never_imply_primary_inventory(self):
        counts={"CoinGate":10,"Amicorp":5,"FCM Bank":6,"Depa":5,"Bit2Me":4,"Zastrpay":1}
        doc=seed()
        doc["source_status"]={name:{"state":"listing_observed","attempted_at":NOW.isoformat(),
                                    "listed":n,"leads":0} for name,n in counts.items()}
        result=manual.select(doc,now=NOW)
        for name,n in counts.items():
            state=result["source_status"][name]
            self.assertEqual(state["listed"],n)
            self.assertFalse(state["complete_inventory_verified"])
            self.assertEqual(state["listing_scope"],manual.SCOPED_LISTING_LABELS[name])
        web=manual.render(result)
        self.assertIn("Europa y Oriente Medio, no inventario global",web)
        self.assertIn("no candidaturas verificadas",web)
        self.assertEqual(len(result["entries"]),1)
