import unittest
from datetime import date
from scanner.nso_catalogue import parse_catalogue,catalogue_leads,verified_header,listing_scope,public_pdf
LIST="https://www.nso.gov.vn/van-ban-phap-ly_gso/"
FILE="https://www.nso.gov.vn/wp-content/uploads/2026/12/doc.pdf"
OTHER="https://www.nso.gov.vn/wp-content/uploads/2026/12/shared.pdf"
HTML=f"""
<div class="tab-pane"><ul><li><h3><a href="{FILE}">Quyết định số 963/QĐ-CTK Quy chế cung cấp thông tin thống kê nhà nước</a></h3></li></ul>
<p>Cơ quan ban hành: Cục Thống kê</p><p>Ngày có hiệu lực: 01/01/2027</p><p>Ngày ban hành: 25/12/2026</p>
<ul><li><a href="{OTHER}">Nghị định số 362/2026/NĐ-CP Quy định về thống kê</a></li></ul><p>Cơ quan ban hành: Chính phủ</p><p>Ngày ban hành: 18/9/2026</p></div>
<div class="tab-pane"><p><a href="{OTHER}"><strong>Thông tư số 157/2026/TT-BTC Quy định về báo cáo thống kê</strong></a></p>
<p>Cơ quan phát hành: Bộ Tài Chính</p><p>Ngày ban hành: 20/12/2026</p><p>Ngày có hiệu lực: 31/12/2026</p>
<ul><li><h3><a href="https://www.nso.gov.vn/wp-content/uploads/2026/12/missing.pdf">Quyết định số 7/QĐ-CTK Quy định mới</a></h3></li></ul><p>Cơ quan ban hành: Cục Thống kê</p>
<ul><li><h3><a href="https://www.nso.gov.vn/wp-content/uploads/2025/09/1142.pdf">Quyết định số 1142/QĐ-CTK về tổ chức</a></h3><p>Cơ quan ban hành: Cục Thống kê</p><p>Ngày ban hành: 25/9/2025</p></li>
<li><h3><a href="https://www.nso.gov.vn/wp-content/uploads/2025/09/1132.pdf">Quyết định số 1132/QĐ-CTK </a><a href="https://www.nso.gov.vn/wp-content/uploads/2025/09/1123.pdf">về an toàn thông tin</a></h3></li></ul>
<p>Cơ quan ban hành: Cục Thống kê</p><p>Ngày ban hành: 15/9/2025</p>
</div>"""

