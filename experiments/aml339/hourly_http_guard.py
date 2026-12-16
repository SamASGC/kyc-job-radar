#!/usr/bin/env python3
"""Guard urllib HTTP calls in AML339 source workers and persist provider Retry-After.
A paused host is never retried by this worker, and a pause is not a job closure.
The separate original radar has its own scheduling and request controls.
"""
import argparse,datetime as dt,json,os,runpy,sys,time,re
from collections import Counter
from urllib.parse import parse_qs
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.error import HTTPError
import urllib.request as ur

UTC=dt.timezone.utc
def now():return dt.datetime.now(UTC)
def parse_time(value):
    stamp=dt.datetime.fromisoformat(value)
    if stamp.tzinfo is None:raise ValueError("Timezone required")
    return stamp
def until_from(headers,stamp):
    val=(headers.get("Retry-After") if headers else None)
    if val:
        try:
            if val.strip().isdigit():deadline=stamp+dt.timedelta(seconds=int(val))
            else:
                deadline=parsedate_to_datetime(val)
                if deadline.tzinfo is None:deadline=deadline.replace(tzinfo=UTC)
            return max(deadline,stamp+dt.timedelta(minutes=5))+dt.timedelta(seconds=10)
        except (ValueError,TypeError,OverflowError):pass
    # Unknown Retry-After: conservative 24-hour pause.
    return stamp+dt.timedelta(hours=24)
def load(path):
    if not path.exists():return {}
    doc=json.loads(path.read_text())
    if doc.get("schema")!="aml339_http_pause_v1" or not isinstance(doc.get("hosts"),dict):raise ValueError("Invalid cooldown ledger")
    for host,record in doc["hosts"].items():
        if not host or "/" in host or not isinstance(record,dict):raise ValueError("Invalid cooldown entry")
        parse_time(record["until"])
    return doc["hosts"]
def merge(prior,receipts,stamp):
    result={h:r for h,r in prior.items() if parse_time(r["until"])>stamp}
    for entries in receipts:
        for h,r in entries.items():
            if parse_time(r["until"])>stamp and (h not in result or parse_time(r["until"])>parse_time(result[h]["until"])):
                result[h]=r
    return result
def save(path,hosts):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":hosts},sort_keys=True,indent=2)+"\n")
    tmp.replace(path)
def is_workday(host):
    host=str(host).lower()
    return host=="myworkdayjobs.com" or host.endswith(".myworkdayjobs.com")

def workday_pause_until(records,stamp):
    ends=[parse_time(r["until"]) for host,r in records.items()
          if is_workday(host) and r.get("status") in (429,503) and parse_time(r["until"])>stamp]
    return max(ends,default=None)

def is_greenhouse(host):
    host=str(host).lower()
    return host=="greenhouse.io" or host.endswith(".greenhouse.io")

def greenhouse_pause_until(records,stamp):
    return max((parse_time(r["until"]) for host,r in records.items()
                if is_greenhouse(host) and r.get("status") in (429,503) and parse_time(r["until"])>stamp),default=None)


class GreenhouseTelemetry:
    """Count allowed opener invocations, not packets or guaranteed HTTP transactions.

    Raw URLs are used only for in-memory exact-repeat detection and are never
    emitted. No requests, credentials, response bodies or headers are added.
    """
    def __init__(self):
        self.attempts=Counter()
        self.outcomes=Counter()
        self.seen=set()
        self.repeated=0
    @staticmethod
    def category(raw):
        u=urlsplit(raw)
        path=u.path.rstrip("/")
        if path=="/robots.txt":return "robots"
        if re.fullmatch(r"/v1/boards/[^/]+/jobs",path):
            content=parse_qs(u.query).get("content",[])
            return "api_listing_with_content" if content==["true"] else "api_listing_without_content"
        if re.fullmatch(r"/v1/boards/[^/]+/jobs/\d+",path):return "api_job_detail"
        if re.search(r"/jobs/\d+$",path):return "job_html"
        if re.fullmatch(r"/[^/]+",path):return "board_html"
        return "other"
    def start(self,raw,method):
        key=(method,raw)
        self.attempts[self.category(raw)]+=1
        if key in self.seen:self.repeated+=1
        self.seen.add(key)
    def finish(self,outcome):
        self.outcomes[outcome]+=1
    def report(self,source):
        return {"schema":"aml339_greenhouse_request_telemetry_v1",
                "source_id":source,"opener_attempts":sum(self.attempts.values()),
                "by_category":dict(sorted(self.attempts.items())),
                "by_outcome":dict(sorted(self.outcomes.items())),
                "exact_repeat_attempts":self.repeated,
                "distinct_method_urls":len(self.seen),
                "basis":"allowed urllib opener invocations; redirect nesting and library internals can affect wire-level counts"}

