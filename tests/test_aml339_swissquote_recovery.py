"""Replay the qualification clause misclassified in production Swissquote evidence."""
import unittest
import test_aml339_requirement_boundaries as boundary

REQ="Minimum 5 years of experience in client onboarding, KYC/AML, or compliance within the financial sector"
DUTY="Conduct ex-ante reviews of all account opening requests involving High-Risk Relationships (HRR) clients and Politically Exposed Persons (PEP)"
YEARS="Exige más de tres años de experiencia"

class SwissquoteRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        boundary.RequirementBoundaryTests.setUpClass()
        cls.qa=boundary.RequirementBoundaryTests.qa
        cls.policy=boundary.RequirementBoundaryTests.policy

    @classmethod
    def tearDownClass(cls):
        boundary.RequirementBoundaryTests.tearDownClass()

    def evaluate(self,description,location="Gland, VD, Switzerland"):
        row={"title":"Compliance Officer – Onboarding, Reviews and Advisory Team",
             "url":"https://jobs.smartrecruiters.com/Swissquote/744000166960245-compliance-officer-onboarding-reviews-and-advisory-team",
             "location":location,"description":description,"date":None}
        row["evaluation"]=self.qa.evaluate(row,True)
        return row

    def test_archived_minimum_with_missing_requirement_heading(self):
        row=self.evaluate("Responsibilities\n"+DUTY+"\n"+REQ)
        self.assertIn(YEARS,row["evaluation"]["barriers"])
        self.assertIn("PEP",row["evaluation"]["explicit_duties"])
        self.assertTrue(any(x["kind"]=="years_requirement" for x in row["evaluation"]["requirement_evidence"]))
        self.assertFalse(any(REQ==x["text"] for x in row["evaluation"]["duty_evidence"]))
        self.assertIsNone(self.policy.triage("swissquote",row)[0])

    def test_lower_tenure_not_barred_and_adjacent_duty_preserved(self):
        clause=REQ.replace("5 years","2 years")
        next_duty="Review sanctions screening alerts and escalate true matches."
        d="Responsibilities\n"+DUTY+"\n"+clause+"\n"+next_duty
        self.assertIn(("requirements",clause),self.qa.sections(d))
        self.assertIn(("duties",next_duty),self.qa.sections(d))
        row=self.evaluate(d,"Malta")
        self.assertNotIn(YEARS,row["evaluation"]["barriers"])
        self.assertIn("Sanctions screening",row["evaluation"]["explicit_duties"])

    def test_optional_context_and_nonmatching_variants(self):
        d="Responsibilities\n"+DUTY+"\nDesirable\n"+REQ
        self.assertIn(("optional",REQ),self.qa.sections(d))
        self.assertNotIn(YEARS,self.evaluate(d)["evaluation"]["barriers"])
        self.assertIsNone(self.qa.standalone_qualification_line(REQ+" would be an advantage."))
        self.assertIsNone(self.qa.standalone_qualification_line(REQ+"; provide staff training."))
