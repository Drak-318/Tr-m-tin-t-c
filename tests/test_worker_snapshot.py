import unittest
from scripts.pdf_worker import merge

class TestWorkerSnapshot(unittest.TestCase):
    before=dict(status="pending",attempts=1,sources=["first"],updated_at="2026-12-23T01:00:00+00:00")
    def test_only_timestamp(self):
        later="2026-12-23T02:00:00+00:00"
        q={"items":{"r":dict(self.before,updated_at=later,last_discovered_at=later)}}
        self.assertEqual(merge(q,{"r":[self.before,dict(self.before,attempts=2)]}),1)
        self.assertEqual(q["items"]["r"]["updated_at"],later)
        self.assertEqual(q["items"]["r"]["last_discovered_at"],later)
        self.assertEqual(q["items"]["r"]["attempts"],2)

    def test_no_overwrite_of_new_evidence(self):
        for fields in [dict(sources=["second"]),dict(attempts=2),dict(status="delivered"),dict(previous_link="other")]:
            current=dict(self.before,**fields)
            q={"items":{"r":current}}
            self.assertEqual(merge(q,{"r":[self.before,dict(self.before,status="ready")]}),0)
            self.assertIs(q["items"]["r"],current)
