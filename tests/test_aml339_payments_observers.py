import datetime as dt
import unittest
from scripts import aml339_regulated_listings as r, aml339_manual_review as m

NOW=dt.datetime(2026,12,11,23,51,31,tzinfo=dt.timezone.utc)
def bit(roles,counts=None):
    a,b=counts or (len(roles),len(roles))
    return f"<p>Tenemos {a} ofertas y {b} vacantes para ti</p>"+''.join(f'<a href="{url}">{label}</a>' for url,label in roles)
def depa(roles):
    return '<h1>Work with us</h1>'+''.join(f'<a class="why-box rails w-inline-block" href="{url}">{label}</a>' for url,label in roles)+'<a href="#" class="why-box rails w-inline-block">Open Positions These are the positions we are currently looking for, but you can always send us your CV.</a><h2>Learn about our teams</h2>'
class PaymentsObservers(unittest.TestCase):
    def assert_manual(self,rows):
        payload=m.select({"schema":"aml339_manual_review_input_v1","entries":rows},now=NOW)
        self.assertTrue(all(x["status"]=="manual_verification_required" and x["application_verified"] is False and x["original_date"] is None for x in payload["entries"]))
    def test_bit_observed(self):
        rows=[("/jobs/tecnico-a-de-soporte-cau-junior-beca","Técnico/a de Soporte CAU Junior (Beca) Castelló de la Plana Presencial"),("/jobs/arquitecto-a-de-soluciones-google-cloud-gcp","Arquitecto/a de Soluciones Google Cloud (GCP) Castelló de la Plana Teletrabajo/Remoto"),("/jobs/analista-grc-resiliencia-operativa-digital-dora","Analista GRC–Resiliencia Operativa Digital (DORA) Castelló de la Plana Teletrabajo/Remoto"),("/jobs/legal-engineer-ia-y-automatizacion-legal","Legal Engineer - IA y automatización legal Lima Teletrabajo/Remoto")]
        self.assertEqual(r.bit2me(bit(rows),NOW),([],4))
    def test_bit_operational(self):
        out,n=r.bit2me(bit([("/jobs/analista-kyc","Analista KYC Castelló de la Plana Teletrabajo/Remoto")]),NOW)
        self.assertEqual(n,1);self.assertEqual(out[0]["location"],"Castelló de la Plana, Spain");self.assert_manual(out)
    def test_bit_count_mismatch(self):
        with self.assertRaises(ValueError):r.bit2me(bit([("/jobs/analista-kyc","Analista KYC Madrid Presencial")],(2,2)),NOW)
    def test_bit_foreign_and_barcelona(self):
        self.assertEqual(r.bit2me(bit([("/jobs/kyc","KYC Analyst Lima Teletrabajo/Remoto"),("/jobs/aml","AML Analyst Barcelona Presencial")]),NOW),([],2))
    def test_bit_spontaneous(self):
        self.assertEqual(r.bit2me(bit([("/jobs/kyc-general","Candidatura espontánea KYC Madrid Presencial")]),NOW),([],1))
    def test_bit_pagination(self):
        with self.assertRaises(ValueError):r.bit2me(bit([("/jobs/kyc","KYC Analyst Madrid Presencial")])+"<p>Cargar más</p>",NOW)
    def test_depa_observed(self):
        def url(i):return "https://www.notion.so/depasify/Example-"+str(i)*32+"?source=copy_link"
        self.assertEqual(r.depa(depa([(url(1),"Full Stack Developer Valencia or Remote"),(url(2),"Senior Backend Engineer (RoR) Valencia or Remote"),(url(3),"Customer Success Manager Valencia or Remote"),("#","HR Manager Valencia or Remote"),(url(4),"Accountant Valencia or Remote")]),NOW),([],5))
    def test_depa_operational(self):
        out,n=r.depa(depa([("https://www.notion.so/depasify/AML-Analyst-"+"a"*32,"AML Analyst Valencia or Remote")]),NOW)
        self.assertEqual(n,1);self.assertEqual(out[0]["review_url"],m.SOURCE_URLS["Depa"]);self.assert_manual(out)
    def test_depa_remote_not_spain(self):
        self.assertEqual(r.depa(depa([("#","AML Analyst Remote")]),NOW),([],1))
    def test_depa_unknown_destination(self):
        with self.assertRaises(ValueError):r.depa(depa([("https://example.com/job","AML Analyst Valencia")]),NOW)
    def test_depa_no_boundary(self):
        with self.assertRaises(ValueError):r.depa(depa([("#","AML Analyst Valencia")]).replace("Learn about our teams","Unknown"),NOW)
    def test_depa_duplicate(self):
        with self.assertRaises(ValueError):r.depa(depa([("#","AML Analyst Valencia"),("#","AML Analyst Valencia")]),NOW)
    def test_dedup_against_future_primary(self):
        out,_=r.depa(depa([("#","AML Analyst Valencia")]),NOW)
        payload=m.select({"schema":"aml339_manual_review_input_v1","entries":out},verified_roles=[{"employer_id":"external-depa","title":"AML Analyst"}],now=NOW)
        self.assertEqual(payload["entries"],[])
