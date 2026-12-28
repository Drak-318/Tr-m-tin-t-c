import copy
import hashlib
import unittest
from unittest.mock import Mock,patch
from scripts import local_identity_repair as repair

class LocalIdentityRepairTests(unittest.TestCase):
    def setUp(self):
        self.e=repair.load_repair();e=self.e
        old={"doc_number":e["old_number"],"doc_type":e["doc_type"],"title":e["old_title"],
             "agency":e["old_agency"],"link":e["old_url"],"source_url":e["old_url"],"fingerprint":e["old_fingerprint"],
             "document_date":e["issue_date"],"date_basis":e["old_date_basis"],"category":e["category"],
             "sheets_receipt":[e["old_number"],e["old_agency"],e["old_url"]],"first_seen":"preserve","last_seen":"preserve"}
        otherkey="number:74/2026/NQ-HĐND|issuer:NQ-HĐND|locality:lâm đồng|authority:hđnd"
        self.state={"documents":{e["old_identity"]:old,otherkey:{"doc_number":e["ref"],"title":"Other province","agency":"HĐND tỉnh Lâm Đồng","link":"other"}},
                    "urls":{e["old_url"]:e["old_identity"],"old-alias":e["old_identity"],"other":otherkey}}
        self.receipt=repair.expected_receipt(e)

    def test_exact_migration_preserves_other_provinces_and_old_url(self):
        e=self.e;before=copy.deepcopy(self.state)
        new=repair.apply_verified_memory(self.state,e,self.receipt)
        self.assertEqual(self.state,before)
        self.assertEqual(len(new["documents"]),len(before["documents"]))
        self.assertNotIn(e["old_identity"],new["documents"])
        self.assertEqual(new["urls"][e["old_url"]],e["identity"])
        self.assertEqual(new["urls"][e["pdf_url"]],e["identity"])
        self.assertEqual(new["urls"]["old-alias"],e["identity"])
        self.assertEqual(new["documents"][e["identity"]]["first_seen"],"preserve")
        self.assertEqual(new["documents"][e["identity"]]["date_basis"],"issue_date_attachment")
        self.assertEqual(repair.validate_state(new,e),"new")
        self.assertEqual(repair.apply_verified_memory(new,e,self.receipt),new)
        self.assertEqual(new["documents"][new["urls"]["other"]],before["documents"][before["urls"]["other"]])

    def test_changed_state_duplicate_or_partial_receipt_fail(self):
        e=self.e
        for ch in ({"title":"changed"},{"fingerprint":"changed"},{"date_basis":"issue_date"},{"sheets_receipt":None}):
            bad=copy.deepcopy(self.state);bad["documents"][e["old_identity"]].update(ch)
            with self.assertRaises(RuntimeError):repair.apply_verified_memory(bad,e,self.receipt)
        duplicate=copy.deepcopy(self.state)
        dupkey=e["identity"].replace("authority:hđnd","authority:hội đồng nhân dân")
        duplicate["documents"][dupkey]={"doc_number":e["ref"],"title":e["title"],"link":"duplicate"}
        with self.assertRaises(RuntimeError):repair.apply_verified_memory(duplicate,e,self.receipt)
        with self.assertRaises(RuntimeError):repair.apply_verified_memory(self.state,e,{**self.receipt,"pdf_url":"wrong"})

    @patch.object(repair,"verify_pdf_bytes")
    @patch.object(repair,"_post")
    @patch.object(repair,"check_receiver_version",return_value={"version":"15.18","central_issuer_repair_batches":1})
    def test_old_receiver_never_fetches_or_mutates(self,health,post,verify):
        with patch.object(repair,"load_state",return_value=self.state),patch.object(repair,"_write_json") as write:
            with self.assertRaises(RuntimeError):repair.run(True)
            verify.assert_not_called();post.assert_not_called();write.assert_not_called()

    @patch.object(repair,"verify_pdf_bytes")
    @patch.object(repair,"_post")
    @patch.object(repair,"check_receiver_version",return_value={"version":"15.18","local_identity_repair":1})
    def test_preview_apply_and_bad_readback(self,health,post,verify):
        digest="b"*64
        preview={"status":"local_identity_repair_preview","count":1,"digest":digest}
        applied={"status":"local_identity_repair_applied","count":1,"digest":digest,"verified":self.receipt}
        with patch.object(repair,"load_state",return_value=self.state),patch.object(repair,"_write_json") as write:
            post.return_value=preview
            self.assertEqual(repair.run(),preview);write.assert_not_called()
            post.reset_mock();post.side_effect=[preview,{**applied,"verified":None}]
            with self.assertRaises(RuntimeError):repair.run(True)
            write.assert_not_called()
            post.reset_mock();post.side_effect=[preview,applied]
            self.assertEqual(repair.run(True),applied)
            write.assert_called_once()
            self.assertEqual(post.call_args.kwargs["attempts"],1)
            self.assertEqual(repair.validate_state(write.call_args.args[1],self.e),"new")

    @patch.object(repair.requests,"get")
    def test_pdf_proof_revalidation_rejects_changed_bytes_and_redirect(self,get):
        b=b"%PDF-1.5\nexample"
        # Use tiny local fixture to exercise exact byte checking, never a live request.
        e={**self.e,"pdf_bytes":len(b),"pdf_sha256":hashlib.sha256(b).hexdigest()}
        response=Mock(status_code=200,iter_content=Mock(return_value=[b]))
        get.return_value.__enter__.return_value=response
        repair.verify_pdf_bytes(e)
        self.assertEqual(get.call_args.kwargs["allow_redirects"],False)
        response.iter_content.return_value=[b+b"x"]
        with self.assertRaises(RuntimeError):repair.verify_pdf_bytes(e)
        response.status_code=302
        with self.assertRaises(RuntimeError):repair.verify_pdf_bytes(e)
