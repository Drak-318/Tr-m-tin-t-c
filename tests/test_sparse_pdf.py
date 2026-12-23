import unittest
from scanner.document_header import sparse_text_layer
from scanner.normalizer import canonicalize_url
from scanner.deduplication import document_url_key
from scanner.pdf_completion import public_url
from scanner.deep_document_discovery import is_article

class SparseTest(unittest.TestCase):
    def test_numeric_overlay(self):
        self.assertTrue(sparse_text_layer("113    22"))
        self.assertFalse(sparse_text_layer("Bộ Giáo dục và Đào tạo ban hành quy chế tiếp nhận học sinh đầu cấp"))
    def test_tracking(self):
        url="https://media.vietnamplus.vn/files/AbC-X/tuyen-sinh.pdf"
        self.assertEqual(public_url(url+"?_gl=1*abc"),url)
        self.assertEqual(document_url_key(url+"?_gl=2"),document_url_key(url))
        self.assertEqual(canonicalize_url(url+"?id=1&_gl=x"),url+"?id=1")
        self.assertFalse(public_url(url.replace("media.","evil.")))
        self.assertTrue(is_article("https://www.vietnamplus.vn/bai-viet-post123456.vnp"))
