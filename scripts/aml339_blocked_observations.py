"""Manually reviewed public job pages of existing suspended sources.

No network, no employer admission, no qualification or novelty claims.
A page observation cannot prove a complete inventory or open application.
"""
from __future__ import annotations
import datetime as dt
import html
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

UTC=dt.timezone.utc
TTL=dt.timedelta(hours=72)
SCHEMA="aml339_blocked_source_observations_v1"
# Exact reviewed public page shapes. Guidehouse pages link to Workday;
# their alternate host is employer-branded, not independently qualified.
ROUTES={"western-union":("careers.westernunion.com",r"/job-details/[0-9]+/[a-z0-9]+(?:-[a-z0-9]+)*/"),
        "guidehouse":("guidehouse.searchgreatcareers.com",r"/job/vilnius/[a-z0-9]+(?:-[a-z0-9]+)*/25181/[0-9]+")}
NAMES={"western-union":"Western Union","guidehouse":"Guidehouse"}
# Only the two individually reviewed alternate pages, not an unrestricted route.
GUIDEHOUSE_REVIEWED={"47428":"/job/vilnius/junior-analyst-politically-exposed-persons-screening/25181/104417440672",
                     "47108":"/job/vilnius/analyst-sar-filing/25181/104293574256"}
FIELDS={"source_id","requisition_id","title","location","url","listed_posted_date","observed_at","note","estimated_end_date"}

def timestamp(value):
    t=dt.datetime.fromisoformat(value)
    if t.tzinfo is None:raise ValueError("Timezone required")
    return t.astimezone(UTC)

def date(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):
        raise ValueError("Invalid calendar date")
    return dt.date.fromisoformat(value)

def select(doc,manifest,checked,roles=()):
    if not isinstance(doc,dict) or set(doc)!={"schema","observations"} or doc["schema"]!=SCHEMA:
        raise ValueError("Invalid blocked-source observation schema")
    rows=doc["observations"]
    if not isinstance(rows,list) or len(rows)>50:raise ValueError("Invalid observation inventory")
    at=timestamp(checked)
    plan=(manifest or {}).get("workday_schedule") or {}
    deferred=plan.get("deferred_sources") or {}
    failures={**(manifest or {}).get("missing_or_failed_core",{}),**(manifest or {}).get("missing_or_failed_expansion",{})}
    verified=set((manifest or {}).get("verified_source_ids",[]))
    urls={str(x.get("url","")).rstrip("/") for x in roles}
    seen=set();links=set();out=[]
    for r in rows:
        if not isinstance(r,dict) or set(r)!=FIELDS:raise ValueError("Invalid observation fields")
        if any(not isinstance(v,str) or not v.strip() or len(v)>1000 for k,v in r.items()
               if not (k=="estimated_end_date" and v is None and r["source_id"]=="guidehouse")):
            raise ValueError("Invalid observation text")
        sid=r["source_id"]
        if sid not in ROUTES:raise ValueError("Unreviewed source")
        host,pattern=ROUTES[sid]
        u=urlsplit(r["url"])
        if u.scheme!="https" or u.netloc!=host or u.query or u.fragment or not re.fullmatch(pattern,u.path):
            raise ValueError("Unreviewed employer role link")
        ident=(sid,r["requisition_id"])
        valid_id=(bool(re.fullmatch(r"JR[0-9]+",ident[1])) if sid=="western-union" else GUIDEHOUSE_REVIEWED.get(ident[1])==u.path)
        if not valid_id or ident in seen or r["url"] in links:
            raise ValueError("Duplicate or invalid requisition")
        seen.add(ident);links.add(r["url"])
        observed=timestamp(r["observed_at"])
        posted=date(r["listed_posted_date"]);end=date(r["estimated_end_date"] or "no indicado") if r["estimated_end_date"] is not None else None
        if posted>observed.date() or (end is not None and (end<posted or end<observed.date())):raise ValueError("Inconsistent employer dates")
        if r["location"]!="Vilnius, Lithuania":raise ValueError("Unreviewed geography")
        # A scan may have started before this manual observation. Never backdate it.
        if observed>at or at>=observed+TTL or (end is not None and at.date()>end):continue
        if plan.get("direct_polling_enabled") is not False or sid in verified or sid not in deferred or failures.get(sid)!=deferred[sid]:
            continue
        if r["url"].rstrip("/") in urls:continue
        out.append({**r,"status":"manual_observation_not_verified","application_verified":False,
            "new_in_scan":False,"expires_at":(observed+TTL).isoformat()})
    return sorted(out,key=lambda r:(r["listed_posted_date"],r["requisition_id"]),reverse=True)

def load(path,manifest,checked,roles=()):
    try:
        return select(json.loads(Path(path).read_text(encoding="utf-8")),manifest,checked,roles)
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
        print("AML339_BLOCKED_OBSERVATIONS_UNAVAILABLE",type(exc).__name__,flush=True)
        return []

def render(rows):
    if not rows:return ""
    e=lambda v:html.escape(str(v),quote=True)
    cards=[]
    for r in rows:
        cards.append("<article class='job'><h3><a target='_blank' rel='noopener noreferrer' href='"+e(r["url"])+"'>"+e(r["title"])+"</a></h3>"
            +"<p>"+e(NAMES[r["source_id"]])+" · "+e(r["location"])+" · "+e(r["requisition_id"])+"</p>"
            +"<p>Fecha indicada por el empleador: "+e(r["listed_posted_date"])+" · Cierre estimado: "+e(r["estimated_end_date"] or "no indicado")+"</p>"
            +"<p>"+e(r["note"])+"</p><p><strong>Observación manual; candidatura y disponibilidad actual no verificadas.</strong></p>"
            +"<small>Observada: "+e(r["observed_at"])+" · Caduca como observación: "+e(r["expires_at"])+"</small></article>")
    return ("<section id='blocked-source-observations'><h2>Vacantes observadas manualmente en fuentes bloqueadas</h2>"
            "<p>Publicaciones individuales de fuentes ya configuradas, no un inventario completo. "
            "No generan alertas, no se suman a la cobertura y no acreditan publicación original ni elegibilidad. "
            "La observación caduca a las 72 horas y se retira si la fuente vuelve a verificarse.</p>"
            +"".join(cards)+"</section>")
