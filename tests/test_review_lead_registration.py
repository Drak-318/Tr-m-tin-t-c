import unittest

from scanner.deduplication import document_identity, register_review_leads


class TestReviewLeadRegistration(unittest.TestCase):
    def test_unidentified_law_and_attachment_leads_do_not_abort_scan(self):
        leads = [
            {"link": "https://vanban.chinhphu.vn/?pageid=27160&docid=42",
             "title": "Luật Giáo dục số 66/2026/QH16",
             "doc_number": "66/2026/QH16", "agency": "Quốc hội"},
            {"link": "https://moet.gov.vn/upload/new.pdf?utm_source=feed",
             "title": "Tệp đính kèm chưa xác minh", "identity": ""},
        ]
        urls, identities = set(), set()
        register_review_leads(leads, urls, identities)
        for lead in leads:
            expected = document_identity(lead.get("doc_number", ""),
                                         lead.get("title", ""),
                                         lead.get("agency", ""), lead["link"])
            self.assertEqual(lead["identity"], expected)
            self.assertIn(expected, identities)
            self.assertIn(lead["link"], urls)
        self.assertIn("https://moet.gov.vn/upload/new.pdf", urls)
        self.assertNotIn("verified_date", leads[0])

    def test_existing_identity_and_incomplete_lead_preserved(self):
        leads = [{"link": "https://example.gov.vn/doc/1", "identity": "kept"},
                 {"title": "Chưa tìm được URL"}]
        urls, identities = {"prior-url"}, {"prior-id"}
        register_review_leads(leads, urls, identities)
        self.assertEqual(identities, {"prior-id", "kept"})
        self.assertEqual(urls, {"prior-url", leads[0]["link"]})
        self.assertEqual(leads[1], {"title": "Chưa tìm được URL"})

if __name__ == "__main__":
    unittest.main()
