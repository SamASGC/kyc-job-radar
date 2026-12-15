"""Independent curated leads. Never produces AML339 verified roles or alert keys."""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

UTC=dt.timezone.utc
TTL=dt.timedelta(hours=72)  # age of observation, NOT age of publication
TEAMTAILOR_SOURCES={
    "Iute Group":"https://careers.iute.com/jobs",
    "JobMatchingPartner (agencia)":"https://www.jobmatchingpartner.com/jobs",
    "May Business Consulting":"https://jobs.mayconsulting.es/jobs",
    "Nordplay":"https://careers.nordplay.com/jobs",
    "HHHub (agencia)":"https://careers.hhhub.eu/jobs",
    "iTalent PLUS (agencia)":"https://italentplus.teamtailor.com/jobs",
}
SOURCE_URLS={
    **TEAMTAILOR_SOURCES,
    "PAYSTRAX":"https://paystrax.com/career/",
    "CAML":"https://www.caml.lt/career",
    "CoinGate":"https://coingate.com/career",
    "Paymont":"https://www.paymont.eu/career/",
    "VCFC":"https://vcfc.recruitee.com/",
    "Zerafa":"https://www.zerafa.com.mt/careers/",
    "GVZH":"https://gvzh.mt/careers-malta-legal-jobs/",
    "Baker Tilly Malta":"https://www.bakertilly.mt/careers/vacancies/",
    "Hub88":"https://hub88.io/careers/",
    "DiPocket":"https://dipocket.org/careers",
    "Amicorp":"https://amicorp.com/ami-news/careers/",
    "FCM Bank":"https://www.fcmbank.com.mt/Vacancies/",
    "Zastrpay":"https://zastrpay.com/en/jobs/",
    "Depa":"https://depa.finance/careers",
    "Bit2Me":"https://empleo.bit2me.com/jobs",
}
# Retain historical source validators, but never schedule promoted employers.
RETIRED_PRIMARY={"VCFC":"external-vcfc","Iute Group":"external-iute-group","Nordplay":"external-nordplay"}
ACTIVE_SOURCE_URLS={name:url for name,url in SOURCE_URLS.items() if name not in RETIRED_PRIMARY}
# These observer counts measure reviewed scope, not full employer inventory.
SCOPED_LISTING_LABELS={
    "CoinGate":"enlaces de vacantes reconciliados con el total anunciado, no candidaturas verificadas",
    "Amicorp":"vacantes de Europa y Oriente Medio, no inventario global",
    "FCM Bank":"enlaces en la sección de vacantes, no fichas verificadas",
    "Depa":"tarjetas de vacantes observadas, no fichas verificadas",
    "Bit2Me":"ofertas del listado anunciado, candidaturas no verificadas",
    "Zastrpay":"ofertas del listado anunciado, no fichas verificadas",
    "Baker Tilly Malta":"vacantes CDD de alcance revisado",
    "Hub88":"vacantes de Legal Assistant de alcance revisado",
    "Zerafa":"puestos de alcance revisado en página compartida",
    "DiPocket":"enlaces externos observados, no detalles verificados",
}

REQUIRED={"id","employer","title","location","source_url","review_url",
          "observed_at","requirements_status","reason"}
STATUSES={"reviewed_with_gaps","not_available"}
ID=re.compile(r"[a-z0-9][a-z0-9-]{2,100}")
LINKEDIN=re.compile(r"/jobs/view/[0-9]+/")
COUNTRIES=("lithuania","estonia","malta","spain")

def timestamp(value):
    parsed=dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:raise ValueError("Timezone required")
    return parsed.astimezone(UTC)

def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFKD",str(value).casefold())
                   if c.isascii() and c.isalnum())

def employer_key(value):
    key=normalize(value)
    if key in ("ltpaystraxofficialexternal","paystrax","externalpaystrax"):return "paystrax"
    if key in ("caml","externalcaml","camluab"):return "caml"
    if key in ("coingate","externalcoingate","uabdecentralized"):return "coingate"
    if key in ("paymont","externalpaymont","paymontuab"):return "paymont"
    if key in ("depa","depafinance","depalatviasia","externaldepa","reglvdepa","depasify"):return "depa"
    if key in ("bit2me","externalbit2me","bitcoinforme","bitcoinformesl"):return "bit2me"
    if key in ("vcfc","externalvcfc","vallettacreditfinancecorporation","vallettacreditfinancecorporationltd"):return "vcfc"
    if key in ("hhhubagencia","hhhub","hhhubseleccionfintechaml"):return "hhhub"
    if key in ("italentplusagencia","italentplus"):return "italentplus"
    if key in ("jobmatchingpartneragencia","jobmatchingpartner"):return "jobmatchingpartner"
    if key in ("iute","iutegroup"):return "iutegroup"
    if key in ("hub88","externalhub88","hub88limited"):return "hub88"
    if key in ("bakertillymalta","externalbakertillymalta"):return "bakertillymalta"
    if key in ("dipocket","dipocketuab","dipocketgroup","rain"):return "rain"
    if key in ("fcmbank","fcmbanklimited","externalfcmbank"):return "fcmbank"
    if key in ("zastrpay","c2dpaymentsolutionsltd","c2dpaymentsolutionslimited","externalzastrpay"):return "zastrpay"
    if key in ("amicorp","amicorpmaltalimited","amicorpgroup","externalamicorp"):return "amicorp"
    return key

