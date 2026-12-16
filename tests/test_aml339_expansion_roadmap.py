import datetime as dt
import unittest
from scripts.aml339_expansion_roadmap import expansion_budget,expiration_projection
from scripts.aml339_rolling_coverage import report
from test_aml339_rolling_coverage import snap

NOW=dt.datetime(2026,12,16,1,40,tzinfo=dt.timezone.utc)

class ExpansionRoadmapTests(unittest.TestCase):
    def capacity(self):
        return {"target":300,"scenarios":[
            {"admitted_scans":12,"optimistic_distinct_from_current_baseline":248},
            {"admitted_scans":24,"optimistic_distinct_from_current_baseline":257}]}
    def test_expansion_headroom_does_not_close_gap(self):
        r=expansion_budget(self.capacity(),361,214,253,400,250,300)
        self.assertEqual(r["actual_gap"],50)
        self.assertEqual(r["unused_registry_slots"],39)
        self.assertEqual(r["gap_if_actual_coverage_unchanged_and_all_slots_verified"],11)
        self.assertEqual(r["scenarios"][0]["remaining_gap_after_headroom"],13)
        self.assertEqual(r["scenarios"][1]["additional_verified_independent_sources_needed"],43)
        self.assertEqual(r["scenarios"][1]["optimistic_with_all_current_registry_headroom"],296)
        self.assertEqual(r["scenarios"][1]["remaining_gap_after_headroom"],4)
    def test_invalid_budget_or_wrong_target(self):
        for inputs in ((361,214,253,399,250,300),(361,254,253,400,250,300),
                       (361,214,253,400,362,300),(361,214,253,400,250,250)):
            with self.assertRaises(ValueError):expansion_budget(self.capacity(),*inputs)
    def test_expiry_counts_only_configured_distinct_latest_observations(self):
        configured={"a","b","c","d"}
        history=[snap(NOW-dt.timedelta(hours=23),["a","b","retired"]),
                 snap(NOW-dt.timedelta(hours=3),["b","c"]),
                 snap(NOW,["c"])]
        window=report(history,configured,NOW,target=4)["trailing_24h"]
        rows=expiration_projection(window,configured,NOW,4)
        self.assertEqual([x["retained_if_no_new_verification"] for x in rows],[3,2,2,2,2,2,0])
        self.assertEqual(rows[1]["gap_if_no_new_verification"],2)
        self.assertEqual(rows[-1]["gap_if_no_new_verification"],4)
        bad=dict(window,configured_verified_distinct=4)
        with self.assertRaises(ValueError):expiration_projection(bad,configured,NOW,4)
        with self.assertRaises(ValueError):expiration_projection(window,configured,NOW+dt.timedelta(seconds=1),4)
    def test_no_recent_publication_is_not_coverage(self):
        configured={"a"}
        window=report([snap(NOW-dt.timedelta(days=1),["a"])],configured,NOW)["trailing_24h"]
        self.assertTrue(all(x["retained_if_no_new_verification"]==0 for x in expiration_projection(window,configured,NOW,300)))
