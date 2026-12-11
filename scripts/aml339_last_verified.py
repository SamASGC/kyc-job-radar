#!/usr/bin/env python3
"""Separate, bounded last-observed qualifying-job archive.

No network, no alerts, no history mutations. A missing or partially audited
source is not evidence that a job closed. A completely checked source replaces
its archive (including a verified zero). Never relabel archived jobs as live.
"""
import argparse
import datetime as dt
import html
import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA="aml339_last_verified_v1"
TTL=dt.timedelta(days=7)
LANES={"confirmed_recent","promising_date_unconfirmed"}
MAX_SOURCES=400
MAX_JOBS=10000

def stamp(value):
    if not isinstance(value,str):raise ValueError("Missing timestamp")
    x=dt.datetime.fromisoformat(value)
    if x.tzinfo is None:raise ValueError("Timezone required")
    return x.astimezone(dt.timezone.utc)

def identifier(s):
    if not isinstance(s,str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,127}",s):
        raise ValueError("Invalid source identity")
    return s

def safe_job(j,sid):
    if not isinstance(j,dict) or j.get("employer_id")!=sid:raise ValueError("Wrong job source")
    key=j.get("role_key")
    if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{24}",key):raise ValueError("Invalid role key")
    url=j.get("url")
    if not isinstance(url,str):raise ValueError("Missing job URL")
    u=urlsplit(url)
    if u.scheme!="https" or not u.hostname or u.username or u.password:raise ValueError("Unsafe job URL")
    if j.get("lane") not in LANES:raise ValueError("Unknown observation category")
    duties=j.get("confirmed_job_duties")
    if not isinstance(duties,list) or any(not isinstance(x,str) or len(x)>200 for x in duties):
        raise ValueError("Invalid job duties")
    for field in ("title","location"):
        if not isinstance(j.get(field),str) or not j[field].strip() or len(j[field])>2000:
            raise ValueError("Invalid job text")
    return {k:j.get(k) for k in ("role_key","employer_id","title","url","location","lane",
              "original_date","confirmed_job_duties","geography","first_seen")}

def desktop(doc):
    if doc.get("schema")!="aml339_desktop_v1" or doc.get("novelty_guard_enabled") is not True:
        raise ValueError("Unverified desktop")
    t=stamp(doc["checked_at_utc"])
    rows=doc["sources"]
    if not isinstance(rows,list) or not 0<len(rows)<=MAX_SOURCES:raise ValueError("Invalid source count")
    ids=[identifier(x["id"]) for x in rows]
    if len(set(ids))!=len(ids) or len(ids)!=doc["sources_expected"]:
        raise ValueError("Inconsistent source inventory")
    by={x["id"]:x for x in rows}
    verified={sid for sid,x in by.items() if x.get("status")=="verified"}
    if len(verified)!=doc["sources_complete"] or any(x.get("status") not in ("verified","failed") for x in rows):
        raise ValueError("Inconsistent verified coverage")
    jobs=defaultdict(list);seen=set()
    if not isinstance(doc["jobs"],list) or len(doc["jobs"])>MAX_JOBS:raise ValueError("Excessive jobs")
    for j in doc["jobs"]:
        sid=j["employer_id"]
        if sid not in verified:raise ValueError("Job without verified source")
        item=safe_job(j,sid)
        if item["role_key"] in seen:raise ValueError("Duplicate desktop role")
        seen.add(item["role_key"]);jobs[sid].append(item)
    return t,by,verified,jobs

def old_snapshots(archive,previous,at):
    if archive is None:
        if previous is None:return {}
        t,by,verified,jobs=desktop(previous)
        if t>at:raise ValueError("Future previous desktop")
        # A legacy seed contains previously published qualifying jobs, not
        # proof of full per-source detail coverage. Never claim otherwise.
        return {sid:{"observed_at":previous["checked_at_utc"],"basis":"previous_published_desktop",
                     "jobs":jobs[sid]} for sid in verified if jobs[sid]}
    if archive.get("schema")!=SCHEMA or stamp(archive["generated_at"])>at:
        raise ValueError("Invalid previous archive")
    rows=archive.get("snapshots")
    if not isinstance(rows,dict) or len(rows)>MAX_SOURCES:raise ValueError("Invalid archive inventory")
    out={};seen=set()
    for sid,snap in rows.items():
        identifier(sid)
        if snap.get("basis") not in ("complete_source_audit","previous_published_desktop"):
            raise ValueError("Unknown archive basis")
        t=stamp(snap["observed_at"])
        if t>stamp(archive["generated_at"]):raise ValueError("Future archived observation")
        jobs=snap.get("jobs")
        if not isinstance(jobs,list) or not jobs:raise ValueError("Empty archive snapshot")
        clean=[]
        for j in jobs:
            item=safe_job(j,sid)
            if item["role_key"] in seen:raise ValueError("Duplicate archived role")
            seen.add(item["role_key"]);clean.append(item)
        out[sid]={"observed_at":snap["observed_at"],"basis":snap["basis"],"jobs":clean}
    if len(seen)>MAX_JOBS:raise ValueError("Excessive archive jobs")
    return out

def full_detail_sources(paths,verified):
    complete=set();seen=set()
    for path in paths:
        d=json.loads(Path(path).read_text(encoding="utf-8"))
        if d.get("mode")!="READ_ONLY_ISOLATED_NO_PRODUCTION_DATA" or d.get("total_configured_sources")!=339 or len(d.get("sources",[]))!=1:
            raise ValueError("Invalid audited source evidence")
        s=d["sources"][0];sid=s["source_id"]
        if sid not in verified or sid in seen:raise ValueError("Wrong/duplicate archive evidence")
        seen.add(sid)
        if (s.get("state")=="listing_extracted" and s.get("list_complete") is True
            and s.get("unverified_in_scope")==0 and s.get("listing_untrackable_count")==0
            and isinstance(s.get("relevant_leads"),int) and isinstance(s.get("audited"),list)
            and len(s["audited"])==s["relevant_leads"]):
            complete.add(sid)
    if seen!=verified:raise ValueError("Archive evidence does not cover verified desktop")
    return complete

