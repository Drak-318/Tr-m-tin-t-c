import unittest
from unittest.mock import patch

from scanner.persistent_memory import record_source_scan_result


class SourceHealthTests(unittest.TestCase):
    def test_fallback_success_does_not_mark_failed_primary_source_recovered(self):
        url = "https://example.gov.vn/documents"
        queue = {
            "items": {
                url: {
                    "name": "Example source",
                    "url": url,
                    "status": "retry_pending",
                    "attempts": 3,
                    "last_failed_at": "2026-11-29T00:00:00+00:00",
                }
            }
        }
        saved = {}

        def capture_write(path, value):
            saved["queue"] = value

        with patch("scanner.persistent_memory._read_json", return_value=queue), \
             patch("scanner.persistent_memory._write_json", side_effect=capture_write):
            pending = record_source_scan_result(
                {"name": "Example source", "url": url, "group": "Văn Bản TW"},
                {
                    "items": [{"title": "Nghị định 1/2026/NĐ-CP"}],
                    "status": "Dự phòng hoạt động; nguồn chính lỗi",
                    "error": "HTTP 403: primary denied",
                    "fallback_used": True,
                    "primary_access_ok": False,
                },
            )

        self.assertEqual(pending, 1)
        row = saved["queue"]["items"][url]
        self.assertEqual(row["status"], "retry_pending")
        self.assertEqual(row["attempts"], 4)
        self.assertIn("HTTP 403", row["last_error"])

    def test_successful_primary_source_is_marked_recovered(self):
        url = "https://example.gov.vn/documents"
        queue = {"items": {url: {"name": "Example", "url": url,
                                  "status": "retry_pending", "attempts": 2}}}
        saved = {}

        def capture_write(path, value):
            saved["queue"] = value

        with patch("scanner.persistent_memory._read_json", return_value=queue), \
             patch("scanner.persistent_memory._write_json", side_effect=capture_write):
            pending = record_source_scan_result(
                {"name": "Example", "url": url, "group": "Văn Bản TW"},
                {
                    "items": [],
                    "status": "Đã truy cập, chưa tìm thấy mục",
                    "error": "",
                    "fallback_used": False,
                    "primary_access_ok": True,
                },
            )

        self.assertEqual(pending, 0)
        self.assertEqual(saved["queue"]["items"][url]["status"], "recovered")


if __name__ == "__main__":
    unittest.main()