LISTING_ONLY_PATTERNS={
    "Bit2Me":("empleo.bit2me.com",r"/jobs/[a-z0-9]+(?:-[a-z0-9]+)*/?"),
    "Amicorp":("amicorp.com",r"/(?:ami-news/)?careers/[a-z0-9-]+-jd[0-9]+/?"),
    "FCM Bank":("www.fcmbank.com.mt",r"/file/[0-9]+/?"),
    "Zastrpay":("zastrpay.com",r"/en/jobs/[a-z0-9]+(?:-[a-z0-9]+)+/?"),
}
def validate(entry):
    if not isinstance(entry,dict) or set(entry)!=REQUIRED:
        raise ValueError("Manual lead schema mismatch")
    if any(not isinstance(v,str) or not v.strip() or len(v)>600 for v in entry.values()):
        raise ValueError("Invalid manual lead fields")
    if not ID.fullmatch(entry["id"]) or entry["requirements_status"] not in STATUSES:
        raise ValueError("Invalid manual identity or review status")
    if SOURCE_URLS.get(entry["employer"])!=entry["source_url"]:
        raise ValueError("Unreviewed source")
    link=urlsplit(entry["review_url"])
    if entry["employer"] in TEAMTAILOR_SOURCES and entry["review_url"]==entry["source_url"]:
        raise ValueError("Individual Teamtailor job link required")
    if entry["employer"]=="Baker Tilly Malta" and not (
        link.scheme=="https" and link.netloc=="www.bakertilly.mt"
        and re.fullmatch(r"/careers/vacancies/customer-due-diligence-cdd-(?:associate|executive)/",link.path)
        and not link.query and not link.fragment):
        raise ValueError("Individual reviewed Baker Tilly role required")
    if entry["employer"]=="DiPocket" and not (link.scheme=="https" and link.netloc=="www.linkedin.com" and LINKEDIN.fullmatch(link.path) and not link.query and not link.fragment):
        raise ValueError("Individual DiPocket job link required")
    if entry["employer"] in LISTING_ONLY_PATTERNS:
        host,pattern=LISTING_ONLY_PATTERNS[entry["employer"]]
        if not (link.scheme=="https" and link.netloc==host and re.fullmatch(pattern,link.path) and not link.query and not link.fragment and not link.username and not link.password):
            raise ValueError("Individual reviewed employer listing link required")
        if entry["requirements_status"]!="not_available":raise ValueError("Listing-only requirements cannot be marked reviewed")
    if entry["employer"]=="Depa" and (entry["review_url"]!=entry["source_url"] or entry["requirements_status"]!="not_available"):
        raise ValueError("Depa listing-only observation required")
    if entry["employer"]=="Hub88" and entry["review_url"]!="https://hub88.io/careers/legal-assistant/":
        raise ValueError("Individual reviewed Hub88 role required")
    if entry["review_url"]!=entry["source_url"] and not (entry["employer"]=="Hub88") and not (
        entry["employer"]=="Baker Tilly Malta") and entry["employer"] not in LISTING_ONLY_PATTERNS and not (
        entry["employer"] in ("PAYSTRAX","DiPocket") and link.scheme=="https"
        and link.netloc=="www.linkedin.com" and LINKEDIN.fullmatch(link.path)
        and not link.query and not link.fragment) and not (
        entry["employer"]=="CoinGate" and link.scheme=="https"
        and link.netloc=="coingate.com" and re.fullmatch(r"/career/[a-z0-9-]+/?",link.path)
        and not link.query and not link.fragment) and not (
        entry["employer"]=="VCFC" and link.scheme=="https"
        and link.netloc=="vcfc.recruitee.com" and re.fullmatch(r"/o/[a-z0-9-]+/?",link.path)
        and not link.query and not link.fragment):
        if not (entry["employer"] in TEAMTAILOR_SOURCES and link.scheme=="https"
                and link.netloc==urlsplit(TEAMTAILOR_SOURCES[entry["employer"]]).netloc
                and re.fullmatch(r"/jobs/[0-9]+-[^/]+/?",link.path)
                and not link.query and not link.fragment and not link.username and not link.password):
            raise ValueError("Unreviewed manual link")
    location=entry["location"].casefold()
    if "barcelona" in location or not any(location.endswith(c) for c in COUNTRIES):
        raise ValueError("Outside approved geography")
    return timestamp(entry["observed_at"])

