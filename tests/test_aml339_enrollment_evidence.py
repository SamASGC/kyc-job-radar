import copy
import unittest
from scripts.aml339_enrollment_scope import changed_ids, scope_required, index_rows
# The executable is imported as a module in tests as well as a CLI.
import sys
from pathlib import Path
sys.path.insert(0, str(Path("scripts").resolve()))
from scripts.aml339_enrollment_evidence import validate_envelope, validate_manifest, manifest_path_allowed

class EnrollmentEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.row = {"id":"a","name":"A","route":["site_jobs","example.org","^/job/[0-9]+$"],
                    "careers_url":"https://example.org/careers","job_pattern":"^/job/[0-9]+$"}
        self.env = {"verified":True,"mode":"READ_ONLY_ISOLATED_NO_PRODUCTION_DATA",
                    "total_configured_sources":339,"sources":[{"source_id":"a",
                    "state":"listing_extracted","list_complete":True,"total_listed":2,
                    "listing_role_keys":["one","two"],"relevant_leads":1,
                    "audited":[{"evaluation":{}}],"unverified_in_scope":0,
                    "listing_untrackable_count":0}]}

    def test_scope_is_identity_specific(self):
        before={"old":{"id":"old"}}
        after={**before,"new":{"id":"new"}}
        change=changed_ids(before,after)
        self.assertEqual(change,{"new"})
        self.assertFalse(scope_required("pull_request",change,["old"]))
        self.assertTrue(scope_required("pull_request",change,["new"]))
        self.assertTrue(scope_required("workflow_dispatch",set(),["old"]))
        self.assertTrue(scope_required("pull_request",set(),["old"],True))
        self.assertEqual(changed_ids(after,before),{"new"})

    def test_duplicate_registry_rejected(self):
        with self.assertRaises(ValueError):
            index_rows({"schema":"aml339_external_live_registry_v1","sources":[{"id":"a"},{"id":"a"}]})

    def test_positive_evidence(self):
        self.assertEqual(validate_envelope(self.row,self.env),2)

    def test_no_false_verification(self):
        for key,value in [("source_id","b"),("list_complete",False),
                          ("listing_role_keys",["one","one"]),("total_listed",0),
                          ("unverified_in_scope",1),("listing_untrackable_count",1),
                          ("audited",[])]:
            with self.subTest(key=key):
                bad=copy.deepcopy(self.env);bad["sources"][0][key]=value
                with self.assertRaises(ValueError):validate_envelope(self.row,bad)
        bad=copy.deepcopy(self.env);bad["verified"]=False
        with self.assertRaises(ValueError):validate_envelope(self.row,bad)

    def test_route_mismatch_rejected(self):
        manifest={"external":[{**self.row,"decision":"audit"}],"catalog":[]}
        validate_manifest(self.row,manifest)
        manifest["external"][0]["route"]=["ashby","api.ashbyhq.com","wrong"]
        with self.assertRaises(ValueError):validate_manifest(self.row,manifest)

    def test_exact_novicap_original_candidate_manifest(self):
        row={"id":"external-novicap","name":"Novicap","route":["personio","novicap.jobs.personio.com",""],
             "careers_url":"https://novicap.jobs.personio.com/",
             "audit_manifest":"docs/aml339/wave38_personio_candidates.json"}
        manifest={"schema":"aml339_family_candidates_v1","candidates":[{**row,"decision":"audit"}]}
        self.assertTrue(manifest_path_allowed(row))
        validate_manifest(row,manifest)
        self.assertFalse(manifest_path_allowed(dict(row,id="other")))
        self.assertFalse(manifest_path_allowed(dict(row,audit_manifest="docs/aml339/other.json")))
        for bad in (dict(manifest,schema="wrong"),dict(manifest,external=[]),
                    dict(manifest,candidates=manifest["candidates"]*2),
                    dict(manifest,candidates=[dict(manifest["candidates"][0],decision="hold")]),
                    dict(manifest,candidates=[dict(manifest["candidates"][0],route=["personio","other.jobs.personio.com",""])])):
            with self.assertRaises(ValueError):validate_manifest(row,bad)
