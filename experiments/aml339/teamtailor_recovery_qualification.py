"""One-shot diagnostic using the production complementary parser, no production writes."""
import json,re,sys,hashlib,zipfile
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts import aml339_manual_discovery as discovery, aml339_manual_review as manual, aml339_teamtailor_manual as tt
from hourly_http_guard import load,save,merge,now
TARGETS={
 "Market Pay":"https://careers.market-pay.com/jobs",
 "JobMatchingPartner (agencia)":"https://www.jobmatchingpartner.com/jobs",
}
def main():
    out=Path("evidence");out.mkdir(exist_ok=True)
    archive=Path("experiments/aml339/full_original_339_sources.zip")
    assert hashlib.sha256(archive.read_bytes()).hexdigest()=="e8a08263115c4bbbaf02d4a4ae59431a7e4b16a0a7c79e339ff2f53ef9aadc02"
    with zipfile.ZipFile(archive) as z:original=json.loads(z.read("fuentes.json"))["sources"]
    registry=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
    published=json.loads(Path("public/aml339/desktop.json").read_text())["sources"]
    assert len(original)==339
    shared=Path("data/aml339_http_cooldowns.json");assert shared.is_file()
    prior=merge(load(shared),[load(Path("data/aml339_manual_review_pauses.json"))],now())
    reports=[]
    for employer,source in TARGETS.items():
        key=tt.norm(employer.replace(" (agencia)",""))
        host=urlsplit(source).netloc
        matches=[]
        for kind,arr in (("original",original),("registry",registry),("published",published)):
            for row in arr:
                if key in {tt.norm(str(row.get(k,""))) for k in ("id","name","legal_name","employer")} or host in json.dumps(row).casefold():
                    matches.append({"inventory":kind,"id":row.get("id"),"status":row.get("status")})
        r={"employer":employer,"source":source,"matches":matches,"checked_at":now().isoformat()}
        receipt=out/("http_pause_"+key+".json");save(receipt,{})
        if any(m["inventory"]=="published" and m["status"]=="verified" for m in matches):
            r["status"]="ALREADY_VERIFIED_NO_REQUEST"
        else:
            manual.SOURCE_URLS[employer]=source;manual.TEAMTAILOR_SOURCES[employer]=source
            def parse(page,stamp,fetch):
                origin="https://"+host
                p=tt.Page().finish(page)
                counts=set(map(int,tt.COUNT.findall(" ".join(p.lines))))
                r["counts"]=sorted(counts)
                raw=fetch(source+".rss")
                rows=tt.rss_rows(raw,origin,stamp)
                keys={tt.identity(origin,h) for h in p.links if tt.identity(origin,h)}
                r["first_page_count"]=len(keys);r["rss_count"]=len(rows)
                r["candidate_diagnostics"]=[]
                for ident,(url,title,lines,places) in rows.items():
                    relevant=(tt.TITLE.search(title) or tt.DUTIES.search(" ".join(lines))) and tt.AML.search(" ".join(lines))
                    if relevant and places:
                        req=tt.requirements(lines)
                        r["candidate_diagnostics"].append({"id":ident,"title":title,"locations":sorted(places),"requirements_section":bool(req),"excluded":tt.incompatible(title,req)})
                # Reuse fetched pages; no second request to the same endpoint.
                cache={source+".rss":raw}
                def cached(url):
                    if url not in cache:cache[url]=fetch(url)
                    return cache[url]
                try:
                    entries,count=tt.parse_board(employer,page,stamp,cached)
                    r["listing_count"]=count
                    return entries,count
                except ValueError as exc:
                    r["parse_error"]=str(exc)
                    for url,html in cache.items():
                        if "?page=" in url:
                            pp=tt.Page().finish(html)
                            keys|={tt.identity(origin,h) for h in pp.links if tt.identity(origin,h)}
                    r["html_unique"]=len(keys);r["rss_only"]=sorted(set(rows)-keys)
                    r["html_only"]=sorted(keys-set(rows))
                    # An inventory mismatch must not be hidden. Do not fetch extra
                    # pages unless the employer board exposes a public pagination link.
                    from urllib.parse import urljoin
                    r["public_pagination_links"]=[urljoin(source,h) for h in p.links if re.search(r"[?&]page=",h)][:12]
                    raise
            try:
                entries,count=discovery.fetch_board(employer,prior,receipt,parse,now())
                manual.select({"schema":"aml339_manual_review_input_v1","entries":entries},now=now())
                r.update(status="PARSER_PASS",listed=count,entries=entries)
            except Exception as exc:
                r.update(status="HOLD",error=type(exc).__name__+": "+str(exc)[:200])
        prior=merge(prior,[load(receipt)],now())
        reports.append(r)
        print("TEAMTAILOR_RECOVERY",json.dumps(r,ensure_ascii=False),flush=True)
        (out/"summary.json").write_text(json.dumps(reports,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