def select(doc,verified_roles=(),now=None):
    now=now or dt.datetime.now(UTC)
    if now.tzinfo is None:raise ValueError("Timezone required")
    if not isinstance(doc,dict) or doc.get("schema")!="aml339_manual_review_input_v1":
        raise ValueError("Invalid manual input schema")
    entries=doc.get("entries")
    if not isinstance(entries,list) or len(entries)>50:raise ValueError("Invalid manual inventory")
    existing={(employer_key(r.get("employer_id")),normalize(r.get("title"))) for r in verified_roles}
    ids=set();identities=set();current=[]
    for entry in entries:
        seen=validate(entry)
        identity=(employer_key(entry["employer"]),normalize(entry["title"]))
        listing_identity=(identity,entry["review_url"]) if entry["employer"]=="PAYSTRAX" or entry["employer"] in TEAMTAILOR_SOURCES else identity
        if entry["id"] in ids or listing_identity in identities:raise ValueError("Duplicate manual lead")
        ids.add(entry["id"]);identities.add(listing_identity)
        if seen>now:raise ValueError("Future observation")
        if entry["employer"] in RETIRED_PRIMARY or now>=seen+TTL or identity in existing:continue
        current.append({**entry,"status":"manual_verification_required",
                        "application_verified":False,"original_date":None,
                        "expires_at":(seen+TTL).isoformat()})
    mode=doc.get("refresh_mode","manual_curation")
    if mode not in ("manual_curation","daily_official_listing"):raise ValueError("Invalid refresh mode")
    states=doc.get("source_status",{})
    if not isinstance(states,dict) or not set(states)<=set(SOURCE_URLS):raise ValueError("Invalid source status")
    for employer,state in states.items():
        if not isinstance(state,dict) or state.get("state") not in ("listing_observed","unavailable","access_review_required") or timestamp(state["attempted_at"])>now:
            raise ValueError("Invalid source observation status")
    return {"schema":"aml339_manual_review_v1","generated_at_utc":now.isoformat(),
            "refresh_mode":mode,"source_status":{k:({**v,"listing_scope":SCOPED_LISTING_LABELS[k],"complete_inventory_verified":False}
                              if k in SCOPED_LISTING_LABELS else v)
                            for k,v in states.items() if k not in RETIRED_PRIMARY},"status":"ok","entries":current}

def load(path,verified_roles=(),now=None):
    """Fail closed for optional manual section, without interrupting audited feeds."""
    try:
        return select(json.loads(Path(path).read_text(encoding="utf-8")),verified_roles,now)
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print("AML339_MANUAL_REVIEW_UNAVAILABLE",type(exc).__name__,flush=True)
        return {"schema":"aml339_manual_review_v1",
                "generated_at_utc":(now or dt.datetime.now(UTC)).isoformat(),
                "refresh_mode":"manual_curation","status":"unavailable","entries":[]}

def render(payload):
    e=lambda v:html.escape(str(v),quote=True)
    cards=[]
    for item in payload["entries"]:
        cards.append(
            f"<article class='job'><h3>{e(item['title'])}</h3>"
            f"<p>{e(item['employer'])} · {e(item['location'])}</p>"
            "<p><strong>Pendiente de comprobación manual</strong> · "
            "Candidatura y fecha original no verificadas.</p>"
            f"<p>{e(item['reason'])}</p>"
            f"<p><a href='{e(item['source_url'])}' rel='noopener noreferrer' target='_blank'>Portal oficial</a> · "
            f"<a href='{e(item['review_url'])}' rel='noopener noreferrer' target='_blank'>Revisar anuncio</a></p>"
            f"<small>Observada: {e(item['observed_at'])}. Válida para revisión hasta: "
            f"{e(item['expires_at'])} (UTC; no es fecha de cierre de la oferta).</small></article>")
    message=("".join(cards) or "<p>No hay observaciones vigentes para revisar.</p>")
    if payload["status"]!="ok":message="<p>Sección no disponible; no se ha podido validar su inventario.</p>"
    statuses="".join(f"<li>{e(name)}: {e({'listing_observed':'listado observado','unavailable':'no disponible','access_review_required':'acceso pendiente de revisión'}[state['state']])} · {e(state['attempted_at'])}"
                     + (f" · {e(state.get('listed','—'))} {e(SCOPED_LISTING_LABELS[name])}" if name in SCOPED_LISTING_LABELS and state["state"]=="listing_observed" else "")
                     + "</li>" for name,state in payload.get("source_status",{}).items())
    return ("<section id='manual-review'><h2>Oportunidades pendientes de verificación manual</h2>"
            "<p>Listado complementario, alimentado por una tarea independiente de revisión de portales oficiales con un intervalo mínimo de 24 horas entre intentos. No son alertas "
            "confirmadas ni fuentes con cobertura completa. La observación caduca a las 72 horas; "
            "no demuestra publicación reciente. Comprueba los requisitos y la candidatura.</p>"
            f"{message}{'<ul>'+statuses+'</ul>' if statuses else ''}<p><a href='manual-review.json'>Datos independientes de revisión manual</a></p></section>")
