import unittest
from scripts.aml339_site import scope_discrepancies,render_html

class ScopeWarnings(unittest.TestCase):
    def test_separate_scope_from_route_verified_status(self):
        sid="external50b-lv-noah"
        self.assertEqual(scope_discrepancies(None),[])
        for verified in ([],[sid]):
            rows=scope_discrepancies({"verified_source_ids":verified})
            self.assertEqual(len(rows),1)
            row=rows[0]
            self.assertEqual(row["source_id"],sid)
            self.assertEqual(row["current_route_verified"],bool(verified))
            self.assertFalse(row["alternate_automated_qualification"])
            self.assertFalse(row["counts_as_additional_source"])
            self.assertEqual(row["alternate_compliance_titles_absent_from_corporate"],2)
            self.assertIn("not_exact_identity_reconciliation",row["observation_type"])
    def test_warning_is_not_a_job_or_new_alert(self):
        manifest={"verified_source_ids":["external50b-lv-noah"]}
        report={"source_count":1,"checked_at_utc":"2026-12-14T19:48:13+00:00","roles_evaluated":0,
                "strict_novelty":True,"new_alert_previews":{"confirmed_recent":[],"promising_date_unconfirmed":[]}}
        html=render_html([],{"records":{}},report,manifest)
        self.assertIn("Noah: alcance del portal pendiente de reconciliación",html)
        self.assertIn("portal alternativo no cuenta como otra fuente",html)
        self.assertNotIn("class='job'",html)
