"""Read-only supplement: audited roles worth a personal second look.

Never contributes to live alert counts, RSS, novelty, or employer coverage.
"""
import html
import re
from urllib.parse import urlsplit
from two_lane_alert_preview import triage, key, listing_identity, career_priority, career_sort_key, CAREER_PRIORITY_LABELS, PURPOSE, REQUIRED_FIELDS

AMBIGUOUS_GEO={"unknown","mixed_location_review","remote_location_review"}
REVIEWABLE_BARRIERS={"Experiencia práctica previa en funciones objetivo aparentemente requerida"}
DATE_LABELS={"fresh":"Reciente según fecha registrada","boundary":"Fecha en el límite del intervalo",
             "undated":"Fecha desconocida","old":"Publicación anterior a 72 horas"}
def review(records):
    records=list(records)
    out={}
    selected={listing_identity(sid,role) for sid,role in records if triage(sid,role)[0] is not None}
    for sid,role in records:
        if not isinstance(sid,str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,127}",sid):continue
        e=role.get("evaluation") or {}
        if not REQUIRED_FIELDS.issubset(e) or e.get("application_verified") is not True:continue
        duties=set(e.get("explicit_duties") or []) & PURPOSE
        if not duties or not set(e.get("functions") or [])&PURPOSE:continue
        url=role.get("url") or ""
        if not isinstance(url,str):continue
        u=urlsplit(url)
        if u.scheme!="https" or not u.hostname or u.username or u.password:continue
        title=role.get("title")
        if not isinstance(title,str) or not title.strip():continue
        date=e.get("publication_status")
        if date not in DATE_LABELS:continue
        geo=e.get("geography")
        if geo not in {"target","swiss_future"}|AMBIGUOUS_GEO:continue
        barriers=set(e.get("barriers") or [])
        if barriers-REVIEWABLE_BARRIERS:continue
        item,reason=triage(sid,role)
        if item:continue
        if reason not in ("not_eligible_for_either_lane","unconfirmed_or_outside_geography","explicit_barrier"):continue
        k=key(sid,role)
        identity=listing_identity(sid,role)
        if not k or not identity or identity in selected:continue
        row={"employer_id":sid,"role_key":k,"title":title,"url":url,"location":role.get("location") or "Sin ubicación acreditada",
             "publication_status":date,"original_date":e.get("original_posting_date"),"date_field":e.get("date_field"),
             "geography":geo,"duties":sorted(duties),"barriers":sorted(barriers),"reason":reason,
             "uncertainties":e.get("uncertainties") or [],"requirement_evidence":e.get("requirement_evidence") or [],
             "status":"manual_second_look_not_alert","new_in_scan":False}
        row["career_priority"]=career_priority({"confirmed_job_duties":row["duties"]})
        prev=out.get(identity)
        if prev is None or review_sort_key(row)<review_sort_key(prev):out[identity]=row
    return sorted(out.values(),key=review_sort_key)

def review_sort_key(row):
    # Eligibility uncertainty first; then the same professional priorities as
    # primary alerts, rather than total keyword count.
    return (bool(row["barriers"]),row["geography"] in AMBIGUOUS_GEO,
            *career_sort_key(dict(row,confirmed_job_duties=row["duties"]))[:3],
            row["publication_status"]=="old",row["employer_id"],row["title"],row["role_key"])

def render(rows):
    e=lambda v:html.escape(str(v or ""),quote=True)
    cards=[]
    for r in rows:
        requirements="".join("<li>"+e(x.get("text"))+"</li>" for x in r["requirement_evidence"] if isinstance(x,dict) and x.get("text"))
        notes="".join("<li>"+e(x)+"</li>" for x in r["barriers"]+r["uncertainties"])
        cards.append("<article class='job'><h3><a target='_blank' rel='noopener noreferrer' href='"+e(r["url"])+"'>"+e(r["title"])+"</a></h3>"
            +"<p>"+e(r["employer_id"])+" · "+e(r["location"])+"</p>"
            +"<p><strong>Prioridad profesional "+e(r["career_priority"])+":</strong> "+e(CAREER_PRIORITY_LABELS[r["career_priority"]])+"</p>"
            +"<p>Funciones registradas: "+e(", ".join(r["duties"]))+"</p>"
            +"<p>"+e(DATE_LABELS[r["publication_status"]])+" · Fecha registrada: "+e(r["original_date"] or "desconocida")+" · Campo: "+e(r["date_field"] or "no acreditado")+"</p>"
            +"<p>Geografía: "+e(r["geography"])+" · Candidatura comprobada en el escaneo; no confirma elegibilidad.</p>"
            +"<p>Motivos de revisión:</p><ul>"+notes+"</ul>"
            +("<p>Extractos de requisitos:</p><ul>"+requirements+"</ul>" if requirements else "")
            +"</article>")
    return ("<section id='second-look'><h2>Segunda revisión manual de vacantes: "+str(len(rows))+"</h2>"
            "<p>Fichas auditadas en esta ejecución, con funciones objetivo y vía de candidatura comprobada, "
            "pero descartadas de las alertas por fecha, geografía incierta o experiencia práctica aparentemente exigida. "
            "Pueden ser incompatibles. Ordenadas primero por barreras e incertidumbre geográfica, después por prioridad profesional A/B/C. No son novedades ni aumentan la cobertura de fuentes.</p>"
            +("".join(cards) if cards else "<p>No hay casos adicionales con estos criterios.</p>")+"</section>")
