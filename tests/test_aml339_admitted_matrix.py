import datetime as dt
import copy
import unittest
from unittest.mock import patch
from scripts.aml339_admitted_matrix import build,select_workers,MAX_ACTIVE_PRODUCTION_WORKERS,MAX_ACTIVE_MATRIX_JOBS
from scripts.aml339_source_manifest import DYNAMIC_LIVE
from scripts.aml339_scan_cadence import admission_receipt,SCHEMA
from scripts.aml339_greenhouse_schedule import inventory,make_plan
from scripts.aml339_workday_schedule import inventory as workday_inventory,make_plan as make_wd_plan
from promoted_daily_schedule import decide as decide_daily,HOSTS,SCHEMA as DAILY_SCHEMA
from external_live_registry import matrix

NOW=dt.datetime(2026,12,16,1,0,tzinfo=dt.timezone.utc)
RUN="123456"
def fixture():
    t=NOW-dt.timedelta(seconds=5)
    prior_state={"schema":SCHEMA,"last_started_at":(t-dt.timedelta(hours=2)).isoformat(),"last_run_id":"123455",
                 "last_payabl_started_at":(t-dt.timedelta(days=2)).isoformat()}
    nxt=dict(prior_state,last_run_id=RUN,last_started_at=t.isoformat())
    d={"due":True,"payabl_due":False,"checked_at":t.isoformat(),"next_allowed_at":(t-dt.timedelta(hours=1)).isoformat(),"run_id":RUN}
    admission=admission_receipt("workflow_dispatch","",d,prior_state,nxt)
    gh,gn=make_plan(inventory(),{"schema":"aml339_greenhouse_schedule_v1","last_reserved":{},"next_slot":0},{},t+dt.timedelta(seconds=1))
    wd,wn=make_wd_plan(workday_inventory(),{"schema":"aml339_workday_schedule_v1","last_reserved":{},"last_source_reserved":{}},{},t+dt.timedelta(seconds=2),direct_polling_enabled=False)
    daily,dn=decide_daily({"schema":DAILY_SCHEMA,"last_reserved":{x:(t-dt.timedelta(hours=1)).isoformat() for x in HOSTS}},{},t+dt.timedelta(seconds=3),RUN)
    return dict(gh=gh,wd=wd,daily=daily,prior={},admission=admission,state=nxt,gh_next=gn,wd_next=wn,daily_next=dn,event="workflow_dispatch",schedule="",run_id=RUN,now=NOW)

