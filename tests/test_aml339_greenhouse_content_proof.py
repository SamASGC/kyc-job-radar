"""Documented Greenhouse content snapshot contract, reconstructed fixtures only."""
import copy
import unittest
from experiments.aml339.greenhouse_content_proof import compare,index

def payload(expanded=False):
    jobs=[]
    for sid,internal in ((42,100),(43,100),(44,None)):
        j={"id":sid,"internal_job_id":internal,"title":"AML Analyst" if internal else "General interest",
           "location":{"name":"Malta"},"absolute_url":f"https://job-boards.greenhouse.io/example/jobs/{sid}",
           "updated_at":"2026-12-16T12:00:00Z"}
        if expanded:j["content"]="Perform AML screening and review customer due diligence."
        jobs.append(j)
    return {"jobs":jobs,"meta":{"total":3}}

class GreenhouseContentTests(unittest.TestCase):
    def test_post_identity_not_internal_job_identity(self):
        r=compare(payload(),payload(True),"example",[42,43,44])
        self.assertEqual((r["listing_count"],r["job_post_count"],r["prospect_count"]),(3,2,1))
        self.assertEqual(r["descriptions_present"],2)
        self.assertFalse(r["application_verified"])
        self.assertFalse(r["original_dates_verified"])
        self.assertFalse(r["production_verified"])
        self.assertEqual(r["network_requests"],0)
    def test_count_duplicate_and_missing_content(self):
        for mutate in (lambda p:p["meta"].update(total=4),
                       lambda p:p["jobs"][1].update(id=42),
                       lambda p:p["jobs"][0].pop("content"),
                       lambda p:p["jobs"][0].pop("internal_job_id")):
            p=payload(True);mutate(p)
            with self.assertRaises(ValueError):index(p,"example",require_content=True)
    def test_board_identity_and_visible_inventory(self):
        for ids in ([42,43],[42,43,44,45],[42,42,44]):
            with self.assertRaises(ValueError):compare(payload(),payload(True),"example",ids)
        p=payload(True);p["jobs"][0]["absolute_url"]="https://job-boards.greenhouse.io/other/jobs/42"
        with self.assertRaises(ValueError):compare(payload(),p,"example",[42,43,44])
    def test_changes_between_snapshots_do_not_pass(self):
        for field,value in (("title","Other title"),("updated_at","2026-12-16T13:00:00Z"),("location",{"name":"Barcelona"})):
            p=payload(True);p["jobs"][0][field]=value
            with self.assertRaises(ValueError):compare(payload(),p,"example",[42,43,44])
    def test_zero_inventory_is_not_positive_proof(self):
        with self.assertRaises(ValueError):index({"jobs":[],"meta":{"total":0}},"example")