def merge(current,previous,archive,complete):
    at,by,verified,jobs=desktop(current)
    if not set(complete)<=verified:raise ValueError("Unverified archive replacement")
    old=old_snapshots(archive,previous,at)
    if archive is not None and previous is not None and stamp(archive["generated_at"])>stamp(previous["checked_at_utc"]):
        raise ValueError("Archive newer than preceding publication")
    snapshots={};stale=[]
    current_keys={j["role_key"] for arr in jobs.values() for j in arr}
    for sid in sorted(by):
        if sid in complete:
            if jobs[sid]:
                snapshots[sid]={"observed_at":current["checked_at_utc"],"basis":"complete_source_audit","jobs":jobs[sid]}
            continue
        prior=old.get(sid)
        if prior is None or at-stamp(prior["observed_at"])>TTL:continue
        snapshots[sid]=prior
        for item in prior["jobs"]:
            if item["role_key"] in current_keys:continue
            stale.append({**item,"last_verified_at":prior["observed_at"],
                          "observation_basis":prior["basis"],
                          "source_status":by[sid]["status"],
                          "source_reason":by[sid].get("reason") or "detail_coverage_incomplete",
                          "status":"historical_not_reverified","new_in_scan":False})
    if sum(len(x["jobs"]) for x in snapshots.values())>MAX_JOBS:raise ValueError("Archive size exceeded")
    return {"schema":SCHEMA,"generated_at":current["checked_at_utc"],"retention_days":7,
            "historical_only_count":len(stale),"snapshots":snapshots,
            "historical_jobs":sorted(stale,key=lambda j:(j["employer_id"],j["title"],j["role_key"]))}

def render(doc):
    e=lambda x:html.escape(str(x or ""),quote=True)
    rows=[]
    for j in doc["historical_jobs"]:
        rows.append("<article><h2><a rel='noopener noreferrer' target='_blank' href='"+e(j["url"])+"'>"+e(j["title"])+"</a></h2>"
          +"<p>"+e(j["employer_id"])+" · "+e(j["location"])+"</p>"
          +"<p>Última observación publicada/verificada: "+e(j["last_verified_at"])+"</p>"
          +"<p>Motivo: "+e(j["source_reason"])+"</p>"
          +"<p>Funciones registradas: "+e(", ".join(j["confirmed_job_duties"]))+"</p>"
          +"<strong>Histórica; disponibilidad actual no comprobada.</strong></article>")
    return ("<!doctype html><html lang='es'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>"
      "<title>AML339 · Últimas observaciones</title><style>body{font-family:system-ui;max-width:850px;margin:2rem auto;padding:0 1rem;line-height:1.55}"
      "article{border:1px solid #ccc;border-radius:8px;padding:1rem;margin:1rem 0}article h2{font-size:1.1rem}</style></head><body>"
      "<p><a href='index.html'>Volver al radar actual</a></p><h1>Últimas vacantes observadas — no verificadas en la última auditoría</h1>"
      "<p>Esta sección es histórica. No confirma ofertas abiertas, no genera alertas ni cuenta como cobertura actual. "
      "Se excluyen observaciones de más de siete días en cada publicación. Comprueba también la fecha de generación del archivo.</p>"
      "<p>Archivo generado: "+e(doc["generated_at"])+" · "+str(doc["historical_only_count"])+" observaciones históricas.</p>"
      +("".join(rows) if rows else "<p>No hay observaciones históricas pendientes de revalidación en este archivo.</p>")+"</body></html>")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--current",type=Path,required=True)
    p.add_argument("--previous",type=Path,required=True)
    p.add_argument("--sources-file",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    cur=json.loads(a.current.read_text())
    prev=json.loads(a.previous.read_text()) if a.previous.exists() else None
    target=a.out/"last-verified.json"
    old=json.loads(target.read_text()) if target.exists() else None
    _,_,verified,_=desktop(cur)
    complete=full_detail_sources([Path(x) for x in a.sources_file.read_text().splitlines() if x.strip()],verified)
    doc=merge(cur,prev,old,complete)
    page=render(doc)
    index=a.out/"index.html"
    current_html=index.read_text(encoding="utf-8")
    marker="</body></html>"
    if current_html.count(marker)!=1 or "last-verified.html" in current_html:
        raise ValueError("Unexpected current dashboard structure")
    link="<section><h2>Observaciones históricas separadas</h2><p><a href=\'last-verified.html\'>Últimas vacantes observadas de fuentes no revalidadas</a> (no son ofertas actuales ni alertas nuevas).</p></section>"
    linked=current_html.replace(marker,link+marker)
    for name,value in (("last-verified.json",json.dumps(doc,ensure_ascii=False,indent=2)+"\n"),("last-verified.html",page),("index.html",linked)):
        tmp=a.out/(name+".tmp")
        tmp.write_text(value,encoding="utf-8")
        tmp.replace(a.out/name)
    print("AML339_LAST_VERIFIED",json.dumps({"fully_checked_sources":len(complete),"historical_only":doc["historical_only_count"],"snapshot_sources":len(doc["snapshots"]),"network_requests":0}))
if __name__=="__main__":main()
