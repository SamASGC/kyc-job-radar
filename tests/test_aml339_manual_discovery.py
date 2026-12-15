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

    @patch.object(discovery,"PARSERS",(("PAYSTRAX",discovery.paystrax),("CAML",discovery.caml)))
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

    def test_coingate_requires_complete_listing_and_filters_languages(self):
        page='<h2>Open positions</h2><p>All teams 3</p><a href="/career/fincrime-kyb">Fincrime KYB Specialist</a><a href="/career/fincrime-tm">Transaction Monitoring Analyst</a><a href="/career/deputy-head">Deputy Head of Fincrime</a>'
        def detail(url):
            title="Fincrime KYB Specialist" if url.endswith("kyb") else "Transaction Monitoring Analyst"
            req="Fluent English and Lithuanian" if url.endswith("kyb") else "Fluent in Lithuanian and English"
            return f'<h1>{title}</h1><p>Vilnius</p><h2>Requirements</h2><ul><li>{req}</li></ul><h2>What we offer</h2>'
        with patch.object(discovery,"now",return_value=NOW):
            self.assertEqual(discovery.coingate(page,NOW,detail),([],3))
            good=lambda url:detail(url).replace("Fluent English and Lithuanian","Fluent English").replace("Fluent in Lithuanian and English","Fluent English")
            rows,total=discovery.coingate(page,NOW,good)
            self.assertEqual(total,3)
            self.assertEqual(len(rows),2)
            self.assertEqual(len(manual.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)["entries"]),2)
            with self.assertRaises(ValueError):discovery.coingate(page.replace("All teams 3","All teams 4"),NOW,detail)
            with self.assertRaises(ValueError):discovery.coingate(page,NOW,lambda url:"<h1>AML Analyst</h1>")

    def test_coingate_exact_scope_receipt_preserves_excluded_fincrime_roles(self):
        page='<h2>Open positions</h2><p>All teams 4</p>'+''.join(
            '<a href="/career/'+slug+'">'+title+'</a>' for slug,title in (
                ("deputy-head","Deputy Head of Fincrime (DMLRO) FinCrime Hybrid"),
                ("fincrime-kyb","Fincrime KYB Specialist FinCrime Hybrid"),
                ("fincrime-tm","Fincrime Transaction Monitoring Analyst FinCrime Hybrid"),
                ("engineer","Security Engineer Engineering Hybrid")))
        base="https://coingate.com/career/"
        observed={
            base+"fincrime-kyb":'<h1>Fincrime KYB Specialist</h1><p>Vilnius</p><h2>Requirements</h2><p>Fluent English and Lithuanian.</p><h2>What we offer</h2><a href="https://www.linkedin.com/jobs/view/123/">Apply for this role</a>',
            base+"fincrime-tm":'<h1>Fincrime Transaction Monitoring Analyst</h1><p>Vilnius</p><h2>Requirements</h2><p>Fluent in Lithuanian and English</p><h2>What we offer</h2><a href="https://www.linkedin.com/jobs/view/456/">Apply for this role</a>'}
        visited=[]
        def read(url):
            visited.append(url)
            return observed[url]
        self.assertEqual(discovery.coingate(page,NOW,read),([],4))
        self.assertEqual(set(visited),set(observed))
        proof=discovery.scoped_proof("CoinGate",page,observed)
        self.assertEqual(proof["advertised_count"],4)
        self.assertTrue(proof["listing_count_reconciled"])
        self.assertFalse(proof["complete_inventory_verified"])
        self.assertFalse(proof["application_verified"])
        self.assertEqual(proof["additional_requests"],0)
        self.assertEqual(proof["detail_observations"],2)
        self.assertEqual(len([r for r in proof["rows"] if r["disposition"]=="requirements_excluded"]),2)
        self.assertEqual(len([r for r in proof["rows"] if r["disposition"]=="title_excluded"]),1)
        self.assertTrue(all(r["application_link_hosts"]==["www.linkedin.com"] for r in proof["rows"] if r["detail_observed"]))
        self.assertNotIn("/jobs/view/",str(proof))
        with self.assertRaises(ValueError):discovery.coingate_scope_proof(page,{})
        with self.assertRaises(ValueError):discovery.coingate_inventory(page+"<button>Load more</button>")
        bad=dict(observed)
        bad[base+"fincrime-kyb"]=bad[base+"fincrime-kyb"].replace("<h1>Fincrime KYB Specialist</h1>","<h1>Other role</h1>")
        with self.assertRaises(ValueError):discovery.coingate(page,NOW,bad.__getitem__)
        self.assertTrue(discovery.coingate_relevant("Fincrime Analyst"))
        self.assertTrue(discovery.coingate_relevant("Fraud Analyst"))

    def test_paymont_managerial_posts_not_leads(self):
        page='<h2>Join Paymont</h2><p>Hiring now 3 open positions</p><h2>Open positions</h2><p>All positions are based in Vilnius, Lithuania.</p><h3>CEO</h3><h4>Requirements</h4><p>Senior management</p><h3>Head of FCP</h3><h4>Requirements</h4><p>Team leadership</p><h3>Board member responsible for Compliance and AML</h3><h4>Requirements</h4><p>Senior experience</p><h2>What we offer</h2>'
        self.assertEqual(discovery.paymont(page,NOW),([],3))
        good=page.replace("Head of FCP","FCP Quality Assurance Officer").replace("Team leadership","2 years of AML experience; fluent English")
        rows,total=discovery.paymont(good,NOW)
        self.assertEqual(total,3)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["employer"],"Paymont")
        with self.assertRaises(ValueError):discovery.paymont(page.replace("3 open positions","4 open positions"),NOW)

    def test_coingate_link_must_stay_on_official_origin(self):
        row=discovery.entry("CoinGate","coingate-test","KYC Analyst","Vilnius, Lithuania","https://coingate.com/career/kyc-analyst",NOW)
        self.assertEqual(manual.validate(row),NOW)
        for link in ("https://coingate.com.example/career/kyc-analyst","https://coingate.com/career/kyc-analyst?next=1","https://www.linkedin.com/jobs/view/123/"):
            with self.assertRaises(ValueError):manual.validate(dict(row,review_url=link))

    @patch.object(discovery,"PARSERS",(("Paymont",discovery.paymont),))
    def test_removed_portal_requires_access_review_and_never_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"input.json";shared=root/"shared.json";local=root/"local.json"
            source.write_text(json.dumps({"schema":"aml339_manual_review_input_v1","entries":[]}))
            shared.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            with patch.object(discovery,"now",return_value=NOW),patch.object(discovery,"fetch_board",side_effect=HTTPError("https://www.paymont.eu/career/",410,"Gone",{},None)):
                result=discovery.refresh(source,shared,local)
            self.assertEqual(result["source_status"]["Paymont"]["state"],"access_review_required")
            with patch.object(discovery,"now",return_value=NOW+dt.timedelta(days=3)),patch.object(discovery,"fetch_board",side_effect=AssertionError("Must not fetch again")):
                later=discovery.refresh(source,shared,local)
            self.assertEqual(later["source_status"]["Paymont"],result["source_status"]["Paymont"])

    def test_vcfc_exact_listing_identity_and_requirements(self):
        page='<h2>Open positions</h2><a href="/o/tm">Transaction Monitoring Analyst</a><a href="/o/tm">View job</a><a href="/o/fraud">Fraud Analyst</a><a href="/o/manager">Operations Manager</a>'
        def detail(url):
            title="Transaction Monitoring Analyst" if url.endswith("/tm") else "Fraud Analyst"
            req="Experience in AML or payments" if url.endswith("/tm") else "At least 5 years of fraud experience"
            return f'<h1>{title}</h1><h2>Job description</h2><p>Investigate AML transaction monitoring alerts.</p><h2>Job requirements</h2><p>{req}</p><p>Birkirkara, Birkirkara, Malta</p>'
        rows,total=discovery.vcfc(page,NOW,detail)
        self.assertEqual(total,3)
        self.assertEqual([x["id"] for x in rows],["vcfc-tm"])
        self.assertEqual(manual.validate(rows[0]),NOW)
        with self.assertRaises(ValueError):
            manual.validate(dict(rows[0],review_url="https://other.recruitee.com/o/tm"))
        with self.assertRaises(ValueError):
            discovery.vcfc(page,NOW,lambda url:detail(url).replace("Transaction Monitoring Analyst","Different role"))
        with self.assertRaises(ValueError):
            discovery.vcfc(page.replace("Open positions","About us"),NOW,detail)
        self.assertEqual(discovery.vcfc(page,NOW,lambda url:detail(url).replace("Experience in AML or payments","Fluent in Maltese"))[0],[])
