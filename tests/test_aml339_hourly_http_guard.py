import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from hourly_http_guard import Guard,PausedHost,load,save,merge,until_from
UTC=dt.timezone.utc
STAMP=dt.datetime(2026,11,24,20,0,tzinfo=UTC)
class HourlyHTTPGuardTests(unittest.TestCase):
    def test_retry_after_seconds_http_date_and_unknown(self):
        self.assertEqual(until_from({"Retry-After":"63364"},STAMP),STAMP+dt.timedelta(seconds=63374))
        self.assertEqual(until_from({"Retry-After":"Wed, 25 Nov 2026 10:00:00 GMT"},STAMP),dt.datetime(2026,11,25,10,0,10,tzinfo=UTC))
        self.assertEqual(until_from({},STAMP),STAMP+dt.timedelta(hours=24))
    def test_no_second_request_and_persistent_pause(self):
        with tempfile.TemporaryDirectory() as tmp,patch("hourly_http_guard.now",return_value=STAMP):
            out=Path(tmp)/"receipt.json";g=Guard({},out);calls=[]
            def blocked(url,*a,**kw):
                calls.append(url)
                raise HTTPError(url,429,"rate limited",{"Retry-After":"7200"},None)
            for _ in range(2):
                with self.assertRaises(PausedHost):g.request(blocked,"https://example.com/jobs")
            self.assertEqual(len(calls),1)
            saved=load(out)
            self.assertEqual(saved["example.com"]["until"],(STAMP+dt.timedelta(seconds=7210)).isoformat())
            g2=Guard(saved,out)
            with self.assertRaises(PausedHost):g2.request(blocked,"https://example.com/next")
            self.assertEqual(len(calls),1)
            self.assertEqual(g2.request(lambda url:"ok","https://different.example/jobs"),"ok")
    def test_cli_without_plan_does_not_contact_workday(self):
        import json, os, subprocess, sys
        guard=Path("experiments/aml339/hourly_http_guard.py").resolve()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            prior=root/"prior.json"
            prior.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            script=root/"probe.py"
            script.write_text(
                "import urllib.request\n"
                "for host in ('myworkdayjobs.com','example.wd1.myworkdayjobs.com'):\n"
                "    try: urllib.request.urlopen('https://'+host+'/jobs')\n"
                "    except RuntimeError as exc: assert 'Workday scheduled deferred' in str(exc)\n"
                "    else: raise AssertionError('Workday request escaped hold')\n"
                "assert urllib.request.urlopen('https://example.org/jobs')=='mocked response'\n"
            )
            # No real network even if the guard regresses.
            harness=(
                "import runpy,sys,urllib.request as ur\n"
                "def mocked(url,*a,**kw):\n"
                "    assert str(url)=='https://example.org/jobs', 'Unexpected network request'\n"
                "    return 'mocked response'\n"
                "ur.urlopen=mocked\n"
                "sys.argv=sys.argv[1:]\n"
                "runpy.run_path(sys.argv[0],run_name='__main__')\n"
            )
            env=dict(os.environ)
            env.pop("AML339_WORKDAY_PLAN_REQUIRED",None)
            env.pop("AML339_GREENHOUSE_PLAN_REQUIRED",None)
            # Reproduce the actual production subprocess, not CI-only paths.
            env.pop("PYTHONPATH",None)
            env.pop("AML339_PROMOTED_PLAN_REQUIRED",None)
            result=subprocess.run([sys.executable,"-c",harness,str(guard),"run",
                "--prior",str(prior),"--receipt",str(root/"receipt.json"),str(script)],
                env=env,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_clean_runpy_promoted_plan_remains_mandatory(self):
        import json, os, subprocess, sys
        guard=Path("experiments/aml339/hourly_http_guard.py").resolve()
        from promoted_daily_schedule import decide, HOSTS, SCHEMA
        now=dt.datetime.now(UTC)
        state={"schema":SCHEMA,"last_reserved":{s:now.isoformat() for s in HOSTS}}
        plan,_=decide(state,{},now,"123")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            prior=root/"prior.json"
            prior.write_text(json.dumps({"schema":"aml339_http_pause_v1","hosts":{}}))
            script=root/"probe.py"
            script.write_text("raise AssertionError('Promoted worker must not start')\n")
            harness="import sys,runpy; sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name='__main__')"
            env=dict(os.environ)
            for name in ("PYTHONPATH","AML339_WORKDAY_PLAN_REQUIRED","AML339_GREENHOUSE_PLAN_REQUIRED"):
                env.pop(name,None)
            env.update(AML339_PROMOTED_PLAN_REQUIRED="1",GITHUB_RUN_ID="123")
            args=[sys.executable,"-c",harness,str(guard),"run","--prior",str(prior),
                  "--receipt",str(root/"receipt.json"),str(script),"--source","external-vcfc"]
            missing=subprocess.run(args,env=env,cwd=root,capture_output=True,text=True,timeout=10)
            self.assertNotEqual(missing.returncode,0)
            self.assertIn("promoted_plan.json",missing.stderr)
            self.assertNotIn("ModuleNotFoundError",missing.stderr)
            self.assertFalse((root/"receipt.json").exists())
            (root/"promoted_plan.json").write_text(json.dumps(plan))
            deferred=subprocess.run(args,env=env,cwd=root,capture_output=True,text=True,timeout=10)
            self.assertEqual(deferred.returncode,0,deferred.stderr)
            self.assertIn("PROMOTED_RESERVATION_DEFERRED",deferred.stdout)
            self.assertEqual(load(root/"receipt.json"),{})
    def test_merge_keeps_longest_future_deadline(self):
        def rec(h):return {"until":(STAMP+dt.timedelta(hours=h)).isoformat(),"status":429}
        data=merge({"a":rec(4),"b":rec(-1)},[{"a":rec(2),"c":rec(3)},{"a":rec(6)}],STAMP)
        self.assertEqual(data,{"a":rec(6),"c":rec(3)})
    def test_workflow_schedules_and_cooldowns(self):
        s=Path(".github/workflows/aml339_main18.yml").read_text()
        self.assertIn('cron: "23 0-6,8-23 * * *"',s)
        self.assertIn('cron: "23 7 * * *"',s)
        self.assertIn('"$SOURCE" == "payabl" && "$PAYABL_DUE" != "true"',s)
        self.assertEqual(s.count('hourly_http_guard.py" run'),14)
        # One additional guarded branch, never a production candidate.
        noah=s.split('elif [[ "$DRIVER" == "qualification" && "$SOURCE" == "noah-greenhouse-qualification" ]]; then',1)[1].split("          else",1)[0]
        self.assertEqual(noah.count('hourly_http_guard.py" run'),1)
        self.assertIn('live_noah_qualification.py',noah)
        self.assertIn('--out qualification_noah.json',noah)
        self.assertNotIn('candidate_',noah)
        self.assertIn('aml339_admitted_matrix.py --plan-dir "$RUNNER_TEMP/aml339-cooldown" --verify-existing',s)
        self.assertIn('aml339_admitted_matrix.py --plan-dir source-plan --verify-existing',s)
        # Nasdaq uses an exclusive branch in the existing catalog worker,
        # not a new job or a second call for that employer.
        start=s.index('if [[ "$SOURCE" == "nasdaq" ]]; then')
        end=s.index('elif [[ "$DRIVER" == "next" ]]; then',start)
        branch=s[start:end]
        self.assertEqual(branch.count('hourly_http_guard.py" run'),1)
        self.assertIn('live_nasdaq_migration.py',branch)
        self.assertIn('--out migration_nasdaq.json',branch)
        self.assertNotIn('candidate_',branch)
        # Run the identical clean-environment suite before any provider
        # reservation is persisted or any worker may fetch.
        prepare=s[s.index("  prepare_cooldowns:"):s.index("  scan:")]
        preflight=prepare.index("unset PYTHONPATH; python -m unittest discover")
        self.assertLess(prepare.index("scan_cadence_next.json"),preflight)
        self.assertLess(preflight,prepare.index("promoted_daily_schedule.py --state"))
        self.assertLess(preflight,prepare.index("git push origin HEAD:main"))
        self.assertIn('python-version: "3.12"',prepare)
        self.assertIn("needs.persist_cooldowns.result == 'success'",s)
        self.assertIn("always() && needs.prepare_cooldowns.result == 'success'",s)
