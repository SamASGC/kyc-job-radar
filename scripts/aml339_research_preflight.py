#!/usr/bin/env python3
"""Read-only employer-first research triage. No ATS requests or automatic admission."""
import argparse, datetime as dt, hashlib, json, re, unicodedata, zipfile
from pathlib import Path
from urllib.parse import urlsplit
from collections import defaultdict, Counter

ROOT=Path(__file__).resolve().parents[1]
ARCHIVE_SHA="e8a08263115c4bbbaf02d4a4ae59431a7e4b16a0a7c79e339ff2f53ef9aadc02"
UTC=dt.timezone.utc

def normalize(s):
    return re.sub(r"[^a-z0-9]","",unicodedata.normalize("NFKD",str(s)).encode("ascii","ignore").decode().lower())

def identities(row):
    # No fuzzy auto-merging or stripping group/company suffixes.
    values=[row.get(k) for k in ("id","name","employer","legal_name","trading_name")]
    aliases=row.get("aliases",[])
    if isinstance(aliases,list):values.extend(aliases)
    return {normalize(x) for x in values if isinstance(x,str) and x and normalize(x)}

def urlkey(s):
    if not isinstance(s,str):return None
    try:u=urlsplit(s)
    except ValueError:return None
    if u.scheme!="https" or not u.hostname or u.username or u.password:return None
    # Keep case-sensitive path and query; no shared-host deduplication.
    return (u.hostname.lower(),u.path.rstrip("/"),u.query)

def routekey(row):
    q=row.get("route")
    if not isinstance(q,list) or len(q)!=3 or not all(isinstance(x,str) for x in q):return None
    driver,host,tenant=q
    if driver in ("smart","smart_external","smartrecruiters"):
        return ("smartrecruiters",tenant.casefold())
    return (driver.casefold(),host.casefold(),tenant)

def records(doc):
    # Explicit, recognized ledger fields only. Notes and nested evidence are not identities.
    for key in ("catalog","external","reviews","original_dormant","external_wave12"):
        for r in doc.get(key,[]) if isinstance(doc.get(key),list) else []:
            if isinstance(r,dict) and identities(r):
                yield r

class Index:
    def __init__(self):
        self.by_key=defaultdict(list)
        self.counts=Counter()
    def add(self,row,category,origin):
        keys={("identity",x) for x in identities(row)}
        route=routekey(row)
        if route:keys.add(("route",route))
        # Research ledgers use url inconsistently (role vs board); index exact only.
        for field in ("careers_url","url","source_url"):
            k=urlkey(row.get(field))
            if k:keys.add(("url",k))
        record={"category":category,"origin":origin,"id":row.get("id"),"name":row.get("name") or row.get("employer") or row.get("legal_name") or row.get("id"),"decision":row.get("decision") or row.get("disposition")}
        if not keys:return
        self.counts[category]+=1
        for key in keys:self.by_key[key].append(record)
    def matches(self,row):
        keys={("identity",x) for x in identities(row)}
        r=routekey(row)
        if r:keys.add(("route",r))
        for field in ("careers_url","url","source_url"):
            u=urlkey(row.get(field))
            if u:keys.add(("url",u))
        unique={}
        for k in keys:
            for m in self.by_key.get(k,[]):
                unique[json.dumps(m,sort_keys=True)]=m
        return sorted(unique.values(),key=lambda m:(m["category"],m["origin"],str(m["id"]),str(m["name"])))

def active_pause(row,pauses,now):
    hosts=set()
    r=row.get("route")
    if isinstance(r,list) and len(r)==3 and isinstance(r[1],str):hosts.add(r[1].lower())
    u=urlkey(row.get("careers_url"))
    if u:hosts.add(u[0])
    # Provider family holds are conservative, not alternative routes around pauses.
    if any(h=="myworkdayjobs.com" or h.endswith(".myworkdayjobs.com") or h=="workable.com" or h.endswith(".workable.com") for h in hosts):
        return "provider_suspended"
    for host in sorted(hosts):
        v=pauses.get(host)
        if v and dt.datetime.fromisoformat(v["until"])>now:return "active_host_pause"
    # Treat a Greenhouse pause as a family hold for research, not a bypass via EU host.
    if any(h=="greenhouse.io" or h.endswith(".greenhouse.io") for h in hosts):
        if any((h=="greenhouse.io" or h.endswith(".greenhouse.io")) and dt.datetime.fromisoformat(v["until"])>now for h,v in pauses.items()):
            return "active_provider_family_pause"
    return None

