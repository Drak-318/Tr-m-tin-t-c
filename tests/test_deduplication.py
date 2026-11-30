import unittest
from scanner.deduplication import document_identity


class DeduplicationIdentityTests(unittest.TestCase):
    def test_same_local_number_in_different_provinces_is_not_duplicate(self):
        dong_nai = document_identity("12/2026/QĐ-UBND", "Quyết định về học phí", "UBND tỉnh Đồng Nai", "https://dongnai.gov.vn/a")
        binh_duong = document_identity("12/2026/QĐ-UBND", "Quyết định về học phí", "UBND tỉnh Bình Dương", "https://binhduong.gov.vn/a")
        self.assertNotEqual(dong_nai, binh_duong)

    def test_same_number_same_issuer_and_locality_matches(self):
        first = document_identity("12/2026/QĐ-UBND", "Quyết định về học phí", "UBND tỉnh Đồng Nai", "https://dongnai.gov.vn/a")
        second = document_identity("12/2026/QĐ-UBND", "Quyết định về học phí", "UBND tỉnh Đồng Nai", "https://dongnai.gov.vn/b")
        self.assertEqual(first, second)

    def test_same_locality_and_number_but_different_authorities_do_not_match(self):
        provincial = document_identity(
            "12/2026/QĐ-UBND", "Quyết định về học phí",
            "UBND tỉnh Đồng Nai", "https://dongnai.gov.vn/a"
        )
        department = document_identity(
            "12/2026/QĐ-UBND", "Quyết định về học phí",
            "Sở Tư pháp tỉnh Đồng Nai", "https://stp.dongnai.gov.vn/a"
        )
        self.assertNotEqual(provincial, department)

    def test_ambiguous_locality_uses_source_host_as_safety_boundary(self):
        first = document_identity("12/2026/QĐ-UBND", "Quyết định", "UBND", "https://a.gov.vn/doc")
        second = document_identity("12/2026/QĐ-UBND", "Quyết định", "UBND", "https://b.gov.vn/doc")
        self.assertNotEqual(first, second)

    def test_unidentified_number_falls_back_to_canonical_url(self):
        first = document_identity("Đang cập nhật", "Thông báo", "Cơ quan", "https://example.gov.vn/a?utm_source=x")
        second = document_identity("Đang cập nhật", "Thông báo", "Cơ quan", "https://example.gov.vn/a")
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
