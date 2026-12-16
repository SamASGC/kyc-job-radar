#!/usr/bin/env python3
"""Publish verified AML339 pilot opportunities into a SEPARATE static dashboard.

This is not the 500-employer production feed and does not send emails.
All roles come from individually audited official HTTP evidence. No cached/unverified
record, date guess or simulation-only alert may masquerade as an open role.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
from email.utils import format_datetime
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments" / "aml339"))
from two_lane_alert_preview import (triage, read_evidence, listing_identity, career_priority,
                                    career_sort_key, CAREER_PRIORITY_LABELS)
from alert_history import check_history
from scripts import aml339_manual_review, aml339_second_look, aml339_blocked_observations
from scripts.aml339_source_manifest import CORE, OPTIONAL, EXTERNAL50_LIVE, CATALOG_LIVE, STRICT_CORE, QUARANTINABLE_CORE, GREENHOUSE_CORE, core_manifest_valid

ROOT = "https://samasgc.github.io/kyc-job-radar/aml339/"
LANES = ("confirmed_recent", "promising_date_unconfirmed")
LANE_NAMES = {
    "confirmed_recent": "Publicación original reciente y comprobada (72 h)",
    "promising_date_unconfirmed": "En revisión: fecha original no acreditada",
}
FEED_FILES = {
    "confirmed_recent": "confirmed.xml",
    "promising_date_unconfirmed": "review.xml",
}


def live_roles(records, strict_novelty=False):
    """Only still-qualifying live roles; prefer fully confirmed evidence."""
    current = {}
    for employer_id, role in records:
        item, reason = triage(employer_id, role)
        if item is None:
            continue
        key = listing_identity(employer_id,item) if strict_novelty else item["role_key"]
        prev = current.get(key)
        if prev is None or (
            item["lane"] == "confirmed_recent"
            and prev["lane"] != "confirmed_recent"
        ):
            current[key] = item
    return sorted(current.values(), key=lambda x: (LANES.index(x["lane"]), career_sort_key(x)))


def display_title(item):
    """Presentation only: preserve the original triage/history identity."""
    title=str(item.get("title") or "")
    if item.get("employer_id")!="aps-bank":
        return title
    # Actual APS.106.26 archived heading included two deadline copies and
    # listing metadata. Match only this documented layout, not arbitrary lines.
    match=re.fullmatch(
        r"(APS\.\d+\.\d+\s+-\s+[^\r\n]+)\s*\n\s*Birkirkara\s+"
        r"([A-Z][a-z]{2}\.\s+\d{1,2},\s+\d{4})\s+Transaction Monitoring\s+"
        r"Full-time\s*\|\s*Hybrid\s+\2\s*",title)
    return match.group(1).strip() if match else title

def scope_discrepancies(manifest):
    """Reviewed route scope warnings, never additional verification or alerts."""
    sid="external50b-lv-noah"
    if manifest is None or sid not in set(CORE+OPTIONAL):
        return []
    return [{
        "source_id":sid,"employer":"Noah","reviewed_on":"2026-12-14",
        "status":"alternate_board_scope_unresolved",
        "current_route":"https://noah.com/careers",
        "alternate_route":"https://job-boards.eu.greenhouse.io/noahhqltd",
        "corporate_observed_count":9,"alternate_observed_count":11,
        "alternate_compliance_titles_absent_from_corporate":2,
        "observation_type":"separate_public_snapshots_not_exact_identity_reconciliation",
        "current_route_verified":sid in set(manifest.get("verified_source_ids",[])),
        "alternate_automated_qualification":False,
        "counts_as_additional_source":False,
    }]

def render_card(item, first_seen, new_keys):
    esc = lambda v: html.escape(str(v or ""), quote=True)
    key = item["role_key"]
    is_new = key in new_keys.get(item["lane"], set())
    flag = " <strong class='new'>Nueva en este seguimiento</strong>" if is_new else ""
    posted = (f"Fecha original acreditada: {esc(item['original_date'])}"
              if item["lane"] == "confirmed_recent"
              else "Fecha original no acreditada. NO significa que sea una vacante nueva.")
    duties = ", ".join(item.get("confirmed_job_duties") or [])
    priority=career_priority(item)
    priority_label=CAREER_PRIORITY_LABELS[priority]
    swiss_note = (
        "<p><strong>Suiza:</strong> elegibilidad para trabajar, permiso y "
        "aceptación de la candidatura sin confirmar.</p>"
        if item.get("geography") == "swiss_future" else ""
    )
    return (
        f"<article class='job'><h3><a rel='noopener noreferrer' target='_blank' href='{esc(item['url'])}'>"
        f"{esc(display_title(item))}</a>{flag}</h3>"
        f"<p>{esc(item['employer_id'])} · {esc(item['location'])}</p>"
        f"<p><strong>Prioridad profesional {esc(priority)}:</strong> {esc(priority_label)}</p>"
        f"<p>Funciones expresas: {esc(duties)}</p><p>{posted}</p>{swiss_note}"
        f"<small>Detectada en el historial: {esc(first_seen or 'desconocido')}. "
        "Revisar personalmente requisitos y disponibilidad antes de solicitar.</small></article>"
    )


def render_html(roles, history, report, manifest=None, manual_review=None, second_look=None, blocked_observations=None):
    esc = lambda v: html.escape(str(v or ""), quote=True)
    recent = {lane: [] for lane in LANES}
    for item in roles:
        recent[item["lane"]].append(item)
    new_keys = {
        lane: {x["role_key"] for x in report["new_alert_previews"][lane]}
        for lane in LANES
    }
    sections = []
    for lane in LANES:
        chunks = []
        for item in sorted(recent[lane],key=career_sort_key):
            seen = history["records"].get(item["role_key"], {}).get("first_seen")
            chunks.append(render_card(item, seen, new_keys))
        sections.append(
            f"<section id='{lane}'><h2>{esc(LANE_NAMES[lane])}</h2>"
            f"<p>{len(recent[lane])} oportunidades verificadas en esta categoría; "
            f"{len(new_keys[lane])} incorporadas al historial en este escaneo.</p>"
            + "<p>Orden A → B → C por funciones acreditadas; no garantiza encaje, formación ni contratación.</p>"
            + ("".join(chunks) if chunks else "<p>No hay ofertas verificadas en esta categoría.</p>")
            + "</section>"
        )
    checked = report["checked_at_utc"]
    truly_new = []
    for lane in LANES:
        for item in report["new_alert_previews"][lane]:
            seen = history["records"].get(item["role_key"], {}).get("first_seen")
            truly_new.append(render_card(item, seen, new_keys))
    newest_html = "".join(truly_new) if truly_new else (
        "<p>No se han detectado nuevas oportunidades que superen los filtros "
        "y la comparación con los anuncios oficiales previamente observados.</p>"
    )
    novelty_text = (
        "La primera revisión completa de una empresa nueva establece un historial "
        "de referencia: las ofertas sin fecha acreditada ya existentes NO generan avisos. "
        "Un cambio en el parser tampoco hace nueva una oferta antigua."
        if report.get("strict_novelty") else
        "Modo de verificación sin comparación estricta de novedades."
    )
    excluded_core=(manifest or {}).get("missing_or_failed_core",{})
    core_warning=(
        "<p><strong>Fuentes del núcleo temporalmente no verificadas: "
        + html.escape(", ".join({"payabl":"Payabl","corpay":"Corpay"}.get(sid,sid) for sid in sorted(excluded_core))) + ".</strong> "
        "Sus anuncios se excluyen de esta ejecución. No debe interpretarse como "
        "cierre de vacantes ni ausencia de contrataciones.</p>"
        if excluded_core else ""
    )
    plan=(manifest or {}).get("workday_schedule") or {}
    deferred=plan.get("deferred_sources") or {}
    wd_count=len(deferred)
    coverage_note=""
    if wd_count:
        status=("consulta directa suspendida; revisión de acceso necesaria" if plan.get("direct_polling_enabled") is False
                else "consultas aplazadas por el calendario o la pausa del proveedor")
        coverage_note=(f"<p><strong>Workday: {wd_count} fuentes no verificadas en este escaneo.</strong> "
                       f"{esc(status)}. No representan ausencia de vacantes.</p>")
    admission=(manifest or {}).get("scan_admission")
    if admission:
        event_label="programada" if admission["event"]=="schedule" else "manual"
        payabl_labels={"manual_dispatch":"excluido por activación manual","minimum_24h_interval":"intervalo mínimo de 24 h no cumplido","outside_daily_window":"fuera de ventana diaria","reserved":"reserva diaria concedida (no equivale a verificación)"}
        coverage_note+="<p>Activación: "+esc(event_label)+". Payabl: "+esc(payabl_labels[admission["payabl_reason"]])+". Última reserva anterior: "+esc(admission["last_payabl_reserved_before"])+".</p>"
    access=(manifest or {}).get("source_access_review") or {}
    if access:
        coverage_note+="<p>Fuentes en revisión de acceso, sin reintentos automáticos: "+esc(", ".join(sorted(access)))+". No implica cierre de vacantes.</p>"
    gh=(manifest or {}).get("greenhouse_schedule") or {}
    if gh.get("deferred_sources"):
        count_deferred=len(set(gh["deferred_sources"])-set(gh.get("qualification_only_sources",[])))
        coverage_note+=f"<p><strong>Greenhouse: {count_deferred} fuentes aplazadas por presupuesto o pausa.</strong> No equivale a vacantes cerradas.</p>"
    if "nasdaq" in gh.get("qualification_only_sources",[]):
        coverage_note+="<p>Nasdaq: candidato a migración, prueba separada en una reserva existente; sigue sin verificarse en Workday y no cuenta dos veces.</p>"
    if "noah-greenhouse-qualification" in gh.get("qualification_only_sources",[]):
        coverage_note+="<p>Noah: reserva de cualificación separada para el portal alternativo de Greenhouse; no acredita cobertura adicional ni sustituye la web corporativa.</p>"
    for warning in scope_discrepancies(manifest):
        coverage_note+=("<p><strong>"+esc(warning["employer"])+": alcance del portal pendiente de reconciliación.</strong> "
                        "La observación pública del "+esc(warning["reviewed_on"])+" mostró dos puestos de Compliance en el "
                        "<a href='"+esc(warning["alternate_route"])+"' rel='noopener noreferrer'>portal alternativo</a> "
                        "ausentes del corporativo. Verificar una ruta no acredita todas las vacantes de la empresa; "
                        "el portal alternativo no cuenta como otra fuente.</p>")
    quality=report.get("quality_diagnostics") or {}
    quality_note=""
    if quality.get("schema")=="aml339_quality_diagnostics_v1":
        rejected=quality.get("rejected_rows_by_reason",{})
        qualified=quality.get("qualified_rows_by_lane",{})
        quality_note=("<details><summary>Diagnóstico de selección (antes de deduplicar)</summary>"
                      f"<p>{sum(qualified.values())} fichas pasan los filtros de contenido; "
                      f"{sum(rejected.values())} no los superan.</p>"
                      "<ul>"+"".join(f"<li>{esc(k)}: {v}</li>" for k,v in sorted(rejected.items()))+"</ul>"
                      "<p>Una ficha compatible no es necesariamente nueva. "
                      "Los contadores no son una medida de todas las vacantes que podrían existir.</p></details>")
    # The audited count is derived from complete evidence, never from the 339-source archive.
    return (
        "<!doctype html><html lang='es'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>AML339 · Radar de {report['source_count']} fuentes verificadas</title>"
        "<style>body{font-family:system-ui,-apple-system,sans-serif;max-width:850px;"
        "margin:3rem auto;padding:0 1rem;line-height:1.55;color:#18212f;background:#f8fafc}"
        "h1{font-size:1.8rem}h2{margin-top:2rem}a{color:#1859a0}"
        "section{margin-bottom:2.5rem}.job{background:white;padding:1.2rem;"
        "border:1px solid #dce2ea;border-radius:10px;margin:1rem 0}"
        ".job h3{margin:.1rem 0}.job p{margin:.4rem 0}.job small{color:#546272}"
        ".new{color:#176332;font-size:.8rem;margin-left:.5rem}"
        ".notice{border-left:4px solid #576d89;padding:.8rem 1rem;background:#eaf0f7}"
        "</style>"
        "<link rel='alternate' type='application/rss+xml' title='AML339 confirmadas' href='confirmed.xml'>"
        "<link rel='alternate' type='application/rss+xml' title='AML339 revisión' href='review.xml'>"
        f"</head><body><h1>Radar AML339 · {report['source_count']} fuentes verificadas</h1>"
        f"<p>Última auditoría completa: {esc(checked)} UTC · "
        f"{report['source_count']}/{len(CORE+OPTIONAL)} fuentes configuradas · {report['roles_evaluated']} fichas evaluadas.</p>"
        + core_warning + coverage_note + quality_note
        + f"<section id='novedades'><h2>Nuevas en este seguimiento: {len(truly_new)}</h2>"
        f"<p>{esc(novelty_text)}</p>{newest_html}</section>"
        "<div class='notice'><strong>Monitor independiente y conservador.</strong> "
        "El radar principal de 500 empleadores sigue separado. La fecha no acreditada "
        "no demuestra que una vacante se haya publicado recientemente. "
        "Las candidaturas se comprueban automáticamente, pero su aceptación "
        "y los requisitos deben verificarse manualmente. Sin envíos de correo automáticos.</div>"
        "<p>RSS: <a href='confirmed.xml'>Novedades confirmadas</a> · "
        "<a href='review.xml'>Revisión por fecha desconocida</a>. "
        "Los elementos conservan un identificador estable para no duplicarse.</p>"
        + "<details><summary>Ver inventario histórico y vacantes con fecha desconocida "
          "(no son nuevos descubrimientos)</summary>"
        + "".join(sections) + "</details>"
        + (aml339_manual_review.render(manual_review) if manual_review is not None else "")
        + (aml339_second_look.render(second_look) if second_look is not None else "")
        + aml339_blocked_observations.render(blocked_observations or [])
        + "<footer><p>Solo anuncios comprobados hoy; 17 fuentes esenciales, una fuente susceptible de bloqueo temporal (Payabl), más fuentes opcionales con exclusión individual de fallos; "
        "no representa la cobertura efectiva de las 339 fuentes originales.</p></footer></body></html>"
    )


def render_rss(items, history, lane, checked, source_count=18):
    channel_root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(channel_root, "channel")
    title = "AML339 — " + LANE_NAMES[lane]
    for name, text in [
        ("title", title), ("link", ROOT),
        ("description", f"Ofertas actualmente verificadas de {source_count} fuentes; "
                        "fecha de aparición en el radar no es fecha de publicación del empleo."),
        ("language", "es"),
        ("lastBuildDate", format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)),
    ]:
        ET.SubElement(channel, name).text = text
    for entry in sorted(items,key=career_sort_key):
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = display_title(entry)
        ET.SubElement(item, "link").text = entry["url"]
        ET.SubElement(item, "guid", isPermaLink="false").text = (
            "aml339:" + entry["role_key"] + ":" + lane
        )
        seen = history["records"].get(entry["role_key"], {}).get("first_seen") or checked
        try:
            ts = dt.datetime.fromisoformat(seen.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                raise ValueError("Missing timezone")
            posted = format_datetime(ts.astimezone(dt.timezone.utc), usegmt=True)
        except (ValueError, TypeError):
            posted = format_datetime(dt.datetime.fromisoformat(checked).astimezone(dt.timezone.utc), usegmt=True)
        ET.SubElement(item, "pubDate").text = posted
        duty = ", ".join(entry.get("confirmed_job_duties") or [])
        note = ("Publicación original no acreditada. NO etiquetar como nueva. "
                if lane == "promising_date_unconfirmed"
                else "Fecha original verificada dentro de 72 horas en el escaneo. ")
        swiss_note = (
            "Suiza: elegibilidad laboral, permiso y aceptación de candidatura por comprobar. "
            if entry.get("geography") == "swiss_future" else ""
        )
        ET.SubElement(item, "description").text = (
            f"{entry['employer_id']} · {entry['location']} · {note}{swiss_note}"
            f"Prioridad profesional {career_priority(entry)}: {CAREER_PRIORITY_LABELS[career_priority(entry)]}. "
            f"Funciones expresas: {duty}. Detección en radar: {seen}."
        )
    return ET.tostring(channel_root, encoding="unicode", xml_declaration=True)


def build(evidence_paths, state, report, output, manifest=None, manual_review_file=None, blocked_observations_file=None):
    count = report.get("source_count")
    if not isinstance(count, int) or not len(STRICT_CORE)-len(GREENHOUSE_CORE) <= count <= len(CORE+OPTIONAL):
        raise ValueError("Refuse to publish a partial core pilot scan or unexpected source count")
    if count != 18 and manifest is None:
        raise ValueError("Refuse partial or expanded source publication without a verified manifest")
    if manifest is not None and (
        not core_manifest_valid(manifest)
        or manifest.get("total_verified") != count
        or manifest.get("expansion_verified") != count - manifest.get("core_verified")
        or manifest.get("expansion_expected") != len(OPTIONAL)
        or manifest.get("catalog_live_expected") != len(CATALOG_LIVE)
        or manifest.get("catalog_live_verified_ids") != [sid for sid in CATALOG_LIVE if sid in set(manifest.get("verified_source_ids",[]))]
        or manifest.get("catalog_live_verified") != len(manifest.get("catalog_live_verified_ids",[]))
        or manifest.get("external50_research_leads") != 50
        or manifest.get("external50_live_expected") != len(EXTERNAL50_LIVE)
        or manifest.get("external50_live_verified_ids") != [sid for sid in EXTERNAL50_LIVE if sid in set(manifest.get("verified_source_ids",[]))]
        or manifest.get("external50_live_verified") != len(manifest.get("external50_live_verified_ids",[]))
        or manifest.get("growth50_expected") != 50
        or manifest.get("growth50_verified") != sum(
            sid in set(manifest.get("verified_source_ids", []))
            for sid in manifest.get("growth50_verified_ids", []))
        or len(manifest.get("growth50_verified_ids", [])) != manifest.get("growth50_verified")
        or manifest.get("reg100_research_leads") != 100
        or manifest.get("reg100_live_expected") != 2
        or manifest.get("reg100_live_verified") != sum(
            sid in set(manifest.get("verified_source_ids",[]))
            for sid in manifest.get("reg100_live_verified_ids",[]))
        or len(manifest.get("reg100_live_verified_ids",[])) != manifest.get("reg100_live_verified")
        or manifest.get("regulator50_discovered") != 50
        or manifest.get("regulator50_live_expected") != 2
        or manifest.get("regulator50_live_verified") != sum(
            sid in set(manifest.get("verified_source_ids",[]))
            for sid in manifest.get("regulator50_live_verified_ids",[]))
        or len(manifest.get("regulator50_live_verified_ids",[])) != manifest.get("regulator50_live_verified")
        or manifest.get("bulk50_expected") != 50
        or manifest.get("bulk50_verified") != sum(
            sid in set(manifest.get("verified_source_ids", []))
            for sid in manifest.get("bulk50_verified_ids", []))
        or len(manifest.get("bulk50_verified_ids", [])) != manifest.get("bulk50_verified")
        or manifest.get("regulated_external_expected") != 5
        or manifest.get("regulated_external_verified") != sum(
            sid in set(manifest.get("verified_source_ids",[]))
            for sid in ("emi-trumia-mt","emi-zen-lt",
                        "emi-andaria-mt","emi-finxp-mt","emi-paydo-mt"))
    ):
        raise ValueError("Invalid live expansion manifest; refusing to publish")
    if set(report.get("new_counts", {})) != set(LANES):
        raise ValueError("Missing both alert lanes")
    history = check_history(state)
    evidence_records = list(read_evidence(evidence_paths))
    roles = live_roles(evidence_records, strict_novelty=bool(report.get("strict_novelty")))
    if len(roles) != report.get("qualifying_distinct_roles"):
        raise ValueError("Mismatch between published live jobs and audited history")
    if any(item["role_key"] not in history["records"] for item in roles):
        raise ValueError("Missing role from persistent history")
    output.mkdir(parents=True, exist_ok=True)
    manual = (aml339_manual_review.load(manual_review_file, roles)
              if manual_review_file is not None else None)
    second_look = aml339_second_look.review(evidence_records) if manifest is not None and report.get("strict_novelty") else None
    blocked = (aml339_blocked_observations.load(blocked_observations_file, manifest, report["checked_at_utc"], roles)
               if blocked_observations_file is not None and manifest is not None and report.get("strict_novelty") else [])
    (output / "index.html").write_text(render_html(roles, history, report, manifest, manual, second_look, blocked), encoding="utf-8")
    if manual is not None:
        (output / "manual-review.json").write_text(json.dumps(manual,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for lane, filename in FEED_FILES.items():
        lane_roles = [x for x in roles if x["lane"] == lane]
        (output / filename).write_text(
            render_rss(lane_roles, history, lane, report["checked_at_utc"], count),
            encoding="utf-8",
        )
    (output / "summary.json").write_text(json.dumps({
        "checked_at_utc": report["checked_at_utc"],
        "sources_complete": count,
        "source_count": count,
        "sources_expected": len(CORE+OPTIONAL),
        "catalog_live_expected": (manifest or {}).get("catalog_live_expected",0),
        "catalog_live_verified": (manifest or {}).get("catalog_live_verified",0),
        "external50_research_leads": (manifest or {}).get("external50_research_leads",0),
        "external50_live_expected": (manifest or {}).get("external50_live_expected",0),
        "external50_live_verified": (manifest or {}).get("external50_live_verified",0),
        "growth50_expected": (manifest or {}).get("growth50_expected",0),
        "growth50_verified": (manifest or {}).get("growth50_verified",0),
        "reg100_research_leads": (manifest or {}).get("reg100_research_leads",0),
        "reg100_live_expected": (manifest or {}).get("reg100_live_expected",0),
        "reg100_live_verified": (manifest or {}).get("reg100_live_verified",0),
        "regulator50_discovered": (manifest or {}).get("regulator50_discovered",0),
        "regulator50_live_expected": (manifest or {}).get("regulator50_live_expected",0),
        "regulator50_live_verified": (manifest or {}).get("regulator50_live_verified",0),
        "bulk50_expected": (manifest or {}).get("bulk50_expected",0),
        "bulk50_verified": (manifest or {}).get("bulk50_verified",0),
        "original_catalog_sources":339,
        "external_regulated_source_ids": (manifest or {}).get("regulated_external_ids",[]),
        "external_regulated_sources_verified": (manifest or {}).get("regulated_external_verified",0),
        "core_sources_complete": (manifest or {}).get("core_verified",18),
        "core_sources_expected":18,
        "strict_core_sources_complete":(manifest or {}).get("strict_core_verified",len(STRICT_CORE)),
        "strict_core_sources_expected":len(STRICT_CORE),
        "missing_or_failed_core":(manifest or {}).get("missing_or_failed_core",{}),
        "provider_deferred_core":(manifest or {}).get("provider_deferred_core",{}),
        "workday_schedule":(manifest or {}).get("workday_schedule"),
        "greenhouse_schedule":(manifest or {}).get("greenhouse_schedule"),
        "promoted_schedule":(manifest or {}).get("promoted_schedule"),
        "scan_admission":(manifest or {}).get("scan_admission"),
        "source_access_review":(manifest or {}).get("source_access_review",{}),
        "known_scope_discrepancies":scope_discrepancies(manifest),
        "expanded_sources_complete": count - (manifest or {}).get("core_verified",18),
        "missing_or_failed_expansion": (manifest or {}).get("missing_or_failed_expansion", {}),
        "roles_evaluated": report["roles_evaluated"],
        "current_qualifying": len(roles),
        "quality_diagnostics": report.get("quality_diagnostics"),
        "current_lanes": {lane: sum(x["lane"] == lane for x in roles) for lane in LANES},
        "new_counts": report["new_counts"],
        "novelty_guard_enabled": bool(report.get("strict_novelty")),
        "listing_ids_added_to_tracking_index_not_new_publications": report.get("newly_observed_listing_keys"),
        "sources_previously_baselined": report.get("sources_previously_baselined"),
        "limitations": [
            "Source discovery does not imply all 50 regulated companies have viable official job boards",
            "No automatic email/push delivery",
            "Date-unconfirmed roles are not claimed newly published",
            "New optional employer baseline and parser changes never generate false novelty alerts",
            "First-seen listing hashes indicate tracking coverage, NOT verified publication dates",
            "18 core sources (two quarantinable on failure; three Greenhouse sources only on documented provider cooldown), 20 previously audited optional catalog providers, 50 additional original-catalog fintech boards and 5 newly sourced regulated EMI sidecar providers; original catalog remains 339",
            "Swiss roles require independent verification of work eligibility and permits",
        ],
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Stable, data-only feed for the original private Windows radar client.
    # Export only current audited job facts, never application history or private state.
    if manifest is not None and report.get("strict_novelty"):
        verified = set(manifest["verified_source_ids"])
        failures = {**manifest.get("missing_or_failed_core",{}), **manifest.get("missing_or_failed_expansion",{})}
        configured = tuple(CORE+OPTIONAL)
        if (len(set(configured)) != len(configured) or verified & set(failures)
                or verified | set(failures) != set(configured) or len(verified) != count):
            raise ValueError("Desktop source inventory differs from verified manifest")
        source_data = {}
        for path in evidence_paths:
            src = json.loads(Path(path).read_text(encoding="utf-8"))["sources"][0]
            source_data[src["source_id"]] = src
        new_keys = {lane: {x["role_key"] for x in report["new_alert_previews"][lane]} for lane in LANES}
        desktop_jobs = []
        for item in roles:
            desktop_jobs.append({
                "role_key": item["role_key"], "employer_id": item["employer_id"],
                "title": display_title(item), "url": item["url"], "location": item["location"],
                "lane": item["lane"], "original_date": item.get("original_date"),
                "confirmed_job_duties": item.get("confirmed_job_duties") or [],
                "career_priority": career_priority(item),
                "geography": item.get("geography"),
                "first_seen": history["records"][item["role_key"]].get("first_seen"),
                "new_in_scan": item["role_key"] in new_keys[item["lane"]],
            })
        desktop_sources = []
        for sid in configured:
            src = source_data.get(sid,{})
            desktop_sources.append({"id": sid, "name": src.get("source_name") or src.get("name") or sid,
                "status": "verified" if sid in verified else "failed",
                "reason": failures.get(sid), "listed": src.get("total_listed"),
                "relevant": src.get("relevant_leads")})
        desktop = {"schema":"aml339_desktop_v1", "checked_at_utc":report["checked_at_utc"],
            "sources_expected":len(configured), "sources_complete":count,
            "roles_evaluated":report["roles_evaluated"], "novelty_guard_enabled":True,
            "new_counts":report["new_counts"], "sources":desktop_sources,"jobs":desktop_jobs,
            "workday_schedule":manifest.get("workday_schedule"),"provider_deferred_core":manifest.get("provider_deferred_core",{}),
             "greenhouse_schedule":manifest.get("greenhouse_schedule"),"promoted_schedule":manifest.get("promoted_schedule"),
             "scan_admission":manifest.get("scan_admission"),
             "source_access_review":manifest.get("source_access_review",{}),
             "known_scope_discrepancies":scope_discrepancies(manifest)}
        (output / "desktop.json").write_text(json.dumps(desktop, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    print("AML339_PUBLIC_SITE_BUILT", json.dumps({
        "current": len(roles), "new": report["new_counts"]
    }, ensure_ascii=False), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sources-file", required=True)
    p.add_argument("--state-file", required=True)
    p.add_argument("--report-file", required=True)
    p.add_argument("--dest", required=True)
    p.add_argument("--manifest-file")
    p.add_argument("--manual-review-file",default=str(Path(__file__).resolve().parents[1]/"data"/"aml339_manual_review.json"))
    p.add_argument("--blocked-observations-file",default=str(Path(__file__).resolve().parents[1]/"data"/"aml339_blocked_observations.json"))
    a = p.parse_args()
    paths = [Path(line.strip()) for line in Path(a.sources_file).read_text().splitlines() if line.strip()]
    manifest = json.loads(Path(a.manifest_file).read_text(encoding="utf-8")) if a.manifest_file else None
    scoped_degraded=(manifest is not None and core_manifest_valid(manifest)
                     and manifest.get("total_verified")==len(paths)
                     and bool(manifest.get("provider_deferred_core")))
    lower=len(STRICT_CORE)-len(manifest["provider_deferred_core"]) if scoped_degraded else len(STRICT_CORE)
    if not lower <= len(paths) <= len(CORE+OPTIONAL):
        raise ValueError("Expected complete strict core and verified remaining configured source snapshots")
    state = json.loads(Path(a.state_file).read_text(encoding="utf-8"))
    report = json.loads(Path(a.report_file).read_text(encoding="utf-8"))
    build(paths, state, report, Path(a.dest), manifest, a.manual_review_file, a.blocked_observations_file)


if __name__ == "__main__":
    main()
