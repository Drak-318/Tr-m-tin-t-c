import unittest
from datetime import date
from scanner.date_verifier import official_posted_date
from scanner.subject_dedup import agency_key
from scripts.pdf_worker import merge

class UpgradeTests(unittest.TestCase):
    def test_dates(self):
        check=lambda text:official_posted_date(text,"1/2026/TT-BTP",date(2026,12,23))
        self.assertEqual(check("Ngày đăng: 20/12/2026"),"2026-12-20")
        for text in ("Ngày đăng: 20/12/2026 Ngày ký: 01/01/2026","Ngày đăng: 24/12/2026","Ngày đăng: 01/01/2026","Ngày hiệu lực: 20/12/2026","Ngày đăng: 01/12/2026 Ngày đăng: 02/12/2026"):
            self.assertEqual(check(text),"")
    def test_authority(self):
        self.assertEqual(agency_key("UBND TP. Hà Nội"),agency_key("Ủy ban nhân dân thành phố Hà Nội"))
        self.assertNotEqual(agency_key("UBND TP Hà Nội"),agency_key("UBND TP Huế"))
    def test_stale(self):
        queue={"items":{"a":{"status":"delivered"},"b":{"status":"pending"}}}
        change=[{"status":"pending"},{"status":"ready"}]
        self.assertEqual(merge(queue,{"a":change,"b":change}),1)
        self.assertEqual(queue["items"]["a"]["status"],"delivered")
        self.assertEqual(merge(queue,{"b":change}),0)
