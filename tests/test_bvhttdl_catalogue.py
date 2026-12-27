import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from bs4 import BeautifulSoup
from scanner.bvhttdl import catalogue_rows, detail_record, header_agrees
from scanner.collectors import parse_html_items, find_next_page, SourceFetchError
from scanner.source_urls import BVHTTDL_ROOT, bvhttdl_detail_id, migrated_bvhttdl_catalogue
from scanner.deep_document_discovery import is_article
from scanner import source_discovery
from scanner.pdf_completion import document_delivery_link
from scanner.persistent_memory import RunSeenIndex
from scanner.review_evidence import verify_review_evidence

ROOT=BVHTTDL_ROOT
HOST="https://bvhttdl.gov.vn"
MAIN="/uploads/pdf/2026/12/25/cv-8920.pdf"
CITED="/uploads/pdf/2026/12/25/79-cd-ttg-15122026-1-signed.pdf"
DETAIL="/van-ban-chi-tiet?vbid=123113"
AGENCY="Bộ Văn hóa, Thể thao và Du lịch"
SUBJECT="Công văn v/v triển khai Công điện số 79/CĐ-TTg ngày 15/12/2026 của Thủ tướng Chính phủ về bảo đảm trật tự, an toàn giao thông dịp nghỉ Tết"


def row(num,title,agency,day,detail,attachments):
    return (f'<tr><td>1</td><td><a href="{detail}">{num}</a></td>'
            f'<td><a href="{detail}">{title}</a></td><td>{agency}</td><td>{day}</td><td>'
            + "".join(f'<a href="{href}">{href.rsplit("/",1)[-1]}</a>' for href in attachments)+"</td></tr>")


def page(rows,current=1,total=566):
    return ('<table class="vb-table"><thead><tr>'
            + "".join(f"<th>{name}</th>" for name in ["STT","Số/Ký hiệu","Trích yếu","Đơn vị ban hành","Ngày ban hành","Tài liệu đính kèm"])
            + '</tr></thead><tbody>'+rows+'</tbody></table>'
            + f'<script>window.__PAGING__ = {{ currentPage: {current}, totalPages: {total} }};</script>')


def detail_doc(record,related=None):
    return "<html><script>window.__VB_DETAIL__ = "+json.dumps(record,ensure_ascii=False)+"; window.__VB_OTHER__ = "+json.dumps(related or [],ensure_ascii=False)+";</script></html>"


def record():
    return {"ID":123113,"SoKyHieu":"8920/BVHTTDL-VP","TrichYeu":SUBJECT,
            "NgayBanHanh":"2026-12-24T00:00:00","TenCoQuanBanHanh":AGENCY,
            "TaiLieuDinhKem":json.dumps([{"RelativeUrl":MAIN,"FileUrl":MAIN,"StoredName":"cv-8920.pdf","UploadedByUserId":"not-exported"},
                                         {"RelativeUrl":CITED,"StoredName":"79-cd-ttg-15122026-1-signed.pdf"}])}


