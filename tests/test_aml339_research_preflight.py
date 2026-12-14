import datetime as dt
import unittest
from scripts.aml339_research_preflight import Index, assess, routekey, records, urlkey, ROOT, build
NOW=dt.datetime(2026,12,11,1,tzinfo=dt.timezone.utc)
class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.i=Index()
        self.i.add({"id":"external-alpha","name":"Álpha Ltd","aliases":["Alpha"],"route":["ashby","api.ashbyhq.com","alpha"],"careers_url":"https://jobs.ashbyhq.com/alpha"},"active","registry")
    def check(self,row,pauses=None):
        return assess(row,self.i,pauses or {},NOW)["status"]
    def test_alias_accent(self):
        self.assertEqual(self.check({"name":"Alpha Ltd"}),"already_primary")
    def test_distinct_shared_provider(self):
        self.assertEqual(self.check({"name":"Beta","route":["ashby","api.ashbyhq.com","beta"],"careers_url":"https://jobs.ashbyhq.com/beta"}),"new_identity_requires_qualification")
    def test_same_route_different_name(self):
        self.assertEqual(self.check({"name":"Other","route":["ashby","api.ashbyhq.com","alpha"]}),"already_primary")
    def test_exact_url(self):
        self.assertEqual(self.check({"name":"New brand","careers_url":"https://jobs.ashbyhq.com/alpha/"}),"already_primary")
    def test_case_sensitive_tenant(self):
        self.assertNotEqual(routekey({"route":["ashby","api.ashbyhq.com","Alpha"]}),routekey({"route":["ashby","api.ashbyhq.com","alpha"]}))
    def test_smart_route_equivalence(self):
        self.assertEqual(routekey({"route":["smart_external","jobs.smartrecruiters.com","Wise"]}),routekey({"route":["smart","api.smartrecruiters.com","wise"]}))
    def test_workable_hold(self):
        self.assertEqual(self.check({"name":"Beta","careers_url":"https://apply.workable.com/beta/"}),"provider_suspended")
    def test_workday_hold(self):
        self.assertEqual(self.check({"name":"Beta","route":["workday","beta.wd1.myworkdayjobs.com","Jobs"]}),"provider_suspended")
    def test_active_pause(self):
        self.assertEqual(self.check({"name":"Beta","route":["ashby","api.ashbyhq.com","beta"]},{"api.ashbyhq.com":{"until":"2026-12-12T00:00:00+00:00"}}),"active_host_pause")
    def test_greenhouse_family_pause(self):
        self.assertEqual(self.check({"name":"Beta","route":["greenhouse","boards-api.eu.greenhouse.io","beta"]},{"boards-api.greenhouse.io":{"until":"2026-12-12T00:00:00+00:00"}}),"active_provider_family_pause")
    def test_manual(self):
        self.i.add({"name":"Gamma"},"manual","manual")
        self.assertEqual(self.check({"name":"Gamma"}),"already_complementary")
    def test_prior_hold(self):
        self.i.add({"name":"Gamma","decision":"hold"},"research","ledger")
        self.assertEqual(self.check({"name":"Gamma"}),"prior_research_review_required")
    def test_dormant_original(self):
        self.i.add({"name":"Gamma"},"original","archive")
        self.assertEqual(self.check({"name":"Gamma"}),"original_catalog_review_required")
    def test_unknown_not_admitted(self):
        self.assertEqual(self.check({"name":"Gamma"}),"new_identity_missing_board_proof")
    def test_nonidentity_ignored(self):
        self.assertEqual(list(records({"notes":[{"name":"not a record"}],"reviews":[{"reason":"anonymous"}]})),[])
    def test_url_reject_credentials(self):
        self.assertIsNone(urlkey("https://user:pass@jobs.ashbyhq.com/alpha"))
    def test_actual_catalog(self):
        _,stats=build(ROOT)
        self.assertEqual(stats["original_count"],339)
        self.assertGreaterEqual(stats["configured_primary"],352)
        self.assertLessEqual(stats["configured_primary"],400)
        self.assertGreaterEqual(stats["research_files"],20)

    def test_existing_noah_group_is_not_new_greenhouse_employer(self):
        index,_=build(ROOT)
        candidate={"id":"external-noah","name":"Noah HQ Ltd","aliases":["Noah HQ","Noah"],
                   "careers_url":"https://job-boards.eu.greenhouse.io/noahhqltd",
                   "route":["greenhouse","boards-api.eu.greenhouse.io","noahhqltd"]}
        result=assess(candidate,index,{},NOW)
        self.assertEqual(result["status"],"already_primary")
        self.assertTrue(any(m["category"]=="active" and m["id"]=="external50b-lv-noah"
                            for m in result["matches"]))
        held=assess(candidate,index,{"boards-api.greenhouse.io":{"until":"2026-12-12T00:00:00+00:00"}},NOW)
        self.assertEqual(held["provider_hold"],"active_provider_family_pause")
        self.assertEqual(held["status"],"already_primary")
