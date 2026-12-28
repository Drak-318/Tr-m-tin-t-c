"""Regression: official Quảng Ngãi decision plus ten reference certificates."""
import unittest
from unittest.mock import patch,MagicMock
from bs4 import BeautifulSoup
from scanner.document_header import (
    parse_header, needs_deep_header_refresh, needs_exact_review_refresh,
    OCOP_CERTIFICATE_ARTICLE, OCOP_CERTIFICATE_ROOT, OCOP_CERTIFICATE_AUDITS,
    OCOP_CERTIFICATE_REFERENCE, NON_INSTRUMENT_OCOP_CERTIFICATE, fetch_document_header,
)
from scanner.deep_document_discovery import inspect_article
from scanner.delivery_reconciliation import replay_block_reason
from scanner.review_evidence import verify_review_evidence


# First-page text structure from the actual public certificates fetched 28 Dec.
CERTIFICATE="""CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Độc lập - Tự do - Hạnh phúc

Sản phẩm: Cà phê ESPRESSO PRO
Đơn vị: Công ty TNHH sản xuất thương mại và
Dịch vụ Xanh Cà Phê
Địa chỉ: Xã Nghĩa Hành, tỉnh Quảng Ngãi
ĐẠT HẠNG OCOP 4 SAO NĂM 2026
Quảng Ngãi, ngày 22 tháng 12 năm 2026
KT. CHỦ TỊCH
PHÓ CHỦ TỊCH
Quyết định số 3026/QĐ-UBND ngày 22/12/2026
Giấy chứng nhận này có giá trị đến hết ngày 22 /12 /2029
"""

DECISION="""ỦY BAN NHÂN DÂN    CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
TỈNH QUẢNG NGÃI           Độc lập - Tự do - Hạnh phúc
Số: 3026 /QĐ-UBND     Quảng Ngãi, ngày 22 tháng 12 năm 2026

QUYẾT ĐỊNH
Công nhận kết quả đánh giá, cấp Giấy chứng nhận sản phẩm OCOP
đạt 3 sao, 4 sao đợt 2 năm 2026 trên địa bàn tỉnh Quảng Ngãi
CHỦ TỊCH ỦY BAN NHÂN DÂN TỈNH QUẢNG NGÃI
Căn cứ Luật Tổ chức chính quyền địa phương ngày 16/6/2025;
"""
MAIN=OCOP_CERTIFICATE_ROOT+"QDUB_18_12_2026_cong_nhan_sp_OCOP_3_sao__4_sao_dot_2_nam_2026__7bdbf.pdf"


