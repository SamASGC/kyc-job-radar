"""Replay actual archived Checkout.com qualification and shadowing lines."""
import unittest
import test_aml339_requirement_boundaries as boundary

EXPERIENCE="Experience: Minimum 3+ years of hands-on experience specifically in AML Transaction Monitoring or Financial Crime Investigations within Fintech or Banking."
TECHNICAL="Technical Savvy: Proficiency in using Transaction Monitoring systems (e.g., Napier, Featurespace, or proprietary tools) and data visualization tools."
SHADOW="Embed with Disputes, CDD, Periodic Review, and Transaction Monitoring to learn how analysts actually work - not how the process doc says they do."
BARRIER="Experiencia práctica previa en funciones objetivo aparentemente requerida"

class RescueEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        boundary.RequirementBoundaryTests.setUpClass()
        cls.qa=boundary.RequirementBoundaryTests.qa
        cls.policy=boundary.RequirementBoundaryTests.policy
    @classmethod
    def tearDownClass(cls):
        boundary.RequirementBoundaryTests.tearDownClass()
    def role(self,description,location="Malta",title="Analyst II, Transaction Monitoring and Screening"):
        row={"title":title,"url":"https://careers.example.org/jobs/123456",
             "description":description,"location":location,"date":None}
        row["evaluation"]=self.qa.evaluate(row,True)
        return row

    def test_exact_checkout_experience_is_requirement_not_duty(self):
        row=self.role("Responsibilities\nDraft Suspicious Activity Reports (SARs) for review by the MLRO.\n"+EXPERIENCE+"\n"+TECHNICAL)
        e=row["evaluation"]
        self.assertIn(BARRIER,e["barriers"])
        self.assertNotIn("TM",e["explicit_duties"])
        self.assertNotIn("Financial crime investigations",e["explicit_duties"])
        self.assertIn("SAR/STR",e["explicit_duties"])
        self.assertIsNone(self.policy.triage("sample",row)[0])

    def test_explicit_qualification_does_not_consume_following_duties(self):
        lines=self.qa.sections("Responsibilities\n"+EXPERIENCE+"\nReview sanctions alerts and escalate true matches.")
        self.assertIn(("requirements",EXPERIENCE),lines)
        self.assertIn(("duties","Review sanctions alerts and escalate true matches."),lines)

    def test_actual_shadowing_not_practical_duties(self):
        row=self.role("Responsibilities\n"+SHADOW+"\nDocument workflow and software implementation plans.\nRequirements\nExperience in KYB.",title="AI & Process Automation Specialist")
        self.assertEqual(row["evaluation"]["explicit_duties"],[])
        self.assertIsNone(self.policy.triage("sample",row)[0])

    def test_real_task_not_lost_and_optional_section_preserved(self):
        duty="Experience customer onboarding first-hand by conducting CDD reviews and analysing PEP alerts."
        rows=self.qa.sections("Responsibilities\n"+duty+"\nDesirable\n"+EXPERIENCE)
        self.assertIn(("duties",duty),rows)
        self.assertIn(("optional",EXPERIENCE),rows)
        row=self.role("Responsibilities\n"+duty+"\nRequirements\nExperience in KYB.")
        self.assertIn("PEP",row["evaluation"]["explicit_duties"])

    def test_exact_archived_locations_and_target_geography(self):
        for location in ("Seoul, Korea, South Korea","Ebene, Mauritius"):
            row=self.role("Responsibilities\nReview sanctions alerts.\nRequirements\nExperience in KYB.",location=location)
            self.assertEqual(row["evaluation"]["geography"],"outside_scope")
            self.assertIn("Ubicación publicada fuera de países objetivo",row["evaluation"]["barriers"])
            self.assertIsNone(self.policy.triage("sample",row)[0])
        for loc in ("Vilnius, Lithuania","Malta","Madrid, Spain"):
            self.assertEqual(self.qa.role_geography(loc),"target")
        self.assertEqual(self.qa.role_geography("Malta; Mauritius"),"mixed_location_review")
        self.assertEqual(self.qa.role_geography("Remote"),"remote_location_review")