class NSOCatalogueTests(unittest.TestCase):
    def test_static_rows_keep_separate_dates_and_duplicate_links(self):
        rows,metrics=parse_catalogue(HTML,LIST)
        keyed={r["doc_number"]:r for r in rows}
        self.assertEqual(metrics["date_labels"],5)
        self.assertEqual(metrics["orphan_date_labels"],0)
        self.assertEqual(len(rows),6)
        self.assertEqual(keyed["963/QĐ-CTK"]["issue_date"],"2026-12-25")
        self.assertEqual(keyed["1132/QĐ-CTK"]["issue_date"],"2025-09-15")
        self.assertEqual(len(keyed["1132/QĐ-CTK"]["urls"]),2)
        self.assertEqual(keyed["1132/QĐ-CTK"]["file_url"],"")
        self.assertTrue(keyed["362/2026/NĐ-CP"]["shared_url"])
        self.assertTrue(keyed["157/2026/TT-BTC"]["shared_url"])
        leads,unresolved,old=catalogue_leads(rows,{"url":LIST},date(2026,12,29))
        self.assertEqual(old,3)
        self.assertEqual({r["doc_number"] for r in leads},{"963/QĐ-CTK","7/QĐ-CTK"})
        self.assertEqual({r["number"] for r in unresolved},{"157/2026/TT-BTC"})
        self.assertTrue(all(r["require_original_header"] and r["deep_file"] and r["review_lead"] for r in leads))
        self.assertEqual(next(r for r in leads if r["doc_number"]=="7/QĐ-CTK")["catalogue_issue_date"],"")

    def test_header_agrees_only_with_own_number_date_printed_issuer(self):
        rows,_=parse_catalogue(HTML,LIST); leads,_,_=catalogue_leads(rows,{"url":LIST},date(2026,12,29))
        row=next(r for r in leads if r["doc_number"]=="963/QĐ-CTK")
        header={"doc_number":"963/QĐ-CTK","doc_type":"Quyết định","issue_date":"2026-12-25","agency":"Cục Thống kê",
                "header_evidence":True,"issuer_masthead_evidence":True}
        self.assertTrue(verified_header(row,header,FILE,"pdf"))
        for delta in ({"doc_number":"962/QĐ-CTK"},{"issue_date":"2026-12-26"},{"agency":"Bộ Tài chính"},
                      {"header_evidence":False},{"issuer_masthead_evidence":False},{"doc_type":"Thông tư"}):
            self.assertFalse(verified_header(row,{**header,**delta},FILE,"pdf"))
        self.assertFalse(verified_header(row,header,FILE+"?foo=1","pdf"))
        self.assertFalse(verified_header(row,header,FILE.replace("www.nso.gov.vn","other.org"),"pdf"))
        self.assertFalse(verified_header(row,header,FILE,"docx"))
        self.assertFalse(verified_header({**row,"catalogue_issue_date":"not-a-date"},header,FILE,"pdf"))
        self.assertIsNone(parse_catalogue(HTML,LIST+"?p=2"))
        self.assertIsNone(parse_catalogue("<div>not catalogue</div>",LIST))
        self.assertFalse(listing_scope("https://www.nso.gov.vn.evil.org/van-ban-phap-ly_gso/"))
        self.assertFalse(public_pdf("https://user@www.nso.gov.vn/wp-content/uploads/2026/12/doc.pdf"))

    def test_source_path_only_fetches_listing_and_stages_reviews(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from scanner.collectors import scan_source
        from scanner.config import config_for_source
        source={"url":LIST,"name":"Cục Thống kê - Văn bản pháp lý","group":"Văn Bản TW"}
        cfg=config_for_source(source,{"sources":{LIST.rstrip("/"):{"mode":"html","parser":"nso_catalogue","max_pages":1,"follow_pagination":False}}})
        self.assertFalse(cfg.get("sitemap_discovery",False))
        # Fix the business date for this synthetic fixture.
        from scanner.nso_catalogue import catalogue_leads as real_leads
        with patch("scanner.collectors.make_session") as session, patch("scanner.collectors.fetch_response",return_value=SimpleNamespace(text=HTML,url=LIST,status_code=200)) as fetch, patch("scanner.nso_catalogue.catalogue_leads",side_effect=lambda rows,src:real_leads(rows,src,date(2026,12,29))):
            result=scan_source(source,cfg)
        self.assertEqual(fetch.call_count,1)
        session.return_value.close.assert_called_once()
        self.assertEqual(result["items"],[])
        self.assertEqual(result["listing_metrics"]["date_labels"],5)
        self.assertEqual(len(result["document_leads"]),2)
        self.assertEqual(result["listing_metrics"]["unresolved_current"],1)
        self.assertEqual(result["header_verified_count"],0)

    def test_printed_statistics_masthead_and_exact_number_required(self):
        from scanner.document_header import parse_header, needs_exact_review_refresh
        text="""BỘ TÀI CHÍNH    CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
CỤC THỐNG KÊ        Độc lập - Tự do - Hạnh phúc
Số: 963/QĐ-CTK    Hà Nội, ngày 25 tháng 12 năm 2026
QUYẾT ĐỊNH
Về việc ban hành quy chế phổ biến và cung cấp thông tin thống kê nhà nước
Căn cứ Luật Thống kê;"""
        r=parse_header(text)
        self.assertEqual(r["agency"],"Cục Thống kê")
        self.assertTrue(r["issuer_masthead_evidence"])
        self.assertFalse(parse_header(text.replace("CỤC THỐNG KÊ","CỤC THUẾ")).get("issuer_masthead_evidence",False))
        url="https://www.nso.gov.vn/wp-content/uploads/2026/12/QD-ban-hanh-quy-che-pho-bien-cung-cap-TTTK_F.pdf"
        digest="1d7fae1df11e8a3e250d35c56ec8925cf7cc04b4befff5b5017d20995e6e7e0e"
        self.assertTrue(needs_exact_review_refresh(url,{"doc_number":"963/QĐ-CTK","agency":"Bộ Tài chính"},digest))
        self.assertFalse(needs_exact_review_refresh(url,r,digest))

    def test_review_gate_refuses_inferred_issuer(self):
        from unittest.mock import patch
        from scanner.review_evidence import verify_review_evidence
        rows,_=parse_catalogue(HTML,LIST); leads,_,_=catalogue_leads(rows,{"url":LIST},date(2026,12,29))
        row=next(r for r in leads if r["doc_number"]=="963/QĐ-CTK")
        header={"doc_number":row["doc_number"],"doc_type":row["doc_type"],"issue_date":row["catalogue_issue_date"],
                "agency":row["agency"],"header_evidence":True,"issuer_masthead_evidence":True}
        with patch("scanner.review_evidence.make_session"),patch("scanner.review_evidence.verify_document_attachment",return_value=(FILE,"pdf","")),patch("scanner.review_evidence.fetch_document_header",return_value=header) as fetch:
            r=verify_review_evidence(row)
            self.assertEqual(r["date"],"2026-12-25");self.assertTrue(r["header_evidence"])
            self.assertTrue(fetch.call_args.args[4]["require_issuer_masthead"])
        with patch("scanner.review_evidence.make_session"),patch("scanner.review_evidence.verify_document_attachment",return_value=(FILE,"pdf","")),patch("scanner.review_evidence.fetch_document_header",return_value={**header,"issuer_masthead_evidence":False}):
            r=verify_review_evidence(row)
            self.assertEqual(r["date"],"");self.assertIn("NSO_OWN_HEADER_MISMATCH",r["error"])
