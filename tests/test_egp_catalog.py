import unittest
from datetime import date
from unittest.mock import Mock
from scanner.egp_catalog import parse_rows,scan_catalog,API

class EGPTests(unittest.TestCase):
    def row(self,**fields):
        return dict({"title":"Thông tư số 168/2026/TT-BTC quy định về đấu thầu","docNo":"168/2026/TT-BTC","issueDate":"2026-11-14T01:26:25.104","issuer":"Bộ Tài chính"},**fields)
    def test_structured_reference_and_no_shared_link(self):
        rows=parse_rows([self.row(),self.row()],today=date(2026,12,10))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["issue_date"],"2026-11-14")
        self.assertNotIn("link",rows[0])
    def test_conflict_and_old_and_effective_date_not_used(self):
        self.assertEqual(parse_rows([self.row(docNo="169/2026/TT-BTC"),self.row(issueDate="2026-09-01"),self.row(issueDate=None,effectFrom="2026-12-09")],today=date(2026,12,10)),[])
    def test_denial_not_success(self):
        session=Mock();session.post.return_value.status_code=403
        r=scan_catalog(session,{"max_pages":1})
        self.assertEqual(r["http_status"],403);self.assertFalse(r["primary_access_ok"])
        self.assertEqual(session.post.call_args.args[0],API)
