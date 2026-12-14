"""Reproduce actual Novicap, Wise and APS Bank requirement-section boundaries."""
import importlib,sys,tempfile,unittest
from pathlib import Path
from zipfile import ZipFile

BARRIER="Experiencia práctica previa en funciones objetivo aparentemente requerida"
CREDENTIAL="Titulación, diploma MCAST o certificación AML/CFT MQF5 obligatoria no acreditada"
LANGUAGE="Idioma adicional obligatorio no acreditado"
YEARS="Exige más de tres años de experiencia"
NOVICAP_REQ="Cuentas con más de 2 años de experiencia en operaciones, onboarding, KYC o crédito dentro del sector bancario, entidades de factoring/confirming o fintech."
WISE_REQ="At least 1 year of experience within AML Investigations or AML Reporting/Fraud Reporting team, specializing in end-to-end transaction monitoring, complex case investigations."
APS_CREDENTIAL="B achelor’s Degree or MCAST Diploma or recognised AML/CFT Certification at MQF5 Level or higher"
APS_IDEAL="Ideally Bachelor’s Degree, MCAST Diploma or recognised AML/CFT Certification at MQF5 Level or higher."

class RequirementBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        with ZipFile("experiments/aml339/full_original_339_sources.zip") as z:
            assert set(z.namelist())=={"amlradar/__init__.py","amlradar/model.py","amlradar/net.py","amlradar/employer_links.py","amlradar/sources.py","fuentes.json","VALIDAR_REAL_SIN_TOCAR_DATOS.py"}
            z.extractall(cls.temp.name)
        cls.paths=[str(Path("experiments/aml339").resolve()),cls.temp.name]
        sys.path[:0]=cls.paths
        cls.qa=importlib.import_module("quality_audit")
        cls.policy=importlib.import_module("two_lane_alert_preview")
    @classmethod
    def tearDownClass(cls):
        for p in cls.paths:sys.path.remove(p)
        cls.temp.cleanup()
    def role(self,description,title="Operations Specialist",location="Malta",verified=True):
        row={"title":title,"description":description,"location":location,"date":None,
             "url":"https://careers.example.org/jobs/123456"}
        row["evaluation"]=self.qa.evaluate(row,verified)
        return row

    def test_novicap_actual_heading_and_optional_section(self):
        desc="Tus tareas\nRecopilar y revisar contratos, KYC, poderes notariales y firmantes.\n¿Cómo lo harás?\nCon integridad.\n¿Con quién trabajarás?\nEquipo de operaciones.\nEres quien estamos buscando si:\n"+NOVICAP_REQ+"\nPuntos extra si:\nTienes experiencia práctica detectando fraude documental o en facturas.\nHablas catalán.\n¿Qué ofrecemos?\nContrato indefinido."
        sections=self.qa.sections(desc)
        self.assertIn(("requirements",NOVICAP_REQ),sections)
        self.assertIn(("optional","Hablas catalán."),sections)
        row=self.role(desc,location="Madrid")
        e=row["evaluation"]
        self.assertEqual(e["explicit_duties"],["CDD/EDD/KYB"])
        self.assertFalse(any("Cuentas con" in x["text"] for x in e["duty_evidence"]))
        self.assertFalse(any("Sección de requisitos no delimitada" in x for x in e["uncertainties"]))
        self.assertEqual(self.policy.triage("sample",row)[0]["lane"],"promising_date_unconfirmed")

    def test_wise_specialist_experience_not_duty(self):
        row=self.role("Your mission:\nReview high risk customers (e.g. PEP), applying a risk-based approach.\nReview and act as final point of approval for all SARs before they are submitted to CTIF.\nWe are looking for someone who is passionate about fighting financial crime, and can demonstrate the following key attributes:\n"+WISE_REQ+"\nAdditional Information\nWe celebrate our differences.",title="Compliance Senior Specialist - FinCrime Operations")
        e=row["evaluation"]
        self.assertIn(BARRIER,e["barriers"])
        self.assertNotIn("TM",e["explicit_duties"])
        self.assertNotIn("Financial crime investigations",e["explicit_duties"])
        self.assertIsNone(self.policy.triage("sample",row)[0])

    def aps(self,credential):
        return "Operational Responsibilities\nAnalyse source of funds and source of wealth and document the results.\nQualifications, Skills & Competencies\nMandatory\nSkill\nExcellent communication skills.\nExperience\nA minimum of one year experience in Compliance;\nQualification\n"+credential+"\nDesirable\nSkill\nBe fluent in Maltese and English language.\nExperience\n-\nQualification\n-"

    def test_aps_explicit_credential_blocks_without_blocking_optional_language(self):
        row=self.role(self.aps(APS_CREDENTIAL),title="Reviews Analyst")
        self.assertIn(CREDENTIAL,row["evaluation"]["barriers"])
        self.assertNotIn(LANGUAGE,row["evaluation"]["barriers"])
        self.assertIsNone(self.policy.triage("sample",row)[0])

    def test_aps_ideal_credential_does_not_block(self):
        row=self.role(self.aps(APS_IDEAL),title="Account Activity Analyst")
        self.assertNotIn(CREDENTIAL,row["evaluation"]["barriers"])
        self.assertNotIn(LANGUAGE,row["evaluation"]["barriers"])
        self.assertEqual(self.policy.triage("sample",row)[0]["lane"],"promising_date_unconfirmed")

    def test_mandatory_language_in_same_section_not_waived(self):
        row=self.role(self.aps(APS_IDEAL).replace("Excellent communication skills.","Fluent Maltese required."))
        self.assertIn(LANGUAGE,row["evaluation"]["barriers"])
        self.assertIsNone(self.policy.triage("sample",row)[0])

    def test_qualification_subheading_in_desirable_does_not_reactivate_requirements(self):
        row=self.role("Responsibilities\nReview sanctions alerts and maintain a complete audit trail.\nRequirements\nExperience in KYB.\nDesirable\nQualification\n"+APS_CREDENTIAL+"\nExperience\nAt least five years of AML experience.")
        self.assertNotIn(CREDENTIAL,row["evaluation"]["barriers"])
        self.assertNotIn(YEARS,row["evaluation"]["barriers"])
        self.assertIsNotNone(self.policy.triage("sample",row)[0])

    def test_explicit_mandatory_subsection_resets_optional(self):
        row=self.role("Responsibilities\nReview sanctions alerts and maintain a complete audit trail.\nDesirable\nSkill\nFluent German.\nMandatory\nExperience\nAt least five years of compliance experience.\nQualification\n"+APS_CREDENTIAL)
        self.assertIn(CREDENTIAL,row["evaluation"]["barriers"])
        self.assertIn(YEARS,row["evaluation"]["barriers"])
        self.assertNotIn(LANGUAGE,row["evaluation"]["barriers"])
        self.assertIsNone(self.policy.triage("sample",row)[0])
