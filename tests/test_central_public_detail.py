"""Regression for actual BCY, MAE and KCB public source structures."""
import unittest
from bs4 import BeautifulSoup
from unittest.mock import Mock,patch
from scanner.central_public_detail import record,detail_key,pending,matching_header,kcb_announcement
from scanner.normalizer import government_resolution_catalogue_status,is_legal_news_article,is_personal_or_one_off_document
from scanner.collectors import enrich_items_from_detail
from scanner.review_evidence import verify_review_evidence

BCY="https://bcy.gov.vn/?pageid=27218&p_steering=221225"
MAE="https://mae.gov.vn/van-ban-dieu-hanh-3715.htm"
KCB="https://kcb.vn/tin-tuc/huong-dan-kham-benh-chua-benh-tu-xa-va-ho-tro-kham-benh-chua-benh-tu-xa.html"
REF="460/2026/NĐ-CP";DAY="2026-12-28"
BT="Nghị định của Chính phủ quy định chi tiết một số điều và biện pháp thi hành Luật Dự trữ quốc gia về quản lý, sử dụng hàng dự trữ chiến lược"
BP="https://media.bcy.gov.vn/tw-bancoyeu/1/FileVanBanChiDao/460_2026_ndcp_28122026-signed.signed.pdf"
MT="Ban hành tiêu chí Nhãn sinh thái Việt Nam đối với Bao bì giấy tổng hợp dùng để đóng gói thực phẩm"
MP="https://mae.gov.vn/noidung/Lists/VanBanDieuHanh/Attachments/3715/Quyết định 4905-QĐ-BNNMT.pdf"
KT="Hướng dẫn khám bệnh, chữa bệnh từ xa và hỗ trợ khám bệnh, chữa bệnh từ xa"
def bcy(ref=REF,title=BT,kind="Nghị định",date="28/12/2026",file=BP):
    return f'''<table><tr><td class="col1">Số ký hiệu văn bản</td><td>{ref}</td></tr>
<tr><td>Ngày ban hành</td><td>{date}</td></tr><tr><td>Ngày hiệu lực</td><td>01/01/2027</td></tr>
<tr><td>Trích yếu nội dung</td><td>{title}</td></tr><tr><td>Hình thức văn bản</td><td>{kind}</td></tr>
<tr class="doc-list"><td>Tài liệu đính kèm</td><td><a href="{file}">Tải về</a></td></tr></table>
<table><tr><td><a href="https://media.bcy.gov.vn/tw-bancoyeu/1/FileVanBanChiDao/181-btc.signed.pdf">Tải về</a></td></tr></table>'''
def mae():
    return f'''<table class="contentvbdh"><tr><td>Số ký hiệu</td><td>4905/QĐ-BNNMT</td><td>Loại văn bản</td><td>Quyết định</td></tr>
<tr><td>Trích yếu</td><td colspan="3">{MT}</td></tr>
<tr><td>Cơ quan ban hành</td><td>Bộ Nông nghiệp và Môi trường</td><td>Ngày ban hành</td><td>29/12/2026</td></tr>
<tr><td>File đính kèm</td><td colspan="3"><a href="https://mae.gov.vn/noidung/Lists/VanBanDieuHanh/Attachments/3715/Phụ lục Quyết định 4905.pdf">Phụ lục</a><a href="{MP}">Bản chính</a></td></tr></table>'''
def article(day="30/12/2026"):
    return f'''<nav>Dự thảo xin ý kiến</nav><article><h1>{KT}</h1><p>Nhằm nâng cao chất lượng, Bộ Y tế đã ban hành Quyết định số 4128/QĐ-BYT ngày {day} về việc ban hành tài liệu chuyên môn “{KT}”. Nội dung tài liệu.</p></article>'''
