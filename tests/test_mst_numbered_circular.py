import unittest
from unittest.mock import MagicMock,patch
from bs4 import BeautifulSoup
from scanner.mst_consolidated import numbered_circular_candidate,fetch_numbered_circular,AGENCY
from scanner.review_evidence import verify_review_evidence
from scanner.collectors import SourceFetchError

PAGE="https://mst.gov.vn/van-ban-phap-luat/35624.htm"
PDF="https://mic.mediacdn.vn/document/2026/12/31/tt822026-1798729999961810381512.pdf"
REF="82/2026/TT-BKHCN"
TITLE="Sửa đổi, bổ sung Thông tư số 19/2026/TT-BKHCN ngày 30/4/2026 về quy chuẩn kỹ thuật"
ROW={"link":PAGE,"doc_number":REF}
HTML=f"""<div id="vbct1"><div class="vb__dtable"><div class="row"><div class="label">Số hiệu</div><div class="value">{REF}</div></div>
<div class="row"><div class="label">Trích yếu nội dung</div><div class="value">Thông tư {TITLE}</div></div>
<div class="row"><div class="label">Ngày ban hành</div><div class="value">31/12/2026</div></div>
<div class="row"><div class="label">Ngày có hiệu lực</div><div class="value">01/01/2027</div></div>
<div class="row"><div class="label">Cơ quan ban hành</div><div class="value">{AGENCY}</div></div>
<div class="row"><div class="label">Hình thức văn bản</div><div class="value">Thông tư</div></div>
</div></div><a class="doc-download" href="{PDF}">TT82_2026.pdf</a>"""
HEADER={"doc_number":REF,"issue_date":"2026-12-31","doc_type":"Thông tư","agency":AGENCY,"title":TITLE,
        "issuer_masthead_parser":2,"issuer_masthead_evidence":True,"header_evidence":True}

class MstNumberedCircularTests(unittest.TestCase):
    def soup(self, html=HTML):
        return BeautifulSoup(html,"html.parser")

    def test_exact_labelled_catalogue_and_literal_cdn_file(self):
        lead=numbered_circular_candidate(self.soup(),PAGE,REF)
        self.assertEqual(lead["url"],PDF)
        self.assertEqual(lead["issue_date"],"2026-12-31")
        for html,page in (
            (HTML.replace(REF,"19/2026/TT-BKHCN"),PAGE),
            (HTML.replace("tt822026","tt192026"),PAGE),
            (HTML.replace("mic.mediacdn.vn","example.org"),PAGE),
            (HTML.replace(PDF,PDF+"?foo=bar"),PAGE),
            (HTML+f'<a class="doc-download" href="{PDF}">dup</a>',PAGE),
            (HTML,PAGE.replace("mst.gov.vn","example.org")),
            (HTML.replace(AGENCY,"Bộ Tài chính"),PAGE),
            (HTML.replace("Ngày ban hành","Ngày đăng"),PAGE),
        ):
            self.assertFalse(numbered_circular_candidate(self.soup(html),page,REF))

    def test_actual_first_page_required_for_delivery(self):
        with patch("scanner.document_header.fetch_document_header",return_value=HEADER) as fetch:
            proof,error=fetch_numbered_circular(MagicMock(),self.soup(),PAGE,ROW,{})
            self.assertEqual(error,"")
            self.assertEqual(proof["attachment_url"],PDF)
            self.assertEqual(proof["date_source"],"document_first_page")
            self.assertEqual(fetch.call_args.args[3],["mic.mediacdn.vn"])
        for changes in ({"doc_number":"19/2026/TT-BKHCN"},{"issue_date":"2027-01-01"},{"agency":"Bộ Tài chính"},
                        {"issuer_masthead_evidence":False},{"title":"Khác"},{"header_evidence":False}):
            with patch("scanner.document_header.fetch_document_header",return_value={**HEADER,**changes}):
                self.assertFalse(fetch_numbered_circular(MagicMock(),self.soup(),PAGE,ROW,{})[0])
        with patch("scanner.document_header.fetch_document_header") as fetch:
            self.assertFalse(fetch_numbered_circular(MagicMock(),self.soup(),PAGE.replace("35624","35625"),ROW,{})[0])
            self.assertFalse(fetch_numbered_circular(MagicMock(),self.soup(),PAGE,{**ROW,"issue_date":"2027-01-01","structured_issue_date_evidence":True},{})[0])
            fetch.assert_not_called()

    def test_durable_review_stops_on_denial_and_does_not_global_allow_cdn(self):
        response=MagicMock(url=PAGE,text=HTML)
        with patch("scanner.review_evidence.fetch_response",return_value=response),patch("scanner.document_header.fetch_document_header",return_value=HEADER):
            proof=verify_review_evidence(ROW,allowed_domains=["mst.gov.vn"])
        self.assertEqual(proof["attachment_url"],PDF)
        self.assertEqual(proof["date"],"2026-12-31")
        def denied(*args):
            args[4]["_header_error"]="ATTACHMENT_HEADER_HTTP_403"
            return {}
        with patch("scanner.review_evidence.fetch_response",return_value=response),patch("scanner.document_header.fetch_document_header",side_effect=denied) as fetch:
            result=verify_review_evidence(ROW,allowed_domains=["mst.gov.vn"])
            self.assertTrue(result["access_restricted"])
            self.assertEqual(result["attachment_error"],"ATTACHMENT_HTTP_403")
            fetch.assert_called_once()
        with patch("scanner.review_evidence.fetch_response",side_effect=SourceFetchError("RATE_LIMIT","429",429,PAGE)):
            result=verify_review_evidence(ROW,allowed_domains=["mst.gov.vn"])
            self.assertTrue(result["access_restricted"])
            self.assertEqual(result["attachment_error"],"ATTACHMENT_HTTP_429")
        with patch("scanner.review_evidence.fetch_response") as fetch:
            self.assertEqual(verify_review_evidence(ROW,check_attachments=False)["error"],"MST_ORIGINAL_PENDING")
            fetch.assert_not_called()
