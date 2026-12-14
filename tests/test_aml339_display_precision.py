import copy
import unittest
from scripts.aml339_site import display_title,render_card,render_rss
from xml.etree import ElementTree as ET

class DisplayPrecision(unittest.TestCase):
    def test_archived_aps_heading_does_not_change_role_identity(self):
        title="APS.106.26 - Account Activity Analyst\n \n \n \n Birkirkara\n \n Dec. 31, 2026\n \n Transaction Monitoring\n Full-time\n | \n Hybrid\n \n Dec. 31, 2026"
        row={"role_key":"50461feae57f728d65181791","employer_id":"aps-bank","title":title,
             "url":"https://apsbank.hire.trakstar.com/jobs/fk0z4zz","location":"Birkirkara, Malta",
             "lane":"promising_date_unconfirmed","original_date":None,"confirmed_job_duties":["SoF","SoW"],"career_priority":"A","geography":"target"}
        original=copy.deepcopy(row)
        clean="APS.106.26 - Account Activity Analyst"
        self.assertEqual(display_title(row),clean)
        html=render_card(row,None,{})
        self.assertIn(clean+"</a>",html)
        rss=ET.fromstring(render_rss([row],{"records":{}} ,row["lane"],"2026-12-14T17:47:04+00:00"))
        self.assertEqual(rss.findtext("./channel/item/title"),clean)
        self.assertEqual(rss.findtext("./channel/item/guid"),"aml339:"+row["role_key"]+":"+row["lane"])
        self.assertEqual(row,original)
        self.assertEqual(display_title(dict(row,employer_id="other")),title)
        self.assertEqual(display_title(dict(row,title="APS.106.26 - Account Activity Analyst\nImportant qualification")), "APS.106.26 - Account Activity Analyst\nImportant qualification")
        self.assertEqual(display_title(dict(row,title=title.replace("Dec. 31, 2026","Jan. 1, 2027",1))),title.replace("Dec. 31, 2026","Jan. 1, 2027",1))