class PausedHost(RuntimeError):pass
class Guard:
    def __init__(self,prior,out,allowed_workday=None,allowed_greenhouse=None):
        self.prior=prior;self.out=out;self.new={}
        self.allowed_workday=allowed_workday
        self.last_workday_request=None
        self.allowed_greenhouse=allowed_greenhouse
        self.last_greenhouse_request=None
        self.greenhouse_telemetry=GreenhouseTelemetry()
    def request(self,original,url,*args,_pace=False,**kw):
        raw=url.full_url if hasattr(url,"full_url") else str(url)
        host=(urlsplit(raw).hostname or "").lower()
        stamp=now()
        if is_workday(host):
            end=max(filter(None,(workday_pause_until(self.prior,stamp),
                                 workday_pause_until(self.new,stamp))),default=None)
            if end:raise PausedHost("Workday provider cooldown active until "+end.isoformat())
            if self.allowed_workday is not None and host not in self.allowed_workday:
                raise PausedHost("Workday scheduled deferred: "+host)
        for h in (host,):
            entries=[x[h] for x in (self.prior,self.new) if h in x]
            if any(parse_time(r["until"])>stamp for r in entries):
                raise PausedHost("Provider cooldown active: "+h)
        if is_greenhouse(host):
            if greenhouse_pause_until(self.prior,stamp) or greenhouse_pause_until(self.new,stamp):
                raise PausedHost("Greenhouse provider family cooldown active")
            if self.allowed_greenhouse is not None and not self.allowed_greenhouse:
                raise PausedHost("Greenhouse scheduled deferred: "+host)
            if _pace and self.allowed_greenhouse is not None:
                current=time.monotonic()
                if self.last_greenhouse_request is not None:
                    time.sleep(max(0,2.0-(current-self.last_greenhouse_request)))
                self.last_greenhouse_request=time.monotonic()
        # Pace actual opener calls, not the outer urlopen wrapper.
        if _pace and is_workday(host) and self.allowed_workday is not None:
            current=time.monotonic()
            if self.last_workday_request is not None:
                time.sleep(max(0,0.75-(current-self.last_workday_request)))
            self.last_workday_request=time.monotonic()
        measured=bool(_pace and is_greenhouse(host) and self.allowed_greenhouse is True)
        if measured:
            method=url.get_method() if hasattr(url,"get_method") else ("POST" if kw.get("data") is not None or (args and args[0] is not None) else "GET")
            self.greenhouse_telemetry.start(raw,method)
        try:
            response=original(url,*args,**kw)
            if measured:self.greenhouse_telemetry.finish("returned")
            return response
        except HTTPError as e:
            if measured:self.greenhouse_telemetry.finish("http_"+str(e.code))
            if e.code==429 or (e.code==503 and e.headers and e.headers.get("Retry-After")):
                final=(urlsplit(e.url).hostname or host).lower()
                end=until_from(e.headers,stamp)
                for h in {host,final}-{""}:
                    record={"until":end.isoformat(),"status":e.code}
                    if h not in self.new or parse_time(self.new[h]["until"])<end:self.new[h]=record
                save(self.out,self.new)
                # Do not let a generic HTTP client immediately retry 429.
                raise PausedHost("HTTP "+str(e.code)+"; provider paused until "+end.isoformat()) from e
            raise
        except Exception:
            if measured:self.greenhouse_telemetry.finish("exception")
            raise
