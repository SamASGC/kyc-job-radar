import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request
from live_wildz_qualification import BASE,allowed,qualify

class WildzQualificationTests(unittest.TestCase):
    def test_exact_read_only_scope(self):
        for suffix in ("/robots.txt","/jobs","/jobs?page=2","/sitemap","/jobs/123-aml-analyst","/jobs/123-aml-analyst/applications/new"):
            self.assertTrue(allowed(BASE+suffix))
        for url in ("http://careers.wildz.group/jobs","https://other.example/jobs",BASE+"/jobs?token=x",BASE+"/admin",BASE+"/jobs/123-aml-analyst#apply","https://user@careers.wildz.group/jobs"):
            self.assertFalse(allowed(url))
        self.assertFalse(allowed(Request(BASE+"/jobs",data=b"x")))
        self.assertFalse(allowed(Request(BASE+"/jobs",method="POST")))
    def test_prior_pause_no_network(self):
        with tempfile.TemporaryDirectory() as d:
            prior=Path(d)/"prior.json";receipt=Path(d)/"receipt.json"
            prior.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{"careers.wildz.group":{"until":"2099-01-01T00:00:00+00:00","status":429}}}))
            with patch("urllib.request.OpenerDirector.open") as op:
                r=qualify(prior,receipt)
                op.assert_not_called()
            self.assertFalse(r["verified"])
            self.assertFalse(r["production_admitted"])
            self.assertIn("PausedHost",r["error"])
            self.assertEqual(r["request_count"],0)

if __name__=="__main__":unittest.main()
