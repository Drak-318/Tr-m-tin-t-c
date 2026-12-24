import unittest
from unittest.mock import patch
from scripts import pdf_identity_repair as repair

class AuditedIdentityRepairTests(unittest.TestCase):
    def test_manifest_matches_independent_pdf_audits(self):
        rows=repair.load_repairs()
        self.assertEqual(len(rows),7)
        self.assertEqual(len({r["ref"] for r in rows}),6)
        self.assertEqual(len({r["url"] for r in rows}),7)

    @patch.object(repair,"_post")
    @patch.object(repair,"check_receiver_version",return_value={"version":"15.17"})
    def test_old_receiver_never_writes(self,health,post):
        with self.assertRaises(RuntimeError): repair.run(True)
        post.assert_not_called()

    @patch.object(repair,"_post")
    @patch.object(repair,"check_receiver_version",return_value={"version":"15.18","pdf_identity_repair":1})
    def test_preview_default_and_apply_uses_exact_digest_without_retries(self,health,post):
        digest="a"*64
        p={"status":"pdf_identity_repair_preview","count":6,"digest":digest}
        post.return_value=p
        self.assertEqual(repair.run(),p)
        self.assertEqual(post.call_count,1)
        post.reset_mock()
        post.side_effect=[p,{"status":"pdf_identity_repair_applied","count":6,"digest":digest}]
        self.assertEqual(repair.run(True)["count"],6)
        self.assertEqual(post.call_count,2)
        self.assertEqual(post.call_args.args[0]["digest"],digest)
        self.assertEqual(post.call_args.kwargs["attempts"],1)

    @patch.object(repair,"_post")
    @patch.object(repair,"check_receiver_version",return_value={"version":"15.18","pdf_identity_repair":1})
    def test_unconfirmed_apply_is_not_success(self,health,post):
        post.side_effect=[{"status":"pdf_identity_repair_preview","count":6,"digest":"a"*64},
                          {"status":"pdf_identity_repair_applied","count":5,"digest":"a"*64}]
        with self.assertRaises(RuntimeError): repair.run(True)
        self.assertEqual(post.call_count,2)

if __name__=="__main__": unittest.main()
