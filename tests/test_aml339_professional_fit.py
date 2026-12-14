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

    def test_aps_overall_purpose_exact_heading_recovers_tm(self):
        text=("Birkirkara\nTransaction Monitoring\nOverall Purpose of the Position\n"
              "Evaluate 1st Level Transaction Monitoring Alerts and obtain documentary evidence from customers.\n"
              "Refer completed alerts to the senior analyst for quality assurance.\n"
              "Operational Responsibilities\nAnalyse source of funds and source of wealth and document findings.\n"
              "Qualifications, Skills & Competencies\nMandatory\nExperience\nA minimum of twoyears previous Compliance experience.\n"
              "Desirable\nSkill\nBe fluent in Maltese and English language.")
        job={"title":"Account Activity Analyst","url":"https://apsbank.hire.trakstar.com/jobs/fk0z4zz/",
             "location":"Malta","date":None,"description":text}
        job["evaluation"]=self.qa.evaluate(job,True)
        self.assertIn("TM",job["evaluation"]["explicit_duties"])
        self.assertIn("SoF",job["evaluation"]["explicit_duties"])
        self.assertIn("SoW",job["evaluation"]["explicit_duties"])
        self.assertEqual(job["evaluation"]["barriers"],[])
        self.assertIn(("optional","Be fluent in Maltese and English language."),self.qa.sections(text))
        self.assertEqual(self.policy.triage("sample",job)[0]["lane"],"promising_date_unconfirmed")
        other="Introduction\nThe overall purpose of the position is to support Transaction Monitoring.\nRequirements\nTransaction monitoring experience."
        self.assertFalse(any(mode=="duties" for mode,line in self.qa.sections(other)))

    def test_noah_experience_headings_distinguish_essential_and_desirable(self):
        text=("Key Responsibilities\nConduct comprehensive Source of Funds and Source of Wealth assessments.\n"
              "Investigate sanctions, PEP and adverse media screening alerts.\n"
              "Essential Experience & Skills\n4+ years of experience in corporate KYC/KYB or AML compliance.\n"
              "Desirable Experience\nExperience in cross-border payments and stablecoins.\n"
              "Preferred Experience\nExperience using blockchain analytics tools.\n"
              "Requirements\nFluent English.")
        rows=self.qa.sections(text)
        for expected in (("requirements","4+ years of experience in corporate KYC/KYB or AML compliance."),
                         ("optional","Experience in cross-border payments and stablecoins."),
                         ("optional","Experience using blockchain analytics tools."),
                         ("requirements","Fluent English.")):
            self.assertIn(expected,rows)
        job={"title":"Senior Onboarding Analyst","url":"https://job-boards.eu.greenhouse.io/noahhqltd/jobs/5044546101",
             "location":"Malta","date":None,"description":text}
        job["evaluation"]=self.qa.evaluate(job,True)
        self.assertIn(YEARS,job["evaluation"]["barriers"])
        self.assertIsNone(self.policy.triage("sample",job)[0])

    def test_noah_optional_experience_never_becomes_confirmed_duties(self):
        text=("Key Responsibilities\nMaintain operational documentation and customer records.\n"
              "Preferred Experience\nExperience in transaction monitoring and sanctions screening.\n"
              "Desirable Experience\nExperience in source of funds and source of wealth assessments.")
        rows=self.qa.sections(text)
        self.assertIn(("optional","Experience in transaction monitoring and sanctions screening."),rows)
        self.assertIn(("optional","Experience in source of funds and source of wealth assessments."),rows)
        self.assertFalse(any(mode=="duties" and "screening" in line for mode,line in rows))
        self.assertEqual(self.qa.sections("Key Responsibilities\nReview preferred experience notes in customer files.")[-1][0],"duties")

    def test_exact_zen_poland_remote_titles_do_not_leak_into_review(self):
        from scripts.aml339_second_look import review
        samples=(
            ("Onboarding & ODD Senior Specialist (Poland/Remote)","b13e628ff2ee643abef62ef15dc8c60047795855"),
            ("Specialist in Onboarding & Due Diligence (Poland / Remote)","2276f89b88afd1bd3c43c00c9ecc344139694f50"),
            ("Team Leader - Onboarding & Due Diligence (Poland / Remote)","002c42a7f50ce346d652d66cc72dc83f642f4672"),
        )
        for title,path in samples:
            job={"title":title,"url":"https://zen.traffit.com/public/an/"+path+"?source=career_page",
                 "location":"","date":None,"description":"Key Responsibilities\nConduct customer due diligence reviews and evaluate KYC documentation.\nRequirements\nFluent English."}
            job["evaluation"]=self.qa.evaluate(job,True)
            self.assertEqual(job["evaluation"]["geography"],"outside_scope")
            self.assertIsNone(self.policy.triage("emi-zen-lt",job)[0])
            self.assertEqual(review([("emi-zen-lt",job)]),[])
            self.assertFalse(self.qa.explicit_zen_poland_remote(dict(job,location="Vilnius, Lithuania")))
            self.assertFalse(self.qa.explicit_zen_poland_remote(dict(job,url="https://other.example/public/an/"+path)))
            self.assertFalse(self.qa.explicit_zen_poland_remote(dict(job,title=title.replace("Poland","Lithuania"))))
        self.assertEqual(self.qa.evaluate(dict(job,title="AML Specialist (Lithuania/Remote)"),True)["geography"],"unknown")

    def test_guidehouse_and_evoke_observed_headings(self):
        text=("What You Will Do:\nSubmit prepared Suspicious Activity Reports (SARs) through FIU platforms.\n"
              "What You Will Need:\nExperience in anti-money laundering (AML), financial crime operations, or another regulated processing role.\n"
              "What Would Be Nice To Have:\nPrior experience filing SARs or submitting other regulatory reports.\nWhat We Offer:\nDevelopment opportunities.")
        rows=self.qa.sections(text)
        self.assertIn(("optional","Prior experience filing SARs or submitting other regulatory reports."),rows)
        self.assertIn(("requirements","Experience in anti-money laundering (AML), financial crime operations, or another regulated processing role."),rows)
        job={"title":"Analyst (SAR Filing)","url":"https://guidehouse.searchgreatcareers.com/job/vilnius/analyst-sar-filing/25181/104293574256","location":"Vilnius, Lithuania","date":None,"description":text}
        ev=self.qa.evaluate(job,True)
        self.assertIn("SAR/STR",ev["explicit_duties"])
        self.assertEqual(ev["barriers"],[])
        text=("What you'll be doing:\nConducting customer investigations and assessing Source of Wealth and Source of Funds information.\n"
              "Who we are looking for:\nNative Italian or Portuguese speaker with excellent written and verbal communication skills in English.")
        ev=self.qa.evaluate(dict(job,title="AML Officer (IT-ES-PT)",location="Malta",description=text),True)
        self.assertIn("Idioma adicional obligatorio no acreditado",ev["barriers"])