class OcopCertificateTests(unittest.TestCase):
    def test_product_certificate_cites_but_is_not_the_decision(self):
        result=parse_header(CERTIFICATE)
        self.assertEqual(result,{"non_instrument":"ocop_certificate","cited_decision_number":OCOP_CERTIFICATE_REFERENCE})
        self.assertNotIn("doc_number",result)
        self.assertNotIn("issue_date",result)
        # Generic content recognition, not a serial/year/product allowlist.
        other=parse_header(CERTIFICATE.replace("3026/QĐ-UBND","301/QĐ-UBND").replace("4 SAO","3 SAO"))
        self.assertEqual(other["cited_decision_number"],"301/QĐ-UBND")

    def test_real_decision_is_not_a_certificate_even_with_same_subject_and_ref(self):
        result=parse_header(DECISION)
        self.assertTrue(result["header_evidence"])
        self.assertEqual(result["doc_number"],OCOP_CERTIFICATE_REFERENCE)
        self.assertEqual(result["issue_date"],"2026-12-22")
        self.assertEqual(result["agency"],"ỦY BAN NHÂN DÂN TỈNH QUẢNG NGÃI")
        self.assertFalse(result.get("non_instrument"))
        self.assertFalse(parse_header(CERTIFICATE.replace("Giấy chứng nhận này có giá trị đến hết ngày","Ngày hết hạn")).get("non_instrument"))
        self.assertFalse(parse_header(CERTIFICATE.replace("Sản phẩm:","Số: 12/QĐ-UBND\nSản phẩm:")).get("non_instrument"))

    def test_exact_stale_cache_refresh_does_not_block_different_file_or_parent(self):
        url,digest=next(iter(OCOP_CERTIFICATE_AUDITS.items()))
        row={"doc_number":OCOP_CERTIFICATE_REFERENCE,"link":url,"attachment_url":url,
             "discovery_article_url":OCOP_CERTIFICATE_ARTICLE}
        self.assertTrue(needs_deep_header_refresh(row))
        self.assertTrue(needs_exact_review_refresh(url,{"header_evidence":True},digest))
        self.assertFalse(needs_exact_review_refresh(url,{"non_instrument":"ocop_certificate"},digest))
        self.assertFalse(needs_exact_review_refresh(url,{}, "a"*64))
        self.assertFalse(needs_deep_header_refresh({**row,"link":MAIN,"attachment_url":MAIN}))
        self.assertFalse(needs_deep_header_refresh({**row,"discovery_article_url":"https://example.gov.vn/other"}))
        self.assertEqual(replay_block_reason(row,set()),"audited_reference_certificate")
        self.assertEqual(replay_block_reason({**row,"link":MAIN,"attachment_url":MAIN},set()),"")

    def test_two_deferred_batches_preserve_verified_main_and_all_ten_certificates(self):
        urls=[MAIN,*OCOP_CERTIFICATE_AUDITS]
        html="<article>"+"".join(f'<a href="{url}">Tải xuống</a>' for url in urls)+"</article>"
        soup=BeautifulSoup(html,"html.parser")
        cfg={"deep_max_files_per_article":6}
        def verify(_session,url,_domains,_config):
            return url,"pdf",""
        def header(_session,url,_kind,_domains,config):
            config.pop("_header_error",None)
            if url==MAIN:
                return parse_header(DECISION)
            config["_header_error"]=NON_INSTRUMENT_OCOP_CERTIFICATE
            return {}
        with patch("scanner.deep_document_discovery.verify_document_attachment",side_effect=verify), \
             patch("scanner.deep_document_discovery.fetch_document_header",side_effect=header) as fetch:
            rows,review,count=inspect_article(None,soup,OCOP_CERTIFICATE_ARTICLE,cfg,lambda:False)
            self.assertEqual((count,len(rows),len(review),fetch.call_count),(11,1,10,6))
            self.assertEqual(sum(r.get("non_instrument")=="ocop_certificate" for r in review),5)
            rows,review,count=inspect_article(None,soup,OCOP_CERTIFICATE_ARTICLE,cfg,lambda:False,
                previous={"status":"pending","rows":rows,"review":review})
        self.assertEqual((count,len(rows),len(review),fetch.call_count),(11,1,10,11))
        self.assertEqual(rows[0]["link"],MAIN)
        self.assertEqual(rows[0]["doc_number"],OCOP_CERTIFICATE_REFERENCE)
        self.assertTrue(all(r["status"]=="not_original" and not r["doc_number"] for r in review))
        self.assertEqual({r["url"] for r in review},set(OCOP_CERTIFICATE_AUDITS))

    def test_header_api_returns_explicit_non_original_not_missing_or_positive_header(self):
        url=next(iter(OCOP_CERTIFICATE_AUDITS))
        session=MagicMock()
        r=session.get.return_value.__enter__.return_value
        r.status_code=200
        r.headers={}
        r.iter_content.return_value=[b"%PDF-fixture"]
        cfg={}
        with patch("scanner.document_header.cached_header_bytes",return_value=parse_header(CERTIFICATE)), \
             patch("scanner.document_header._persist_header_cache"),patch("scanner.document_header._load_header_cache"), \
             patch("scanner.document_header._VALIDATOR_CACHE",{}):
            self.assertEqual(fetch_document_header(session,url,"pdf",["snn.quangngai.gov.vn"],cfg),{})
        self.assertEqual(cfg["_header_error"],NON_INSTRUMENT_OCOP_CERTIFICATE)

    def test_pending_direct_review_terminates_without_a_date_or_delivery_proof(self):
        url=next(iter(OCOP_CERTIFICATE_AUDITS))
        row={"link":url,"doc_number":OCOP_CERTIFICATE_REFERENCE,"deep_file":True,
             "require_original_header":True,"discovery_article_url":OCOP_CERTIFICATE_ARTICLE}
        with patch("scanner.review_evidence.verify_document_attachment",return_value=(url,"pdf","")), \
             patch("scanner.review_evidence.fetch_document_header",return_value=parse_header(CERTIFICATE)):
            proof=verify_review_evidence(row)
        self.assertEqual(proof["non_instrument"],"ocop_certificate")
        self.assertEqual(proof["basis"],"not_original")
        self.assertEqual(proof["date"],"")
        self.assertFalse(proof.get("attachment_url"))