class BVHTTDLTests(unittest.TestCase):
    def test_real_table_controls_own_number_date_and_issuer_not_citations(self):
        html=page(row("8920/BVHTTDL-VP",SUBJECT,AGENCY,"24/12/2026",DETAIL,[MAIN,CITED])+
            row("2049/VP-TKTH","Công văn v/v triển khai thực hiện Công điện số 75/CĐ-TTg ngày 24/11/2026",AGENCY,"25/11/2026","/van-ban-chi-tiet?vbid=123075",["/uploads/pdf/2026/11/27/cv-trien-khai.pdf"])+
            row("7946/BVHTTDL-VHTTCSGĐ","Công văn v/v triển khai thực hiện Kế hoạch số 89 - KH/BTGTW","Bộ Văn hoá, Thông tin và Thể thao","25/11/2026","/van-ban-chi-tiet?vbid=123080",["/uploads/pdf/2026/12/02/cv-7946.pdf"])+
            row("24/2026/VBHN-NĐ-BVHTTDL","Nghị định Quy định về hoạt động thông tin cơ sở",AGENCY,"10/12/2026","/van-ban-chi-tiet?vbid=123093",[]))
        rows,_=parse_html_items(html,ROOT,{})
        self.assertEqual([r["doc_number"] for r in rows],["8920/BVHTTDL-VP","2049/VP-TKTH","7946/BVHTTDL-VHTTCSGĐ","24/2026/VBHN-NĐ-BVHTTDL"])
        self.assertEqual(rows[0]["issue_date"],"2026-12-24")
        self.assertEqual(rows[0]["agency"],AGENCY)
        self.assertEqual(rows[0]["doc_type"],"Công văn")
        self.assertTrue(rows[0]["title"].startswith("Công văn 8920/BVHTTDL-VP"))
        self.assertEqual([a["url"] for a in rows[0]["attachment_candidates"]],[HOST+MAIN,HOST+CITED])
        self.assertTrue(all(not a["number"] for a in rows[0]["attachment_candidates"]))
        self.assertNotIn("attachment_url",rows[0])
        self.assertNotIn("header_evidence",rows[0])
        self.assertIsNone(rows[0]["published_date"])
        self.assertTrue(rows[2]["bvhttdl_agency_review"])
        self.assertNotIn("structured_agency_evidence",rows[2])
        self.assertNotIn("agency",rows[2])
        self.assertEqual(rows[3]["doc_type"],"Văn bản hợp nhất")

    def test_public_pagination_scoped_to_exact_root_and_filter(self):
        s=BeautifulSoup(page(row("8920/BVHTTDL-VP",SUBJECT,AGENCY,"24/12/2026",DETAIL,[MAIN]),2,3),"html.parser")
        self.assertEqual(find_next_page(s,ROOT+"?nhom=2&page=2",{}),ROOT+"?nhom=2&page=3")
        self.assertIsNone(find_next_page(s,ROOT+"?page=1",{}))
        self.assertIsNone(find_next_page(s,ROOT+"?page=2&other=1",{}))
        self.assertIsNone(find_next_page(BeautifulSoup(str(s).replace("totalPages: 3","totalPages: 2"),"html.parser"),ROOT+"?page=2",{}))
        self.assertIsNone(catalogue_rows(s,ROOT+"?page=2&other=1"))
        with self.assertRaises(SourceFetchError):
            parse_html_items(str(s).replace("Ngày ban hành","Ngày đăng"),ROOT+"?page=2",{})
        with self.assertRaises(SourceFetchError):
            parse_html_items(str(s).replace(DETAIL,"/van-ban-chi-tiet?vbid=123114",1),ROOT+"?page=2",{})

    def test_own_detail_literal_not_related_or_foreign_file(self):
        obj=record()
        obj["TaiLieuDinhKem"]=json.dumps(json.loads(obj["TaiLieuDinhKem"])+[
              {"RelativeUrl":"https://evil.example/a.pdf","StoredName":"bad.pdf"},
              {"RelativeUrl":"/uploads/pdf/2026/12/25/extra.pdf","FileUrl":MAIN}])
        soup=BeautifulSoup(detail_doc(obj,[{"ID":123114,"SoKyHieu":"79/CĐ-TTG"}]),"html.parser")
        out=detail_record(soup,HOST+DETAIL)
        self.assertEqual(out["doc_number"],"8920/BVHTTDL-VP")
        self.assertEqual(out["issue_date"],"2026-12-24")
        self.assertEqual([c["url"] for c in out["attachment_candidates"]],[HOST+MAIN,HOST+CITED])
        self.assertNotIn("UploadedByUserId",json.dumps(out))
        self.assertIsNone(detail_record(soup,HOST+DETAIL.replace("123113","123114")))
        self.assertIsNone(detail_record(soup,HOST+DETAIL+"&page=2"))
        self.assertIsNone(detail_record(BeautifulSoup(detail_doc({**obj,"ID":123114}),"html.parser"),HOST+DETAIL))
        self.assertIsNone(detail_record(BeautifulSoup(detail_doc(obj)+detail_doc(obj),"html.parser"),HOST+DETAIL))

    def test_review_selects_exact_own_header_and_rejects_conflicting_catalogue(self):
        obj=record()
        obj["TaiLieuDinhKem"]=json.dumps([{"RelativeUrl":CITED},{"RelativeUrl":MAIN}])
        url=HOST+DETAIL
        response=SimpleNamespace(url=url,text=detail_doc(obj))
        bad={"doc_number":"79/CĐ-TTG","agency":"Thủ tướng Chính phủ","issue_date":"2026-12-15","header_evidence":True}
        good={"doc_number":"8920/BVHTTDL-VP","agency":AGENCY,"issue_date":"2026-12-24","header_evidence":True,"doc_type":"Công văn"}
        with patch("scanner.review_evidence.make_session",return_value=Mock()), \
             patch("scanner.review_evidence.fetch_response",return_value=response), \
             patch("scanner.review_evidence.verify_document_attachment",side_effect=lambda s,u,*a,**kw:(u,"pdf","")) as verify, \
             patch("scanner.review_evidence.fetch_document_header",side_effect=[bad,good]):
            result=verify_review_evidence({"link":url,"doc_number":"8920/BVHTTDL-VP"})
        self.assertEqual(result["attachment_url"],HOST+MAIN)
        self.assertEqual(result["date"],"2026-12-24")
        self.assertTrue(result["header_evidence"])
        self.assertEqual(verify.call_count,2)
        with patch("scanner.review_evidence.make_session",return_value=Mock()), \
             patch("scanner.review_evidence.fetch_response",return_value=response), \
             patch("scanner.review_evidence.verify_document_attachment") as verify:
            result=verify_review_evidence({"link":url,"doc_number":"79/CĐ-TTG"})
        self.assertTrue(result["date_conflict"])
        verify.assert_not_called()
        item=detail_record(BeautifulSoup(response.text,"html.parser"),url)
        self.assertTrue(header_agrees(item,good))
        self.assertFalse(header_agrees(item,{**good,"issue_date":"2026-12-25"}))
        self.assertFalse(header_agrees(item,{**good,"agency":"Bộ Tài chính"}))

    def test_legacy_aliases_and_seed_registry_no_deletion_or_repeat_detail_scan(self):
        old=ROOT+".htm"; old2=HOST+"/van-ban-quanly.htm"; url=HOST+DETAIL
        self.assertEqual(migrated_bvhttdl_catalogue(old),ROOT)
        self.assertEqual(migrated_bvhttdl_catalogue(old2),ROOT)
        self.assertEqual(migrated_bvhttdl_catalogue(ROOT+"?nhom=1"),"")
        self.assertEqual(migrated_bvhttdl_catalogue(url),"")
        self.assertTrue(is_article(url))
        self.assertEqual(bvhttdl_detail_id(url),"123113")
        state={url:{"status":"pending","origin_url":ROOT+"?nhom=2","anchor_label":SUBJECT},
               ROOT:{"status":"active"},ROOT+"?nhom=1":{"status":"active"}}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"sources.json"
            source_discovery._write({"items":state},path)
            self.assertEqual([r["url"] for r in source_discovery.active_sources(path=path)],[ROOT,ROOT+"?nhom=1"])
            self.assertEqual(source_discovery.pending_candidates(path=path),[])
            self.assertEqual([r["link"] for r in source_discovery.bvhttdl_article_seeds(path=path)],[url])
            self.assertEqual(source_discovery._read(path)["items"],state)
        item=detail_record(BeautifulSoup(detail_doc(record()),"html.parser"),url)
        self.assertEqual(document_delivery_link(item),url)
        self.assertEqual(document_delivery_link({**item,"structured_agency_evidence":False}),"")

    def test_known_existing_detail_key_blocks_new_identity_without_deletion(self):
        idx=RunSeenIndex()
        url=HOST+"/van-ban-chi-tiet?vbid=123075"
        idx.add("historic-cited-number",url)
        self.assertTrue(idx.contains("new-own-2049",url))

    def test_conflicted_catalogue_requires_printed_masthead_not_number_inference(self):
        from scanner.document_header import parse_header
        title="Công văn v/v triển khai thực hiện Kế hoạch số 89 - KH/BTGTW"
        html=page(row("7946/BVHTTDL-VHTTCSGĐ",title,"Bộ Văn hoá, Thông tin và Thể thao","25/11/2026","/van-ban-chi-tiet?vbid=123080",["/uploads/pdf/2026/12/02/cv-7946.pdf"]))
        item=catalogue_rows(BeautifulSoup(html,"html.parser"),ROOT)[0]
        text="BỘ VĂN HÓA, THỂ THAO VÀ DU LỊCH\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nĐộc lập - Tự do - Hạnh phúc\nSố: 7946/BVHTTDL-VHTTCSGĐ\nHà Nội, ngày 25 tháng 11 năm 2026\nV/v triển khai thực hiện Kế hoạch\nKính gửi:"
        header=parse_header(text)
        self.assertEqual(header["doc_number"],"7946/BVHTTDL-VHTTCSGĐ")
        self.assertTrue(header["issuer_masthead_evidence"])
        self.assertTrue(header_agrees(item,header))
        inferred=parse_header(text.replace("BỘ VĂN HÓA, THỂ THAO VÀ DU LỊCH","BỘ TÀI CHÍNH"))
        self.assertNotIn("issuer_masthead_evidence",inferred)
        self.assertFalse(header_agrees(item,inferred))
