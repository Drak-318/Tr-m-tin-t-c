import unittest
from bs4 import BeautifulSoup
from scanner.normalizer import normalize_document_number, extract_doc_info, extract_central_references, issuer_from_document_number
from scanner.document_header import parse_header
from scanner.attachments import attachment_candidates
from scanner.collectors import parse_html_items

class MinistryDiscoveryRegression(unittest.TestCase):
    def test_ampersand_dispatch(self):
        ref="14443/BNV-CTL&BHXH"
        self.assertEqual(normalize_document_number(ref),ref)
        self.assertEqual(normalize_document_number("14443/BNV-CTL & BHXH"),ref)
        self.assertEqual(extract_doc_info("Công văn "+ref+" về phụ cấp công vụ"),("Công văn",ref))
        self.assertEqual(extract_central_references("Thực hiện Công văn "+ref),[ref])
        self.assertEqual(issuer_from_document_number(ref),"Bộ Nội vụ")
        self.assertEqual(normalize_document_number("14443/BNV-CTL&"),"")
        self.assertEqual(normalize_document_number("15/12/2026"),"")

    def test_interleaved_health_pdf_header(self):
        text="""BỘ Y TẾ      CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM
Độc lập - Tự do - Hạnh phúc
Số: 9641 /BYT-TCCB        Hà Nội, ngày 15 tháng 12 năm 2026    V/v hướng dẫn sắp xếp21:57:36đơn vị
sự nghiệp công lập lĩnh vực y tế
Kính gửi: Ủy ban nhân dân"""
        header=parse_header(text)
        self.assertEqual(header["doc_number"],"9641/BYT-TCCB")
        self.assertEqual(header["issue_date"],"2026-12-15")
        self.assertEqual(header["title"],"V/v hướng dẫn sắp xếp đơn vị sự nghiệp công lập lĩnh vực y tế")

    def test_scan_header_requires_number_and_date(self):
        base="""BỘ QUỐC PHÒNG
CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Độc lập - Tự do - Hạnh phúc
Số: 227/2026/TT-BQP    Hà Nội, ngày 15 tháng 12 năm 2026
THÔNG TƯ
Hướng dẫn thực hiện chế độ tiền thưởng
Căn cứ Nghị định số 161/2026/NĐ-CP"""
        self.assertEqual(parse_header(base)["doc_number"],"227/2026/TT-BQP")
        self.assertEqual(parse_header(base.replace("15 tháng 12 năm 2026","tháng 12 năm 2026")),{})

    def test_generic_download_pdf(self):
        html='<a href="/documents/123/document.pdf/abc123">Tải</a><a href="https://unrelated.example/x.pdf">Tải</a>'
        config={"discover_direct_pdf_links":True,"require_document_attachment":True,
                "strict_attachment_identity":True,"attachment_allowed_domains":["moh.gov.vn"]}
        items,_=parse_html_items(html,"https://moh.gov.vn/van-ban",config)
        self.assertEqual(len(items),1)
        self.assertTrue(items[0]["_direct_attachment_lead"])
        self.assertEqual(items[0]["attachment_candidates"][0]["number"],"")
        candidates=attachment_candidates(BeautifulSoup(html,"html.parser"),"https://moh.gov.vn/van-ban",["moh.gov.vn"])
        self.assertEqual(len(candidates),1)

if __name__=="__main__":
    unittest.main()
