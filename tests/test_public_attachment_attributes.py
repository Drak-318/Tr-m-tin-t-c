import unittest
from bs4 import BeautifulSoup
from scanner.attachments import attachment_candidates


class PublicAttachmentAttributesTests(unittest.TestCase):
    def test_public_button_download_and_placeholder_anchor(self):
        soup = BeautifulSoup(
            '<button data-file-url="/download?name=12.docx">Tải về</button>'
            '<a href="#" data-download-url="/12.pdf">Tải văn bản</a>',
            "html.parser")
        results = attachment_candidates(soup, "https://example.gov.vn/list", ["example.gov.vn"])
        self.assertEqual({r["url"] for r in results}, {
            "https://example.gov.vn/download?name=12.docx", "https://example.gov.vn/12.pdf"})

    def test_no_script_execution_or_cross_host(self):
        soup = BeautifulSoup(
            '<button onclick="download(12)">Tải về</button>'
            '<a data-url="https://other.example/12.pdf">Tải về</a>'
            '<a data-url="javascript:download(12)">Tải về</a>', "html.parser")
        self.assertEqual(attachment_candidates(soup, "https://example.gov.vn/", ["example.gov.vn"]), [])
