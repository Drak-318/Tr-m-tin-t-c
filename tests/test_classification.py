import unittest
from scanner.classification import classify_document


class ClassificationServiceTests(unittest.TestCase):
    def test_draft_has_its_own_category(self):
        self.assertEqual(classify_document("Dự thảo Nghị định về..."), "Dự thảo")

    def test_party_document_is_not_misclassified_as_regulation(self):
        self.assertEqual(classify_document("Nghị quyết 18-NQ/TW", doc_type="Nghị quyết", doc_number="18-NQ/TW"), "Văn bản Đảng")

    def test_official_dispatch_has_its_own_category(self):
        self.assertEqual(classify_document("Công văn 1234/VPCP-KTTH", doc_type="Công văn", doc_number="1234/VPCP-KTTH"), "Công văn")

    def test_central_normative_document(self):
        self.assertEqual(classify_document("Nghị định 425/2026/NĐ-CP", doc_type="Nghị định", doc_number="425/2026/NĐ-CP"), "Văn bản quy phạm pháp luật")

    def test_local_decision_is_classified_as_local(self):
        self.assertEqual(classify_document("Quyết định 12/QĐ-UBND", agency="UBND tỉnh Đồng Nai", doc_type="Quyết định", doc_number="12/QĐ-UBND"), "Văn bản địa phương")

    def test_local_hndn_resolution_is_classified_as_local_not_central_normative(self):
        self.assertEqual(
            classify_document("Nghị quyết 12/2026/NQ-HĐND về mức thu học phí",
                              agency="HĐND tỉnh Đồng Nai", doc_type="Nghị quyết",
                              doc_number="12/2026/NQ-HĐND"),
            "Văn bản địa phương"
        )

    def test_central_government_resolution_remains_normative(self):
        self.assertEqual(
            classify_document("Nghị quyết 01/2026/NQ-CP", agency="Chính phủ",
                              doc_type="Nghị quyết", doc_number="01/2026/NQ-CP"),
            "Văn bản quy phạm pháp luật"
        )

    def test_other_document_falls_back_to_other(self):
        self.assertEqual(classify_document("Thông báo nội bộ", doc_type="Thông báo"), "Văn bản khác")


if __name__ == "__main__":
    unittest.main()