def assess(row,index,pauses,now):
    if not identities(row):raise ValueError("Missing employer identity")
    hits=index.matches(row);categories={h["category"] for h in hits}
    hold=active_pause(row,pauses,now)
    if "active" in categories:status="already_primary"
    elif "manual" in categories:status="already_complementary"
    elif hold:status=hold
    elif "original" in categories:status="original_catalog_review_required"
    elif "research" in categories:status="prior_research_review_required"
    elif not urlkey(row.get("careers_url")) or not routekey(row):status="new_identity_missing_board_proof"
    else:status="new_identity_requires_qualification"
    return {"candidate":row,"status":status,"provider_hold":hold,"matches":hits}

def read(path):return json.loads(path.read_text(encoding="utf-8"))

# Historical discovery queues were not included by the ledger glob. Their
# legal/trading names are identity evidence, never licence or access proof.
DISCOVERY_QUEUES={
    "regulator50_external_candidates.json":50,
    "regulator100_discovery_queue.json":100,
    "external_regulated50_wave02.json":50,
}

def discovery_rows(root):
    for filename,count in DISCOVERY_QUEUES.items():
        path=root/"experiments/aml339"/filename
        rows=read(path).get("candidates")
        if (not isinstance(rows,list) or len(rows)!=count
            or any(not isinstance(r,dict) or not isinstance(r.get("id"),str)
                   or not str(r.get("legal_name") or "").strip() for r in rows)
            or len({r["id"] for r in rows})!=count):
            raise ValueError("Invalid historical discovery inventory: "+filename)
        for row in rows:
            yield row,str(path.relative_to(root))

LEGACY_QUALIFICATION_LEDGER="docs/aml339_free_expansion_2026-12-09.json"
LEGACY_QUALIFICATION_IDENTITIES={
    "citco":("Citco",[]),
    "csc":("CSC",["Corporation Service Company"]),
    "amex":("American Express",["Amex"]),
    "external-bdo-malta":("BDO Malta",["BDO Malta Limited"]),
    "external-gaming-innovation-group":("Gaming Innovation Group",["GiG"]),
    "external-anthesis":("Anthesis",[]),
    "external-davies":("Davies",["Davies Group"]),
}

def legacy_qualification_rows(root):
    """Import the exact earlier Oracle/Pinpoint decisions, not arbitrary notes."""
    doc=read(root/LEGACY_QUALIFICATION_LEDGER)["oracle_pinpoint_research_2026_12_10"]
    seen=set()
    for family in ("oracle","pinpoint"):
        part=doc[family]
        for r in part["results"]:
            sid=r["id"];status=r["status"]
            if sid not in LEGACY_QUALIFICATION_IDENTITIES or sid in seen or not isinstance(status,str) or not status.startswith("HOLD_"):
                raise ValueError("Unexpected legacy qualification identity or status")
            seen.add(sid)
            name,aliases=LEGACY_QUALIFICATION_IDENTITIES[sid]
            yield {"id":sid,"name":name,"aliases":aliases,"decision":status,
                   "qualification_family":family,"qualification_run":part["run"]},LEGACY_QUALIFICATION_LEDGER
    if seen!=set(LEGACY_QUALIFICATION_IDENTITIES):
        raise ValueError("Incomplete legacy qualification history")

