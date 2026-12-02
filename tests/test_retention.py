import unittest
from datetime import datetime
from scanner.retention import plan_result_retention, row_digest


class RetentionTests(unittest.TestCase):
    def test_only_exact_archived_old_rows_qualify(self):
        old=["01/10/2026 10:00:00","Thông tư","Bộ Y tế","Thông tư 12","12/2026/TT-BYT","https://example.gov.vn/12","fp12","Văn bản quy phạm pháp luật"]
        fresh=["30/11/2026 10:00:00",*old[1:]]
        missing_time=["",*old[1:]]
        changed=[*old[:3],"Tiêu đề đã sửa",*old[4:]]
        archive={row_digest(old):old,row_digest(fresh):fresh}
        plan=plan_result_retention([(2,fresh),(3,missing_time),(4,old),(5,changed)],archive,datetime(2026,12,1))
        self.assertEqual(plan["eligible"],[{"row":4,"digest":row_digest(old)}])
        self.assertEqual(plan["retained"],{"recent":1,"unknown_or_incomplete":1,"not_archived":1})
        self.assertTrue(plan["dry_run"])

    def test_corrupt_archive_fails_closed(self):
        row=["01/10/2026 10:00:00","Thông tư","Bộ Y tế","Tiêu đề","12/2026/TT-BYT","https://example.gov.vn/12","fp12","Nhóm"]
        self.assertEqual(plan_result_retention([(2,row)],{row_digest(row):["invalid"]},datetime(2026,12,1))["eligible"],[])


    def test_public_repository_cannot_apply_exact_sheet_archive(self):
        from unittest.mock import patch
        from scripts import archive_results
        with patch("sys.argv",["archive_results","--apply"]), patch.dict("os.environ",{"ARCHIVE_REPOSITORY_PRIVATE":"false"}), patch.object(archive_results,"check_receiver_version") as check:
            with self.assertRaisesRegex(RuntimeError,"private GitHub repository"):
                archive_results.main()
        check.assert_not_called()