def soup(x):return BeautifulSoup(x,"html.parser")
def status(row):return government_resolution_catalogue_status(row["title"],row.get("doc_number"),row.get("doc_type"),row)
class CentralPublicDetail(unittest.TestCase):
    def test_bcy_exact_fields_and_no_sidebar(self):
        row=record(soup(bcy()),BCY)
        self.assertEqual((row["doc_number"],row["agency"],row["issue_date"]),(REF,"Chính phủ",DAY))
        self.assertEqual([r["url"] for r in row["attachment_candidates"]],[BP])
        self.assertFalse(row.get("header_evidence"))
        self.assertFalse(pending(row["title"],REF,"Nghị định",{**row,"link":BCY}))
        for html in (bcy(kind="Thông tư"),bcy(date="28/12/2025"),bcy(file=BP.replace("460_","999_")),
                     bcy()+bcy(),bcy().replace("Số ký hiệu văn bản","Số dẫn chiếu")):
            self.assertIsNone(record(soup(html),BCY))
        self.assertIsNone(detail_key(BCY+"&foo=1"))
    def test_bcy_known_ttg_not_guessed_by_portal(self):
        url=BCY.replace("221225","221227");ref="2612/QĐ-TTg";title="Quyết định của Thủ tướng Chính phủ ban hành Kế hoạch triển khai thi hành luật"
        f=BP.replace("460_2026_ndcp_28122026-signed.signed","2612_qdttg_28122026_3-signed")
        x=record(soup(bcy(ref,title,"Quyết định",file=f)),url)
        self.assertEqual(x["agency"],"Thủ tướng Chính phủ")
        self.assertIsNone(record(soup(bcy(ref,"Quyết định về nội dung không ghi cơ quan", "Quyết định",file=f)),url))
    def test_mae_own_pdf_excludes_appendix(self):
        x=record(soup(mae()),MAE)
        self.assertEqual(x["doc_number"],"4905/QĐ-BNNMT")
        self.assertEqual([r["url"] for r in x["attachment_candidates"]],[MP])
        self.assertIn(MT,x["title"])
        self.assertIsNone(record(soup(mae().replace("Attachments/3715/Quyết","Attachments/3716/Quyết")),MAE))
    def test_hold_blank_central_number_and_generic_title(self):
        for row,html,ref,issuer in (
            ({"link":BCY,"title":BT,"doc_type":"Nghị định","agency":"Ban cơ yếu chính phủ","issue_date":DAY},bcy(),REF,"Chính phủ"),
            ({"link":MAE,"title":"4905/QĐ-BNNMT","doc_number":"4905/QĐ-BNNMT","doc_type":"Quyết định","agency":"Bộ Nông nghiệp và Môi trường","issue_date":"2026-12-29"},mae(),"4905/QĐ-BNNMT","Bộ Nông nghiệp và Môi trường")):
            self.assertEqual(status(row),"pending")
            with patch("scanner.collectors.fetch_response",return_value=Mock(url=row["link"],text=html,headers={"Content-Type":"text/html"})):
                enrich_items_from_detail(Mock(),[row],row["link"],{"detail_metadata_enrichment":True})
            self.assertEqual((row["doc_number"],row["agency"]),(ref,issuer))
            self.assertEqual(status(row),"")
    def test_review_only_exact_file_header_proof(self):
        row={"link":BCY,"title":BT,"doc_number":REF,"doc_type":"Nghị định","require_original_header":True}
        header={"header_evidence":True,"doc_number":REF,"doc_type":"Nghị định","issue_date":DAY,"agency":"Chính phủ"}
        for h,expected in [(header,DAY),({**header,"issue_date":"2025-12-28"},""),({**header,"agency":"Ban cơ yếu chính phủ"},"")]:
            with patch("scanner.review_evidence.fetch_response",return_value=Mock(url=BCY,text=bcy())),patch("scanner.review_evidence.verify_document_attachment",return_value=(BP,"pdf","")) as v,patch("scanner.review_evidence.fetch_document_header",return_value=h):
                # Restrict to declared public source; the exact own BCY path adds only sanctioned publisher CDN.
                proof=verify_review_evidence(row)
            self.assertEqual(proof["date"],expected)
            self.assertEqual(v.call_args.args[1],BP)
    def test_kcb_news_lead_not_main_instrument(self):
        self.assertTrue(is_legal_news_article(KCB))
        self.assertFalse(is_legal_news_article("https://kcb.vn/van-ban/chi-dao-dieu-hanh"))
        x=kcb_announcement(soup(article()),KCB)
        self.assertEqual((x["doc_number"],x["issue_date"]),("4128/QĐ-BYT","2026-12-30"))
        self.assertTrue(x["require_original_header"])
        self.assertFalse(x.get("header_evidence"))
        self.assertIsNone(kcb_announcement(soup(article().replace("đã ban hành","đề xuất ban hành")),KCB))
        self.assertIsNone(kcb_announcement(soup(article().replace("Bộ Y tế","Sở Y tế")),KCB))
        self.assertIsNone(kcb_announcement(soup(article()),KCB+"?different=1"))
        cfg={"detail_metadata_enrichment":True}
        with patch("scanner.collectors.fetch_response",return_value=Mock(url=KCB,text=article(),headers={"Content-Type":"text/html"})):
            enrich_items_from_detail(Mock(),[{"link":KCB,"title":KT}],KCB,cfg)
        self.assertEqual(cfg["_central_announcement_reviews"][0]["doc_number"],"4128/QĐ-BYT")
    def test_kcb_numbered_announcement_lead_never_proves_attachment(self):
        url="https://kcb.vn/tin-tuc/quyet-dinh-4031-qd-byt-ban-hanh-tai-lieu-chuyen-mon-huong-dan-chan-doan-va-dieu-tri-dai-thao-duong-tip-2-.html"
        subject="Hướng dẫn chẩn đoán và điều trị đái tháo đường típ 2"
        html=f'''<article><div>Thứ sáu, 25/12/2026 | 16:15</div>
        <h1>Quyết định 4031/QĐ-BYT ban hành tài liệu chuyên môn "{subject}"</h1>
        <a href="/upload/2005611/20261225/QD__Ban_hanh_Huong_dan_CD__va_DT_DTD_tip2_2026.12.22_final.signed_8290c.pdf">PDF</a>
        <p>Tài liệu chuyên môn {subject} được áp dụng tại các cơ sở khám, chữa bệnh trong cả nước.</p>
        <p>Ngày 25/12, Bộ Y tế đã có Quyết định 4031/QĐ-BYT ban hành Tài liệu chuyên môn {subject} được áp dụng tại các cơ sở khám, chữa bệnh trong cả nước.</p></article>'''
        lead=kcb_announcement(soup(html),url)
        self.assertEqual((lead["doc_number"],lead["issue_date"],lead["agency"]),("4031/QĐ-BYT","2026-12-25","Bộ Y tế"))
        self.assertTrue(lead["review_lead"])
        self.assertTrue(lead["require_original_header"])
        self.assertFalse(lead.get("header_evidence"))
        self.assertFalse(lead.get("attachment_url"))
        self.assertFalse(lead.get("structured_number_evidence"))
        for bad in (html.replace("Ngày 25/12,","Ngày 24/12,"),
                    html.replace("25/12/2026 | 16:15",""),
                    html.replace("đã có Quyết định","đề xuất Quyết định"),
                    html.replace("Bộ Y tế đã có Quyết định 4031","Bộ Y tế đã có Quyết định 4032"),
                    html.replace(subject+" được áp dụng",subject+" khác được áp dụng"),
                    html.replace("16:15","16:15 26/12/2026 | 16:15")):
            self.assertIsNone(kcb_announcement(soup(bad),url))
        self.assertIsNone(kcb_announcement(soup(html),url.replace("4031","4032")))
        cfg={"detail_metadata_enrichment":True}
        with patch("scanner.collectors.fetch_response",return_value=Mock(url=url,text=html,headers={"Content-Type":"text/html"})):
            enrich_items_from_detail(Mock(),[{"link":url,"title":"Quyết định 4031/QĐ-BYT ban hành tài liệu chuyên môn "+subject}],url,cfg)
        self.assertEqual(cfg["_central_announcement_reviews"][0]["doc_number"],"4031/QĐ-BYT")

    def test_individual_complaint_disposition(self):
        for title in ["Quyết định số 4195/QĐ-UBND Về việc đình chỉ giải quyết khiếu nại của ông Nguyễn Văn An",
                      "Quyết định số 4195/QĐ-UBND Về việc đình chỉ giải quyết khiếu nại của bà Trần Thị Hạnh"]:
            self.assertTrue(is_personal_or_one_off_document(title,"Quyết định","4195/QĐ-UBND"))
        for title in ["Quyết định về quy trình đình chỉ giải quyết khiếu nại","Quyết định đình chỉ giải quyết khiếu nại của ông, bà", "Quyết định đình chỉ giải quyết khiếu nại của tổ chức"]:
            self.assertFalse(is_personal_or_one_off_document(title,"Quyết định","4195/QĐ-UBND"))
