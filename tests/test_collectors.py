import unittest
from scanner.collectors import SourceFetchError, _resolve_aggregator_links, _collect_primary
from scanner.collectors import parse_feed, _deduplicate_items, find_next_page, parse_html_items, search_central_reference_web, is_original_central_document_result
from bs4 import BeautifulSoup

class CollectorTests(unittest.TestCase):


    def test_failed_listing_probes_one_historical_detail_and_preserves_remaining_queue(self):
        from unittest.mock import patch,Mock
        from scanner.collectors import scan_source
        from scanner.scan_budget import transport_failure
        from scanner import deep_article_memory
        source={"name":"Sở Nông nghiệp và Môi trường Hải Phòng",
                "url":"https://sonnmt.haiphong.gov.vn/van-ban-chi-dao-dieu-hanh"}
        host="sonnmt.haiphong.gov.vn"
        error=f"HTTPSConnectionPool(host='{host}', port=443): Max retries exceeded with url: /van-ban-chi-dao-dieu-hanh (Caused by ConnectTimeoutError('Connection timed out'))"
        rows=[{"link":f"https://{host}/tin-tuc/van-ban-cu-{i}.html",
               "title":f"Văn bản cũ {i}","_deep_retry":True} for i in range(3)]
        prior={"source":source["url"],"article":rows[0]["link"],"status":"pending","attempts":2,
               "rows":[],"review":[],"count":0}
        def detail(session,link,config,**kwargs):
            raise SourceFetchError("TIMEOUT",error,url=link)
        config={"mode":"html","source_validation_only":True,"browser_fallback":True,
                "deep_document_discovery":True,"_deep_memory_source":source["url"]}
        with patch("scanner.collectors.make_session",return_value=Mock()), \
             patch("scanner.collectors._collect_primary",side_effect=SourceFetchError("TIMEOUT",error,url=source["url"])), \
             patch("scanner.browser_collector.fetch_rendered_html",side_effect=TimeoutError("Page.goto timeout")), \
             patch.object(deep_article_memory,"register",return_value={"new":0,"changed":0,"unchanged":0}), \
             patch.object(deep_article_memory,"due",return_value=rows), \
             patch.object(deep_article_memory,"refresh_due",return_value=[]), \
             patch.object(deep_article_memory,"lookup",return_value=prior), \
             patch.object(deep_article_memory,"record") as record, \
             patch.object(deep_article_memory,"stats",return_value={"pending":3,"checked":0}), \
             patch("scanner.collectors.fetch_response",side_effect=detail) as fetch:
            result=scan_source(source,config)
        self.assertFalse(result["primary_access_ok"])
        self.assertEqual(result["primary_item_count"],0)
        self.assertEqual(result["deep_transport_deferred"],2)
        self.assertEqual(fetch.call_count,1)
        self.assertEqual(fetch.call_args.args[1],rows[0]["link"])
        self.assertEqual([r["link"] for r in result["items"]],[rows[0]["link"]])
        self.assertEqual(result["status"],"Lỗi: nguồn chính; hậu kiểm chưa truy cập")
        self.assertEqual(transport_failure(source,result),"connect_timeout")
        # Only the actually attempted detail can have a new retry observation.
        self.assertLessEqual(record.call_count,1)
        if record.called:
            self.assertEqual(record.call_args.args[1],rows[0]["link"])

    def test_historical_detail_read_timeout_does_not_defer_other_retries(self):
        from unittest.mock import patch,Mock
        from scanner.collectors import enrich_items_from_detail
        from scanner.scan_budget import exact_origin
        host="sonnmt.haiphong.gov.vn"
        url=f"https://{host}/van-ban"
        rows=[{"link":f"https://{host}/van-ban/{i}","title":f"Văn bản cũ {i}","_deep_retry":True} for i in range(2)]
        cfg={"detail_metadata_enrichment":True,"_failed_listing_origin":exact_origin({"url":url})}
        def failed(_session,link,_config,**kwargs):
            raise SourceFetchError("TIMEOUT",f"HTTPSConnectionPool(host='{host}', port=443): ReadTimeoutError",url=link)
        with patch("scanner.collectors.fetch_response",side_effect=failed) as fetch:
            result=enrich_items_from_detail(Mock(),rows,url,cfg)
        self.assertEqual(fetch.call_count,2)
        self.assertEqual(len(result),2)
        self.assertNotIn("_deep_transport_deferred",cfg)

    def test_historical_detail_independent_origin_still_attempted(self):
        from unittest.mock import patch,Mock
        from scanner.collectors import enrich_items_from_detail
        from scanner.scan_budget import exact_origin
        host="sonnmt.haiphong.gov.vn"
        url=f"https://{host}/van-ban"
        rows=[{"link":f"https://{host}/van-ban/1","title":"Văn bản cũ 1","_deep_retry":True},
              {"link":f"https://{host}/van-ban/2","title":"Văn bản cũ 2","_deep_retry":True},
              {"link":"https://other.haiphong.gov.vn/van-ban/3","title":"Văn bản cũ 3","_deep_retry":True}]
        cfg={"detail_metadata_enrichment":True,"allowed_final_domains":["haiphong.gov.vn"],
             "_failed_listing_origin":exact_origin({"url":url})}
        def failed(_session,link,_config,**kwargs):
            from urllib.parse import urlsplit
            raise SourceFetchError("TIMEOUT",f"HTTPSConnectionPool(host='{urlsplit(link).hostname}', port=443): ConnectTimeoutError",url=link)
        with patch("scanner.collectors.fetch_response",side_effect=failed) as fetch:
            result=enrich_items_from_detail(Mock(),rows,url,cfg)
        self.assertEqual([call.args[1] for call in fetch.call_args_list],[rows[0]["link"],rows[2]["link"]])
        self.assertEqual(len(result),2)
        self.assertEqual(cfg["_deep_transport_deferred"],1)

    def test_party_detail_own_number_from_real_layout(self):
        from scanner.collectors import party_detail_metadata
        title="Chỉ thị số 22-CT/TW ngày 22/12/2026 của Bộ Chính trị về tăng cường vai trò lãnh đạo của Đảng đối với hoạt động giám sát của Quốc hội, Hội đồng nhân dân"
        doc='<div class="docummnent-detail-type2"><div class="title-doccumnent">'+title+'</div><div class="cont-document">'
        for label,value in [("Số hiệu","22-CT/TW"),("Loại văn bản","Chỉ thị"),("Ngày ban hành","22/12/2026"),("Ngày hiệu lực","23/12/2026"),("Cơ quan BH","Bộ Chính trị")]:
            doc+='<div class="layout-info d-flex"><div class="col-left"><span>'+label+':</span></div><div class="flex-1">'+value+'</div></div>'
        doc+='</div></div>'
        url="https://tulieuvankien.dangcongsan.vn/he-thong-van-ban/van-ban-cua-dang/chi-thi-so-22-ct-tw-ngay-22-12-2026-cua-bo-chinh-tri-ve-tang-cuong-vai-tro-lanh-dao-cua-dang-doi-voi-hoat-dong-giam-sat-.html?categoryId=102000092"
        result=party_detail_metadata(BeautifulSoup(doc,"html.parser"),url)
        self.assertEqual(result["doc_number"],"22-CT/TW")
        self.assertEqual(result["agency"],"Bộ Chính trị")
        self.assertEqual(result["issue_date"],"2026-12-22")
        self.assertEqual(result["title"],title)
        self.assertTrue(result["structured_number_evidence"])
        from scanner.normalizer import document_type_from_number
        self.assertEqual(document_type_from_number("22-CT/TW"),"Chỉ thị")
        self.assertEqual(document_type_from_number("29-NQ/TW"),"Nghị quyết")
        self.assertEqual(document_type_from_number("15-HD/TW"),"Hướng dẫn")
        self.assertFalse(party_detail_metadata(BeautifulSoup(doc.replace("22-CT/TW </div>","23-CT/TW </div>").replace(">22-CT/TW<",">23-CT/TW<"),"html.parser"),url))
        self.assertFalse(party_detail_metadata(BeautifulSoup(doc,"html.parser"),url.replace("tulieuvankien.dangcongsan.vn","example.com")))
        self.assertFalse(party_detail_metadata(BeautifulSoup(doc.replace(">22/12/2026<",">24/12/2026<"),"html.parser"),url))



    def test_party_office_detail_requires_exact_own_series_agency_date(self):
        from scanner.collectors import party_detail_metadata
        cases=[("27-HD/BTGTW","Hướng dẫn","24/12/2026","Ban Tuyên giáo Trung ương",""),
               ("14-HD/BTCTW","Hướng dẫn","15/12/2026","Ban Tổ chức Trung ương",""),
               ("806-QĐ/BTCTW","Quyết định","07/11/2026","Ban Tổ chức Trung ương",""),
               ("762-QĐ/VPTW","Quyết định","31/10/2026","Văn phòng Trung ương Đảng",",")]
        for number,kind,day,agency,comma in cases:
            title=f"{kind} số {number}{comma} ngày {day} của {agency} về công tác năm 2027"
            def html(fields):
                return '<div class="docummnent-detail-type2"><div class="title-doccumnent">'+title+'</div><div class="cont-document">'+''.join(
                    '<div class="layout-info"><div class="col-left">'+label+':</div><div class="flex-1">'+value+'</div></div>'
                    for label,value in fields)+'</div></div>'
            fields=[("Số hiệu",number),("Loại văn bản",kind),("Ngày ban hành",day),("Ngày hiệu lực","01/01/2027"),("Cơ quan BH",agency)]
            url="https://dangcongsan.vn/van-ban-cua-dang/van-ban-test.html"
            result=party_detail_metadata(BeautifulSoup(html(fields),"html.parser"),url)
            self.assertEqual(result["doc_number"],number)
            self.assertEqual(result["agency"],agency)
            self.assertEqual(result["issue_date"],"-".join(reversed(day.split("/"))))
            for changed in (("Cơ quan BH","Bộ Chính trị"),("Số hiệu","999-HD/BTGTW"),("Ngày ban hành","01/01/2027")):
                self.assertFalse(party_detail_metadata(BeautifulSoup(html([(k,changed[1] if k==changed[0] else v) for k,v in fields]),"html.parser"),url))
            self.assertFalse(party_detail_metadata(BeautifulSoup(html(fields),"html.parser"),url.replace("dangcongsan.vn","other.gov.vn")))

    def test_party_notification_compound_heading_requires_own_fields(self):
        from scanner.collectors import party_detail_metadata
        from scanner.normalizer import extract_doc_info, document_type_from_number
        number="10-TB/CQTTBCĐ"
        title=f"Thông báo kết luận số {number} ngày 26/12/2026 của Ban Chỉ đạo chuyển đổi số trong các cơ quan đảng tại Hội nghị tổng kết công tác năm 2026 và triển khai nhiệm vụ năm 2027"
        fields=[("Số hiệu",number),("Loại văn bản","Thông báo"),("Ngày ban hành","26/12/2026"),
                ("Ngày hiệu lực","26/12/2026"),("Cơ quan BH","Văn phòng Trung ương Đảng")]
        def html(heading, fields):
            return '<div class="docummnent-detail-type2"><div class="title-doccumnent">'+heading+'</div><div class="cont-document">'+''.join(
                '<div class="layout-info"><div class="col-left">'+k+':</div><div class="flex-1">'+v+'</div></div>'
                for k,v in fields)+'</div></div>'
        url="https://tulieuvankien.dangcongsan.vn/he-thong-van-ban/van-ban-cua-dang/thong-bao-ket-luan-so-10-tb-cqttbcd-ngay-26-12-2026-cua-ban-chi-dao-chuyen-doi-so-trong-cac-co-quan-dang-tai-hoi-nghi-to.html?categoryId=102000091"
        result=party_detail_metadata(BeautifulSoup(html(title,fields),"html.parser"),url)
        self.assertEqual(result["doc_number"],number)
        self.assertEqual(result["doc_type"],"Thông báo")
        self.assertEqual(result["agency"],"Văn phòng Trung ương Đảng")
        self.assertEqual(result["issue_date"],"2026-12-26")
        self.assertTrue(result["structured_number_evidence"])
        self.assertEqual(extract_doc_info(title),("Thông báo",number))
        self.assertEqual(document_type_from_number(number),"Thông báo")
        self.assertEqual(extract_doc_info("Thông báo kết luận của hội nghị về thực hiện văn bản 10-TB/CQTTBCĐ"),("Thông báo",None))
        for field,bad in [("Số hiệu","11-TB/CQTTBCĐ"),("Cơ quan BH","Bộ Chính trị"),("Loại văn bản","Kết luận"),("Ngày ban hành","29/12/2026")]:
            self.assertFalse(party_detail_metadata(BeautifulSoup(html(title,[(k,bad if k==field else v) for k,v in fields]),"html.parser"),url))
        self.assertFalse(party_detail_metadata(BeautifulSoup(html(title.replace("số 10","số 11"),fields),"html.parser"),url))
        self.assertFalse(party_detail_metadata(BeautifulSoup(html(title,fields),"html.parser"),url.replace("tulieuvankien.dangcongsan.vn","other.gov.vn")))

    def test_hard_routing_unreachable_defers_to_source_retry_queue(self):
        from scanner.collectors import ScanRetry
        from urllib3.exceptions import NewConnectionError, MaxRetryError, ReadTimeoutError
        retry=ScanRetry(total=2,connect=2,read=2)
        for cause in ("[Errno 101] Network is unreachable","[Errno 113] No route to host"):
            with self.assertRaises(MaxRetryError):
                retry.increment(method="GET",url="/",error=NewConnectionError(None,cause))
        self.assertEqual(retry.increment(method="GET",url="/",error=NewConnectionError(None,"[Errno 111] Connection refused")).total,1)
        self.assertEqual(retry.increment(method="GET",url="/",error=ReadTimeoutError(None,"/","timed out")).total,1)

    def test_invalid_redirect_encoding_is_classified_source_error(self):
        from unittest.mock import Mock
        from scanner.collectors import fetch_response,SourceFetchError
        session=Mock()
        session.get.side_effect=UnicodeDecodeError("utf-8",b"\xa4",0,1,"invalid start byte")
        with self.assertRaises(SourceFetchError) as caught:
            fetch_response(session,"https://example.gov.vn/van-ban/123",{})
        self.assertEqual(caught.exception.kind,"REDIRECT_ENCODING")

    def test_detail_metadata_keeps_tor_trinh_separate_from_cited_resolution(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import enrich_items_from_detail
        title="V/v: Tờ trình sửa đổi Nghị quyết số 65/NQ-HĐND"
        url="https://syt.lamdong.gov.vn/?pageid=52444&p_steering=716445"
        html='<article><h1>'+title+'</h1><p>Căn cứ Nghị quyết số 65/NQ-HĐND ngày 19/11/2026.</p><p>Thực hiện Nghị định 123/2026/NĐ-CP ngày 20/11/2026.</p></article>'
        with patch("scanner.collectors.fetch_response",return_value=SimpleNamespace(text=html,url=url)):
            rows=enrich_items_from_detail(SimpleNamespace(),[{"title":title,"link":url}],url,{"detail_metadata_enrichment":True})
        self.assertFalse(rows[0].get("doc_number"))
        self.assertFalse(rows[0].get("issue_date"))

    def test_detail_dedicated_fields_read_own_number_date_and_issuer(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import enrich_items_from_detail
        url="https://syt.lamdong.gov.vn/?pageid=52444&p_steering=716445"
        html='<dl><dt>Số ký hiệu</dt><dd>123/SYT-NVY</dd><dt>Ngày ký</dt><dd>19 tháng 12 năm 2026</dd><dt>Cơ quan ban hành</dt><dd>Sở Y tế tỉnh Lâm Đồng</dd></dl><article><p>Căn cứ Nghị quyết số 65/NQ-HĐND ngày 19/11/2026.</p></article>'
        with patch("scanner.collectors.fetch_response",return_value=SimpleNamespace(text=html,url=url)):
            rows=enrich_items_from_detail(SimpleNamespace(),[{"title":"V/v chế độ khám chữa bệnh","link":url}],url,{"detail_metadata_enrichment":True})
        self.assertEqual(rows[0]["doc_number"],"123/SYT-NVY")
        self.assertEqual(rows[0]["issue_date"],"2026-12-19")
        self.assertEqual(rows[0]["agency"],"Sở Y tế tỉnh Lâm Đồng")
        self.assertTrue(rows[0]["structured_number_evidence"])
        self.assertTrue(rows[0]["structured_issue_date_evidence"])

    def test_detail_date_conflicts_and_prose_do_not_supply_issue_date(self):
        from scanner.collectors import extract_detail_date
        self.assertEqual(extract_detail_date('<p>Căn cứ văn bản có ngày ban hành: 10/11/2026.</p>')["basis"],"unknown")
        result=extract_detail_date('<div>Ngày ban hành: 2026-12-17</div><meta name="DC.date.issued" content="2026-12-18">')
        self.assertTrue(result["date_conflict"])
        self.assertFalse(result["date"])

    def test_detail_number_mismatch_does_not_overwrite_listing_issue_date(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import enrich_items_from_detail
        url="https://example.gov.vn/van-ban/123"
        html='<dl><dt>Số ký hiệu</dt><dd>124/2026/TT-BTC</dd><dt>Ngày ban hành</dt><dd>18/12/2026</dd></dl>'
        with patch("scanner.collectors.fetch_response",return_value=SimpleNamespace(text=html,url=url)):
            row=enrich_items_from_detail(SimpleNamespace(),[{"title":"Thông tư 123/2026/TT-BTC","link":url,"doc_number":"123/2026/TT-BTC","issue_date":"2026-12-17"}],url,{"detail_metadata_enrichment":True})[0]
        self.assertTrue(row["detail_identity_conflict"])
        self.assertEqual(row["doc_number"],"123/2026/TT-BTC")
        self.assertEqual(row["issue_date"],"2026-12-17")

    def test_vbpl_central_title_with_number_at_end_and_labelled_issue_date(self):
        html="""<div><a href="/van-ban/chi-tiet/fixture-32">Luật VĂN BẢN QUY PHẠM PHÁP LUẬT số 32/2026/QH16</a>
        <span>Ngày ban hành: 20/11/2026</span><span>Ngày hiệu lực: 01/03/2027</span></div>"""
        items,_=parse_html_items(html,"https://vbpl.vn/van-ban/trung-uong",{"parser":"vbpl_central"})
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]["doc_type"],"Luật")
        self.assertEqual(items[0]["doc_number"],"32/2026/QH16")
        self.assertEqual(items[0]["issue_date"],"2026-11-20")
        self.assertIsNone(items[0]["published_date"])

    def test_vbpl_central_shell_and_neighbour_dates_are_not_documents(self):
        html="""<div><a href="/van-ban/trung-uong">Văn bản pháp luật trung ương</a>
        <div><a href="/van-ban/chi-tiet/a">Luật số 32/2026/QH16</a></div>
        <div><a href="/van-ban/chi-tiet/b">Luật số 31/2026/QH16</a>Ngày ban hành: 18/11/2026</div>
        <a href="https://elsewhere.example/a">Luật số 33/2026/QH16</a></div>"""
        items,_=parse_html_items(html,"https://vbpl.vn/van-ban/trung-uong",{"parser":"vbpl_central"})
        self.assertEqual(len(items),2)
        self.assertNotIn("issue_date",items[0])
        self.assertEqual(items[1]["issue_date"],"2026-11-18")
        self.assertEqual(parse_html_items("<div>Ngày ban hành</div>","https://vbpl.vn/van-ban/trung-uong",{"parser":"vbpl_central"})[0],[])

    def test_luatvietnam_law_number_after_title_is_not_discarded(self):
        from scanner.collectors import catalog_document_number
        from scanner.normalizer import resolve_document_agency
        config={"public_document_catalog":"luatvietnam"}
        link="https://luatvietnam.vn/hanh-chinh/luat-fixture-123456-d1.html"
        title="Luật Văn bản quy phạm pháp luật số 32/2026/QH16"
        self.assertEqual(catalog_document_number(title,link,config),"32/2026/QH16")
        self.assertEqual(catalog_document_number("Luật Luật sư 2026, số 30/2026/QH16",link,config),"30/2026/QH16")
        self.assertEqual(catalog_document_number("Luật sửa đổi Luật X số 12/2025/QH15",link,config),"")
        self.assertEqual(catalog_document_number("Luật sửa đổi Luật X số 12/2025/QH15, số 32/2026/QH16",link,config),"")
        self.assertEqual(catalog_document_number(title,"https://luatvietnam.vn/tin-van-ban-moi/fixture-article.html",config),"")
        html=f'<article><h3><a href="{link}">{title}</a></h3><p>Ban hành: 20/11/2026</p><p>Cập nhật: 03/12/2026</p></article>'
        items,_=parse_html_items(html,"https://luatvietnam.vn/van-ban-moi.html",config)
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]["issue_date"],"2026-11-20")
        self.assertEqual(items[0]["doc_type"],"Luật")
        self.assertEqual(resolve_document_agency(title,items[0]["doc_number"],"Luật","LuatVietnam",evidence=items[0])[0],"Quốc hội")

    def test_luatvietnam_pagination_uses_adjacent_link_not_first_page(self):
        config={"public_document_catalog":"luatvietnam","follow_pagination":True}
        soup=BeautifulSoup('<a href="?PageIndex=1&amp;PageSize=20">1</a><a href="?PageIndex=4&amp;PageSize=20">4</a><a href="?PageIndex=3&amp;PageSize=20">3</a><a href="?PageIndex=3&amp;PageSize=100">»</a>',"html.parser")
        self.assertEqual(find_next_page(soup,"https://luatvietnam.vn/van-ban-moi.html?PageIndex=2&PageSize=20",config),"https://luatvietnam.vn/van-ban-moi.html?PageIndex=3&PageSize=20")
        self.assertIsNone(find_next_page(soup,"https://luatvietnam.vn/van-ban-moi.html?PageIndex=4&PageSize=20",config))

    def test_unresolved_rss_keeps_number_lead_without_google_url(self):
        from scanner.collectors import rss_discovery_leads, scan_source
        from unittest.mock import patch, Mock
        from datetime import datetime
        from zoneinfo import ZoneInfo
        year=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).year
        feed=f"""<rss><channel><item><title>Thông tư 61/{year}/TT-BYT hướng dẫn định mức tại Trạm Y tế</title><link>https://news.google.com/rss/articles/example</link><source url="https://thuvienphapluat.vn">Thư Viện Pháp Luật</source></item></channel></rss>"""
        items=parse_feed(feed)
        config={"mode":"rss","allowed_final_domains":["thuvienphapluat.vn"]}
        leads=rss_discovery_leads(items,config)
        self.assertEqual(leads[0]["doc_number"],f"61/{year}/TT-BYT")
        self.assertNotIn("link",leads[0])
        self.assertEqual(rss_discovery_leads(items,{"allowed_final_domains":["moh.gov.vn"]}),[])
        with patch("scanner.collectors.make_session",return_value=Mock()), patch("scanner.collectors._collect_primary",return_value=(items,1,200)), patch("scanner.collectors._resolve_aggregator_links",return_value=[]):
            result=scan_source({"name":"TVPL","url":"https://news.google.com/rss/search?q=example"},config)
        self.assertEqual(result["items"],[])
        self.assertEqual(result["document_leads"][0]["doc_number"],f"61/{year}/TT-BYT")

    def test_wrapped_read_timeout_is_classified_for_browser_fallback(self):
        from unittest.mock import patch
        from scanner.collectors import fetch_response
        import requests
        class SlowSession:
            def get(self, *args, **kwargs):
                raise requests.exceptions.ConnectionError("HTTPSConnectionPool: Read timed out.")
        with self.assertRaises(SourceFetchError) as caught:
            fetch_response(SlowSession(), "https://example.gov.vn/list", {})
        self.assertEqual(caught.exception.kind, "TIMEOUT")


    def test_urllib3_read_timeouterror_class_name_is_classified_as_timeout(self):
        from unittest.mock import patch
        from scanner.collectors import fetch_response
        import requests

        class SlowSession:
            def get(self, *args, **kwargs):
                raise requests.exceptions.ConnectionError(
                    "HTTPSConnectionPool(host='example.gov.vn'): ReadTimeoutError"
                )

        with self.assertRaises(SourceFetchError) as caught:
            fetch_response(SlowSession(), "https://example.gov.vn/list", {})
        self.assertEqual(caught.exception.kind, "TIMEOUT")

    def test_configured_chromium_renders_empty_javascript_shell(self):
        from unittest.mock import patch
        from scanner.collectors import scan_source
        fake_session = type("Session", (), {"close": lambda self: None})()
        html = """<html><body>
          <a href="/van-ban/1">Nghị định 12/2026/NĐ-CP quy định chi tiết một số điều</a>
        </body></html>"""
        with patch("scanner.collectors.make_session", return_value=fake_session), \
             patch("scanner.collectors._collect_primary", return_value=([], 1, 200)), \
             patch("scanner.browser_collector.fetch_rendered_html", return_value=(html, "https://example.com/list")):
            result = scan_source(
                {"name":"JS portal","url":"https://example.gov.vn/list"},
                {"browser_fallback":True,"mode":"html","max_items":20,"max_pages":1}
            )
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["retrieval_method"], "chromium")
        self.assertTrue(result["primary_access_ok"])

    def test_automatic_chromium_fallback_runs_for_retryable_http_failure(self):
        from unittest.mock import patch
        from scanner.collectors import scan_source
        fake_session = type("Session", (), {"close": lambda self: None})()
        html = '<html><body><a href="/vb/1">Nghị định 12/2026/NĐ-CP quy định chi tiết thủ tục hành chính</a></body></html>'
        with patch("scanner.collectors.make_session", return_value=fake_session), \
             patch("scanner.collectors._collect_primary", side_effect=SourceFetchError("TIMEOUT", "timeout")), \
             patch("scanner.browser_collector.fetch_rendered_html", return_value=(html, "https://example.gov.vn/list")) as browser:
            result = scan_source(
                {"name":"Auto fallback","url":"https://example.gov.vn/list"},
                {"mode":"html","max_items":20,"max_pages":1}
            )
        browser.assert_called_once()
        self.assertEqual(result["retrieval_method"], "chromium")
        self.assertEqual(len(result["items"]), 1)

    def test_automatic_chromium_detects_javascript_shell(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from scanner.collectors import scan_source
        fake_session = type("Session", (), {"close": lambda self: None})()
        shell = '<html><head><script>window.webpackChunk = [];</script></head><body><div id="root"></div></body></html>'
        rendered = '<html><body><a href="/vb/2">Thông tư 22/2026/TT-BTC hướng dẫn thực hiện quy định mới</a></body></html>'
        response = SimpleNamespace(url="https://example.gov.vn/list", status_code=200,
                                   headers={"Content-Type":"text/html"}, text=shell, content=shell.encode())
        with patch("scanner.collectors.make_session", return_value=fake_session), \
             patch("scanner.collectors.fetch_response", return_value=response), \
             patch("scanner.browser_collector.fetch_rendered_html", return_value=(rendered, "https://example.gov.vn/list")) as browser:
            result = scan_source(
                {"name":"JS shell","url":"https://example.gov.vn/list"},
                {"mode":"html","max_items":20,"max_pages":1}
            )
        browser.assert_called_once()
        self.assertEqual(result["retrieval_method"], "chromium")
        self.assertEqual(len(result["items"]), 1)

    def test_configured_chromium_is_not_used_to_bypass_http_403(self):
        from unittest.mock import patch
        from scanner.collectors import scan_source
        fake_session = type("Session", (), {"close": lambda self: None})()
        with patch("scanner.collectors.make_session", return_value=fake_session), \
             patch("scanner.collectors._collect_primary", side_effect=SourceFetchError("HTTP","HTTP 403",http_status=403)), \
             patch("scanner.browser_collector.fetch_rendered_html") as browser:
            result = scan_source(
                {"name":"Blocked portal","url":"https://example.com/list"},
                {"browser_fallback":True,"mode":"html","max_items":20,"max_pages":1}
            )
        browser.assert_not_called()
        self.assertFalse(result["primary_access_ok"])
        self.assertIn("HTTP", result["status"])

    def test_budget_warning_does_not_hide_actual_primary_connection_error(self):
        from unittest.mock import patch,Mock
        from scanner.collectors import scan_source
        def expired(config):
            config["_optional_budget_exhausted"]=True
            return True
        with patch("scanner.collectors.make_session",return_value=Mock()), patch("scanner.collectors._collect_primary",side_effect=SourceFetchError("CONNECTION","Connection reset")), patch("scanner.collectors.optional_budget_exhausted",side_effect=expired):
            result=scan_source({"name":"Public portal","url":"https://example.gov.vn/list"},{"mode":"html","browser_fallback":False})
        self.assertFalse(result["primary_access_ok"])
        self.assertEqual(result["status"],"Lỗi: CONNECTION")
        self.assertIn("OPTIONAL_BUDGET",result["error"])

    def test_http_access_with_empty_browser_result_is_coverage_warning(self):
        from unittest.mock import patch,Mock
        from scanner.collectors import scan_source
        with patch("scanner.collectors.make_session",return_value=Mock()), patch("scanner.collectors._collect_primary",return_value=([],1,200)), patch("scanner.browser_collector.fetch_rendered_html",return_value=("<html></html>","https://example.com/list")):
            result=scan_source({"name":"Portal","url":"https://example.com/list"},{"mode":"html","browser_fallback":True})
        self.assertTrue(result["primary_access_ok"])
        self.assertEqual(result["status"],"Đã truy cập, cần hậu kiểm độ bao phủ")
        self.assertEqual(result["browser_status"],"no_items")

    def test_automatic_discovery_feed_is_limited_to_official_domains(self):
        from scanner.collectors import _automatic_official_feed_url
        feed = _automatic_official_feed_url("https://www.agency.gov.vn/van-ban")
        self.assertIsNotNone(feed)
        self.assertIn("site%3Aagency.gov.vn", feed)
        self.assertIn("when%3A60d", feed)
        self.assertIsNone(_automatic_official_feed_url("https://example.com/van-ban"))

    def test_failed_official_source_uses_host_restricted_discovery_feed(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from scanner.collectors import scan_source

        feed = b"""<rss><channel>
          <item><title>Thong tu 22/2026/TT-BTC quy dinh ve phi</title>
            <link>https://news.google.com/rss/articles/example</link>
            <pubDate>Mon, 23 Nov 2026 10:00:00 GMT</pubDate></item>
        </channel></rss>"""
        response = SimpleNamespace(content=feed, url="https://news.google.com/rss", status_code=200)
        official_item = [{
            "title":"Thong tu 22/2026/TT-BTC quy dinh ve phi",
            "link":"https://agency.gov.vn/van-ban/22",
            "source_published_date":"Mon, 23 Nov 2026 10:00:00 GMT",
            "published_date":None,
            "date_source":"fallback_aggregator",
        }]
        fake_session = SimpleNamespace(close=lambda: None)
        with patch("scanner.collectors.make_session", return_value=fake_session), \
             patch("scanner.collectors._collect_primary", side_effect=SourceFetchError("HTTP","HTTP 403",http_status=403)), \
             patch("scanner.collectors.fetch_response", return_value=response) as fetch, \
             patch("scanner.collectors._resolve_aggregator_links", return_value=official_item) as resolve:
            result = scan_source(
                {"name":"Agency","url":"https://agency.gov.vn/van-ban"},
                {"mode":"html","max_items":20,"max_pages":1}
            )
        self.assertEqual(len(result["items"]), 1)
        self.assertTrue(result["fallback_used"])
        self.assertFalse(result["primary_access_ok"])
        self.assertEqual(result["items"][0]["link"], "https://agency.gov.vn/van-ban/22")
        self.assertIsNone(result["items"][0]["published_date"])
        self.assertEqual(result["items"][0]["date_source"], "fallback_aggregator")
        self.assertIn("news.google.com/rss/search", fetch.call_args.args[1])
        self.assertEqual(resolve.call_args.args[2]["allowed_final_domains"], ["agency.gov.vn"])

    def test_rss_feed_supplements_partial_primary_listing(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from scanner.collectors import scan_source

        feed = b"""<rss><channel>
          <item><title>Thong tu 12/2026/TT-BTC ve phi</title>
            <link>https://example.gov.vn/vb/12</link>
            <pubDate>Mon, 16 Nov 2026 10:00:00 GMT</pubDate></item>
        </channel></rss>"""
        response = SimpleNamespace(content=feed, url="https://news.google.com/rss", status_code=200)
        fake_session = SimpleNamespace(close=lambda: None)
        primary = ([{"title":"Nghi dinh 1/2026/ND-CP","link":"https://example.gov.vn/vb/1","published_date":None}], 1, 200)
        with patch("scanner.collectors.make_session", return_value=fake_session), \
             patch("scanner.collectors._collect_primary", return_value=primary), \
             patch("scanner.collectors.fetch_response", return_value=response):
            result = scan_source(
                {"name":"Example","url":"https://example.gov.vn/list"},
                {"max_items":100,"max_pages":3,"fallback_feed_urls":["https://news.google.com/rss"]}
            )
        self.assertEqual(len(result["items"]), 2)
        self.assertTrue(result["feed_supplement_used"])
        self.assertFalse(result["fallback_used"])
        supplement = next(item for item in result["items"] if item["link"].endswith("/12"))
        self.assertIsNone(supplement["published_date"])
        self.assertEqual(supplement["date_source"], "fallback_aggregator")


    def test_failed_review_pages_retry_after_seven_day_cooldown(self):
        from datetime import datetime, timezone, timedelta
        from unittest.mock import patch
        from scanner.persistent_memory import pending_review_documents

        old = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
        recent = datetime.now(timezone.utc).isoformat()
        queue = {
            "https://example.gov.vn/old-failure": {
                "status":"manual_review","verification_status":"manual_review",
                "attempts":3,"last_checked":old
            },
            "https://example.gov.vn/recent-failure": {
                "status":"manual_review","verification_status":"manual_review",
                "attempts":3,"last_checked":recent
            },
            "https://example.gov.vn/human-review": {
                "status":"manual_review","verification_status":"needs_manual_review",
                "attempts":1,"last_checked":old
            },
        }
        with patch("scanner.persistent_memory.load_review_queue", return_value=queue):
            rows = pending_review_documents(limit=20,max_attempts=3,retry_manual_after_days=7)
        urls = {row["link"] for row in rows}
        self.assertIn("https://example.gov.vn/old-failure", urls)
        self.assertNotIn("https://example.gov.vn/recent-failure", urls)
        self.assertNotIn("https://example.gov.vn/human-review", urls)

    def test_keeps_first_page_items_when_next_page_fails(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        html = """<html><body>
          <a href="/van-ban/1">Nghị định 1/2026/NĐ-CP quy định về thủ tục hành chính</a>
          <a rel="next" href="/van-ban?page=2">Trang tiếp</a>
        </body></html>"""
        first = SimpleNamespace(
            url="https://example.gov.vn/van-ban", status_code=200,
            headers={"Content-Type":"text/html"}, text=html, content=html.encode("utf-8")
        )
        config = {"mode":"html","follow_pagination":True}
        with patch("scanner.collectors.fetch_response",
                   side_effect=SourceFetchError("HTTP","HTTP 503",http_status=503)):
            items, pages, status = _collect_primary(
                SimpleNamespace(), "https://example.gov.vn/van-ban", config, 100, 3,
                initial_response=first
            )
        self.assertEqual(status, 200)
        self.assertEqual(len(items), 1)
        self.assertEqual(pages, 1)
        self.assertTrue(config["_partial_errors"])
        self.assertIn("HTTP 503", config["_partial_errors"][0])


    def test_noisy_duplicate_links_do_not_consume_pagination_limit(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        page1="".join(f'<a href="/menu-{i}">Thông tin địa chỉ và liên hệ cơ quan {i}</a>' for i in range(12))
        page1+=('<a href="/van-ban/01">Thông tư 01/2026/TT-BTC quy định về phí</a>'+
                '<a href="/van-ban/01">Thông tư 01/2026/TT-BTC quy định về phí</a>'+
                '<a rel="next" href="?page=2">Tiếp theo</a>')
        page2='<table><tr><td><a href="/van-ban/02">02/2026/TT-BTC</a></td><td>Quy định về phí</td></tr></table>'
        def response(html,url):
            return SimpleNamespace(url=url,status_code=200,headers={"Content-Type":"text/html"},text=html,content=html.encode())
        base="https://example.gov.vn/van-ban"
        cfg={"mode":"html","quality_recovery":True,"follow_pagination":True}
        with patch("scanner.collectors.fetch_response",return_value=response(page2,base+"?page=2")) as fetch:
            items,pages,status=_collect_primary(SimpleNamespace(),base,cfg,2,3,initial_response=response(page1,base))
        self.assertEqual(pages,2)
        self.assertEqual(status,200)
        self.assertEqual({i["link"] for i in items},{base+"/01",base+"/02"})
        self.assertEqual(next(i["doc_number"] for i in items if i["link"].endswith("/02")),"02/2026/TT-BTC")
        self.assertEqual(cfg["_listing_metrics"]["priority_links"],2)
        fetch.assert_called_once()

    def test_generic_wrapper_does_not_borrow_number_for_navigation(self):
        html='<div><a href="/menu">Thông tin địa chỉ liên hệ cơ quan</a><a href="/van-ban/1">Thông tư 01/2026/TT-BTC về phí</a></div>'
        items,_=parse_html_items(html,"https://example.gov.vn/list",{})
        menu=next(i for i in items if i["link"].endswith("/menu"))
        self.assertFalse(menu.get("doc_number"))
        self.assertFalse(menu.get("doc_type"))

    def test_native_feed_supplements_html_catalog_instead_of_replacing_it(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        base="https://example.gov.vn/van-ban"
        html='<html><head><link rel="alternate" type="application/rss+xml" href="/rss.xml"></head><body><a href="/van-ban/01">Thông tư 01/2026/TT-BTC quy định về phí</a></body></html>'
        feed="""<rss><channel><item><title>Thông tư 02/2026/TT-BTC quy định lệ phí</title><link>https://example.gov.vn/van-ban/02</link><pubDate>Sun, 20 Dec 2026 08:00:00 GMT</pubDate></item>
        <item><title>Thông tư 03/2026/TT-BTC giả mạo</title><link>https://unrelated.example/03</link></item></channel></rss>"""
        page=SimpleNamespace(url=base,status_code=200,headers={"Content-Type":"text/html"},text=html,content=html.encode())
        rss=SimpleNamespace(url="https://example.gov.vn/rss.xml",status_code=200,headers={"Content-Type":"application/rss+xml"},text=feed,content=feed.encode())
        cfg={"mode":"auto","quality_recovery":True}
        with patch("scanner.collectors.fetch_response",return_value=rss):
            items,pages,status=_collect_primary(SimpleNamespace(),base,cfg,4,1,initial_response=page)
        self.assertEqual({i["link"] for i in items},{base+"/01",base+"/02"})
        self.assertEqual(cfg["_listing_metrics"]["native_rss_items"],1)
        feed_item=next(i for i in items if i["link"].endswith("/02"))
        self.assertTrue(feed_item["published_date"])
        self.assertNotIn("issue_date",feed_item)


    def test_year_filtered_browser_pass_retains_http_only_document(self):
        from unittest.mock import patch
        from scanner.collectors import scan_source
        original={"title":"Thông tư 01/2026/TT-BTC quy định về phí","link":"https://example.gov.vn/1"}
        rendered={"title":"Thông tư 02/2026/TT-BTC quy định lệ phí","link":"https://example.gov.vn/2"}
        source={"name":"Example","url":"https://example.gov.vn/list"}
        with patch("scanner.collectors._collect_primary",return_value=([original],1,200)), \
             patch("scanner.browser_collector.fetch_rendered_html",return_value=("<html></html>",source["url"])), \
             patch("scanner.collectors.parse_html_items",return_value=([rendered],None)), \
             patch("scanner.collectors._automatic_official_feed_url",return_value=None):
            result=scan_source(source,{"mode":"html","quality_recovery":True,"browser_fallback":True,"browser_year_label":"2026","max_items":2})
        self.assertEqual({x["link"] for x in result["items"]},{original["link"],rendered["link"]})

    def test_pdf_signature_requires_actual_file_and_checks_redirect_domain(self):
        from unittest.mock import Mock
        from scanner.collectors import verify_pdf_attachment
        url="https://cdn.example.gov.vn/luat.pdf"
        def response(status, data=b"", headers=None):
            r=Mock()
            r.status_code=status
            r.headers=headers or {}
            r.iter_content.return_value=iter([data])
            return r
        good=response(206,b"%PDF-1.7\n")
        fake=response(200,b"<html>Login</html>")
        redirect=response(302,headers={"Location":"https://untrusted.example/file.pdf"})
        session=Mock()
        for r,expected in [(good,url),(fake,""),(redirect,"")]:
            session.get.reset_mock()
            session.get.return_value=r
            actual,error=verify_pdf_attachment(session,url,["example.gov.vn"])
            self.assertEqual(actual,expected)
            self.assertEqual(bool(error),not bool(expected))
            self.assertEqual(session.get.call_count,1)
            r.close.assert_called_once()

    def test_structured_number_cell_never_exports_dates_or_full_menu(self):
        html="""<table>
        <tr><td>428/2026/NĐ-CP 30/11/2026</td><td>30/11/2026</td><td><a href="/doc/1">Trích yếu</a></td></tr>
        <tr><td>25/11/2026</td><td>25/11/2026</td><td><a href="/doc/2">Trích yếu khác</a></td></tr>
        <tr><td>Trang chủ Hệ thống văn bản 30/2026/QH16</td><td></td><td><a href="/doc/3">Danh mục</a></td></tr>
        </table>"""
        items,_=parse_html_items(html,"https://example.gov.vn/list",{
            "item_selector":"tr","title_selector":"td:nth-child(3) a",
            "link_selector":"td:nth-child(3) a","document_number_selector":"td:first-child",
            "issue_date_selector":"td:nth-child(2)"})
        self.assertEqual(items[0]["doc_number"],"428/2026/NĐ-CP")
        self.assertEqual(items[0]["doc_type"],"Nghị định")
        self.assertNotIn("doc_number",items[1])
        self.assertNotIn("doc_number",items[2])

    def test_extract_pdf_attachment_accepts_official_cdn_pdf(self):
        from scanner.collectors import extract_pdf_attachment
        soup = BeautifulSoup("""
          <html><body>
            <a href="https://xdcs.cdnchinhphu.vn/files/414-2026-ndcp.pdf">
              Toàn văn Nghị định 414/2026/NĐ-CP
            </a>
            <a href="https://unrelated.example/file.pdf">PDF khác</a>
          </body></html>
        """, "html.parser")
        result = extract_pdf_attachment(
            soup,
            "https://xaydungchinhsach.chinhphu.vn/article.htm",
            {"pdf_allowed_domains":["chinhphu.vn","cdnchinhphu.vn"]}
        )
        self.assertEqual(
            result,
            "https://xdcs.cdnchinhphu.vn/files/414-2026-ndcp.pdf"
        )

    def test_extract_pdf_attachment_rejects_article_page_without_file(self):
        from scanner.collectors import extract_pdf_attachment
        soup = BeautifulSoup("""
          <html><body>
            <a href="/nghi-dinh-414-2026.htm">Đọc toàn văn</a>
            <a href="https://unrelated.example/document.pdf">Tải PDF</a>
          </body></html>
        """, "html.parser")
        self.assertEqual(
            extract_pdf_attachment(
                soup,
                "https://xaydungchinhsach.chinhphu.vn/article.htm",
                {"pdf_allowed_domains":["chinhphu.vn","cdnchinhphu.vn"]}
            ),
            ""
        )

    def test_detail_enrichment_resolves_rss_article_and_extracts_pdf(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import enrich_items_from_detail

        article = """<html><head><title>Nghị định 414/2026/NĐ-CP</title></head>
          <body><article>
            <h1>Nghị định số 414/2026/NĐ-CP quy định chi tiết</h1>
            <p>Chính phủ ban hành Nghị định số 414/2026/NĐ-CP ngày 29/11/2026.</p>
            <a href="https://xdcs.cdnchinhphu.vn/files/414-2026-ndcp.pdf">Toàn văn Nghị định số 414/2026/NĐ-CP quy định chi tiết, hướng dẫn thi hành Luật Tín ngưỡng, tôn giáo</a>
          </article></body></html>"""
        items = [{
            "title":"Quy định mới về tín ngưỡng, tôn giáo",
            "link":"https://xaydungchinhsach.chinhphu.vn/nghi-dinh-414.htm"
        }]
        response = SimpleNamespace(
            text=article,
            url="https://xaydungchinhsach.chinhphu.vn/nghi-dinh-414.htm",
            headers={"Content-Type":"text/html"}
        )
        with patch("scanner.collectors.fetch_response", return_value=response):
            result = enrich_items_from_detail(
                SimpleNamespace(), items, "https://news.google.com/rss",
                {
                    "detail_metadata_enrichment":True,
                    "require_pdf_attachment":True,
                    "allowed_final_domains":["xaydungchinhsach.chinhphu.vn"],
                    "pdf_allowed_domains":["chinhphu.vn","cdnchinhphu.vn"],
                    "detail_content_selectors":["article"]
                }
            )
        self.assertEqual(result[0]["doc_number"], "414/2026/NĐ-CP")
        self.assertEqual(
            result[0]["title"],
            "Nghị định số 414/2026/NĐ-CP quy định chi tiết, hướng dẫn thi hành Luật Tín ngưỡng, tôn giáo"
        )
        self.assertEqual(result[0]["pdf_url"],
                         "https://xdcs.cdnchinhphu.vn/files/414-2026-ndcp.pdf")
        self.assertEqual(result[0]["source_url"], items[0]["link"])

    def test_pdf_label_identity_is_not_overwritten_by_earlier_citation(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import enrich_items_from_detail

        article = """<html><article>
          <h1>Quy định mới về tín ngưỡng, tôn giáo</h1>
          <p>Tham khảo Nghị định 413/2026/NĐ-CP trước khi thực hiện.</p>
          <a href="https://xdcs.cdnchinhphu.vn/files/414.pdf">
            Toàn văn Nghị định 414/2026/NĐ-CP quy định chi tiết
          </a>
        </article></html>"""
        original = "https://xaydungchinhsach.chinhphu.vn/tin-tuc-414.htm"
        response = SimpleNamespace(
            text=article, url=original, headers={"Content-Type": "text/html"}
        )
        items = [{"title": "Quy định mới về tín ngưỡng, tôn giáo", "link": original}]
        with patch("scanner.collectors.fetch_response", return_value=response):
            result = enrich_items_from_detail(
                SimpleNamespace(), items, "https://xaydungchinhsach.chinhphu.vn",
                {"require_pdf_attachment": True,
                 "pdf_allowed_domains": ["chinhphu.vn", "cdnchinhphu.vn"]}
            )
        self.assertEqual(result[0]["doc_number"], "414/2026/NĐ-CP")
        self.assertEqual(result[0]["doc_type"], "Nghị định")
        self.assertEqual(result[0]["metadata_extracted_from"], "pdf_link_label")

    def test_generic_pdf_article_does_not_borrow_cited_decree_number(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import enrich_items_from_detail

        article = """<html><article>
          <h1>Những điểm mới trong chính sách</h1>
          <p>Theo Nghị định 413/2026/NĐ-CP đã ban hành trước đó.</p>
          <a href="https://xdcs.cdnchinhphu.vn/files/attachment.pdf">Tải PDF</a>
        </article></html>"""
        original = "https://xaydungchinhsach.chinhphu.vn/bai-viet.htm"
        response = SimpleNamespace(
            text=article, url=original, headers={"Content-Type": "text/html"}
        )
        items = [{"title": "Những điểm mới trong chính sách", "link": original}]
        with patch("scanner.collectors.fetch_response", return_value=response):
            result = enrich_items_from_detail(
                SimpleNamespace(), items, "https://xaydungchinhsach.chinhphu.vn",
                {"require_pdf_attachment": True,
                 "pdf_allowed_domains": ["chinhphu.vn", "cdnchinhphu.vn"]}
            )
        self.assertTrue(result[0]["pdf_url"].endswith("/attachment.pdf"))
        self.assertFalse(result[0].get("doc_number"))
        self.assertFalse(result[0].get("doc_type"))

    def test_detail_enrichment_replaces_unknown_number_placeholder(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import enrich_items_from_detail

        url = "https://ninhbinh.gov.vn/tin-tuc/424"
        article = """<html><article><h1>Quy định mới về mức đóng bảo hiểm</h1>
          <p>Chính phủ ban hành Nghị định 424/2026/NĐ-CP ngày 27/11/2026.</p>
        </article></html>"""
        items = [{
            "title": "Quy định mới về mức đóng bảo hiểm",
            "link": url, "doc_number": "Đang cập nhật"
        }]
        with patch("scanner.collectors.fetch_response", return_value=SimpleNamespace(
            text=article, url=url, headers={"Content-Type": "text/html"}
        )):
            result = enrich_items_from_detail(
                SimpleNamespace(), items,
                "https://ninhbinh.gov.vn/Default.aspx?pageid=27172",
                {"detail_metadata_enrichment": True, "max_detail_enrichment": 5,
                 "detail_content_selectors": ["article"]}
            )
        self.assertEqual(result[0]["doc_number"], "424/2026/NĐ-CP")

    def test_government_news_repairs_unstructured_cited_identity_but_not_catalogue(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import enrich_items_from_detail
        title="Chương trình hành động của Chính phủ phát triển công nghiệp vật liệu"
        link="https://baochinhphu.vn/chuong-trinh-102261223174331392.htm"
        html="<article><h1>"+title+"</h1><h2>(Chinhphu.vn) - Thay mặt Chính phủ, Phó Thủ tướng Thường trực Phạm Gia Túc ký Nghị quyết số 424/NQ-CP ngày 23/12/2026 thực hiện Kết luận số 83-KL/TW ngày 8/8/2026.</h2></article>"
        row={"title":title,"link":link,"doc_number":"83-KL/TW","doc_type":"Kết luận"}
        with patch("scanner.collectors.fetch_response",return_value=SimpleNamespace(text=html,url=link)):
            result=enrich_items_from_detail(SimpleNamespace(),[dict(row)],"https://baochinhphu.vn/",
                    {"detail_metadata_enrichment":True,"detail_content_selectors":["article"]})
            self.assertEqual(result[0]["doc_number"],"424/NQ-CP")
            self.assertEqual(result[0]["issue_date"],"2026-12-23")
            self.assertNotEqual(result[0].get("date_source"),"document_first_page")
            protected=enrich_items_from_detail(SimpleNamespace(),[{**row,"structured_number_evidence":True}],"https://baochinhphu.vn/",
                    {"detail_metadata_enrichment":True,"detail_content_selectors":["article"]})
            self.assertEqual(protected[0]["doc_number"],"83-KL/TW")

    def test_detail_article_body_enriches_missing_decree_number_and_issue_date(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import enrich_items_from_detail

        article = """<html><article>
          <h1>Quy định mới về mức đóng bảo hiểm</h1>
          <p>Phó Thủ tướng ký Nghị định số 424/2026/NĐ-CP ngày 27/11/2026.</p>
        </article></html>"""
        items = [{
            "title":"Quy định mới về mức đóng bảo hiểm",
            "link":"https://ninhbinh.gov.vn/tin-tuc/424"
        }]
        with patch("scanner.collectors.fetch_response", return_value=SimpleNamespace(text=article)):
            result = enrich_items_from_detail(
                SimpleNamespace(), items, "https://ninhbinh.gov.vn/Default.aspx?pageid=27172",
                {"detail_metadata_enrichment":True,"max_detail_enrichment":5,
                 "detail_content_selectors":["article"]}
            )
        self.assertEqual(result[0]["doc_number"], "424/2026/NĐ-CP")
        self.assertEqual(result[0]["doc_type"], "Nghị định")
        self.assertEqual(result[0]["issue_date"], "2026-11-27")
        self.assertNotIn("published_date", result[0])
        self.assertEqual(result[0]["metadata_extracted_from"], "detail_page")

    def test_official_document_number_columns_recognize_decrees_and_circulars(self):
        html = """<html><body><table>
          <tr><td>426/2026/NĐ-CP</td><td>27/11/2026</td>
            <td><a href="/van-ban/426">Quy định về chế độ, chính sách mới</a></td></tr>
          <tr><td>74/2026/TT-BCT</td><td>26/11/2026</td>
            <td><a href="/van-ban/74">Sửa đổi quy chuẩn kỹ thuật quốc gia</a></td></tr>
        </table></body></html>"""
        items, _ = parse_html_items(html, "https://vanban.chinhphu.vn/he-thong-van-ban", {
            "item_selector":"table tr",
            "title_selector":"td:nth-child(3) a[href]",
            "link_selector":"td:nth-child(3) a[href]",
            "document_number_selector":"td:nth-child(1)",
            "issue_date_selector":"td:nth-child(2)",
        })
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["doc_number"], "426/2026/NĐ-CP")
        self.assertEqual(items[0]["doc_type"], "Nghị định")
        self.assertEqual(items[1]["doc_number"], "74/2026/TT-BCT")
        self.assertEqual(items[1]["doc_type"], "Thông tư")
        self.assertEqual(items[0]["issue_date"], "27/11/2026")
        self.assertEqual(items[0]["title"], "Quy định về chế độ, chính sách mới")

    def test_feed_issued_and_updated_dates_keep_distinct_provenance(self):
        xml = b"""<feed><entry>
          <title>Thong tu 12/2026/TT-BTC quy dinh ve phi</title>
          <link href="https://example.gov.vn/vb/12"/>
          <issued>2026-11-12</issued>
          <updated>2026-11-29T10:00:00Z</updated>
        </entry></feed>"""
        items = parse_feed(xml)
        self.assertEqual(items[0]["issue_date"], "2026-11-12")
        self.assertEqual(items[0]["source_updated_date"], "2026-11-29T10:00:00Z")
        self.assertIsNone(items[0]["published_date"])

    def test_parse_rss_feed(self):
        xml=b"""<rss><channel><item><title>Thong tu 12/2026/TT-BTC</title><link>https://example.gov.vn/vb/12</link><pubDate>Mon, 16 Nov 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
        items=parse_feed(xml)
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]["link"],"https://example.gov.vn/vb/12")
        self.assertIsNotNone(items[0]["published_date"])

    def test_malformed_xml_is_reported_as_parser_error(self):
        with self.assertRaises(SourceFetchError) as ctx:
            parse_feed(b"<rss><channel><item>")
        self.assertEqual(ctx.exception.kind,"PARSER")

    def test_javascript_pager_is_not_returned_as_url(self):
        soup=BeautifulSoup('<a href="javascript:__doPostBack(\'pager\',\'10\')">Next</a>',"html.parser")
        self.assertIsNone(find_next_page(soup,"https://example.gov.vn/list",{"follow_pagination":True}))

    def test_real_next_page_url_is_preserved(self):
        soup=BeautifulSoup('<a rel="next" href="/list?page=2">Next</a>',"html.parser")
        self.assertEqual(find_next_page(soup,"https://example.gov.vn/list",{}),
                         "https://example.gov.vn/list?page=2")


    def test_generic_table_row_reads_number_and_date_outside_title_link(self):
        html="""<table><tbody><tr>
          <td>Số 123/2026/QĐ-UBND</td>
          <td><a href="/van-ban/123">Ban hành bảng giá đất áp dụng trên địa bàn</a></td>
          <td>16/11/2026</td>
        </tr></tbody></table>"""
        items,_=parse_html_items(html,"https://example.gov.vn/van-ban",{})
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]["doc_type"],"Quyết định")
        self.assertEqual(items[0]["doc_number"],"123/2026/QĐ-UBND")
        self.assertEqual(items[0]["published_date"],"2026-11-16")

    def test_table_document_row_extracts_number_and_issue_date(self):
        html="""<table><tbody><tr>
          <td>123-KL/TW</td><td><a href="/van-ban/123">Kết luận của Bộ Chính trị về công tác</a></td>
          <td>13/11/2026</td><td>13/11/2026</td>
        </tr></tbody></table>"""
        items,_=parse_html_items(html,"https://dangcongsan.vn/van-ban-cua-dang",{
            "item_selector":"table tr","title_selector":"td:nth-child(2) a",
            "link_selector":"td:nth-child(2) a","document_number_selector":"td:nth-child(1)",
            "issue_date_selector":"td:nth-child(3)"
        })
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]["doc_number"],"123-KL/TW")
        self.assertEqual(items[0]["doc_type"],"Kết luận")
        self.assertEqual(items[0]["issue_date"],"13/11/2026")
        self.assertEqual(items[0]["title"], "Kết luận của Bộ Chính trị về công tác")
        self.assertEqual(items[0]["issue_date"], "13/11/2026")
        self.assertIsNone(items[0]["published_date"])

    def test_detail_page_labelled_issue_date_has_priority(self):
        from scanner.collectors import extract_detail_date
        html='<html><body><div>Ngày ban hành: 10/11/2026</div><meta property="article:published_time" content="2026-11-16T10:00:00+07:00"></body></html>'
        result=extract_detail_date(html)
        self.assertEqual(result["date"],"2026-11-10")
        self.assertEqual(result["basis"],"issue_date_detail")

    def test_detail_page_meta_date_is_labelled_as_source_posted_date(self):
        from scanner.collectors import extract_detail_date
        html='<html><head><meta property="article:published_time" content="2026-11-16T10:00:00+07:00"></head></html>'
        result=extract_detail_date(html)
        self.assertEqual(result["date"],"2026-11-16")
        self.assertEqual(result["basis"],"source_posted_date_detail")

    def test_detail_page_dc_issued_metadata_is_not_mislabelled_as_posted_date(self):
        from scanner.collectors import extract_detail_date
        html = '''<html><head>
          <meta name="DC.date.issued" content="2026-11-10">
          <meta property="article:published_time" content="2026-11-16T10:00:00+07:00">
        </head></html>'''
        result = extract_detail_date(html)
        self.assertEqual(result["date"], "2026-11-10")
        self.assertEqual(result["basis"], "issue_date_detail")
        self.assertIn("dc.date.issued", result["evidence"])

    def test_arbitrary_old_citation_date_is_not_used_as_issue_date(self):
        from scanner.collectors import extract_detail_date
        html='<html><body>Nghị định 320/2025/NĐ-CP ngày 15/12/2025 được sửa đổi.</body></html>'
        result=extract_detail_date(html)
        self.assertEqual(result["basis"],"unknown")

    def test_google_news_link_is_not_used_as_source_date(self):
        from scanner.collectors import verify_document_detail_date
        result=verify_document_detail_date("https://news.google.com/rss/articles/example")
        self.assertEqual(result["basis"],"fetch_error")
        self.assertIn("không dùng ngày Google News",result["error"])

    def test_deduplicate_preserves_fallback_provenance(self):
        items=[{"title":"Nghi dinh 1/2026/ND-CP","link":"https://example.gov.vn/a",
                "published_date":None,"source_published_date":"2026-11-16","date_source":"fallback_aggregator"}]
        result=_deduplicate_items(items,20)
        self.assertEqual(result[0]["date_source"],"fallback_aggregator")
        self.assertIsNone(result[0]["published_date"])


    def test_discovery_rss_accepts_only_allowlisted_official_domains(self):
        from types import SimpleNamespace

        class FakeSession:
            def get(self, url, **kwargs):
                host = "chinhphu.vn" if "official" in url else "example.com"
                return SimpleNamespace(url=f"https://{host}/van-ban/1", ok=True)

        items = [
            {"title":"Nghị định 1/2026/NĐ-CP","link":"https://news.google.com/rss/articles/official"},
            {"title":"Nghị định 2/2026/NĐ-CP","link":"https://news.google.com/rss/articles/untrusted"},
        ]
        result = _resolve_aggregator_links(
            FakeSession(), items, {"allowed_final_domains":["chinhphu.vn"]}
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["link"], "https://chinhphu.vn/van-ban/1")


    def test_direct_rss_links_are_also_checked_against_allowlist(self):
        items = [
            {"title":"Nghị định 1/2026/NĐ-CP","link":"https://chinhphu.vn/van-ban/1"},
            {"title":"Nghị định 2/2026/NĐ-CP","link":"https://example.com/van-ban/2"},
        ]
        result = _resolve_aggregator_links(
            object(), items, {"allowed_final_domains":["chinhphu.vn"]}
        )
        self.assertEqual([row["link"] for row in result], ["https://chinhphu.vn/van-ban/1"])

    def test_configured_fallback_uses_registered_source_host_as_default_allowlist(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from scanner.collectors import scan_source

        xml=b"""<rss><channel>
          <item><title>Thong tu 25/2026/TT-BTC quy dinh ve phi</title>
            <link>https://news.google.com/rss/articles/example</link>
            <pubDate>Mon, 23 Nov 2026 10:00:00 GMT</pubDate></item>
        </channel></rss>"""
        response=SimpleNamespace(content=xml,url="https://news.google.com/rss",status_code=200)
        fake_session=SimpleNamespace(close=lambda:None)
        with patch("scanner.collectors.make_session",return_value=fake_session), \
             patch("scanner.collectors._collect_primary",side_effect=SourceFetchError("HTTP","HTTP 403",http_status=403)), \
             patch("scanner.collectors.fetch_response",return_value=response), \
             patch("scanner.collectors._resolve_aggregator_links",return_value=[]) as resolve:
            scan_source(
                {"name":"Agency","url":"https://www.agency.gov.vn/van-ban"},
                {"mode":"html","max_items":20,"max_pages":1,
                 "fallback_feed_urls":["https://news.google.com/rss/search?q=site%3Aagency.gov.vn"]}
            )
        self.assertEqual(resolve.call_args.args[2]["allowed_final_domains"],["agency.gov.vn"])


    def test_configured_listing_url_is_used_for_homepage_source(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import scan_source

        source = {"name": "Sở Xây dựng Quảng Ngãi", "url": "https://sxd.quangngai.gov.vn/"}
        listing_url = "https://sxd.quangngai.gov.vn/chi-dao-dieu-hanh/van-ban-so-xay-dung"
        seen = {}

        def fake_collect(session, url, config, max_items, max_pages, **kwargs):
            seen["url"] = url
            return ([{"title": "Công văn 1/SXD-VP về việc triển khai", "link": listing_url + "/1"}], 1, 200)

        fake_session = SimpleNamespace(close=lambda: None)
        with patch("scanner.collectors.make_session", return_value=fake_session), patch("scanner.collectors._collect_primary", side_effect=fake_collect):
            result = scan_source(source, {"listing_url": listing_url, "max_items": 20, "max_pages": 1})

        self.assertEqual(seen["url"], listing_url)
        self.assertEqual(len(result["items"]), 1)

    def test_syt_lam_dong_table_selectors_extract_number_and_issue_date(self):
        html = """<table><tbody><tr>
          <td>9901/SYT-TCCB</td><td>25/11/2026</td>
          <td><a href="/van-ban/9901">Báo cáo tình hình thực hiện nhiệm vụ</a></td>
          <td><a href="/files/9901.pdf">Tải về</a></td>
        </tr></tbody></table>"""
        items, _ = parse_html_items(html, "https://syt.lamdong.gov.vn/van-ban-quan-ly", {
            "item_selector": "table tr",
            "title_selector": "td:nth-child(3) a[href]",
            "link_selector": "td:nth-child(3) a[href]",
            "document_number_selector": "td:nth-child(1)",
            "issue_date_selector": "td:nth-child(2)",
        })
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["doc_number"], "9901/SYT-TCCB")
        self.assertEqual(items[0]["issue_date"], "25/11/2026")
        self.assertIsNone(items[0]["published_date"])
        self.assertEqual(items[0]["doc_type"], "Công văn")

    def test_sxd_quang_ngai_table_selectors_extract_number_and_issue_date(self):
        html = """<table><tbody><tr>
          <td>1</td><td>9731/SXD-VP</td><td>27/11/2026</td>
          <td><a href="/van-ban/9731">V/v báo cáo thực hiện nhiệm vụ công tác</a></td>
          <td></td><td>Công văn</td><td></td>
        </tr></tbody></table>"""
        items, _ = parse_html_items(html, "https://sxd.quangngai.gov.vn/chi-dao-dieu-hanh/van-ban-so-xay-dung", {
            "item_selector": "table tr",
            "title_selector": "td:nth-child(4) a[href]",
            "link_selector": "td:nth-child(4) a[href]",
            "document_number_selector": "td:nth-child(2)",
            "issue_date_selector": "td:nth-child(3)",
            "document_type_selector": "td:nth-child(6)",
        })
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["doc_number"], "9731/SXD-VP")
        self.assertEqual(items[0]["issue_date"], "27/11/2026")
        self.assertIsNone(items[0]["published_date"])
        self.assertEqual(items[0]["doc_type"], "Công văn")


    def test_ddgs_reference_fallback_accepts_only_exact_central_domain_results(self):
        from unittest.mock import patch

        class FakeDDGS:
            def __init__(self, timeout=10):
                self.timeout = timeout

            def text(self, query, **kwargs):
                return [
                    {
                        "title": "Thông tư số 151/2026/TT-BTC của Bộ Tài chính",
                        "href": "https://vanban.chinhphu.vn/?docid=219933&pageid=27160",
                        "body": "Số ký hiệu 151/2026/TT-BTC",
                        "date": "2026-10-09",
                    },
                    {
                        "title": "Công văn triển khai Thông tư 151/2026/TT-BTC",
                        "href": "https://snv.lamdong.gov.vn/van-ban/123",
                        "body": "151/2026/TT-BTC",
                    },

                    {
                        "title": "Triển khai Thông tư 151/2026/TT-BTC đến các đơn vị",
                        "href": "https://chinhphu.vn/tin-tuc/trien-khai-thong-tu-151",
                        "body": "151/2026/TT-BTC",
                    },
                    {
                        "title": "Unrelated central page",
                        "href": "https://vanban.chinhphu.vn/?docid=1",
                        "body": "No matching reference",
                    },
                ]

        with patch("ddgs.DDGS", FakeDDGS):
            items, error = search_central_reference_web(
                "151/2026/TT-BTC",
                ["vanban.chinhphu.vn", "chinhphu.vn"],
                max_results=8,
            )

        self.assertEqual(error, "")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["link"], "https://vanban.chinhphu.vn/?docid=219933&pageid=27160")
        self.assertIsNone(items[0]["published_date"])
        self.assertEqual(items[0]["source_published_date"], "2026-10-09")
        self.assertEqual(items[0]["doc_type"], "Thông tư")
        self.assertEqual(items[0]["doc_number"], "151/2026/TT-BTC")
        self.assertEqual(items[0]["agency"], "Bộ Tài chính")

    def test_ddgs_reference_fallback_reports_missing_dependency(self):
        from unittest.mock import patch
        import builtins

        real_import = builtins.__import__

        def import_without_ddgs(name, *args, **kwargs):
            if name == "ddgs":
                raise ImportError("not installed")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=import_without_ddgs):
            items, error = search_central_reference_web(
                "151/2026/TT-BTC", ["vanban.chinhphu.vn"]
            )

        self.assertEqual(items, [])
        self.assertEqual(error, "DDGS_NOT_INSTALLED")



    def test_original_central_result_validator_rejects_rollout_article(self):
        self.assertTrue(is_original_central_document_result(
            "Thông tư số 151/2026/TT-BTC của Bộ Tài chính",
            "https://vanban.chinhphu.vn/?docid=219933",
            "151/2026/TT-BTC"
        ))
        self.assertFalse(is_original_central_document_result(
            "Triển khai Thông tư 151/2026/TT-BTC đến các đơn vị",
            "https://chinhphu.vn/tin-tuc/trien-khai-thong-tu-151",
            "151/2026/TT-BTC"
        ))


if __name__=="__main__": unittest.main()


class DanangCatalogueTests(unittest.TestCase):
    url="https://danang.gov.vn/web/dng/van-ban-chi-dao-dieu-hanh/-/van-ban/23071"
    homepage="https://danang.gov.vn/web/dng/trang-chu/-/van-ban/23071"
    subject="Phát triển các ngành công nghiệp văn hoá thành phố Đà Nẵng đến năm 2030"
    html='<table class="bang"><tr><th>Số văn bản</th><td>666/KH-UBND</td></tr><tr><th>Trích yếu</th><td>'+subject+'</td></tr><tr><th>Hình thức văn bản</th><td>Kế hoạch</td></tr><tr><th>Ngày ban hành</th><td>24/12/2026</td></tr><tr><th>Cơ quan ban hành</th><td>Ủy ban Nhân dân thành phố</td></tr></table>'
    def test_real_ssr_listing_pairs_number_and_subject(self):
        fragment='<table><tr data-testid="van-ban-bang-dong"><td>1</td><td><a href="'+self.url+'">666/KH-UBND</a></td><td><a href="'+self.url+'">'+self.subject+'</a></td><td>24/12/2026</td><td>Kế hoạch</td></tr></table>'
        rows,_=parse_html_items(fragment,"https://danang.gov.vn/web/dng/van-ban-chi-dao-dieu-hanh",{})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["title"],"Kế hoạch 666/KH-UBND "+self.subject)
        self.assertEqual(rows[0]["issue_date"],"2026-12-24")
        self.assertTrue(rows[0]["structured_number_evidence"])
        self.assertIsNone(rows[0]["published_date"])
    def test_detail_subject_does_not_require_heading_number(self):
        from scanner.collectors import danang_detail_subject
        result=danang_detail_subject(BeautifulSoup(self.html,"html.parser"),self.homepage,"666/KH-UBND")
        self.assertEqual(result["title"],"Kế hoạch 666/KH-UBND "+self.subject)
        self.assertEqual(result["agency"],"UBND thành phố Đà Nẵng")
        self.assertEqual(danang_detail_subject(BeautifulSoup(self.html,"html.parser"),self.homepage,"665/KH-UBND"),{})
        self.assertEqual(danang_detail_subject(BeautifulSoup(self.html,"html.parser"),"https://example.gov.vn/web/dng/-/van-ban/23071","666/KH-UBND"),{})
    def test_number_only_title_forces_detail_even_when_other_fields_known(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scanner.collectors import enrich_items_from_detail
        item={"link":self.homepage,"title":"666/KH-UBND","doc_number":"666/KH-UBND","doc_type":"Kế hoạch","issue_date":"2026-12-24","structured_number_evidence":True,"structured_issue_date_evidence":True}
        with patch("scanner.collectors.fetch_response",return_value=SimpleNamespace(text=self.html,url=self.homepage,headers={})):
            rows=enrich_items_from_detail(SimpleNamespace(),[item],self.homepage,{"detail_metadata_enrichment":True,"discover_structured_document_first":True})
        self.assertEqual(rows[0]["title"],"Kế hoạch 666/KH-UBND "+self.subject)
        self.assertEqual(rows[0]["agency"],"UBND thành phố Đà Nẵng")
    def test_number_only_is_not_delivery_and_named_land_case_excluded(self):
        from scanner.normalizer import danang_number_only_title, classify_for_delivery, is_personal_or_one_off_document
        self.assertTrue(danang_number_only_title("Kế hoạch số 666/KH-UBND","666/KH-UBND",self.homepage))
        self.assertFalse(danang_number_only_title(self.subject,"666/KH-UBND",self.homepage))
        self.assertFalse(classify_for_delivery("666/KH-UBND","UBND thành phố Đà Nẵng","Kế hoạch","666/KH-UBND","Địa phương",issue_date="2026-12-24",evidence={"link":self.homepage,"structured_number_evidence":True,"structured_issue_date_evidence":True})[0])
        self.assertTrue(is_personal_or_one_off_document("Phê duyệt giá đất cụ thể làm cơ sở tính nghĩa vụ tài chính phát sinh (nếu có) do điều chỉnh quy hoạch đối với dự án Khu du lịch sinh thái Nam Ô thời điểm ngày 30/6/2025","Quyết định","5988/QĐ-UBND"))
        self.assertFalse(is_personal_or_one_off_document("Quy định trình tự phê duyệt giá đất cụ thể đối với dự án khu dân cư trên địa bàn thành phố","Quyết định","999/QĐ-UBND"))
    def test_exact_alias_does_not_remove_other_url_ids(self):
        from scanner.deduplication import document_url_key
        self.assertEqual(document_url_key(self.url),document_url_key(self.homepage))
        self.assertNotEqual(document_url_key(self.url),document_url_key(self.homepage.replace("23071","23044")))
        self.assertNotEqual(document_url_key(self.url),document_url_key(self.homepage+"?id=22"))
