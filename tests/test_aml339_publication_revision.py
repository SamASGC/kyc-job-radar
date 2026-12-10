import subprocess
import tempfile
import unittest
from pathlib import Path
from scripts.aml339_publication_revision import assert_compatible

class PublicationRevisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.git("init","-q")
        self.git("config","user.email","test@example.org")
        self.git("config","user.name","test")
        self.write("experiments/aml339/external_live_registry.json","old registry")
        self.write("data/aml339_main18_state.json","old history")
        self.write("public/aml339/desktop.json","old report")
        self.sha=self.commit()
    def git(self,*args):
        return subprocess.check_output(["git",*args],cwd=self.root,text=True,stderr=subprocess.STDOUT).strip()
    def write(self,path,body):
        p=self.root/path
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(body)
    def commit(self):
        self.git("add",".")
        self.git("commit","-qm","fixture")
        return self.git("rev-parse","HEAD")
    def test_new_history_is_compatible_and_not_overwritten(self):
        self.write("data/aml339_main18_state.json","new history")
        self.write("public/aml339/desktop.json","new report")
        self.commit()
        assert_compatible(self.sha,self.root)
        self.assertEqual((self.root/"data/aml339_main18_state.json").read_text(),"new history")
    def test_registry_change_rejects_stale_scan(self):
        self.write("experiments/aml339/external_live_registry.json","different registry")
        self.commit()
        with self.assertRaisesRegex(ValueError,"Scan contract changed"):
            assert_compatible(self.sha,self.root)
    def test_parser_change_rejects_stale_scan(self):
        self.write("experiments/aml339/live_external_generic.py","different parser")
        self.commit()
        with self.assertRaisesRegex(ValueError,"Scan contract changed"):
            assert_compatible(self.sha,self.root)
    def test_invalid_revision_rejected(self):
        with self.assertRaises(ValueError):
            assert_compatible("main",self.root)
    def test_workflow_uses_latest_history_and_no_rebase(self):
        w=Path(".github/workflows/aml339_main18.yml").read_text()
        publish=w.split("\n  publish:\n",1)[1]
        self.assertIn("ref: main, fetch-depth: 0",publish)
        self.assertIn("scripts/aml339_publication_revision.py",publish)
        self.assertNotIn("git pull --rebase",publish)
        self.assertIn("git push origin HEAD:main",publish)
        self.assertLess(publish.index("Confirm scan contract"),publish.index("Validate existing state"))
