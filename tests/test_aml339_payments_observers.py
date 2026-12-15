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

    def test_bit2me_selected_closure_control_and_exact_identity(self):
        from scripts import aml339_manual_discovery as d
        from unittest.mock import Mock
        page=bit([("/jobs/analista-kyc","Analista KYC Madrid Presencial"),
                  ("/jobs/analista-kyb","Analista KYB Valencia Híbrido"),
                  ("/jobs/analista-aml","Analista AML Castelló de la Plana Teletrabajo/Remoto")])
        base="https://empleo.bit2me.com/jobs/"
        observed={
            base+"analista-kyc":"<h1>Analista KYC</h1><p>Publicada 27 de Mayo</p><button>¡Aplica ahora!</button><p>Oferta cerrada</p>",
            base+"analista-kyb":"<h1>Analista KYB</h1><p>Publicada 27 de Noviembre</p><button type='button'>¡Aplica ahora!</button>",
            base+"analista-aml":"<h1>Analista AML</h1><p>Aplica ahora para unirte.</p><button disabled>¡Aplica ahora!</button>"}
        read=Mock(side_effect=observed.__getitem__)
        rows,n=d.bit2me_selected(page,NOW,read)
        self.assertEqual(n,3)
        self.assertEqual([x["title"] for x in rows],["Analista KYB"])
        self.assertEqual(read.call_count,3)
        self.assert_manual(rows)
        proof=d.scoped_proof("Bit2Me",page,observed)
        self.assertFalse(proof["complete_inventory_verified"])
        self.assertFalse(proof["application_verified"])
        self.assertEqual(proof["additional_proof_requests"],0)
        self.assertEqual(proof["selected_detail_observations"],3)
        by={x["title"]:x for x in proof["rows"]}
        self.assertEqual(by["Analista KYC"]["disposition"],"closed_detail")
        self.assertEqual(by["Analista AML"]["disposition"],"application_signal_missing")
        self.assertEqual(by["Analista KYB"]["displayed_date_labels"],["Publicada 27 de Noviembre"])
        self.assertIsNone(by["Analista KYB"]["original_date"])
        bad=dict(observed)
        bad[base+"analista-kyb"]="<h1>Other role</h1><button>¡Aplica ahora!</button>"
        with self.assertRaises(ValueError):d.bit2me_selected(page,NOW,bad.__getitem__)
        with self.assertRaises(ValueError):d.bit2me_scope_proof(page,{})

    def test_bit2me_current_exclusions_and_budget_before_access(self):
        from scripts import aml339_manual_discovery as d
        from unittest.mock import Mock
        read=Mock(side_effect=AssertionError("Unplanned request"))
        page=bit([("/jobs/analista-grc","Analista GRC–Resiliencia Operativa Digital (DORA) Castelló de la Plana Teletrabajo/Remoto"),
                  ("/jobs/analista-kyb","Analista KYB Lima Teletrabajo/Remoto")])
        self.assertEqual(d.bit2me_selected(page,NOW,read),([],2))
        self.assertEqual(d.bit2me_scope_proof(page,{})["selected_detail_observations"],0)
        with self.assertRaises(ValueError):
            d.bit2me_selected(bit([("/jobs/aml-"+str(i),"AML Analyst Madrid Presencial") for i in range(4)]),NOW,read)
        read.assert_not_called()
        for markup in ("<p>¡Aplica ahora!</p>","<button aria-disabled='true'>¡Aplica ahora!</button>","<script>¡Aplica ahora!</script>"):
            self.assertFalse(d.bit2me_detail_signal("<h1>AML Analyst</h1>"+markup,"AML Analyst")["application_cta_signal"])