def combined_pauses(root):
    """Use both durable ledgers. A research report never overrides a pause."""
    result={}
    for rel in ("data/aml339_http_cooldowns.json","data/aml339_manual_review_pauses.json"):
        doc=read(root/rel)
        if doc.get("schema")!="aml339_http_pause_v1" or not isinstance(doc.get("hosts"),dict):
            raise ValueError("Invalid pause ledger")
        for host,record in doc["hosts"].items():
            until=dt.datetime.fromisoformat(record["until"])
            if until.tzinfo is None or not host or "/" in host:raise ValueError("Invalid pause record")
            if host not in result or until>dt.datetime.fromisoformat(result[host]["until"]):
                result[host]=record
    return result

def build(root):
    from scripts.aml339_manual_review import ACTIVE_SOURCE_URLS as SOURCE_URLS
    from scripts.aml339_source_manifest import CORE,OPTIONAL
    index=Index()
    archive=root/"experiments/aml339/full_original_339_sources.zip"
    raw=archive.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=ARCHIVE_SHA:raise ValueError("Original archive hash mismatch")
    with zipfile.ZipFile(archive) as z:
        info=z.getinfo("fuentes.json")
        if info.file_size>800000:raise ValueError("Oversized original catalog")
        original=json.loads(z.read(info))["sources"]
    if len(original)!=339 or len({r["id"] for r in original})!=339:raise ValueError("Incomplete original catalog")
    active=set(CORE+OPTIONAL)
    for r in original:
        index.add(r,"original","pinned original")
        if r["id"] in active:index.add(r,"active","pinned original configured")
    registry=read(root/"experiments/aml339/external_live_registry.json")["sources"]
    if len({r["id"] for r in registry})!=len(registry):raise ValueError("Duplicate registry")
    for r in registry:
        if r["id"] not in active:raise ValueError("Registry/manifest mismatch")
        index.add(r,"active","live registry")
    # Include fixed configured IDs absent from the last published roster.
    for sid in sorted(active):index.add({"id":sid},"active","current manifest")
    published=read(root/"public/aml339/desktop.json")
    for r in published["sources"]:
        if r["id"] in active:index.add(r,"active","last published roster")
    for name,url in SOURCE_URLS.items():
        index.add({"name":name,"careers_url":url},"manual","manual source registry")
    discovery_count=0
    for row,origin in discovery_rows(root):
        discovery_count+=1
        index.add(row,"research",origin)
        if row["id"] in active:index.add(row,"active",origin+" (configured identity only)")
    legacy_count=0
    for row,origin in legacy_qualification_rows(root):
        legacy_count+=1
        index.add(row,"research",origin)
    paths=sorted((root/"docs/aml339").glob("research_ledger_wave*.json"))+sorted((root/"experiments/aml339").glob("primary_*.json"))
    for path in paths:
        for r in records(read(path)):
            index.add(r,"research",str(path.relative_to(root)))
    return index,{"original_count":len(original),"configured_primary":len(active),"configured_manual":len(SOURCE_URLS),"last_published":published["sources_expected"],"research_files":len(paths),"discovery_queue_records":discovery_count,"legacy_qualification_records":legacy_count,"indexed_records":dict(index.counts)}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--candidates",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    index,stats=build(ROOT)
    candidates=read(a.candidates)["candidates"]
    if not isinstance(candidates,list) or not 1<=len(candidates)<=100:raise ValueError("Invalid candidate batch")
    if len({r["id"] for r in candidates})!=len(candidates):raise ValueError("Duplicate candidate IDs")
    pauses=combined_pauses(ROOT)
    now=dt.datetime.now(UTC)
    results=[assess(r,index,pauses,now) for r in candidates]
    out={"schema":"aml339_offline_preflight_v1","checked_at":now.isoformat(),"network_requests":0,"admissions":0,"index":stats,"dispositions":dict(Counter(r["status"] for r in results)),"results":results}
    a.out.write_text(json.dumps(out,indent=2,ensure_ascii=False)+"\n")
    print("AML339_PREFLIGHT",json.dumps({k:v for k,v in out.items() if k!="results"}),flush=True)

if __name__=="__main__":main()
