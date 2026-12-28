"""Observed category routes and provincial collective label comparison."""
import unittest
from scanner.config import config_for_source,load_source_config
from scanner.collectors import parse_html_items,_select_listing
from scanner.normalizer import resolve_document_agency
from scanner.deduplication import document_identity,collective_comparison_key
from scanner.persistent_memory import RunSeenIndex

ROUTES=["https://luatvietnam.vn/van-ban-uy-ban-nhan-dan.html","https://luatvietnam.vn/van-ban-luat-viet-nam.html","https://luatvietnam.vn/van-ban-luat-viet-nam.html?PageSize=20&PageIndex=2","https://luatvietnam.vn/van-ban-moi.html?PageSize=20&PageIndex=2"]
PDF="https://qppl.dienbien.gov.vn/qlvb/vbpq.nsf/AEFDB4954AA5D15F47258EDB0028E036/$file/Du-thao-QD-uy-quyen-giai-quyet-5-TTHC-So-Y-te_LDVP-THAM_signed_doatnv_25-12-2026-18-05-35(26.12.2026_09h12p00)_signed.pdf"
TITLE="Quyết định 2879/QĐ-UBND của Ủy ban nhân dân tỉnh Điện Biên ủy quyền cho Giám đốc Sở Y tế thực hiện giải quyết thủ tục hành chính trong lĩnh vực Y, Dược cổ truyền thuộc thẩm quyền của Ủy ban nhân dân tỉnh Điện Biên"
LINK="https://luatvietnam.vn/y-te/quyet-dinh-2879-qd-ubnd-dien-bien-2026-uy-quyen-giam-doc-so-y-te-giai-quyet-thu-tuc-y-duoc-co-truyen-462456-d2.html"
CHAIR_TITLE="Quyết định 2880/QĐ-CTUBND của Chủ tịch Ủy ban nhân dân tỉnh Điện Biên về việc chấp thuận điều chỉnh tài liệu giáo dục địa phương tỉnh Điện Biên từ lớp 1 đến lớp 12"
CHAIR_LINK="https://luatvietnam.vn/giao-duc/quyet-dinh-2880-qd-ctubnd-dien-bien-2026-dieu-chinh-tai-lieu-giao-duc-dia-phuong-lop-1-12-462457-d2.html"
HTML=f"""<main><div class="doc"><h3><a href="{LINK}">{TITLE}</a></h3><div>Ban hành: 26/12/2026</div></div>
<div class="doc"><h3><a href="{CHAIR_LINK}">{CHAIR_TITLE}</a></h3><div>Ban hành: 26/12/2026</div></div>
<div><a href="https://luatvietnam.vn/tin-van-ban-moi/cac-van-ban-can-luu-y-98765-article.html">Các văn bản cần lưu ý về giáo dục địa phương</a></div></main>"""

class CatalogueComparisonTests(unittest.TestCase):
    def test_annotation_keeps_generic_leads_and_exact_date(self):
        for url in ROUTES:
            config=config_for_source({"url":url},load_source_config())
            self.assertEqual(config.get("annotate_direct_document_catalog"),"luatvietnam")
            generic={k:v for k,v in config.items() if k!="annotate_direct_document_catalog"}
            old,_=parse_html_items(HTML,url,generic)
            new,_=parse_html_items(HTML,url,config)
            d0={r["link"]:r for r in _select_listing(old,len(old),generic,prioritize=False)}
            d1={r["link"]:r for r in _select_listing(new,len(new),config,prioritize=False)}
            self.assertEqual(set(d0),set(d1))
            self.assertFalse(d0[CHAIR_LINK].get("catalog_number_evidence"))
            row=d1[CHAIR_LINK]
            self.assertTrue(row["catalog_number_evidence"])
            self.assertEqual(row["issue_date"],"2026-12-26")
            self.assertEqual(resolve_document_agency(row["title"],row["doc_number"],row["doc_type"],"LuatVietnam",evidence=row),("Chủ tịch UBND tỉnh Điện Biên","catalogue_title_slug"))
            self.assertFalse(d1["https://luatvietnam.vn/tin-van-ban-moi/cac-van-ban-can-luu-y-98765-article.html"].get("catalog_number_evidence"))
            changed=HTML.replace("Ban hành: 26/12/2026","Cập nhật: 26/12/2026")
            rs,_=parse_html_items(changed,url,config)
            own=[r for r in rs if r.get("catalog_number_evidence") and r["link"]==CHAIR_LINK]
            self.assertTrue(own)
            self.assertFalse(any(r.get("issue_date") or r.get("published_date") for r in own))
        self.assertIsNone(config_for_source({"url":"https://luatvietnam.vn/du-thao.html"},load_source_config()).get("annotate_direct_document_catalog"))

    def test_actual_dien_bien_duplicate_compare_only_exact_receipt(self):
        n="2879/QĐ-UBND"
        full="ỦY BAN NHÂN DÂN TỈNH ĐIỆN BIÊN"
        short="UBND tỉnh Điện Biên"
        old=document_identity(n,TITLE,full,PDF,"2026")
        alternate=document_identity(n,TITLE,short,LINK,"2026")
        self.assertNotEqual(old,alternate) # keep old persistent key format
        self.assertEqual(collective_comparison_key(old),collective_comparison_key(alternate))
        row={"doc_number":n,"doc_type":"Quyết định","agency":full,"title":TITLE,"link":PDF,
             "document_date":"2026-12-26","date_basis":"issue_date","sheets_receipt":[n,full,PDF]}
        state={"documents":{old:row},"urls":{PDF:old}}
        self.assertTrue(RunSeenIndex(state).contains(alternate,LINK))
        for changed in [{"sheets_receipt":None},{"date_basis":"source_posted_date"},{"document_date":"2025-12-26"},{"link":"https://example.invalid/changed"}]:
            self.assertFalse(RunSeenIndex({"documents":{old:{**row,**changed}},"urls":{PDF:old}}).contains(alternate,LINK))
        for other,year in [("UBND tỉnh Hưng Yên","2026"),(short,"2027"),(short,""),("Chủ tịch UBND tỉnh Điện Biên","2026")]:
            self.assertFalse(RunSeenIndex(state).contains(document_identity(n,TITLE,other,LINK,year),LINK))
        live=RunSeenIndex()
        live.add(old,PDF)
        self.assertTrue(live.contains(alternate,LINK))
        self.assertEqual(list(state["documents"]),[old])
        self.assertEqual(row["agency"],full)

    def test_bare_chair_alias_requires_own_date_and_exact_receipt(self):
        n="2880/QĐ-CTUBND";label="LuatVietnam - Văn bản mới - Văn bản luật Việt Nam"
        row={"doc_number":n,"doc_type":"Quyết định","agency":label,"title":CHAIR_TITLE,"link":CHAIR_LINK,
             "document_date":"2026-12-26","date_basis":"issue_date_detail","sheets_receipt":[n,label,CHAIR_LINK]}
        alias=document_identity(n,CHAIR_TITLE,"Chủ tịch UBND tỉnh Điện Biên","https://example.invalid/file.pdf","2026")
        self.assertTrue(RunSeenIndex({"documents":{"url:"+CHAIR_LINK:row}}).contains(alias,"https://example.invalid/file.pdf"))
        for changed in ({"date_basis":"source_posted_date"},{"sheets_receipt":None},{"title":CHAIR_TITLE.replace("Điện Biên","Hưng Yên",1)}):
            self.assertFalse(RunSeenIndex({"documents":{"url:"+CHAIR_LINK:{**row,**changed}}}).contains(alias,"https://example.invalid/file.pdf"))

if __name__=="__main__":
    unittest.main()
