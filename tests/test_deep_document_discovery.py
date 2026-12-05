import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from scanner.deep_document_discovery import discover_candidates, inspect_article, is_article

PAGE="https://ninhbinh.gov.vn/thong-tin-chi-dao-dieu-hanh/trien-khai-401245"
A="https://storage-vnportal.vnpt.vn/nbh-ubnd/2453/2024/Vanban/13701%20bo.pdf"
B="https://storage-vnportal.vnpt.vn/nbh-ubnd/2453/2024/Vanban/7449%20vp3.pdf"
HTML=f"""<article><a href="{A}">Xem</a><a href="{A}">Văn bản số 13701/BNNMT-MT;</a>
<button data-file-url="{B}" href="#">Văn bản số 7449/VPUBND-VP3 tại đây.</button>
<a href="https://untrusted.example/fake.pdf">Tải về</a>
<a href="{A}?token=abc">Tải về</a></article>"""
class DeepDiscoveryTest(unittest.TestCase):
    def test_multi_file_labels_and_safe_domains(self):
        rows=discover_candidates(BeautifulSoup(HTML,"html.parser"),PAGE,["ninhbinh.gov.vn","storage-vnportal.vnpt.vn"])
        self.assertEqual({r["url"] for r in rows},{A,B})
        self.assertEqual({r["number"] for r in rows},{"13701/BNNMT-MT","7449/VPUBND-VP3"})
        self.assertTrue(is_article(PAGE))
        self.assertFalse(is_article("https://ninhbinh.gov.vn/thong-tin-chi-dao-dieu-hanh"))
    @patch("scanner.deep_document_discovery.fetch_document_header")
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_two_independent_documents(self,verify,header):
        verify.side_effect=lambda session,url,*args:(url,"pdf","")
        header.side_effect=lambda session,url,*args:{"doc_number":"13701/BNNMT-MT" if url==A else "7449/VPUBND-VP3","issue_date":"2026-12-01","doc_type":"Công văn","agency":"Cơ quan thử nghiệm"}
        rows,review,count=inspect_article(None,BeautifulSoup(HTML,"html.parser"),PAGE,{},lambda:False)
        self.assertEqual(count,2)
        self.assertEqual(review,[])
        self.assertEqual({x["source_url"] for x in rows},{A,B})
        self.assertTrue(all(x["discovery_article_url"]==PAGE and x["published_date"] is None for x in rows))
    @patch("scanner.deep_document_discovery.fetch_document_header",return_value={})
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_missing_header_stays_pending(self,verify,header):
        verify.side_effect=lambda session,url,*args:(url,"pdf","")
        rows,review,count=inspect_article(None,BeautifulSoup(HTML,"html.parser"),PAGE,{},lambda:False)
        self.assertEqual(rows,[])
        self.assertEqual(len(review),2)
        self.assertTrue(all(x["error"]=="DEEP_HEADER_UNVERIFIED" for x in review))
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_budget_keeps_candidates_visible(self,verify):
        rows,review,count=inspect_article(None,BeautifulSoup(HTML,"html.parser"),PAGE,{},lambda:True)
        self.assertEqual(rows,[])
        self.assertEqual(len(review),2)
        verify.assert_not_called()
