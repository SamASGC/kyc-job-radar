import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import aml339_manual_discovery as discovery, aml339_manual_review as manual

NOW=dt.datetime(2026,12,9,20,tzinfo=dt.timezone.utc)
def paycard(title,loc,ident):
    return f'<h4>{title}</h4><p>Operations • {loc}</p><a href="https://www.linkedin.com/jobs/view/job-{ident}/">View role</a>'
PAY='<h2>Open vacancies</h2>'+paycard("KYC Analyst","Vilnius, Lithuania","123")+paycard("KYC Analyst","Klaipėda, Lithuania","456")+paycard("Senior AML Analyst","Vilnius, Lithuania","789")+paycard("Sales Manager","Vilnius, Lithuania","999")+paycard("KYC Analyst","Vilnius, Lithuania","123")+'<h2>Our teams</h2>'
CAML='<h3>Current Openings</h3><h3>KYC / CDD Analyst</h3><p>Full-time</p><p>Junior-Mid</p><p>Vilnius</p><h3>+</h3><h3>Senior AML Analyst</h3><p>Full-time Senior Vilnius</p><h3>AML Analyst</h3><p>Full-time Mid Vilnius Fluent Lithuanian</p><h3>Let Us Know About You</h3>'

class DiscoveryTests(unittest.TestCase):
    def test_paystrax_ids_and_geography(self):
        rows,total=discovery.paystrax(PAY,NOW)
        self.assertEqual(total,4)
        self.assertEqual(len(rows),2)
        self.assertEqual({x["id"] for x in rows},{"paystrax-123","paystrax-456"})
        doc={"schema":"aml339_manual_review_input_v1","entries":rows}
        self.assertEqual(len(manual.select(doc,now=NOW)["entries"]),2)
        self.assertTrue(all(x["requirements_status"]=="not_available" for x in rows))
        with self.assertRaises(ValueError):
            discovery.paystrax(PAY.replace("<h2>Our teams</h2>",""),NOW)

    def test_caml_and_language_exclusion(self):
        rows,total=discovery.caml(CAML,NOW)
        self.assertEqual(total,3)
        self.assertEqual([x["title"] for x in rows],["KYC / CDD Analyst"])
        self.assertEqual(rows[0]["location"],"Vilnius, Lithuania")

    def test_daily_bound_and_failure_not_vacancy_closure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"input.json";shared=root/"shared.json";local=root/"local.json"
            source.write_text(json.dumps({"schema":"aml339_manual_review_input_v1","entries":[]}))
            shared.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            with patch.object(discovery,"now",return_value=NOW),patch.object(discovery,"fetch_board",side_effect=[PAY,CAML]) as fetch:
                doc=discovery.refresh(source,shared,local)
                self.assertEqual(len(doc["entries"]),3)
                discovery.refresh(source,shared,local)
                self.assertEqual(fetch.call_count,2)
            with patch.object(discovery,"now",return_value=NOW+dt.timedelta(hours=25)),patch.object(discovery,"fetch_board",side_effect=[HTTPError("https://paystrax.com",403,"Forbidden",{},None),CAML]):
                doc=discovery.refresh(source,shared,local)
                self.assertEqual(doc["source_status"]["PAYSTRAX"]["state"],"access_review_required")
                self.assertEqual([x["employer"] for x in doc["entries"]],["CAML"])
            with patch.object(discovery,"now",return_value=NOW+dt.timedelta(hours=50)),patch.object(discovery,"fetch_board",return_value=CAML) as fetch:
                discovery.refresh(source,shared,local)
                self.assertEqual(fetch.call_count,1)
                self.assertEqual(fetch.call_args.args[0],"CAML")

    def test_production_scheduler_is_independent_and_not_forced(self):
        workflow=Path(".github/workflows/aml339_manual_discovery.yml").read_text()
        self.assertIn('cron: "43 8,20 * * *"',workflow)
        self.assertIn('group: aml339-manual-discovery',workflow)
        self.assertIn('git add data/aml339_manual_review.json data/aml339_manual_review_pauses.json',workflow)
        self.assertNotIn('--force',workflow)
        self.assertNotIn('aml339_main18_state.json',workflow)
        self.assertNotIn('public/aml339/',workflow)
        self.assertNotIn('deploy-pages',workflow)
