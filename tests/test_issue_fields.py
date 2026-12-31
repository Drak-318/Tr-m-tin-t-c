import unittest
from datetime import datetime
from scanner.date_verifier import extract_issue_date, resolve_document_date, parse_date


class IssueFields(unittest.TestCase):
    def test_field(self):
        for title in ("Ngày ban hành: 31.12.2026", "Ngày ký：31/12/2026",
                      "Thông tư 80/2026/TT-BKHCN | Ngày ban hành: 31-12-2026"):
            self.assertEqual(extract_issue_date(title), datetime(2026, 12, 31))

    def test_wrong_basis(self):
        for title in ("Ngày có hiệu lực: ngày 01/01/2027",
                      "Thời hạn nộp hồ sơ ngày 01/01/2027",
                      "Thông tư 12/2026/TT-BTC sửa đổi Thông tư 01/2026/TT-BTC ngày ban hành: 01/01/2026",
                      "Ngày ký: 31.11.2026", "Ngày ký: 01.12/2026"):
            self.assertIsNone(extract_issue_date(title), title)

    def test_year_boundary(self):
        self.assertIsNone(parse_date("31.02.2026"))
        self.assertEqual(resolve_document_date("Ngày ký: 01.01.2027", "31.12.2026",
                         today=datetime(2026, 12, 31).date()),
                         (datetime(2026, 12, 31), "source_posted_date"))
