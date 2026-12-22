import unittest
from datetime import datetime

from scanner.date_verifier import (
    parse_date, extract_issue_date, resolve_document_date, has_document_date,
)


class DateVerifierTests(unittest.TestCase):
    def test_natural_vietnamese_and_iso_fractional_timestamp(self):
        self.assertEqual(parse_date("ngày 19 tháng 12 năm 2026"),datetime(2026,12,19))
        self.assertEqual(parse_date("2026-12-19T19:20:30.123Z").date(),datetime(2026,12,20).date())
        self.assertIsNone(parse_date("31 tháng 11 năm 2026"))

    def test_issue_date_has_priority_over_source_posted_date(self):
        value, basis = resolve_document_date(
            "Quyết định ban hành ngày 01/11/2026", "2026-11-29"
        )
        self.assertEqual(value, datetime(2026, 11, 1))
        self.assertEqual(basis, "issue_date")

    def test_explicit_issue_date_field_precedes_recent_source_date(self):
        value, basis = resolve_document_date(
            "Thông tư 12/2026/TT-BTC quy định về phí",
            "2026-11-29",
            issue_date="2026-11-12",
        )
        self.assertEqual(value, datetime(2026, 11, 12))
        self.assertEqual(basis, "issue_date")

    def test_iso_issue_date_is_not_mislabelled_as_source_publication(self):
        value, basis = resolve_document_date(
            "Quyết định 12/2026/QĐ-UBND",
            "2026-11-29",
            issue_date="2026-11-10T08:00:00",
        )
        self.assertEqual(value, datetime(2026, 11, 10, 8, 0))
        self.assertEqual(basis, "issue_date")

    def test_source_date_is_explicitly_marked_as_fallback(self):
        value, basis = resolve_document_date("Công văn số 123/VPCP", "2026-11-29")
        self.assertEqual(value, datetime(2026, 11, 29))
        self.assertEqual(basis, "source_posted_date")

    def test_future_source_date_is_not_accepted_as_publication_date(self):
        today = datetime(2026, 11, 30).date()
        self.assertEqual(
            resolve_document_date("Công văn 123/VPCP", "2027-01-01", today=today),
            (None, "unknown"),
        )
        self.assertFalse(has_document_date(
            "Công văn 123/VPCP", "2027-01-01", today=today
        ))

    def test_future_issue_date_falls_back_only_to_valid_source_publication(self):
        today = datetime(2026, 11, 30).date()
        value, basis = resolve_document_date(
            "Thông tư 12/2026/TT-BTC", "2026-11-20",
            issue_date="2027-01-01", today=today
        )
        self.assertEqual(value, datetime(2026, 11, 20))
        self.assertEqual(basis, "source_posted_date")

    def test_unknown_date_is_not_filled_with_current_or_scan_time(self):
        self.assertEqual(resolve_document_date("Công văn số 123/VPCP"), (None, "unknown"))
        self.assertFalse(has_document_date("Công văn số 123/VPCP"))

    def test_parse_supported_vietnamese_date_formats(self):
        self.assertEqual(parse_date("30/11/2026"), datetime(2026, 11, 30))
        self.assertEqual(parse_date("2026-11-30"), datetime(2026, 11, 30))

    def test_issue_date_can_be_extracted_from_title(self):
        self.assertEqual(extract_issue_date("Ban hành ngày 15/11/2026"), datetime(2026, 11, 15))

    def test_cited_decree_date_is_not_circular_issue_date(self):
        title = ("Thông tư 111/2026/TT-BGDĐT Quy định chi tiết một số điều của "
                 "Nghị định số 88/2026/NĐ-CP ngày 28 tháng 3 năm 2026 của Chính phủ")
        self.assertIsNone(extract_issue_date(title))
        self.assertEqual(resolve_document_date(title, today=datetime(2026,12,22).date()), (None,"unknown"))
        self.assertEqual(resolve_document_date(title,"2026-12-22",today=datetime(2026,12,22).date()),
                         (datetime(2026,12,22),"source_posted_date"))
        self.assertIsNone(extract_issue_date(title.replace("111/2026/TT-BGDĐT ","")))
        self.assertIsNone(extract_issue_date("Thông tư quy định chi tiết Thông tư 99/2026/TT-BGDĐT ngày 01/11/2026"))
        self.assertEqual(extract_issue_date("Thông tư 111/2026/TT-BGDĐT ngày 19/12/2026"),datetime(2026,12,19))
        self.assertEqual(extract_issue_date("88/2026/NĐ-CP ngày 28/3/2026"),datetime(2026,3,28))

    def test_effective_date_in_title_is_not_misread_as_issue_date(self):
        self.assertIsNone(extract_issue_date(
            "Nghị định có hiệu lực từ ngày 01/01/2027"
        ))


if __name__ == "__main__":
    unittest.main()
