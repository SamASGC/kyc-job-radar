import unittest
from experiments.aml339.live_wave119_sipay_qualification import BASE,permitted

class SipayQualificationScopeTests(unittest.TestCase):
    def test_exact_board_and_robots(self):
        for path in ("/robots.txt","/embed/jobs","/embed/job_posting/aml-analyst-123","/embed/apply/aml-analyst-123"):
            self.assertTrue(permitted(BASE+path))
    def test_generic_application_never_accepted(self):
        self.assertFalse(permitted(BASE+"/embed/apply"))
        self.assertFalse(permitted(BASE+"/embed/job_posting/talent-pool"))
    def test_non_get_and_cross_host_rejected(self):
        self.assertFalse(permitted(BASE+"/embed/jobs","POST"))
        self.assertFalse(permitted("https://other.factorial.es/embed/jobs"))
        self.assertFalse(permitted("https://sipay-plus-sl.factorial.es.evil.example/embed/jobs"))
    def test_query_fragment_and_credentials_rejected(self):
        for url in (BASE+"/embed/jobs?page=2",BASE+"/embed/jobs#vacancies","https://user@sipay-plus-sl.factorial.es/embed/jobs"):
            self.assertFalse(permitted(url))
