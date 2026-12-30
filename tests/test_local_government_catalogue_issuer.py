"""Regress actual Phú Thọ and aggregator catalogue route observations."""
import unittest
from unittest.mock import Mock, patch
from scanner.collectors import parse_html_items,enrich_items_from_detail
from scanner.config import config_for_source,load_source_config
from scanner.normalizer import resolve_document_agency

DETAIL="https://chinhphu.vn/?pageid=27160&docid=220938&classid=1&orggroupid=6"
REF="106/2026/QĐ-UBND"
DAY="25/12/2026"
TITLE="Quy định chức năng, nhiệm vụ, quyền hạn và cơ cấu tổ chức của Sở Giáo dục và Đào tạo tỉnh Phú Thọ"
PDF="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/106-ubnd-pt.signed.pdf"
LIST=f"""<table class="search-result"><tr><td><a href="{DETAIL}"><span class="code">{REF}</span></a></td>
<td><span class="issued-date">{DAY}</span></td><td><a href="{DETAIL}">{TITLE}</a>
<div class="bl-doc-files"><a download href="{PDF}">Tài liệu đính kèm</a></div></td></tr></table>"""
HTML=f"""<table><tr><td>Số ký hiệu</td><td>{REF}</td></tr>
<tr><td>Ngày ban hành</td><td>25-12-2026</td></tr><tr><td>Ngày có hiệu lực</td><td>25-12-2026</td></tr>
<tr><td>Cơ quan ban hành</td><td>UBND Tỉnh Phú Thọ</td></tr><tr><td>Trích yếu</td><td>{TITLE}</td></tr>
<tr><td>Tài liệu đính kèm</td><td><a href="{PDF}">106-ubnd-pt.signed.pdf</a></td></tr></table>"""
def cfg(url):
    return config_for_source({"url":url},load_source_config())
def response(html=HTML,url=DETAIL):
    return Mock(url=url,text=html,headers={"Content-Type":"text/html"})

class LocalGovernmentCatalogueIssuer(unittest.TestCase):
    def test_exact_local_route_and_bounded_detail(self):
        for host in ("chinhphu.vn","vanban.chinhphu.vn"):
            root=f"https://{host}/he-thong-van-ban?classid=1&mode=1&orggroupid=6"
            config=cfg(root)
            rows,_=parse_html_items(LIST.replace(DETAIL,DETAIL.replace("chinhphu.vn",host)),root,config)
            self.assertEqual(len(rows),1)
            row=rows[0]
            self.assertTrue(row["structured_number_evidence"])
            self.assertTrue(row["structured_issue_date_evidence"])
            self.assertEqual(row["attachment_candidates"][0]["url"],PDF)
            self.assertNotIn("agency",row)
            with patch("scanner.collectors.fetch_response",return_value=response(url=row["link"])) as fetch:
                enrich_items_from_detail(Mock(),rows,root,config)
                self.assertEqual(fetch.call_count,1)
            self.assertEqual(row["agency"],"UBND Tỉnh Phú Thọ")
            self.assertTrue(row["structured_agency_evidence"])
            self.assertEqual(row["issue_date"],"2026-12-25")
            self.assertEqual(resolve_document_agency(TITLE,REF,"Quyết định",row["agency"],evidence=row),
                             ("UBND Tỉnh Phú Thọ","detail_attributes"))
            self.assertFalse(row.get("header_evidence"))

    def test_conflicting_detail_never_supplies_issuer_or_own_date(self):
        root="https://chinhphu.vn/he-thong-van-ban?classid=1&mode=1&orggroupid=6"
        for html,url in ((HTML.replace(REF,"107/2026/QĐ-UBND"),DETAIL),
                         (HTML.replace("25-12-2026","26-12-2026"),DETAIL),
                         (HTML.replace("UBND Tỉnh Phú Thọ","HĐND tỉnh Phú Thọ"),DETAIL),
                         (HTML.replace("UBND Tỉnh Phú Thọ","UBND tỉnh/thành phố"),DETAIL),
                         (HTML,DETAIL.replace("220938","220937"))):
            rows,_=parse_html_items(LIST,root,cfg(root))
            with patch("scanner.collectors.fetch_response",return_value=response(html,url)):
                enrich_items_from_detail(Mock(),rows,root,cfg(root))
            self.assertFalse(rows[0].get("structured_agency_evidence"))
            self.assertEqual(rows[0]["issue_date"],DAY)
            self.assertTrue(rows[0]["detail_identity_conflict"])

    def test_only_configured_budget_and_exact_routes(self):
        root="https://chinhphu.vn/he-thong-van-ban?classid=1&mode=1&orggroupid=6"
        config=cfg(root)
        rows,_=parse_html_items(LIST,root,config)
        with patch("scanner.collectors.fetch_response",return_value=response()) as fetch:
            enrich_items_from_detail(Mock(),[dict(rows[0]) for _ in range(20)],root,config)
            self.assertEqual(fetch.call_count,12)
        self.assertFalse(cfg(root+"&unverified=1").get("verify_local_government_issuer"))

    def test_actual_discovered_aggregator_routes_annotate_own_title_slug(self):
        title="Quyết định 5783/QĐ-UBND Nghệ An 2026 duyệt quy trình nội bộ, điện tử thủ tục hành chính sở hữu trí tuệ"
        link="https://luatvietnam.vn/khoa-hoc/quyet-dinh-5783-qd-ubnd-nghe-an-2026-duyet-quy-trinh-noi-bo-dien-tu-thu-tuc-hanh-chinh-so-huu-tri-tue-462709-d2.html"
        for root in ("https://luatvietnam.vn/van-ban/tim-van-ban.html","https://luatvietnam.vn/van-ban-cua-dang.html"):
            config=cfg(root)
            self.assertEqual(config["annotate_direct_document_catalog"],"luatvietnam")
            rows,_=parse_html_items(f'<article><a href="{link}">{title}</a><p>Ban hành: 28/12/2026</p></article>',root,config)
            row=rows[0]
            self.assertTrue(row["catalog_number_evidence"])
            self.assertEqual(resolve_document_agency(title,row["doc_number"],row["doc_type"],"LuatVietnam",evidence=row),
                             ("UBND tỉnh Nghệ An","catalogue_title_slug"))
            self.assertFalse(cfg(root+"?unverified=1").get("annotate_direct_document_catalog"))
            news,_=parse_html_items(f'<article><a href="{link.replace("-d2.html","-article.html")}">{title}</a></article>',root,config)
            self.assertFalse(any(r.get("catalog_number_evidence") for r in news))
