import unittest
from scripts.aml339_matrix_rehearsal import partition,rehearsal,QUALIFICATION

def rows(n):
    return [{"source":f"test-source-{i:03d}","driver":"generic"} for i in range(n)]

class MatrixRehearsalTests(unittest.TestCase):
    def test_existing_and_boundary_matrix(self):
        for n,sizes in ((214,[214]),(253,[253]),(254,[253,1]),(303,[253,50])):
            original=rows(n)
            r=partition(original)
            self.assertEqual([len(x["matrix"]["include"]) for x in r["blocks"]],sizes)
            self.assertEqual([v for b in r["blocks"] for v in b["matrix"]["include"]],original)
            self.assertTrue(all(b["max_parallel"]==6 for b in r["blocks"]))
            self.assertEqual([b["needs_previous"] for b in r["blocks"]],[False]+[True]*(len(sizes)-1))
            self.assertFalse(r["execution_enabled"])
            self.assertEqual(r["admissions"],0)
    def test_qualification_is_single_and_never_production(self):
        q={"source":QUALIFICATION,"driver":"qualification"}
        r=partition(rows(303)+[q],qualification_expected=True)
        self.assertEqual(r["production_rows"],303)
        self.assertEqual(r["qualification_only_rows"],1)
        self.assertEqual([len(b["matrix"]["include"]) for b in r["blocks"]],[254,50])
        self.assertEqual(r["blocks"][0]["matrix"]["include"][-1],q)
        with self.assertRaises(ValueError):partition(rows(2)+[q])
        with self.assertRaises(ValueError):partition(rows(2),qualification_expected=True)
        with self.assertRaises(ValueError):partition(rows(2)+[q,q],qualification_expected=True)
    def test_invalid_or_duplicate_worker_fails_closed(self):
        for bad in ([],rows(304),rows(2)+rows(1),rows(2)+[{"source":QUALIFICATION,"driver":"generic"}],
                    rows(2)+[{"source":"fake-qualified","driver":"qualification"}],
                    rows(2)+[{"source":"unknown-driver","driver":"unreviewed"}],
                    rows(2)+[{"source":"unexpected-field","driver":"generic","extra":True}]):
            with self.assertRaises(ValueError):partition(bad)
    def test_real_registry_rehearsal_with_and_without_qualification(self):
        plan={"schema":"aml339_greenhouse_plan_v1","allowed_sources":[],
              "source_hosts":{QUALIFICATION:"boards-api.eu.greenhouse.io"},
              "qualification_only_sources":[QUALIFICATION],"deferred_sources":{QUALIFICATION:"greenhouse_scheduled_deferred"},
              "provider_pause_until":None}
        r=rehearsal(plan)
        self.assertEqual(r["actual_configured"],r["actual_dynamic"]+147)
        self.assertEqual(r["actual_cap"],450)
        self.assertEqual(r["hypothetical_configured"],450)
        self.assertEqual([b["jobs"] for b in r["hypothetical"]["blocks"]],[253,50])
        plan.update(allowed_sources=[QUALIFICATION],deferred_sources={})
        r=rehearsal(plan)
        self.assertEqual(r["current"]["matrix_jobs"],r["actual_dynamic"]+1)
        self.assertEqual([b["jobs"] for b in r["hypothetical"]["blocks"]],[254,50])
        self.assertEqual(r["hypothetical"]["qualification_only_rows"],1)
        self.assertFalse(r["hypothetical"]["execution_enabled"])
        plan["provider_pause_until"]="2026-12-17T00:00:00+00:00"
        with self.assertRaises(ValueError):rehearsal(plan)
