"""Offline regression for the actual reviewed Teamtailor inventory function."""
import ast
import re
import unittest
from pathlib import Path
from urllib.parse import urljoin,urlsplit

def load_inventory():
    tree=ast.parse(Path("experiments/aml339/live_external_generic.py").read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="teamtailor_inventory")
    ns={"re":re,"urljoin":urljoin,"urlsplit":urlsplit}
    exec(compile(ast.Module(body=[fn],type_ignores=[]),"<reviewed inventory>","exec"),ns)
    return ns["teamtailor_inventory"]

inventory=load_inventory()
MAY="jobs.mayconsulting.es"
OTHER="careers.iute.com"

def board(label,count=2):
    return f"<h2>{count} {label}</h2><a href='/jobs/101-analyst'>Analyst</a>"
SITEMAP="<h2>Job openings</h2><a href='/jobs/101-analyst'>Analyst</a><a href='/jobs/102-specialist'>Specialist</a>"

class MayLocalizedInventoryTests(unittest.TestCase):
    def test_exact_spanish_count(self):
        keys,_=inventory(board("vacantes"),SITEMAP,MAY)
        self.assertEqual(keys,{"101","102"})
    def test_original_english_contract(self):
        for host in (MAY,OTHER):
            self.assertEqual(inventory(board("jobs"),SITEMAP,host)[0],{"101","102"})
    def test_other_employer_not_relaxed(self):
        with self.assertRaises(ValueError):inventory(board("vacantes"),SITEMAP,OTHER)
    def test_incomplete_or_conflicting_count_rejected(self):
        for page,sitemap in (
            (board("vacantes",3),SITEMAP),
            (board("vacantes")+ "<p>3 jobs</p>",SITEMAP),
            (board("vacantes"),SITEMAP.replace("Job openings","Unverified heading")),
            (board("vacantes"),SITEMAP.replace("102-specialist","101-analyst")),
            (board("vacantes").replace("101-analyst","999-unknown"),SITEMAP),
        ):
            with self.assertRaises(ValueError):inventory(page,sitemap,MAY)
