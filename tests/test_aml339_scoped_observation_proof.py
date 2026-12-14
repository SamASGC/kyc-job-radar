"""Scoped proof cannot turn manual observations into verified inventory or applications."""
import datetime as dt
import unittest
from unittest.mock import patch, MagicMock
from pathlib import Path
from scripts import aml339_manual_discovery as d
from scripts import aml339_manual_review as m

NOW=dt.datetime(2026,12,14,12,tzinfo=dt.timezone.utc)
BASE=m.SOURCE_URLS["Baker Tilly Malta"]
SLUGS=list(d.BAKER_ROLES)
URLS=[BASE+s+"/" for s in SLUGS]
LIST="<h1>Vacancies</h1>"+ "".join(f'<a href="{u}">Details</a>' for u in URLS)+ '<a href="'+BASE+'tax-associate/">Tax Associate</a>'
def detail(i):
    return f"<h1>{d.BAKER_ROLES[SLUGS[i]]}</h1><h2>Role responsibilities</h2><p>Perform due diligence and screening.</p><h2>Educational and skill requirements</h2><p>English, with proficiency in Maltese considered an asset.</p><h2>Job location</h2><p>Pietà, Malta</p><h2>To apply</h2><p>Send your CV.</p>"

class ScopedProofTests(unittest.TestCase):
    def test_baker_counts_unreviewed_paths_without_certifying_inventory(self):
        p=d.scoped_proof("Baker Tilly Malta",LIST,{URLS[0]:detail(0),URLS[1]:detail(1)})
        self.assertEqual((p["visible_job_like_paths"],p["reviewed_scope_paths"],p["other_visible_paths"]),(3,2,1))
        self.assertEqual(len(p["observed_details"]),2)
        self.assertTrue(all(x["application_instruction_signal"] for x in p["observed_details"]))
        self.assertFalse(p["complete_inventory_verified"])
        self.assertFalse(p["application_verified"])

    def test_hub88_different_paths_and_hidden_links(self):
        base=m.SOURCE_URLS["Hub88"]
        url=base+"legal-assistant/"
        page=f'<a href="{url}">Legal Assistant</a><a href="{base}other-role/">Other role</a><script><a href="{base}hidden/">Hidden</a></script><p>Load more</p>'
        p=d.scoped_proof("Hub88",page,{url:"<h1>Legal Assistant</h1><p>Job text</p>",base+"unlisted/":"<h1>Unlisted</h1>"})
        self.assertEqual((p["visible_job_like_paths"],p["other_visible_paths"]),(2,1))
        self.assertEqual(len(p["observed_details"]),1)
        self.assertFalse(p["observed_details"][0]["application_instruction_signal"])
        self.assertTrue(p["pagination_signal"])
        self.assertFalse(p["complete_inventory_verified"])

    def test_inline_and_external_links_are_not_full_role_evidence(self):
        p=d.scoped_proof("Zerafa","<h2>Client Services Executive</h2><h2>Junior Lawyer</h2>",{})
        self.assertEqual(p["visible_h2_count"],2)
        self.assertEqual(p["scope"],"inline_role")
        q=d.scoped_proof("DiPocket",'<a href="https://www.linkedin.com/jobs/view/4487736204/">TM</a><a href="https://lt.linkedin.com/jobs/view/4487736204/">TM</a>',{})
        self.assertEqual(q["visible_external_job_ids"],1)
        self.assertEqual(q["destination_details_read"],0)
        self.assertEqual(q["known_primary_group"],"rain")
        self.assertFalse(q["complete_inventory_verified"])

    def test_observer_capture_uses_exact_existing_requests(self):
        origin="https://www.bakertilly.mt"
        pages={origin+"/robots.txt":"User-agent: *\nAllow: /",BASE:LIST,URLS[0]:detail(0),URLS[1]:detail(1)}
        def read(opener,request,timeout):
            response=MagicMock()
            response.__enter__.return_value=response
            response.status=200
            response.read.return_value=pages[request.full_url].encode()
            return response
        with patch.object(d.Guard,"request",side_effect=read) as access,patch.object(d.time,"sleep"):
            scope={}
            result=d.fetch_board("Baker Tilly Malta",{},Path("unused.json"),d.baker_tilly,NOW,scope_diagnostics=scope)
            self.assertEqual(len(result[0]),2)
            self.assertEqual([x.args[1].full_url for x in access.call_args_list],[origin+"/robots.txt",BASE,*sorted(URLS)])
            self.assertEqual(scope["additional_requests"],0)
            self.assertEqual(scope["other_visible_paths"],1)

    def test_historical_counts_explicitly_scoped_in_export(self):
        source={"attempted_at":NOW.isoformat(),"state":"listing_observed","listed":2,"leads":2}
        doc={"schema":"aml339_manual_review_input_v1","entries":[],"source_status":{"Baker Tilly Malta":source}}
        out=m.select(doc,now=NOW)
        self.assertFalse(out["source_status"]["Baker Tilly Malta"]["complete_inventory_verified"])
        self.assertIn("alcance revisado",out["source_status"]["Baker Tilly Malta"]["listing_scope"])
        self.assertIn("2 vacantes CDD de alcance revisado",m.render(out))
        self.assertNotIn("listing_scope",source)
