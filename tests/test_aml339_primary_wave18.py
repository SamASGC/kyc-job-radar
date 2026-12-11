"""Independent SMS public role-card inventory regression, no employer requests."""
import ast
import json
import re
import unittest
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from scripts.aml339_source_manifest import CORE,OPTIONAL

FILE=Path("experiments/aml339/live_external_generic.py")
# The reviewed helper is isolated from original-archive-only dependencies.
tree=ast.parse(FILE.read_text())
helper=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="sms_visible_inventory")
ns={"re":re,"urlsplit":urlsplit,"urljoin":urljoin}
exec(compile(ast.Module(body=[helper],type_ignores=[]),str(FILE),"exec"),ns)
inventory=ns["sms_visible_inventory"]
ROOT="https://sms.com.mt/careers/"
PATTERN=r"^/(?:careers/)?[a-z0-9]+(?:-[a-z0-9]+)+/?$"

def card(title,path):
    return f'<h1>{title}</h1><a href="{path}">Learn More</a>'

def board(cards):
    return "<h1>Job Opportunities</h1>"+cards+"<h2>Why Work With Us</h2>"

class SMSInventoryTests(unittest.TestCase):
    def test_exact_mixed_routes(self):
        html=board(card("Digital Marketing Executive","/digital-marketing-executive/")+card("Compliance Executive","/careers/compliance-executive/"))
        self.assertEqual(inventory(html,ROOT,PATTERN),{"/digital-marketing-executive","/careers/compliance-executive"})
    def test_missing_card_link(self):
        with self.assertRaises(ValueError):inventory(board("<h1>Compliance Executive</h1>"),ROOT,PATTERN)
    def test_off_origin(self):
        with self.assertRaises(ValueError):inventory(board(card("Compliance Executive","https://other.invalid/careers/compliance-executive/")),ROOT,PATTERN)
    def test_duplicate_identity(self):
        with self.assertRaises(ValueError):inventory(board(card("Role One","/careers/role-one/")+card("Role Two","/careers/role-one/")),ROOT,PATTERN)
    def test_hidden_link_not_counted(self):
        with self.assertRaises(ValueError):inventory(board('<h1>Compliance Executive</h1><script><a href="/careers/compliance-executive/">Learn More</a></script>'),ROOT,PATTERN)
    def test_ambiguous_link(self):
        with self.assertRaises(ValueError):inventory(board(card("Role One","/careers/role-one/")+'<a href="/careers/role-two/">Learn More</a>'),ROOT,PATTERN)
    def test_missing_section_end(self):
        with self.assertRaises(ValueError):inventory("<h1>Job Opportunities</h1>"+card("Role One","/role-one/"),ROOT,PATTERN)
    def test_query_link_rejected(self):
        with self.assertRaises(ValueError):inventory(board(card("Role One","/role-one/?id=123")),ROOT,PATTERN)
    def test_exact_admission_receipt_and_distinct_source(self):
        rows=json.loads(Path("experiments/aml339/external_live_registry.json").read_text())["sources"]
        registry={r["id"]:r for r in rows}
        self.assertEqual(len(rows),len(registry))
        row=registry["external-sms-group"]
        self.assertEqual(row["route"],["site_jobs","sms.com.mt",PATTERN])
        self.assertEqual(row["job_pattern"],PATTERN)
        self.assertEqual(row["careers_url"],ROOT)
        self.assertEqual(row["audit_run"],48688288312)
        self.assertEqual(row["audit_artifact"],16474537979)
        self.assertIn("external-sms-group",OPTIONAL)
        self.assertNotIn("external-sms-group-mt",OPTIONAL)
        self.assertLessEqual(len(CORE+OPTIONAL),400)
