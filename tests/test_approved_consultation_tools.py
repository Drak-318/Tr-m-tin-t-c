import unittest
from html import escape
from scanner.classification import classify_document
from scanner.normalizer import is_draft_title, resolve_document_agency, parse_date
from scanner.config import config_for_source, load_source_config
from scanner.collectors import parse_html_items, _select_listing
from scanner.deduplication import document_identity

TITLE="Phê duyệt Đề án “Thiết lập và vận hành hiệu quả hệ thống thông tin hai chiều giữa Nhà nước và người dân thông qua các nền tảng số, các công cụ lấy ý kiến Nhân dân”"
URL="https://chinhphu.vn/?pageid=27160&docid=220915"
PDF="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/2616_qdttg_28122026-signed.signed.pdf"
NUMBER="2616/QĐ-TTG"

class ApprovedConsultationToolsTests(unittest.TestCase):
    def test_observed_catalogue_and_pdf_subjects_are_not_drafts(self):
        for title in (TITLE,TITLE+" THỦ TƯỚNG CHÍNH PHỦ",
                      TITLE.replace("“","").replace("”",""),
                      "Quyết định 2616/QĐ-TTG "+TITLE,
                      "Quyết định số 2616/QĐ-TTg của Thủ tướng Chính phủ: "+TITLE):
            self.assertFalse(is_draft_title(title))
            self.assertEqual(classify_document(title,"Thủ tướng Chính phủ","Quyết định",NUMBER),"Văn bản khác")
        # The actual Sheet titles were initially stored as draft records.
        # A reconstructed catalogue fixture verifies preservation of labelled
        # number/date. The official detail and PDF first page were later
        # independently checked: 2616/QĐ-TTg, 28/12/2026, Thủ tướng Chính phủ.
        # PDF SHA256 0a3f16a43ef516c6e98212f8a417769eaa7c5b5eadb0dcb73de4730b11aa2865.
        root="https://chinhphu.vn/he-thong-van-ban"
        cfg=config_for_source({"url":root},load_source_config())
        html=f'''<table class="table search-result"><tr><th>Số ký hiệu</th><th>Ngày ban hành</th><th>Trích yếu</th></tr>
        <tr><td><a href="/?pageid=27160&amp;docid=220915"><span class="code">{NUMBER}</span></a></td>
        <td><span class="issued-date">28/12/2026</span></td><td><a href="/?pageid=27160&amp;docid=220915"><span class="substract">{escape(TITLE)}</span></a><div class="bl-doc-files"><a href="{PDF}" download>Tài liệu đính kèm</a></div></td></tr></table>'''
        items,_=parse_html_items(html,root,cfg)
        rows=[row for row in _select_listing(items,len(items),cfg,prioritize=False) if "docid=220915" in row["link"]]
        self.assertEqual(len(rows),1)
        row=rows[0]
        self.assertEqual(row["doc_number"],NUMBER)
        self.assertEqual(row["doc_type"],"Quyết định")
        self.assertEqual(parse_date(row["issue_date"]).date().isoformat(),"2026-12-28")
        self.assertEqual(resolve_document_agency(row["title"],NUMBER,row["doc_type"],row.get("agency"),"Hệ thống Văn bản Chính phủ",row)[0],"Thủ tướng Chính phủ")
        self.assertFalse(is_draft_title(row["title"]))
        self.assertEqual(document_identity(NUMBER,TITLE,"Thủ tướng Chính phủ",URL),
                         document_identity(NUMBER,TITLE+" THỦ TƯỚNG CHÍNH PHỦ","Thủ tướng Chính phủ",PDF))

    def test_actual_draft_and_consultation_titles_remain_drafts(self):
        for title in ("Dự thảo "+TITLE,"Lấy ý kiến "+TITLE,
                      "Lấy ý kiến dự thảo Quyết định "+TITLE,
                      TITLE+" - lấy ý kiến góp ý",
                      "Phê duyệt đề án lấy ý kiến về dự thảo Nghị định",
                      "Lấy ý kiến dự thảo Nghị định về quản lý dữ liệu",
                      "Phê duyệt Đề án lấy ý kiến Nhân dân"):
            self.assertTrue(is_draft_title(title),title)
            self.assertEqual(classify_document(title,"Thủ tướng Chính phủ","Quyết định",NUMBER),"Dự thảo")