def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="mode",required=True)
    run=sub.add_parser("run");run.add_argument("--prior",type=Path,required=True);run.add_argument("--receipt",type=Path,required=True);run.add_argument("script");run.add_argument("args",nargs=argparse.REMAINDER)
    combine=sub.add_parser("merge");combine.add_argument("--prior",type=Path,required=True);combine.add_argument("--receipts",type=Path,required=True);combine.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.mode=="merge":
        save(a.out,merge(load(a.prior),[load(x) for x in a.receipts.rglob("http_pause_*.json")],now()));return
    if not a.prior.is_file():raise ValueError("Missing cooldown snapshot")
    # Explicit reviewed access denial is not a timed cooldown. Do not retry
    # this enrolled source or allow it to produce a fresh candidate receipt.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from source_access_review import HOLDS as access_holds
    if a.args.count("--source")==1 and a.args.index("--source")+1<len(a.args):
        held=a.args[a.args.index("--source")+1]
        if held in access_holds:
            if Path(a.script).name!="live_batch50_probe.py" or held!="bigbank":
                raise ValueError("Unexpected held source worker")
            save(a.receipt,{})
            print("SOURCE_ACCESS_REVIEW_REQUIRED",held,flush=True)
            return
    # Historical diagnostics must not bypass the production Workday hold.
    # Without a reviewed per-source plan no Workday host is authorized.
    allowed=set()
    if os.environ.get("AML339_WORKDAY_PLAN_REQUIRED")=="1":
        plan=json.loads(a.prior.with_name("workday_plan.json").read_text())
        if plan.get("schema")!="aml339_workday_plan_v1" or not isinstance(plan.get("allowed_hosts"),list):
            raise ValueError("Missing or invalid production Workday plan")
        hosts=set(plan["allowed_hosts"])
        selected=plan.get("allowed_sources")
        if (len(hosts)>4 or len(hosts)!=len(plan["allowed_hosts"]) or any(not is_workday(h) for h in hosts)
            or not isinstance(selected,dict) or set(selected.values())!=hosts or len(selected)!=len(hosts)):
            raise ValueError("Invalid Workday budget")
        if a.args.count("--source")!=1 or a.args.index("--source")+1>=len(a.args):
            raise ValueError("Production guard requires an exact source ID")
        source=a.args[a.args.index("--source")+1]
        allowed={selected[source]} if source in selected else set()
    gh_allowed=None
    if os.environ.get("AML339_GREENHOUSE_PLAN_REQUIRED")=="1":
        plan=json.loads(a.prior.with_name("greenhouse_plan.json").read_text())
        selected=plan.get("allowed_sources")
        hosts=plan.get("source_hosts")
        if (plan.get("schema")!="aml339_greenhouse_plan_v1" or not isinstance(selected,list)
            or len(selected)>1 or not isinstance(hosts,dict)
            or not set(selected)<=set(hosts) or any(not is_greenhouse(h) for h in hosts.values())
            or plan.get("provider_pause_until") and selected):
            raise ValueError("Invalid Greenhouse reservation")
        if a.args.count("--source")!=1 or a.args.index("--source")+1>=len(a.args):
            raise ValueError("Greenhouse guard requires exact source ID")
        source=a.args[a.args.index("--source")+1]
        gh_allowed=source in selected
        qualifications=plan.get("qualification_only_sources",[])
        reviewed_qualifications={"nasdaq":("boards-api.greenhouse.io","live_nasdaq_migration.py","migration_nasdaq.json"),
                                 "noah-greenhouse-qualification":("boards-api.eu.greenhouse.io","live_noah_qualification.py","qualification_noah.json")}
        expected=sorted(set(hosts)&set(reviewed_qualifications))
        if qualifications!=expected or any(hosts[sid]!=reviewed_qualifications[sid][0] for sid in expected):
            raise ValueError("Invalid qualification-only reservation inventory")
        if source in reviewed_qualifications:
            _,script_name,output_name=reviewed_qualifications[source]
            if (source not in qualifications or Path(a.script).name!=script_name
                or a.args.count("--out")!=1 or a.args.index("--out")+1>=len(a.args)
                or Path(a.args[a.args.index("--out")+1]).name!=output_name or allowed):
                raise ValueError("Qualification-only source cannot supply production evidence")
            if source=="noah-greenhouse-qualification" and (a.args.count("--plan")!=1
                or a.args.index("--plan")+1>=len(a.args)
                or Path(a.args[a.args.index("--plan")+1]).resolve()!=a.prior.with_name("greenhouse_plan.json").resolve()):
                raise ValueError("Noah qualification requires the same durable reservation plan")
        deferred=plan.get("deferred_sources")
        if (not isinstance(deferred,dict) or set(deferred)!=set(hosts)-set(selected)
            or any(v not in ("greenhouse_provider_cooldown","greenhouse_scheduled_deferred") for v in deferred.values())):
            raise ValueError("Invalid Greenhouse deferred inventory")
        if source in deferred:
            # This is a reservation receipt, not a fetched source report.
            save(a.receipt,{})
            if source in ("n26","bvnk","transfergo"):
                if a.args.count("--out")!=1:raise ValueError("Missing output path")
                out=Path(a.args[a.args.index("--out")+1])
                doc={"mode":"READ_ONLY_ISOLATED_NO_PRODUCTION_DATA","total_configured_sources":339,
                     "checked_at_utc":now().isoformat(),"sources_requested":[source],
                     "sources":[{"source_id":source,"state":"scheduled_deferred","list_complete":False,
                                 "total_listed":None,"relevant_leads":None,"audited":[],
                                 "unverified_in_scope":0,"errors":[],"greenhouse_deferral":deferred[source],
                                 "plan_created_at":plan["created_at"]}]}
                out.write_text(json.dumps(doc,indent=2)+"\n")
            print("GREENHOUSE_RESERVATION_DEFERRED",source,deferred[source],flush=True)
            return
    # runpy.run_path(file) does not install the file's directory on sys.path.
    # Resolve our checked-in sibling even in a clean publication environment.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from promoted_daily_schedule import HOSTS as promoted_hosts, validate as validate_promoted
    if a.args.count("--source")==1 and a.args.index("--source")+1<len(a.args):
        source=a.args[a.args.index("--source")+1]
        if source in promoted_hosts and ("--production" in a.args or os.environ.get("AML339_PROMOTED_PLAN_REQUIRED")=="1"):
            plan=json.loads(a.prior.with_name("promoted_plan.json").read_text())
            deferred=validate_promoted(plan,load(a.prior),now(),os.environ.get("GITHUB_RUN_ID"))
            if source in deferred:
                save(a.receipt,{})
                print("PROMOTED_RESERVATION_DEFERRED",source,deferred[source],flush=True)
                return
    guard=Guard(load(a.prior),a.receipt,allowed,gh_allowed)
    save(a.receipt,{})
    original=ur.urlopen
    ur.urlopen=lambda url,*args,**kw:guard.request(original,url,*args,**kw)
    # Also cover explicit build_opener/open calls and redirect targets.
    original_open=ur.OpenerDirector.open
    def guarded_open(self,url,*args,**kw):
        return guard.request(lambda u,*aa,**kk:original_open(self,u,*aa,**kk),url,*args,_pace=True,**kw)
    ur.OpenerDirector.open=guarded_open
    # urllib's redirect handler invokes parent.open; redirected hosts are checked too.
    script=Path(a.script).resolve()
    sys.path.insert(0,str(script.parent));sys.argv=[str(script),*a.args]
    try:
        runpy.run_path(str(script),run_name="__main__")
    finally:
        if gh_allowed is True:
            print("AML339_GREENHOUSE_TRAFFIC",json.dumps(guard.greenhouse_telemetry.report(source),sort_keys=True),flush=True)
if __name__=="__main__":main()
