"""Replay actual VCFC qualification evidence and independent mandatory checks."""
import datetime as dt
import unittest
import test_aml339_requirement_boundaries as boundary

VCFC="Proven experience in transaction monitoring, AML, payments, or a similar compliance‑related role."
BARRIER="Experiencia práctica previa en funciones objetivo aparentemente requerida"
YEARS="Exige más de tres años de experiencia"

class VCFCEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        boundary.RequirementBoundaryTests.setUpClass()
        cls.qa=boundary.RequirementBoundaryTests.qa
        cls.policy=boundary.RequirementBoundaryTests.policy
    @classmethod
    def tearDownClass(cls):
        boundary.RequirementBoundaryTests.tearDownClass()
    def role(self,req,date):
        row={"title":"Transaction Monitoring & Payments Analyst",
             "url":"https://vcfc.recruitee.com/o/transaction-monitoring-payments-analyst-3",
             "location":"Birkirkara, Malta","date":date,"date_field":"JSON-LD.datePosted",
             "description":"Responsibilities\nDaily analysis of the Transaction Monitoring Alerts;\nDocument the findings and maintain complete case records for the compliance team.\nRequirements\n"+req}
        row["evaluation"]=self.qa.evaluate(row,True)
        return row
    def test_exact_vcfc_requirement_old_stays_excluded(self):
        row=self.role(VCFC,"2026-12-01")
        self.assertNotIn(BARRIER,row["evaluation"]["barriers"])
        self.assertIn("TM",row["evaluation"]["explicit_duties"])
        self.assertEqual(row["evaluation"]["requirement_evidence"][0]["kind"],"prior_skill_alternative")
        self.assertIsNone(self.policy.triage("external-vcfc",row)[0])
    def test_same_explicit_alternative_in_synthetic_fresh_role(self):
        now=dt.datetime.now(dt.timezone.utc).isoformat()
        row=self.role(VCFC,now)
        self.assertEqual(self.policy.triage("sample",row)[0]["lane"],"confirmed_recent")
    def test_independent_mandatory_requirements_preserved(self):
        for req in ("Proven experience in transaction monitoring, payments, or a similar compliance-related role.",
                    "Proven experience in transaction monitoring and AML, or payments.",
                    "Proven experience in transaction monitoring, AML, or payments systems.",
                    VCFC+"\nPrior experience in PEP screening is required."):
            self.assertIn(BARRIER,self.role(req,None)["evaluation"]["barriers"])
        row=self.role(VCFC+"\nAt least 5 years of relevant experience in fraud detection, fraud prevention or transaction monitoring, preferably within banking, payments, fintech or another regulated financial services environment.",None)
        self.assertIn(YEARS,row["evaluation"]["barriers"])
        self.assertIsNone(self.policy.triage("sample",row)[0])
