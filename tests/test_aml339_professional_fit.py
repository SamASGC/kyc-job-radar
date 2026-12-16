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

    def test_may_spanish_mandatory_screening_and_optional_sections(self):
        for req in ("Experiencia específica en AML Screening, análisis de alertas y prevención del crimen financiero.",
                    "Experiencia en AML Screening, Sanctions Screening y Financial Crime Operations."):
            desc=("Funciones:\nAnalizar alertas de screening de clientes y revisar posibles sanciones internacionales.\n"
                  "Investigar coincidencias mediante Sanctions Screening.\nRequisitos:\n"+req+
                  "\nMejor si tienes:\nExperiencia en Transaction Monitoring.\nOfrecemos:\nFormación gratuita.")
            job={"title":"Analista AML Screening","url":"https://jobs.mayconsulting.es/jobs/8662512-analista-aml-screening-banca-internacional","location":"Madrid","date":None,"description":desc}
            ev=self.qa.evaluate(job,True)
            self.assertIn(boundary.BARRIER,ev["barriers"])
            self.assertIn("Sanctions screening",ev["explicit_duties"])
            self.assertNotIn("TM",ev["explicit_duties"])
            self.assertIn(("optional","Experiencia en Transaction Monitoring."),self.qa.sections(desc))
            self.assertIn(("other","Formación gratuita."),self.qa.sections(desc))
            self.assertIsNone(self.policy.triage("sample",dict(job,evaluation=ev))[0])

    def test_spanish_degree_years_and_transferable_experience_are_distinct(self):
        self.assertEqual(self.qa.spanish_requirement_evidence("Mínimo 4 años de experiencia en KYC."),["years"])
        self.assertEqual(self.qa.spanish_requirement_evidence("Más de 3 años de experiencia en KYC."),["years"])
        self.assertEqual(self.qa.spanish_requirement_evidence("Mínimo 2–4 años de experiencia en KYC."),[])
        self.assertEqual(self.qa.spanish_requirement_evidence("Mínimo 2 años de experiencia en funciones de KYC, onboarding de clientes o áreas relacionadas dentro del sector financiero."),[])
        self.assertEqual(self.qa.spanish_requirement_evidence("Titulación universitaria."),["degree"])
        self.assertEqual(self.qa.spanish_requirement_evidence("Formación universitaria en ADE, Economía, Derecho, Finanzas o titulaciones similares."),["degree"])
        self.assertEqual(self.qa.spanish_requirement_evidence("Se valorará positivamente experiencia en AML Screening."),[])
        self.assertEqual(self.qa.spanish_requirement_evidence("Experiencia en KYC o Transaction Monitoring."),[])
        self.assertEqual(self.qa.spanish_requirement_evidence("Conocimiento de herramientas de monitorización y screening."),[])
        job={"title":"Analista de Transaction Monitoring","url":"https://jobs.mayconsulting.es/jobs/8640549-analista-de-transaction-monitoring","location":"Madrid","date":None,"description":"Funciones:\nMonitor transaction alerts and review source of funds.\nRequisitos:\nTitulación universitaria.\nExperiencia en procesos de evaluación de riesgos, gestión de clientes de alto riesgo y análisis de operaciones sospechosas."}
        ev=self.qa.evaluate(job,True)
        self.assertIn(boundary.BARRIER,ev["barriers"])
        self.assertTrue(any("Titulación universitaria" in x for x in ev["uncertainties"]))

    def test_actual_evoke_requirements_boundary(self):
        heading="We are committed to responsible gambling, and we are looking for people who can support our ethos. To apply to this post, you should demonstrate the following characteristics:"
        desc=("What you'll be doing:\nReview customer documents for Source of Funds.\n"+heading+
              "\nAt least 4 years of experience in AML.\nPrior experience in transaction monitoring required.\nWhat we offer:\nTraining.")
        rows=self.qa.sections(desc)
        self.assertIn(("requirements","At least 4 years of experience in AML."),rows)
        job={"title":"AML Officer","url":"https://careers.evokeplc.com/en/jobs/42111/aml-officer-row/","location":"Malta","date":None,"description":desc}
        ev=self.qa.evaluate(job,True)
        self.assertIn(YEARS,ev["barriers"])
        self.assertIn(boundary.BARRIER,ev["barriers"])
        self.assertNotIn("TM",ev["explicit_duties"])

    def test_zen_kyiv_listing_is_outside_scope_before_detail(self):
        import importlib
        from unittest.mock import patch,Mock
        full=importlib.import_module("live_e2e18_full")
        job={"title":"Chief Risk Officer (CRO) in Ukraine",
             "url":"https://zen.traffit.com/public/an/d0ddb82e2625dc3676974576e72935af38695741?source=career_page",
             "location":"Kyiv, Ukraine","date":None,"description":""}
        self.assertEqual(self.qa.role_geography(job["location"]),"outside_scope")
        self.assertEqual(self.qa.role_geography("Kiev, Ukraine"),"outside_scope")
        self.assertEqual(self.qa.role_geography("Ukraine"),"outside_scope")
        self.assertNotEqual(self.qa.role_geography("Vilnius, Lithuania / Kyiv, Ukraine"),"outside_scope")
        self.assertNotEqual(self.qa.role_geography("Remote in Europe except Ukraine"),"outside_scope")
        board=Mock();board.listing.return_value=[job];board.complete=True;board.warnings=[]
        with patch.object(full,"Board",return_value=board),patch.object(full,"Client"),patch.object(full,"candidate",return_value=True):
            result=full.audit_one({"id":"emi-zen-lt","name":"ZEN.COM"})
        self.assertEqual(result["state"],"listing_extracted")
        self.assertEqual(result["skipped_details_outside_geo"],1)
        self.assertEqual(result["unverified_in_scope"],0)
        self.assertTrue(result["audited"][0]["detail_skipped_outside_geo"])
        self.assertFalse(result["audited"][0]["evaluation"]["application_verified"])
        board.hydrate.assert_not_called()
        board.verify.assert_not_called()

    def test_alter_domus_explicit_completed_degree_not_a_confirmed_fit(self):
        import datetime as dt
        base=("Your responsibilities:\nReviewing KYC documents for existing investors;\n"
              "Maintaining the KYC information in the investors database.\nYour profile:\n")
        job={"title":"Junior AML/KYC Officer","url":"https://careers.alterdomus.com/en/job/vilnius/junior-aml-kyc-officer/38735/47775855872",
             "location":"Vilnius, Lithuania","date":dt.datetime.now(dt.timezone.utc).date().isoformat(),
             "date_field":"JSON-LD.datePosted","description":base+"You hold a University degree;\nExperience in Compliance and/or a strong AML/KYC background, preferably in Legal or Financial Services environment;\nWhat we offer\nFlexible arrangements and support for development."}
        ev=self.qa.evaluate(job,True)
        self.assertIn("Titulación universitaria terminada obligatoria no acreditada",ev["barriers"])
        self.assertTrue(any(x["kind"]=="explicit_degree_requirement" for x in ev["requirement_evidence"]))
        self.assertIsNone(self.policy.triage("alter-domus",dict(job,evaluation=ev))[0])
        self.assertIn("CDD/EDD/KYB",ev["explicit_duties"])
        for text in ("You hold a University degree or equivalent experience;","A University degree would be a plus;","Nice to have:\nYou hold a University degree;"):
            ev=self.qa.evaluate(dict(job,description=base+text+"\nWhat we offer\nFlexible working."),True)
            self.assertNotIn("Titulación universitaria terminada obligatoria no acreditada",ev["barriers"])

    def test_avarda_required_degree_with_optional_certification(self):
        import datetime as dt
        base=("Key Responsibilities:\nDesign and implement AML processes end to end, including customer onboarding (KYC/CDD) and ongoing monitoring, reviews and case handling.\n"
              "Develop and implement AML policies, procedures, controls and frameworks across relevant jurisdictions.\n"
              "Qualifications and Experience\nProven AML / Financial Crime experience, ideally in consumer finance, fintech or banking.\n")
        barrier="Titulación universitaria terminada obligatoria no acreditada"
        for ident,location in (("8888755","Tallinn, Estonia"),("8888725","Málaga, Spain")):
            job={"title":"AML Subject Matter Expert","url":"https://career.avardagroup.com/jobs/"+ident+"-aml-subject-matter-expert",
                 "location":location,"date":dt.datetime.now(dt.timezone.utc).date().isoformat(),
                 "date_field":"JSON-LD.datePosted","description":base+"Bachelor's degree; CAMS, ICA or equivalent is a plus."}
            ev=self.qa.evaluate(job,True)
            self.assertIn(barrier,ev["barriers"])
            self.assertTrue(any(x["kind"]=="explicit_degree_requirement" for x in ev["requirement_evidence"]))
            self.assertNotIn("Certificación CAMS obligatoria no acreditada",ev["barriers"])
            self.assertIsNone(self.policy.triage("avarda-bank",dict(job,evaluation=ev))[0])
            self.assertIn("CDD/EDD/KYB",ev["explicit_duties"])
        for clause in ("Bachelor's degree or equivalent experience; CAMS, ICA or equivalent is a plus.",
                       "Bachelor's degree is a plus; CAMS, ICA or equivalent is a plus.",
                       "Nice to have:\nBachelor's degree; CAMS, ICA or equivalent is a plus."):
            ev=self.qa.evaluate(dict(job,description=base+clause),True)
            self.assertNotIn(barrier,ev["barriers"])
            self.assertNotIn("Certificación CAMS obligatoria no acreditada",ev["barriers"])
        ev=self.qa.evaluate(dict(job,description=base+"Bachelor’s degree; CAMS, ICA or equivalent is a plus"),True)
        self.assertIn(barrier,ev["barriers"])
