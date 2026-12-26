import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scanner import source_discovery as discovery


class SourceDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "discovered_sources.json"
        self.patch = patch.object(discovery, "DISCOVERY_PATH", self.path)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_danang_policy_articles_move_from_sources_to_root_review(self):
        from scanner.source_urls import DANANG_POLICY_SOURCE,is_danang_policy_article
        from scanner.deep_document_discovery import is_article
        urls=["https://danang.gov.vn/web/dng/-/cac-chinh-sach-moi-noi-bat-trong-thang-4-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-12-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-5-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-6-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-7-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-8-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-9-2026",
              "https://danang.gov.vn/web/dng/-/nhieu-chinh-sach-moi-co-hieu-luc-tu-thang-11-2026",
              "https://danang.gov.vn/web/dng/-/nhung-chinh-sach-moi-cua-thanh-pho-co-hieu-luc-trong-thang-6-2026",
              "https://danang.gov.vn/web/dng/-/nhung-chinh-sach-moi-cua-thanh-pho-co-hieu-luc-tu-thang-8-2026",
              "https://danang.gov.vn/web/dng/-/nhung-chinh-sach-moi-noi-bat-co-hieu-luc-tu-thang-10-2026"]
        listing=DANANG_POLICY_SOURCE
        rows={url:{"status":"active","name":"Chính sách mới","anchor_label":"Bài chính sách","origin_url":"https://danang.gov.vn/chinh-sach-moi"} for url in urls}
        rows[listing]={"status":"active","name":"Chính sách mới"}
        other=urls[0].replace("danang.gov.vn","other.gov.vn")
        rows[other]={"status":"active","name":"Other"}
        discovery._write({"items":rows},self.path)
        self.assertEqual(set(r["url"] for r in discovery.active_sources(path=self.path)),{listing,other})
        self.assertEqual(set(r["link"] for r in discovery.danang_policy_article_seeds(path=self.path)),set(urls))
        self.assertTrue(all(is_article(u) for u in urls))
        self.assertFalse(is_article(listing))
        self.assertFalse(is_danang_policy_article(other))
        self.assertFalse(is_danang_policy_article(urls[0]+"?unknown=1"))
        self.assertFalse(is_danang_policy_article(urls[0].replace("thang-4","thang-13")))
        html=''.join(f'<a href="{u}">Chính sách mới tháng 4</a>' for u in urls)
        self.assertEqual(discovery.extract_source_candidates(html,listing),[])
        self.assertEqual(len(discovery._read(self.path)["items"]),len(rows))

    def test_legacy_active_details_are_not_recurring_sources(self):
        detail_urls=[
            "http://csdl.ubdt.gov.vn/noidung/vanban/Pages/chi-tiet-vbpq.aspx?ItemId=21157",
            "https://dbndthanhhoa.gov.vn/portal/Home/van-ban/details.aspx?v=2292",
            "https://luatvietnam.vn/van-hoa/van-ban-hop-nhat-21-2026-vbhn-tt-bvhttdl-2026-quy-dinh-to-chuc-thi-lien-hoan-van-nghe-quan-chung-456790-d5.html"
        ]
        listing="https://luatvietnam.vn/van-ban-luat-viet-nam.html?PageSize=20&PageIndex=2"
        rows={u:{"status":"active","name":"Test"} for u in detail_urls+[listing]}
        discovery._write({"items":rows},self.path)
        self.assertEqual([r["url"] for r in discovery.active_sources(path=self.path)],[listing])
        self.assertEqual(len(discovery._read(self.path)["items"]),4)

    def test_extracts_same_site_listing_link_only(self):
        html = """
        <a href="/van-ban-phap-luat">Văn bản pháp luật</a>
        <a href="https://other.gov.vn/van-ban">Văn bản ngoài</a>
        <a href="/van-ban/123">Thông tư số 12/2026/TT-BTC về phí</a>
        <a href="/news/latest">Tin mới</a>
        """
        rows = discovery.extract_source_candidates(
            html, "https://example.gov.vn/", "Cổng thông tin", "Văn Bản TW"
        )
        self.assertEqual(len(rows), 2)
        by_url = {row["url"]: row for row in rows}
        self.assertIn("https://example.gov.vn/van-ban-phap-luat", by_url)
        self.assertIn("https://other.gov.vn/van-ban", by_url)
        self.assertEqual(by_url["https://example.gov.vn/van-ban-phap-luat"]["status"], "pending")
        self.assertEqual(by_url["https://other.gov.vn/van-ban"]["group"], "Địa phương")


    def test_discovers_cross_agency_official_portal_as_hub_not_active_source(self):
        html = '<a href="https://snv.lamdong.gov.vn/">Sở Nội vụ tỉnh Lâm Đồng</a>'
        rows = discovery.extract_source_candidates(
            html, "https://moha.gov.vn/", "Cơ quan Trung ương", "Văn Bản TW"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://snv.lamdong.gov.vn/")
        self.assertEqual(rows[0]["group"], "Địa phương")
        self.assertEqual(rows[0]["candidate_kind"], "portal_hub")
        discovery.record_candidates(rows, path=self.path)
        self.assertEqual(discovery.active_sources(path=self.path), [])
        self.assertEqual(len(discovery.pending_candidates(path=self.path)), 1)

    def test_discovers_central_ministry_from_local_portal_directory(self):
        html = '<a href="https://moha.gov.vn/">Bộ Nội vụ</a>'
        rows = discovery.extract_source_candidates(
            html, "https://snv.lamdong.gov.vn/", "Sở Nội vụ Lâm Đồng", "Địa phương"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["group"], "Văn Bản TW")
        self.assertEqual(rows[0]["candidate_kind"], "portal_hub")

    def test_ignores_cross_site_non_official_or_unlabelled_links(self):
        html = '''
        <a href="https://example.com/van-ban">Văn bản</a>
        <a href="https://random.gov.vn/">Trang chủ</a>
        <a href="https://facebook.com/example">Sở Nội vụ</a>
        '''
        rows = discovery.extract_source_candidates(
            html, "https://moha.gov.vn/", "Bộ", "Văn Bản TW"
        )
        self.assertEqual(rows, [])

    def test_candidate_becomes_active_only_after_explicit_validation_update(self):
        rows = discovery.extract_source_candidates(
            '<a href="/van-ban">Văn bản</a>',
            "https://example.gov.vn/", "Cổng", "Văn Bản TW"
        )
        discovery.record_candidates(rows, path=self.path)
        self.assertEqual(len(discovery.pending_candidates(path=self.path)), 1)
        self.assertEqual(discovery.active_sources(path=self.path), [])
        url = rows[0]["url"]
        discovery.update_candidate(url, {"status": "active", "validated_document_count": 3}, path=self.path)
        self.assertEqual(discovery.pending_candidates(path=self.path), [])
        self.assertEqual(discovery.active_sources(path=self.path)[0]["url"], url)

    def test_repeated_candidate_is_not_duplicated(self):
        rows = discovery.extract_source_candidates(
            '<a href="/van-ban">Văn bản</a>',
            "https://example.gov.vn/", "Cổng", "Văn Bản TW"
        )
        self.assertEqual(discovery.record_candidates(rows, path=self.path), 1)
        self.assertEqual(discovery.record_candidates(rows, path=self.path), 0)
        self.assertEqual(len(discovery.pending_candidates(path=self.path)), 1)

    def test_document_detail_urls_are_not_auto_discovered_as_sources(self):
        html = '''
        <a href="/van-ban-cua-dang/chi-thi-so-16-ct-tw-ngay-02-11-2026-cua-ban-bi-thu-ve-day-manh-cong-tac.html">Văn bản của Đảng</a>
        <a href="/van-ban-cua-dang">Văn bản của Đảng</a>
        <a href="/tin-van-ban-moi-c186-article.html">Tin văn bản mới</a>
        <a href="/tin-van-ban-moi/doanh-nghiep-nho-va-vua-duoc-ho-tro-80-chi-phi-186-112349-article.html">Tin mới</a>
        '''
        rows = discovery.extract_source_candidates(
            html, "https://dangcongsan.vn/", "Cổng Đảng", "Văn Bản Đảng"
        )
        urls = {row["url"] for row in rows}
        self.assertIn("https://dangcongsan.vn/van-ban-cua-dang", urls)
        self.assertIn("https://dangcongsan.vn/tin-van-ban-moi-c186-article.html", urls)
        self.assertNotIn("https://dangcongsan.vn/van-ban-cua-dang/chi-thi-so-16-ct-tw-ngay-02-11-2026-cua-ban-bi-thu-ve-day-manh-cong-tac.html", urls)
        self.assertFalse(any("112349-article.html" in url for url in urls))

    def test_existing_active_detail_url_is_retained_but_not_scanned(self):
        rows = discovery.extract_source_candidates(
            '<a href="/van-ban">Văn bản</a>',
            "https://example.gov.vn/", "Cổng", "Văn Bản TW"
        )
        discovery.record_candidates(rows, path=self.path)
        listing_url = rows[0]["url"]
        detail_url = "https://example.gov.vn/van-ban/quyet-dinh-so-12-ngay-01-11-2026-ve-viec-abc-def-ghi-jkl-mno.html"
        discovery.record_candidates([{
            "url": detail_url, "name": "Quyết định số 12", "group": "Văn Bản TW",
            "status": "pending", "candidate_kind": "listing"
        }], path=self.path)
        discovery.update_candidate(listing_url, {"status": "active"}, path=self.path)
        discovery.update_candidate(detail_url, {"status": "active"}, path=self.path)
        active = discovery.active_sources(path=self.path)
        self.assertEqual([row["url"] for row in active], [listing_url])
        saved = discovery._read(self.path)["items"]
        self.assertEqual(saved[detail_url]["status"], "active")
        self.assertIn(detail_url, saved)

    def test_haiphong_short_detail_routes_are_never_recurring_or_validated(self):
        root="https://sonnmt.haiphong.gov.vn"
        details=[
            root+"/van-ban-chi-dao-dieu-hanh/hoi-nghi-tap-huan-kien-thuc-an-toan-thuc-pham-nam-2026-898239",
            root+"/van-ban-quy-pham-phap-luat/van-ban-hop-nhat-thong-tu-quy-dinh-ve-do-trong-luc-chi-tiet-996732",
            root+"/van-ban-quy-pham-phap-luat/van-ban-hop-nhat-thong-tu-quy-dinh-ve-kiem-dich-thuc-vat-noi-dia-996698",
            root+"/van-ban-chi-dao-dieu-hanh/chuong-trinh-cong-tac-nam-2026-cua-so-nong-nghiep-va-moi-truong-1012199"
        ]
        listings=[
            root+"/van-ban-quy-pham-phap-luat",
            root+"/van-ban-quy-pham-phap-luat?page=2",
            root+"/van-ban-chi-dao-dieu-hanh",
            root+"/he-thong-van-ban",
            root+"/van-ban-hanh-chinh",
        ]
        for url in details:
            self.assertTrue(discovery.looks_like_document_detail_url(url))
        for url in listings:
            self.assertFalse(discovery.looks_like_document_detail_url(url))
        page="".join(f'<a href="{url}">Danh mục văn bản</a>' for url in details+listings)
        candidates=discovery.extract_source_candidates(page,root+"/")
        self.assertEqual({r["url"] for r in candidates},set(listings))
        # Existing active and pending rows are retained verbatim; only their
        # listing-scheduler view excludes them. A parent still scans attachments.
        rows={}
        for index,url in enumerate(details+listings):
            rows[url]={"status":"active" if index%2==0 else "pending","attempts":0,
                       "name":"Danh mục văn bản","origin_url":listings[0],
                       "last_validation_status":"Hoạt động"}
        discovery._write({"items":rows},self.path)
        self.assertEqual({r["url"] for r in discovery.active_sources(path=self.path)},
                         {url for url in listings if rows[url]["status"]=="active"})
        self.assertEqual({r["url"] for r in discovery.pending_candidates(path=self.path,limit=20)},
                         {url for url in listings if rows[url]["status"]=="pending"})
        self.assertEqual(discovery._read(self.path)["items"],rows)
        self.assertFalse(discovery.looks_like_document_detail_url(
            "https://example.gov.vn/van-ban-quy-pham-phap-luat/chuyen-muc-123456"))

    def test_legacy_pending_details_do_not_consume_validation_slots(self):
        details=[
            "https://vanban.chinhphu.vn/?pageid=27160&docid=220852",
            "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/64-byt.signed.pdf",
            "https://luatvietnam.vn/y-te/thong-tu-64-2026-tt-byt-462100-d1.html",
        ]
        listing="https://example.gov.vn/van-ban-phap-luat"
        rows={u:{"status":"pending","attempts":0,"first_seen":"2026-11-01","name":"Văn bản"}
              for u in details+[listing]}
        discovery._write({"items":rows},self.path)
        self.assertEqual([r["url"] for r in discovery.pending_candidates(path=self.path,limit=1)],[listing])
        self.assertEqual(discovery._read(self.path)["items"],rows)

    def test_known_listing_html_urls_are_not_overfiltered(self):
        self.assertFalse(discovery.looks_like_document_detail_url("https://luatvietnam.vn/du-thao-moi.html"))
        self.assertFalse(discovery.looks_like_document_detail_url("https://bdttg.gov.vn/gop-y-du-thao-van-ban.htm"))
        self.assertFalse(discovery.looks_like_document_detail_url("https://luatvietnam.vn/tin-van-ban-moi-c186-article.html"))


if __name__ == "__main__":
    unittest.main()
