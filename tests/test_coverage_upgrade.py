import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from scanner.collectors import parse_html_items
from scanner.document_header import cached_header_bytes
from scanner.session_watch import law_search_batches, law_candidate

class CoverageTests(unittest.TestCase):
    def test_dien_bien_icon_table_reads_own_fields(self):
        html='<table><tr><th>Tài liệu</th><th>Số ký hiệu</th><th>Ngày ban hành</th><th>Cơ quan ban hành</th><th>Trích yếu</th></tr><tr><td><a href="/file/one.pdf"><img src="/pdf.gif"></a></td><td>2663/QĐ-UBND</td><td>30/11/2026</td><td>UBND tỉnh Điện Biên</td><td>Phê duyệt danh mục đầu tư</td></tr></table>'
        rows,_=parse_html_items(html,"https://qppl.dienbien.gov.vn/list",{"parser":"dien_bien"})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["doc_number"],"2663/QĐ-UBND")
        self.assertEqual(rows[0]["issue_date"],"2026-11-30")
        self.assertEqual(rows[0]["agency"],"UBND tỉnh Điện Biên")
        self.assertEqual(rows[0]["attachment_candidates"][0]["url"],"https://qppl.dienbien.gov.vn/file/one.pdf")

    def test_changed_file_requires_new_parse_and_failures_not_cached(self):
        verified={"doc_number":"59/2026/TT-BYT","header_evidence":True}
        with patch("scanner.document_header.extract_header_bytes",return_value=verified) as parse:
            self.assertEqual(cached_header_bytes(b"cache-test-a","pdf"),verified)
            self.assertEqual(cached_header_bytes(b"cache-test-a","pdf"),verified)
            self.assertEqual(parse.call_count,1)
            cached_header_bytes(b"cache-test-b","pdf")
            self.assertEqual(parse.call_count,2)
        with patch("scanner.document_header.extract_header_bytes",return_value={}) as parse:
            cached_header_bytes(b"cache-test-failure","pdf")
            cached_header_bytes(b"cache-test-failure","pdf")
            self.assertEqual(parse.call_count,2)

    def test_session_catalog_is_rotated_and_not_proof_of_law(self):
        entries=[{"id":i,"query_title":"Luật Luật sư"} for i in range(38)]
        start=datetime(2026,12,1,0,0,tzinfo=timezone.utc)
        from datetime import timedelta
        found=set()
        for step in range(10):
            groups=law_search_batches(entries,start+timedelta(minutes=30*step))
            for group in groups: found.update(row["id"] for row in group)
        self.assertEqual(len(found),38)
        batch=entries[:1]
        valid={"title":"Luật Luật sư số 30/2026/QH16","doc_number":"30/2026/QH16","link":"https://luatvietnam.vn/luat-luat-su-30-2026-d1.html"}
        self.assertFalse(law_candidate({**valid,"title":"Luật Luật sư"},batch,2026))
        self.assertTrue(law_candidate(valid,batch,2026))
        self.assertFalse(law_candidate({**valid,"title":"Dự thảo Luật Luật sư"},batch,2026))
        self.assertFalse(law_candidate({**valid,"doc_number":"65/2006/QH11"},batch,2026))
        self.assertFalse(law_candidate({**valid,"link":"https://quochoi.vn/tintuc/Pages/tin.aspx?ItemID=123"},batch,2026))

if __name__=="__main__":
    unittest.main()
