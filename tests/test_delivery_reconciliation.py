import unittest
from unittest.mock import patch
from scanner.delivery_reconciliation import audit, reconcile

class ReadbackTests(unittest.TestCase):
    def test_missing_is_not_acknowledged(self):
        doc={"identity":"url:https://example.gov.vn/a","link":"https://example.gov.vn/a"}
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[{**doc,"status":"missing"}]}):
            self.assertEqual(list(audit([doc]).values()),["missing"])

    def test_readback_transports_issue_date_not_source_posting_date(self):
        docs=[]
        for i,basis in enumerate(("issue_date", "issue_date_detail", "issue_date_attachment",
                                  "source_posted_date", "session_vote_date_detail", "", None)):
            docs.append({"identity":str(i),"link":f"https://example.gov.vn/{i}",
                         "document_date":"2026-10-30","date_basis":basis})
        response={"status":"delivery_audit","results":[
            {"identity":d["identity"],"link":d["link"],"status":"alias_visible"} for d in docs]}
        with patch("scanner.delivery_reconciliation._post",return_value=response) as post:
            self.assertEqual(len(audit(docs)),len(docs))
            sent=post.call_args.args[0]["documents"]
        self.assertEqual([d.get("issue_date") for d in sent],
                         ["2026-10-30"]*3+[None]*4)
        self.assertEqual([d["identity"] for d in sent],[d["identity"] for d in docs])

    def test_receipt_mismatch_fails(self):
        doc={"identity":"a","link":"https://example.gov.vn/a"}
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[{"identity":"b","link":doc["link"],"status":"visible"}]}):
            with self.assertRaises(RuntimeError):
                audit([doc])

    def test_legacy_receiver_does_not_guess_missing(self):
        with patch("scanner.delivery_reconciliation.check_receiver_version",return_value={"version":"15.15"}):
            self.assertEqual(reconcile({"documents":{}}),[])

    def test_receiver_trims_trailing_slash_but_keeps_original_key(self):
        doc={"identity":"url:https://example.gov.vn/a/","link":"https://example.gov.vn/a/?page=2"}
        receipt={**doc,"link":"https://example.gov.vn/a?page=2","status":"visible"}
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[receipt]}):
            self.assertEqual(audit([doc]),{(doc["identity"],doc["link"]):"visible"})

    def test_thanh_hoa_receiver_alias_keeps_original_requested_url(self):
        doc={"identity":"a","link":"https://dbndthanhhoa.gov.vn/portal/home/van-ban/details.aspx?v=2292"}
        receipt={**doc,"link":doc["link"].replace("/home/","/Home/"),"status":"visible"}
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[receipt]}):
            self.assertEqual(audit([doc]),{("a",doc["link"]):"visible"})
        receipt["link"]=receipt["link"].replace("2292","2293")
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[receipt]}):
            with self.assertRaises(RuntimeError): audit([doc])

    def test_different_path_still_rejected(self):
        doc={"identity":"a","link":"https://example.gov.vn/a/"}
        receipt={**doc,"link":"https://example.gov.vn/b","status":"visible"}
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[receipt]}):
            with self.assertRaises(RuntimeError):audit([doc])


class RetiredCatalogueTests(unittest.TestCase):
    previous="https://kiemtra-phapche.hcm.edu.vn/van-ban/thong-tu-so-972026tt-bgddt-quy-dinh-to-chuc-va-hoat-dong-giam-sat-danh-gia-to-c/vbct/41014/91256"
    pdf="https://kiemtra-phapche.hcm.edu.vn/tai/abc/def/972026ttbgddtsigned81d0197b5.pdf"
    title="Thông tư số 97/2026/TT-BGDĐT quy định tổ chức và hoạt động; giám sát, đánh giá tổ chức kiểm định chất lượng giáo dục"

    def setUp(self):
        self.row={"identity":"legacy","link":self.previous,"doc_number":"97/2026/TT-BGD","title":self.title,"agency":"Phòng Kiểm tra - Pháp chế TP.HCM",
                  "category":"Văn bản quy phạm pháp luật","date_basis":"source_posted_date","document_date":"2026-12-03","doc_type":"Thông tư","fingerprint":"74bd3c9fe22fb4c6e799df485b43ef22d5bc31d2b47756860a764271d0b89f85"}
        self.original={**self.row,"identity":"correct","link":self.pdf,"doc_number":"97/2026/TT-BGDĐT","agency":"Bộ Giáo dục và Đào tạo","document_date":"2026-11-26","date_basis":"issue_date_attachment"}
        self.item={"status":"delivered","receipt_status":"pdf_updated","previous_link":self.previous,
                   "proof":{"doc_number":"97/2026/TT-BGDĐT","attachment_url":self.pdf,"date_source":"document_first_page","date":"2026-11-26","agency":"Bộ Giáo dục và Đào tạo"}}
        self.queue={"items":{"97/2026/TT-BGDĐT":self.item}}

    def test_exact_replacement_and_bad_number_not_replayed(self):
        from scanner.delivery_reconciliation import retired_pdf_catalogues,replay_block_reason
        retired=retired_pdf_catalogues(self.queue)
        self.assertEqual(replay_block_reason(self.row,retired),"truncated_own_number")
        self.assertEqual(replay_block_reason({**self.row,"doc_number":"97/2026/TT-BGDĐT"},retired),"replaced_pdf_catalogue")
        self.assertEqual(replay_block_reason(self.original,retired),"")
        self.assertEqual(replay_block_reason({**self.original,"link":self.previous+"7"},retired),"")
    def test_no_receipt_no_retirement(self):
        from scanner.delivery_reconciliation import retired_pdf_catalogues
        for delta in ({"receipt_status":""},{"status":"ready"},{"proof":{**self.item["proof"],"doc_number":"98/2026/TT-BGDĐT"}},
                      {"proof":{**self.item["proof"],"date_source":"filename"}}):
            self.assertEqual(retired_pdf_catalogues({"items":{"97/2026/TT-BGDĐT":{**self.item,**delta}}}),set())
    def test_audit_keeps_current_pdf_and_preserves_memory(self):
        state={"documents":{"legacy":self.row,"correct":self.original}}
        with patch("scanner.delivery_reconciliation.check_receiver_version",return_value={"delivery_audit":1}), patch("scanner.delivery_reconciliation.eligible",return_value=True), patch("scanner.delivery_reconciliation.audit",return_value={("correct",self.pdf):"missing"}) as audit_mock:
            self.assertEqual(reconcile(state,pdf_queue=self.queue),[self.original])
            self.assertEqual(audit_mock.call_args.args[0],[self.original])
        self.assertEqual(state["documents"]["legacy"],self.row)
