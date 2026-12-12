import unittest
from experiments.aml339.pagination_proof import START, prove

def page(n, total=2, count=3, ids=(), link=None):
    out=f"<p>{count} jobs found</p><p>Page {n} of {total}</p>"
    out+="".join(f'<a href="/en/jobs/{i}/role-{i}/">Role {i}</a>' for i in ids)
    if link:
        out+=f'<a rel="next" href="{link}">Next</a>'
    return out

NEXT=START+"?orderby=0&page=2&pagesize=20&radius=100"

class PaginationProofTests(unittest.TestCase):
    def test_exact_complete_listing(self):
        pages={START:page(1,ids=(1,2),link=NEXT), NEXT:page(2,ids=(3,))}
        result=prove(pages.__getitem__)
        self.assertTrue(result["inventory_complete"])
        self.assertEqual(result["unique_ids"],["1","2","3"])
        self.assertEqual(result["qualification"],"listing_only_not_enrolled")
    def test_no_guessing_js_only(self):
        with self.assertRaisesRegex(ValueError,"next-page hyperlink"):
            prove(lambda u:page(1,ids=(1,2))+"<button>Next</button>")
    def test_repeated_job_rejects(self):
        pages={START:page(1,ids=(1,2),link=NEXT),NEXT:page(2,ids=(2,3))}
        with self.assertRaisesRegex(ValueError,"Repeated identities"):
            prove(pages.__getitem__)
    def test_count_change_rejects(self):
        pages={START:page(1,ids=(1,2),link=NEXT),NEXT:page(2,count=4,ids=(3,))}
        with self.assertRaisesRegex(ValueError,"Declared inventory changed"):
            prove(pages.__getitem__)
    def test_partial_last_page_rejects(self):
        pages={START:page(1,count=4,ids=(1,2),link=NEXT),NEXT:page(2,count=4,ids=(3,))}
        with self.assertRaisesRegex(ValueError,"Final unique"):
            prove(pages.__getitem__)
    def test_cross_origin_rejects(self):
        with self.assertRaisesRegex(ValueError,"outside exact"):
            prove(lambda u:page(1,ids=(1,2),link="https://example.org/en/jobs/?page=2"))
    def test_policy_blocks_next_before_fetch(self):
        visited=[]
        def fetch(u):
            visited.append(u)
            return page(1,ids=(1,2),link=NEXT)
        with self.assertRaisesRegex(ValueError,"disallowed"):
            prove(fetch,lambda u:u==START)
        self.assertEqual(visited,[START])
    def test_skipped_page_rejects(self):
        with self.assertRaisesRegex(ValueError,"skips"):
            prove(lambda u:page(1,ids=(1,2),link=NEXT.replace("page=2","page=3")))