class AdmittedMatrixTests(unittest.TestCase):
    def test_real_inventory_exact_deferrals_without_artifacts(self):
        x=fixture();r=build(**x)
        omitted=set(r["omitted"]);active={a["source"] for a in r["matrix"]["include"]}
        self.assertEqual(active|omitted,set(DYNAMIC_LIVE))
        self.assertFalse(active&omitted)
        self.assertGreater(len(omitted),90)
        self.assertTrue(set(HOSTS)<=omitted)
        self.assertEqual(r["omitted"]["nasdaq"],"workday_scheduled_deferred")
        self.assertFalse(r["qualification_only_active"])
        self.assertEqual(r["active_matrix_jobs"],len(active))
        self.assertEqual(r["configured_external"],len(DYNAMIC_LIVE))

    def test_nasdaq_selected_still_only_qualification_and_noah_single_worker(self):
        x=fixture()
        for sid in ("nasdaq","noah-greenhouse-qualification"):
            y=copy.deepcopy(x)
            plan=y["gh"];old=plan["allowed_sources"][0];plan["allowed_sources"]=[sid]
            plan["deferred_sources"][old]="greenhouse_scheduled_deferred"
            del plan["deferred_sources"][sid]
            y["gh_next"]["last_reserved"]={sid:plan["created_at"]}
            r=build(**y)
            self.assertEqual(r["qualification_only_active"],[sid])
            self.assertEqual(r["active_matrix_jobs"],r["active_production_workers"]+1)
            self.assertEqual(sum(a["source"]==sid for a in r["matrix"]["include"]),1)
            self.assertNotIn(sid,r["omitted"])

    def test_invalid_plans_and_wrong_ledger_rejected(self):
        for change in (
            lambda x:x["gh_next"]["last_reserved"].clear(),
            lambda x:x["gh"]["deferred_sources"].pop(next(iter(x["gh"]["deferred_sources"]))),
            lambda x:x["wd"].update(direct_polling_enabled=True),
            lambda x:x["wd"]["source_hosts"].pop(next(iter(x["wd"]["source_hosts"]))),
            lambda x:x["daily"].update(run_id="999"),
            lambda x:x["daily_next"]["last_reserved"].clear(),
            lambda x:x.update(run_id="999"),
            lambda x:x.update(event="schedule"),
            lambda x:x["gh"].update(minimum_request_spacing_seconds=0)):
            y=fixture();change(y)
            with self.assertRaises((ValueError,KeyError)):build(**y)
    def test_family_pause_deferred_and_daily_cooldown(self):
        x=fixture()
        x["prior"]={"boards-api.greenhouse.io":{"until":(NOW+dt.timedelta(hours=2)).isoformat(),"status":429},
                    "careers.eeze.com":{"until":(NOW+dt.timedelta(hours=2)).isoformat(),"status":429}}
        t=dt.datetime.fromisoformat(x["gh"]["created_at"])
        x["gh"],x["gh_next"]=make_plan(inventory(),{"schema":"aml339_greenhouse_schedule_v1","last_reserved":{},"next_slot":1},x["prior"],t)
        d=x["daily"]
        x["daily"],x["daily_next"]=decide_daily({"schema":DAILY_SCHEMA,"last_reserved":d["previous_reserved"]},x["prior"],dt.datetime.fromisoformat(d["created_at"]),RUN)
        r=build(**x)
        self.assertEqual(r["omitted"]["external-eeze"],"promoted_provider_cooldown")
        self.assertIn("greenhouse_provider_cooldown",r["omitted"].values())
        self.assertFalse(r["qualification_only_active"])
    def test_capacity_expansion_and_overflow_are_not_silent_deferrals(self):
        x=fixture();r=build(**x);base=matrix(qualification_plan=x["gh"])["include"]
        extra=[{"source":f"synthetic-future-{i}","driver":"generic"} for i in range(89)]
        q=select_workers(base+extra,set(DYNAMIC_LIVE)|{a["source"] for a in extra},x["gh"]["deferred_sources"],x["wd"]["deferred_sources"],x["daily"]["deferred_sources"],x["gh"]["qualification_only_sources"],x["gh"]["allowed_sources"])
        self.assertEqual(q["configured_external"],len(DYNAMIC_LIVE)+89)
        self.assertEqual(q["active_matrix_jobs"],r["active_matrix_jobs"]+89)
        self.assertLessEqual(q["active_matrix_jobs"],MAX_ACTIVE_MATRIX_JOBS)
        rows=[{"source":f"synthetic-overflow-{i}","driver":"generic"} for i in range(MAX_ACTIVE_PRODUCTION_WORKERS+1)]
        with self.assertRaisesRegex(ValueError,"oversized"):
            select_workers(rows,[r["source"] for r in rows],{},{},{},[],[])
    def test_no_unknown_or_duplicate_matrix_id(self):
        rows=[{"source":"x1","driver":"generic"}]
        for invalid,dyn in ((rows+rows,{"x1"}),(rows,{"x1","x2"}),(rows,{"x2"})):
            with self.assertRaises(ValueError):select_workers(invalid,dyn,{},{},{},[],[])
    def test_production_workflow_validates_before_reservation_and_again_before_publish(self):
        from pathlib import Path
        w=Path(".github/workflows/aml339_main18.yml").read_text()
        self.assertLess(w.index("aml339_admitted_matrix.py --plan-dir cooldown"),w.index("git commit -m \"aml339: reserve guarded scan"))
        self.assertIn('aml339_admitted_matrix.py --plan-dir "$RUNNER_TEMP/aml339-cooldown" --verify-existing',w)
        self.assertIn("aml339_admitted_matrix.py --plan-dir source-plan --verify-existing",w)
        self.assertIn("needs.prepare_external.result == 'success'",w)
        self.assertIn("max-parallel: 6",w)
