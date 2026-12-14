"""Career value is independent of admissibility and freshness."""
import json
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from collections import Counter
from two_lane_alert_preview import (career_priority, career_sort_key, role_template,
                                    preview, triage)
from alert_history import blank_history, select_and_merge, listing_identity
from scripts.aml339_site import live_roles, render_card, render_rss

def role(n,duties,**kwargs):
    e={"functions":duties,"explicit_duties":duties}
    e.update(kwargs.pop("evaluation",{}))
    return role_template(title="Analyst "+str(n),url="https://careers.example.org/jobs/"+str(100000+n),
                         evaluation=e,**kwargs)

class CareerPriorityTests(unittest.TestCase):
    def test_strict_primary_precedence_even_with_many_secondary_duties(self):
        a=role(1,["PEP"])
        b=role(2,["TM","SAR/STR","Financial crime investigations","CDD/EDD/KYB"])
        c=role(3,["CDD/EDD/KYB"])
        items=[triage("sample",r)[0] for r in (c,b,a)]
        self.assertEqual([career_priority(x) for x in sorted(items,key=career_sort_key)],["A","B","C"])

    def test_mentions_not_duties_and_no_unproven_value(self):
        row=role(1,["CDD/EDD/KYB"],evaluation={"functions":["CDD/EDD/KYB","PEP","SoW"]})
        self.assertEqual(career_priority(triage("sample",row)[0]),"C")
        self.assertEqual(career_priority({"skills_mentioned":["PEP"]}),"unknown")

    def test_rejected_primary_never_becomes_eligible(self):
        for e in ({"barriers":["Experience required"]},{"application_verified":False},
                  {"geography":"outside_scope"},{"publication_status":"old"}):
            self.assertIsNone(triage("sample",role(1,["PEP"],evaluation=e))[0])

    def test_order_consistent_across_preview_history_and_site(self):
        rows=[("sample",role(3,["CDD/EDD/KYB"])),("sample",role(2,["TM"])),
              ("sample",role(1,["SoF"]))]
        lane="promising_date_unconfirmed"
        state=blank_history()
        state["novelty"]={"baselined_sources":["sample"],"observed_listing_keys":[]}
        keys={"sample":[listing_identity(s,r) for s,r in rows]}
        state,report=select_and_merge(rows,state,strict_novelty=True,configured_sources=["sample"],listing_keys=keys)
        live=live_roles(rows,strict_novelty=True)
        for items in (preview(rows)["preview"][lane],report["new_alert_previews"][lane],live):
            self.assertEqual([career_priority(x) for x in items],["A","B","C"])
        _,repeat=select_and_merge(rows,state,strict_novelty=True,configured_sources=["sample"],listing_keys=keys)
        self.assertEqual(repeat["new_counts"][lane],0)

    def test_date_lanes_separate_and_rss_guid_unchanged(self):
        recent=role(1,["CDD/EDD/KYB"],evaluation={"class":"possible_match_confirmed_recent",
                    "publication_status":"fresh","date_field":"JSON-LD.datePosted","original_posting_date":"2026-12-14"})
        review=role(2,["PEP"])
        live=live_roles([("sample",review),("sample",recent)])
        self.assertEqual([x["lane"] for x in live],["confirmed_recent","promising_date_unconfirmed"])
        item=live[1]
        xml=render_rss([item],blank_history(),item["lane"],"2026-12-14T11:16:49+00:00")
        node=ET.fromstring(xml).find("./channel/item")
        self.assertEqual(node.findtext("guid"),"aml339:"+item["role_key"]+":"+item["lane"])
        self.assertIn("Prioridad profesional A",node.findtext("description"))
        self.assertIn("NO etiquetar como nueva",node.findtext("description"))
        self.assertIn("Prioridad profesional A",render_card(item,None,{}))

    def test_published_snapshot_replay_is_order_only(self):
        # The branch is pinned to the publication audited in wave 81.
        # Avoid making future regressions depend on a changing live snapshot.
        data=json.loads(Path("public/aml339/desktop.json").read_text())
        rows=data["jobs"]
        ordered=sorted(rows,key=career_sort_key)
        self.assertEqual(Counter(x["role_key"] for x in rows),Counter(x["role_key"] for x in ordered))
        self.assertEqual(sum(bool(x["new_in_scan"]) for x in rows),sum(bool(x["new_in_scan"]) for x in ordered))
        for x in ordered:
            self.assertIn(career_priority(x),("A","B","C"))
        if data["checked_at_utc"]=="2026-12-14T11:16:49+00:00":
            self.assertEqual(Counter(career_priority(x) for x in rows),{"A":6,"B":2,"C":2})
            print("WAVE82_SNAPSHOT",json.dumps([{"title":x["title"].splitlines()[0],"priority":career_priority(x)} for x in ordered],ensure_ascii=False),flush=True)
