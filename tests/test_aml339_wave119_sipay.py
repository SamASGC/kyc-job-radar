import unittest
from experiments.aml339.live_wave119_sipay_qualification import BASE,permitted

class SipayQualificationScopeTests(unittest.TestCase):
    def test_exact_board_and_robots(self):
        for path in ("/robots.txt","/embed/jobs","/embed/job_posting/aml-analyst-123","/embed/apply/aml-analyst-123"):
            self.assertTrue(permitted(BASE+path))
    def test_generic_application_never_accepted(self):
        self.assertFalse(permitted(BASE+"/embed/apply"))
        self.assertFalse(permitted(BASE+"/embed/job_posting/talent-pool"))
    def test_non_get_and_cross_host_rejected(self):
        self.assertFalse(permitted(BASE+"/embed/jobs","POST"))
        self.assertFalse(permitted("https://other.factorial.es/embed/jobs"))
        self.assertFalse(permitted("https://sipay-plus-sl.factorial.es.evil.example/embed/jobs"))
    def test_query_fragment_and_credentials_rejected(self):
        for url in (BASE+"/embed/jobs?page=2",BASE+"/embed/jobs#vacancies","https://user@sipay-plus-sl.factorial.es/embed/jobs"):
            self.assertFalse(permitted(url))

    def test_exact_row_and_daily_reservation(self):
        import datetime as dt
        import json
        from pathlib import Path
        from external_live_registry import load_registry
        from promoted_daily_schedule import decide,validate,HOSTS
        from experiments.aml339.live_wave119_sipay_qualification import SOURCE,HOST,PATTERN
        row=next(x for x in load_registry() if x["id"]==SOURCE)
        self.assertEqual(row["route"],["site_jobs",HOST,PATTERN])
        self.assertEqual(row["job_pattern"],PATTERN)
        self.assertEqual((row["audit_run"],row["audit_artifact"]),(49804777974,17002148157))
        self.assertEqual(HOSTS[SOURCE],HOST)
        state=json.loads(Path("data/aml339_promoted_schedule.json").read_text())
        seed=dt.datetime.fromisoformat("2026-12-16T13:13:00.776121+00:00")
        self.assertGreaterEqual(dt.datetime.fromisoformat(state["last_reserved"][SOURCE]),seed)
        state["last_reserved"]={sid:seed.isoformat() for sid in HOSTS}
        due=seed+dt.timedelta(hours=24)
        plan,_=decide(state,{},due-dt.timedelta(microseconds=1),"123")
        self.assertEqual(plan["deferred_sources"][SOURCE],"promoted_scheduled_deferred")
        plan,nxt=decide(state,{},due,"124")
        self.assertIn(SOURCE,plan["allowed_sources"])
        self.assertEqual(validate(plan,{},due,"124"),plan["deferred_sources"])
        plan,_=decide(nxt,{},due+dt.timedelta(hours=1),"125")
        self.assertEqual(plan["deferred_sources"][SOURCE],"promoted_scheduled_deferred")

    def test_scope_guard_is_reused_and_restores_patches(self):
        import io
        import urllib.request as ur
        from types import SimpleNamespace
        from unittest.mock import patch
        from experiments.aml339.live_wave119_sipay_qualification import guarded_audit,SOURCE,HOST,PATTERN
        row={"id":SOURCE,"careers_url":BASE+"/embed/jobs","route":["site_jobs",HOST,PATTERN],"job_pattern":PATTERN}
        calls=[]
        def fake_open(self,url,*a,**kw):
            calls.append(url.full_url)
            return io.BytesIO(b"User-agent: *\\nAllow: /\\n" if url.full_url.endswith("/robots.txt") else b"board")
        opener=ur.build_opener()
        def read(url):
            return opener.open(ur.Request(url,headers={"User-Agent":"AML339-source-audit/1.0"})).read().decode()
        generic=SimpleNamespace(read_page=read)
        def audit(r):
            self.assertEqual(r,row)
            self.assertIn("Allow: /",generic.read_page(BASE+"/robots.txt"))
            self.assertEqual(generic.read_page(BASE+"/embed/jobs"),"board")
            return {"state":"listing_extracted"},True
        generic.audit_exact_direct=audit
        redirect=ur.HTTPRedirectHandler.redirect_request
        with patch.object(ur.OpenerDirector,"open",fake_open),patch("time.sleep"):
            result,ok,details=guarded_audit(row,generic)
            self.assertIs(ur.OpenerDirector.open,fake_open)
        self.assertTrue(ok)
        self.assertEqual(details["requests"],2)
        self.assertEqual(calls,[BASE+"/robots.txt",BASE+"/embed/jobs"])
        self.assertIs(generic.read_page,read)
        self.assertIs(ur.HTTPRedirectHandler.redirect_request,redirect)

    def test_scope_rejects_retry_after_first_error(self):
        import io
        import urllib.request as ur
        from types import SimpleNamespace
        from unittest.mock import patch
        from urllib.error import HTTPError
        from experiments.aml339.live_wave119_sipay_qualification import guarded_audit,SOURCE,HOST,PATTERN
        row={"id":SOURCE,"careers_url":BASE+"/embed/jobs","route":["site_jobs",HOST,PATTERN],"job_pattern":PATTERN}
        calls=[]
        def fake_open(self,url,*a,**kw):
            calls.append(url.full_url)
            if url.full_url.endswith("/robots.txt"):
                return io.BytesIO(b"User-agent: *\\nAllow: /\\n")
            raise HTTPError(url.full_url,403,"forbidden",{},None)
        opener=ur.build_opener()
        def read(url):
            return opener.open(ur.Request(url,headers={"User-Agent":"AML339-source-audit/1.0"})).read().decode()
        generic=SimpleNamespace(read_page=read)
        def audit(r):
            with self.assertRaises(HTTPError):
                generic.read_page(BASE+"/embed/jobs")
            with self.assertRaises(PermissionError):
                generic.read_page(BASE+"/embed/jobs")
            return {"state":"listing_extracted"},True
        generic.audit_exact_direct=audit
        with patch.object(ur.OpenerDirector,"open",fake_open),patch("time.sleep"):
            result,ok,details=guarded_audit(row,generic)
        self.assertFalse(ok)
        self.assertTrue(details["request_failed"])
        self.assertEqual(calls,[BASE+"/robots.txt",BASE+"/embed/jobs"])
