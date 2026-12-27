import unittest
import tempfile
from pathlib import Path
from bs4 import BeautifulSoup
from scanner.collectors import parse_html_items
from scanner.medinet import medinet_catalogue_rows
from scanner.source_urls import medinet_catalogue_parent, medinet_document_detail_pair
from scanner.deep_document_discovery import is_article
from scanner import source_discovery


HOST="https://medinet.hochiminhcity.gov.vn"
ROOT=HOST+"/van-ban-cua-so-y-te-vb4639.aspx"
DETAIL="/van-ban-cua-so-y-te/quyet-dinh-so-5649qd-ubnd-ngay-2882026-ve-viec-bai-bo-quyet-dinh-so-052003qd-ub-vbct4639-76261.aspx"
NQ="/van-ban-phap-luat/bai-bo-nghi-quyet-so-1272016nq-hdnd-tphcm-cu-va-nghi-quyet-so-482017nq-hdnd-ba-vbct1291-74992.aspx"
NO_NUM="/van-ban-qlnn-ve-y-te/loi-hieu-trieu-phong-chong-dich-covid-19-cua-bo-truong-bo-y-te-nguyen-thanh-long-vbct4638-44093.aspx"
TITLE="Quyết định số 5649/QĐ-UBND ngày 28/8/2026 Về việc bãi bỏ Quyết định số 05/2003/QĐ-UB ngày 06/01/2003"
# Observed Gov GridView: number/subject links identical; file lives in subject
# cell, publishing department and posting date are separate labelled columns.
def row(num,title,url,day):
    return f'<tr><td>1</td><td><a class="timkiemtieude" href="{url}" title="{title}">{num}</a></td><td><a class="timkiemtieude" href="{url}" title="{title}">{title}</a><b>Đính kèm file:</b><a href="https://admin.medinet.gov.vn/old.pdf">filename.pdf</a></td><td>Văn bản của Sở Y tế</td><td>Sở Y tế TP. Hồ Chí Minh</td><td>{day}</td></tr>'


def page(rows):
    return '<a href="/van-ban/Contact.aspx">Văn bản liên hệ</a><table id="plcall_Documents1_grvmn"><tr><th>STT</th><th>Số văn bản</th><th>Tiêu đề</th><th>Loại tài liệu</th><th>Phòng ban</th><th>Ngày đăng</th></tr>'+rows+'<tr><td colspan="6"><table><tr><td><span>1</span></td><td><a href="javascript:__doPostBack(1,2)">2</a></td></tr></table></td></tr></table>'


class MedinetCatalogueTests(unittest.TestCase):
    def test_own_number_and_posting_date_not_cited_identity_or_issuance(self):
        html=page(row("5649/QĐ-UBND",TITLE,DETAIL,"02-10-2026")+
                  row("Nghị quyết 525/2025/NQ-HĐND ngày 14/12/2025","Bãi bỏ Nghị quyết số 127/2016/NQ-HĐND",NQ,"04-04-2026")+
                  row("","Lời hiệu triệu; thực hiện Quyết định số 1053/QĐ-BYT",NO_NUM,"13-05-2021"))
        rows,_=parse_html_items(html,ROOT,{})
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[0]["doc_number"],"5649/QĐ-UBND")
        self.assertEqual(rows[0]["title"],TITLE)
        self.assertEqual(rows[0]["published_date"],"2026-10-02")
        self.assertEqual(rows[0]["source_published_date"],"2026-10-02")
        self.assertEqual(rows[1]["doc_number"],"525/2025/NQ-HĐND")
        self.assertNotIn("doc_number",rows[2])
        self.assertTrue(rows[2]["_sitemap_attachment_only"])
        for item in rows:
            self.assertNotIn("issue_date",item)
            self.assertNotIn("agency",item)
            self.assertNotIn("header_evidence",item)
            self.assertNotIn("attachment_url",item)
            self.assertTrue(is_article(item["link"]))

    def test_unknown_layout_falls_back_and_unknown_routes_remain(self):
        html=page(row("5649/QĐ-UBND",TITLE,DETAIL,"02-10-2026"))
        self.assertIsNone(medinet_catalogue_rows(BeautifulSoup(html.replace("Ngày đăng","Ngày ban hành"),"html.parser"),ROOT))
        self.assertIsNone(medinet_catalogue_rows(BeautifulSoup(html,"html.parser"),ROOT+"?unknown=1"))
        self.assertIsNone(medinet_catalogue_rows(BeautifulSoup(html.replace(DETAIL,NQ,1),"html.parser"),ROOT))
        self.assertIsNone(medinet_document_detail_pair(HOST+DETAIL+"?unknown=1"))
        self.assertIsNone(medinet_document_detail_pair("https://other.gov.vn"+DETAIL))
        self.assertIsNone(medinet_document_detail_pair(HOST+DETAIL.replace("vbct4639","vbct1291")))
        self.assertEqual(medinet_catalogue_parent(HOST+DETAIL),ROOT)
        self.assertEqual(medinet_catalogue_parent(ROOT),"")
        # Public cross-category links are article leads; no inferred listing alias.
        cross=HOST+"/van-ban-chi-dao-dieu-hanh/chi-thi-so-11ct-ubnd-cua-uy-ban-nhan-dan-thanh-pho-vbct4677-60381.aspx"
        self.assertTrue(is_article(cross))
        self.assertEqual(medinet_catalogue_parent(cross),"")

    def test_legacy_detail_rehomed_without_registry_deletion(self):
        status={HOST+DETAIL:{"status":"active","origin_url":ROOT},
                HOST+NQ:{"status":"active"} ,ROOT:{"status":"active"}}
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"sources.json"
            source_discovery._write({"items":status},p)
            self.assertEqual([r["url"] for r in source_discovery.active_sources(path=p)],[ROOT])
            self.assertEqual([r["link"] for r in source_discovery.medinet_catalogue_article_seeds(ROOT,path=p)],[HOST+DETAIL])
            self.assertEqual(source_discovery.medinet_catalogue_article_seeds("",path=p),[])
            self.assertEqual(source_discovery._read(p)["items"],status)


if __name__=="__main__":
    unittest.main()
