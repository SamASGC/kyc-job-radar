import copy,json,unittest
from pathlib import Path
from scripts.aml339_regulatory_roster_diff import compare,validate

BASE=Path(__file__).resolve().parents[1]/"docs/aml339/regulatory_snapshots/ee_pi_emi_20261211.json"
class RosterDiffTests(unittest.TestCase):
    def setUp(self):
        self.old=json.loads(BASE.read_text())
        self.new=copy.deepcopy(self.old)
        self.new["observed_on"]="2026-12-12"
    def test_exact_baseline(self):
        _,rows=validate(self.old)
        self.assertEqual(len(rows),13)
        self.assertEqual(sum(r["type"]=="PI" for r in rows.values()),9)
    def test_unchanged(self):
        d=compare(self.old,self.new)
        self.assertEqual(d["unchanged_records"],13)
        self.assertEqual(d["added_record_candidates"],[])
    def test_added_not_authorised(self):
        group=self.new["categories"][0]
        group["entries"].append({"name":"Synthetic Test PI","detail_url":group["source"]+"/synthetic-test","last_changed":"2026-12-12 09:00"})
        d=compare(self.old,self.new)
        self.assertEqual(len(d["added_record_candidates"]),1)
        self.assertEqual(d["confirmed_new_licences"],[])
        self.assertEqual(d["admissions"],0)
    def test_missing_not_withdrawn(self):
        self.new["categories"][0]["entries"].pop()
        d=compare(self.old,self.new)
        self.assertEqual(len(d["missing_record_candidates"]),1)
        self.assertEqual(d["confirmed_withdrawals"],[])
    def test_change_not_new(self):
        self.new["categories"][1]["entries"][0]["last_changed"]="2026-12-12 09:00"
        d=compare(self.old,self.new)
        self.assertEqual(len(d["changed_records"]),1)
        self.assertEqual(d["added_record_candidates"],[])
    def test_rename_detected(self):
        self.new["categories"][1]["entries"][0]["name"]="Synthetic changed name"
        self.assertEqual(compare(self.old,self.new)["changed_records"][0]["fields"],["name"])
    def test_host_alias_not_new(self):
        for r in self.new["categories"][0]["entries"]:
            r["detail_url"]=r["detail_url"].replace("www.fi.ee","fi.ee")
        self.assertEqual(compare(self.old,self.new)["unchanged_records"],13)
    def test_incomplete(self):
        self.new["complete"]=False
        with self.assertRaises(ValueError):compare(self.old,self.new)
    def test_empty_group(self):
        self.new["categories"][0]["entries"]=[]
        with self.assertRaises(ValueError):compare(self.old,self.new)
    def test_wrong_category(self):
        self.new["categories"].pop()
        with self.assertRaises(ValueError):compare(self.old,self.new)
    def test_duplicate(self):
        self.new["categories"][0]["entries"].append(copy.deepcopy(self.new["categories"][0]["entries"][0]))
        with self.assertRaises(ValueError):compare(self.old,self.new)
    def test_foreign_host(self):
        self.new["categories"][0]["entries"][0]["detail_url"]="https://example.com/adson"
        with self.assertRaises(ValueError):compare(self.old,self.new)
    def test_future_metadata(self):
        self.new["categories"][0]["entries"][0]["last_changed"]="2027-01-01 09:00"
        with self.assertRaises(ValueError):compare(self.old,self.new)
    def test_older_snapshot(self):
        self.new["observed_on"]="2026-12-10"
        with self.assertRaises(ValueError):compare(self.old,self.new)

if __name__=="__main__":unittest.main()
