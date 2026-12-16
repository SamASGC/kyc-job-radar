"""Greenhouse traffic diagnostics must not grant network access or change pacing."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request
from hourly_http_guard import Guard,GreenhouseTelemetry,PausedHost

BASE="https://boards-api.greenhouse.io/v1/boards/example/jobs"
NOW=dt.datetime(2026,12,16,23,tzinfo=dt.timezone.utc)

class GreenhouseTelemetryTests(unittest.TestCase):
    def test_categories_and_privacy(self):
        t=GreenhouseTelemetry()
        urls=[BASE+"?content=true",BASE+"?content=true",BASE+"?content=false",BASE+"/42?questions=true",
              "https://job-boards.greenhouse.io/example/jobs/42?secret=private",
              "https://job-boards.greenhouse.io/example","https://job-boards.greenhouse.io/robots.txt"]
        for url in urls:t.start(url,"GET");t.finish("returned")
        r=t.report("sample")
        self.assertEqual(r["opener_attempts"],7)
        self.assertEqual(r["exact_repeat_attempts"],1)
        self.assertEqual(r["distinct_method_urls"],6)
        self.assertEqual(r["by_category"],{"api_listing_with_content":2,"api_listing_without_content":1,"api_job_detail":1,"job_html":1,"board_html":1,"robots":1})
        self.assertNotIn("private",str(r));self.assertNotIn("https://",str(r))
    def test_outer_wrapper_not_counted_twice(self):
        with tempfile.TemporaryDirectory() as td:
            guard=Guard({},Path(td)/"receipt.json",allowed_greenhouse=True)
            with patch("hourly_http_guard.now",return_value=NOW):
                result=guard.request(lambda u:guard.request(lambda _:42,u,_pace=True),BASE)
            self.assertEqual(result,42)
            self.assertEqual(guard.greenhouse_telemetry.report("sample")["opener_attempts"],1)
    def test_pause_never_attempted_and_first_429_counted(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"receipt.json"
            g=Guard({},p,allowed_greenhouse=True)
            def fail(u):raise HTTPError(u,429,"Too Many Requests",{"Retry-After":"1200"},None)
            with patch("hourly_http_guard.now",return_value=NOW):
                with self.assertRaises(PausedHost):g.request(fail,BASE,_pace=True)
                with self.assertRaises(PausedHost):g.request(lambda _:self.fail(),BASE+"/42",_pace=True)
            r=g.greenhouse_telemetry.report("sample")
            self.assertEqual(r["opener_attempts"],1)
            self.assertEqual(r["by_outcome"],{"http_429":1})
            self.assertTrue(p.exists())
    def test_not_reserved_and_other_provider_not_counted(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"receipt.json"
            g=Guard({},p,allowed_greenhouse=False)
            with self.assertRaises(PausedHost):g.request(lambda _:self.fail(),BASE,_pace=True)
            self.assertEqual(g.request(lambda _:42,"https://other.example/job",_pace=True),42)
            self.assertEqual(g.greenhouse_telemetry.report("sample")["opener_attempts"],0)
    def test_non_http_exception_counted_without_retry(self):
        with tempfile.TemporaryDirectory() as td:
            g=Guard({},Path(td)/"receipt.json",allowed_greenhouse=True)
            def fail(u):raise OSError("test")
            with self.assertRaises(OSError):g.request(fail,BASE,_pace=True)
            self.assertEqual(g.greenhouse_telemetry.report("sample")["by_outcome"],{"exception":1})
