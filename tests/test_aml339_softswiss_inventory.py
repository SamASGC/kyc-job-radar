import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"experiments"/"aml339"))
from softswiss_inventory import ROOT,inventory,parse_page
def page(total,ids,nxt=None):
    html=f"<h2>{total} Open Vacancies</h2>"
    html+="".join(f'<a href="/vacancies/role-{i}/">Role {i} View details</a>' for i in ids)
    if nxt:html+=f'<a href="{nxt}">Next Page</a>'
    return html
P2=ROOT+"?pages=2"
P3=ROOT+"?pages=3"
class SoftswissInventoryTests(unittest.TestCase):
    def complete(self):
        return {ROOT:page(13,range(1,7),P2),P2:page(13,range(7,13),P3),P3:page(13,[13])}
    def test_exact_complete(self):
        self.assertEqual(inventory(self.complete().__getitem__)["advertised"],13)
    def test_missing_page(self):
        with self.assertRaises(ValueError):parse_page(page(13,range(1,7)),ROOT,1)
    def test_duplicate(self):
        pages=self.complete();pages[P2]=page(13,range(6,12),P3)
        with self.assertRaises(ValueError):inventory(pages.__getitem__)
    def test_changed_count(self):
        pages=self.complete();pages[P2]=page(14,range(7,13),P3)
        with self.assertRaises(ValueError):inventory(pages.__getitem__)
    def test_off_origin(self):
        with self.assertRaises(ValueError):parse_page(page(13,range(1,7),"https://example.com/vacancies/?pages=2"),ROOT,1)
    def test_skipped_page(self):
        with self.assertRaises(ValueError):parse_page(page(13,range(1,7),P3),ROOT,1)
    def test_extra_final(self):
        with self.assertRaises(ValueError):parse_page(page(13,[13,14]),P3,3)
    def test_hidden_not_counted(self):
        with self.assertRaises(ValueError):parse_page("<script>6 Open Vacancies</script>"+page(6,range(1,6)),ROOT,1)
    def test_first_page_changes_same_total(self):
        pages=self.complete();hits=0
        def fetch(url):
            nonlocal hits
            if url==ROOT:
                hits+=1
                if hits>1:return page(13,range(2,8),P2)
            return pages[url]
        with self.assertRaises(ValueError):inventory(fetch)
    def test_35_33_mismatch(self):
        pages={ROOT:page(35,range(1,7),P2),P2:page(33,range(7,13),P3)}
        with self.assertRaises(ValueError):inventory(pages.__getitem__)
    def test_cardinality_diagnostic(self):
        with self.assertRaisesRegex(ValueError,r"page=1, expected=6, observed=5, advertised=13"):
            parse_page(page(13,range(1,6),P2),ROOT,1)
    def test_count_change_diagnostic(self):
        pages=self.complete();pages[P2]=page(14,range(7,13),P3)
        with self.assertRaisesRegex(ValueError,r"page=2, initial=13, observed=14"):
            inventory(pages.__getitem__)
