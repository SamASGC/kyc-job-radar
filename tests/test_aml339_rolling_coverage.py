import datetime as dt
import copy
import unittest
from scripts.aml339_rolling_coverage import report,validate

NOW=dt.datetime(2026,12,14,19,30,tzinfo=dt.timezone.utc)
def snap(t,verified,failed=()):
    rows=[{"id":x,"status":"verified","reason":None} for x in verified]+[
          {"id":x,"status":"failed","reason":"scheduled_deferred"} for x in failed]
    d={"schema":"aml339_desktop_v1","checked_at_utc":t.isoformat(),"sources_expected":len(rows),
       "sources_complete":len(verified),"sources":rows,"jobs":[]}
    return {k:d[k] for k in ("checked_at_utc","sources_expected","sources_complete")},d

class RollingCoverageTests(unittest.TestCase):
    def test_expiring_coverage_and_no_duplicate_count(self):
        old=snap(NOW-dt.timedelta(hours=25),["a","b"])
        recent=snap(NOW-dt.timedelta(hours=2),["a","c"],["b"])
        r=report([old,recent,recent],{"a","b","c","new"},NOW,target=4)
        self.assertEqual(r["anchored_at_publication"]["verified_distinct"],3)
        self.assertEqual(r["trailing_24h"]["verified_distinct"],2)
        self.assertEqual(r["trailing_24h"]["configured_without_verification"],["b","new"])
        self.assertEqual(r["trailing_24h"]["gap_to_target"],2)
        self.assertEqual(r["publication_age_minutes"],120)
        self.assertEqual(r["trailing_24h"]["snapshots"],1)
    def test_exact_cutoff_excluded_and_no_recent_publication(self):
        r=report([snap(NOW-dt.timedelta(hours=24),["a"])],{"a"},NOW)
        self.assertEqual(r["trailing_24h"]["verified_distinct"],0)
        self.assertEqual(r["anchored_at_publication"]["verified_distinct"],1)
    def test_unknown_historical_ids_not_counted_toward_configured_target(self):
        r=report([snap(NOW,["a","retired"])],{"a","b"},NOW,target=2)
        self.assertEqual(r["trailing_24h"]["verified_distinct"],2)
        self.assertEqual(r["trailing_24h"]["configured_verified_distinct"],1)
        self.assertEqual(r["trailing_24h"]["gap_to_target"],1)
    def test_conflicting_time_or_future_fails_closed(self):
        for rows in ([snap(NOW,["a"]),snap(NOW,["b"])],[snap(NOW+dt.timedelta(seconds=1),["a"])]):
            with self.assertRaises(ValueError):report(rows,{"a","b"},NOW)
    def test_mismatch_and_unverified_role_rejected(self):
        s,d=snap(NOW,["a"],["b"])
        d["jobs"]=[{"employer_id":"b"}]
        with self.assertRaises(ValueError):validate(s,d)
        d["jobs"]=[];s["sources_complete"]=0
        with self.assertRaises(ValueError):validate(s,d)
    def test_duplicate_roster_rejected(self):
        s,d=snap(NOW,["a","a"])
        with self.assertRaises(ValueError):validate(s,d)

    def test_gap_reasons_are_historical_not_access_permits(self):
        old=snap(NOW-dt.timedelta(hours=25),["expired"],["deferred"])
        r=report([old],{"expired","deferred","new"},NOW)
        self.assertEqual(r["trailing_24h"]["gap_reason_counts"],
            {"last_verified_outside_window":1,"not_in_latest_snapshot":1,"scheduled_deferred":1})
        self.assertEqual(r["anchored_at_publication"]["gap_reason_counts"],
            {"not_in_latest_snapshot":1,"scheduled_deferred":1})
        newer=snap(NOW,["deferred"],["expired"])
        r=report([old,newer],{"expired","deferred","new"},NOW)
        self.assertEqual(r["trailing_24h"]["gap_reason_counts"],
            {"not_in_latest_snapshot":1,"scheduled_deferred":1})
