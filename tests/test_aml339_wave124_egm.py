import unittest
from experiments.aml339.live_wave124_egm_qualification import BASE,ROLES,permitted,visible_inventory

def fixture():
    return "<h2>Current Open Roles</h2>"+"".join('<a href="'+p+'">Apply now</a>' for p in sorted(ROLES))

class EgmQualificationTests(unittest.TestCase):
    def test_exact_card_inventory_and_responsive_duplicates(self):
        self.assertEqual(visible_inventory(fixture()+fixture()),ROLES)
    def test_missing_unknown_and_paginated_cards_fail_closed(self):
        for html in (fixture().replace("Apply now","Read more",1),fixture()+'<a href="/careers/new-role">Apply now</a>',fixture()+'<a href="?page=2">Next</a>',fixture().replace("Current Open Roles","General applications")):
            with self.assertRaises(ValueError):visible_inventory(html)
    def test_no_scope_expansion_or_submissions(self):
        for p in ROLES|{"/robots.txt","/careers"}:
            self.assertTrue(permitted(BASE+p))
            self.assertFalse(permitted(BASE+p,"POST"))
            self.assertFalse(permitted(BASE+p+"?page=2"))
        self.assertFalse(permitted("https://other.example/careers"))
        self.assertFalse(permitted(BASE+"/careers/other"))
    def test_valueless_rel_attribute_does_not_break_inventory(self):
        self.assertEqual(visible_inventory(fixture().replace("<a href=","<a rel href=")),ROLES)
