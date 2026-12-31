import io
import unittest
import zipfile
from unittest.mock import Mock,patch
from bs4 import BeautifulSoup
from scanner.attachments import attachment_candidates,verify_document_attachment
from scanner.collectors import parse_html_items

class AttachmentTests(unittest.TestCase):
    def test_candidates_match_number_and_ignore_decorative_images(self):
        soup=BeautifulSoup('''<div><a href="/a.docx">Toàn văn Thông tư 54/2026/TT-BYT</a><a href="/b.pdf">Thông tư 53/2026/TT-BYT</a><img src="/logo.png" alt="Logo"><a href="/signed.png">Ảnh văn bản gốc</a><a href="https://evil.example/a.pdf">Tải về</a></div>''',"html.parser")
        got=attachment_candidates(soup,"https://moh.gov.vn/news",["moh.gov.vn"],"54/2026/TT-BYT")
        self.assertEqual([x["url"] for x in got],["https://moh.gov.vn/a.docx","https://moh.gov.vn/signed.png"])
        self.assertTrue(got[1]["scan"])

    def test_literal_pdf_before_equal_rank_pdfjs_viewer(self):
        path="/upload/2007219/20261231/123_2026_TT_BGDDT.signed_ab13_5d504.pdf"
        viewer="/3rdparty/pdfjs/web/viewer.html?file="+path
        soup=BeautifulSoup(f'<iframe src="{viewer}"></iframe><a href="{path}">Thông tư Quy định tổ chức bữa ăn</a>',"html.parser")
        got=attachment_candidates(soup,"https://moet.gov.vn/van-ban",["moet.gov.vn"],"123/2026/TT-BGDĐT")
        self.assertEqual(got[0]["url"],"https://moet.gov.vn"+path)
        self.assertIn("viewer.html?file=",got[1]["url"])
        self.assertEqual(got[0]["score"],got[1]["score"])
        # A query-based attachment with the exact own number must still
        # outrank a direct but unidentified file. No guessed URLs.
        soup=BeautifulSoup('<a href="/other.pdf">Tải về</a><a href="/download?id=12&amp;filename=original.pdf">Thông tư 123/2026/TT-BGDĐT</a>',"html.parser")
        got=attachment_candidates(soup,"https://moet.gov.vn/van-ban",["moet.gov.vn"],"123/2026/TT-BGDĐT")
        self.assertIn("/download?",got[0]["url"])
        self.assertEqual(got[0]["number"],"123/2026/TT-BGDĐT")

    def test_verify_formats_and_reject_html(self):
        b=io.BytesIO()
        with zipfile.ZipFile(b,"w") as z:
            z.writestr("[Content_Types].xml","<Types/>")
            z.writestr("word/document.xml","<document/>")
        for name,blob,scan,expected in [
            ("a.pdf",b"%PDF-1.7\n",False,"pdf"),
            ("a.docx",b.getvalue(),False,"docx"),
            ("a.doc",bytes.fromhex("D0CF11E0A1B11AE1")+b"word",False,"doc"),
            ("a.png",b"\x89PNG\r\n\x1a\n",True,"png"),
            ("a.png",b"\x89PNG\r\n\x1a\n",False,""),
            ("a.pdf",b"<html>Login required</html>",False,""),
            ("a.docx",b"PK\x03\x04invalid",False,""),
        ]:
            with self.subTest(name=name,expected=expected):
                response=Mock(status_code=200,headers={})
                response.iter_content.return_value=iter([blob])
                session=Mock()
                session.get.return_value=response
                url,kind,error=verify_document_attachment(session,"https://moh.gov.vn/"+name,["moh.gov.vn"],allow_scan=scan)
                self.assertEqual(kind,expected)
                self.assertEqual(bool(url),bool(expected))
                self.assertEqual(bool(error),not bool(expected))
                response.close.assert_called_once()

    def test_redirect_outside_allowlist(self):
        session=Mock()
        session.get.return_value=Mock(status_code=302,headers={"Location":"https://evil.example/a.pdf"})
        self.assertEqual(verify_document_attachment(session,"https://moh.gov.vn/a.pdf",["moh.gov.vn"])[2],"ATTACHMENT_HOST_NOT_ALLOWED")
        self.assertEqual(session.get.call_count,1)

    def test_government_row_uses_own_attachment(self):
        html='<table><tr><td>54/2026/TT-BYT</td><td>29/11/2026</td><td><a href="/?docid=1">Thông tư về y tế</a><a href="https://datafiles.chinhphu.vn/54.docx">Tài liệu đính kèm</a></td></tr></table>'
        items,_=parse_html_items(html,"https://vanban.chinhphu.vn/",{"item_selector":"table tr","title_selector":"td:nth-child(3) a","link_selector":"td:nth-child(3) a","document_number_selector":"td:nth-child(1)","issue_date_selector":"td:nth-child(2)","require_document_attachment":True,"attachment_allowed_domains":["chinhphu.vn"]})
        self.assertEqual(items[0]["doc_number"],"54/2026/TT-BYT")
        self.assertEqual(items[0]["attachment_candidates"][0]["url"],"https://datafiles.chinhphu.vn/54.docx")

if __name__=="__main__":
    unittest.main()
