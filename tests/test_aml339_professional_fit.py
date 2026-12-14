"""Replay official APS Bank joined year units and Verifo desirable headings."""
import unittest
import test_aml339_requirement_boundaries as boundary

YEARS="Exige más de tres años de experiencia"

class ProfessionalFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        boundary.RequirementBoundaryTests.setUpClass()
        cls.qa=boundary.RequirementBoundaryTests.qa
        cls.policy=boundary.RequirementBoundaryTests.policy

    @classmethod
    def tearDownClass(cls):
        boundary.RequirementBoundaryTests.tearDownClass()

    def evaluate(self,requirement):
        job={"title":"Account Activity Analyst","url":"https://careers.example.org/jobs/123456",
             "location":"Malta","date":None,
             "description":"Operational Responsibilities\nAnalyse source of funds and source of wealth and document the findings for compliance.\nQualifications, Skills & Competencies\nMandatory\nExperience\n"+requirement}
        job["evaluation"]=self.qa.evaluate(job,True)
        return job

    def test_exact_aps_senior_minimum(self):
        job=self.evaluate("A minimum of fiveyears previous Compliance experience.")
        self.assertIn(YEARS,job["evaluation"]["barriers"])
        self.assertIsNone(self.policy.triage("sample",job)[0])

    def test_exact_aps_analyst_minimum(self):
        job=self.evaluate("A minimum of twoyears previous Compliance experience.")
        self.assertNotIn(YEARS,job["evaluation"]["barriers"])
        self.assertEqual(self.policy.triage("sample",job)[0]["lane"],"promising_date_unconfirmed")

    def test_joined_and_normal_ranges_and_word_boundaries(self):
        for text,expected in (("Fiveyears","5 years"),("twoyears","2 years"),("five-year","five-year"),
                              ("three to five years","3 to 5 years"),("fiveyearsold","fiveyearsold"),
                              ("twoyearship","twoyearship"),("twentyfiveyears","twentyfiveyears")):
            with self.subTest(text=text):
                self.assertEqual(self.qa.numeric_experience_years(text),expected)
        for text in ("At least five years of compliance experience.",
                     "At least 5 years of compliance experience.",
                     "Four to six years of compliance experience."):
            self.assertIn(YEARS,self.evaluate(text)["evaluation"]["barriers"])

    def test_verifo_considerable_advantages_not_mandatory(self):
        text="Key Responsibilities\nMonitor transactions and perform EDD reviews.\nCriteria\nMinimum 1 year of experience in KYC.\nConsiderable advantages\nACAMS or similar qualification would be a strong benefit.\nWe Offer\nDevelopment opportunities."
        rows=self.qa.sections(text)
        self.assertIn(("optional","ACAMS or similar qualification would be a strong benefit."),rows)
        self.assertIn(("requirements","Minimum 1 year of experience in KYC."),rows)
        self.assertIn(("other","Development opportunities."),rows)
