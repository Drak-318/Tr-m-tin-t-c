import unittest

from scanner.pipeline_roles import PIPELINE_ROLES, StageLedger


class PipelineRoleTests(unittest.TestCase):
    def test_roles_have_clear_owners_and_boundaries(self):
        self.assertIn("source_collection", PIPELINE_ROLES)
        for name, role in PIPELINE_ROLES.items():
            self.assertTrue(role["owner"], name)
            self.assertTrue(role["responsibility"], name)
            self.assertTrue(role["must_not"], name)
            self.assertTrue(role["reads"], name)
            self.assertTrue(role["writes"], name)

    def test_stage_ledger_records_handoffs(self):
        ledger = StageLedger()
        ledger.record("source_registry", input_count=10, output_count=10)
        ledger.record("source_collection", input_count=10, output_count=9, error_count=1)
        rows = ledger.as_dict()
        self.assertEqual(rows[0]["stage"], "source_registry")
        self.assertEqual(rows[1]["error_count"], 1)

    def test_stage_ledger_rejects_unknown_roles_and_negative_counts(self):
        ledger = StageLedger()
        with self.assertRaises(ValueError):
            ledger.record("everything_department", input_count=1)
        with self.assertRaises(ValueError):
            ledger.record("source_registry", input_count=-1)

    def test_quality_audit_reports_stage_errors(self):
        ledger = StageLedger()
        ledger.record("source_collection", input_count=3, output_count=2, error_count=1, status="error")
        self.assertTrue(any("source_collection" in error for error in ledger.validate()))

    def test_stage_ledger_detects_duplicate_stage_ownership(self):
        ledger = StageLedger()
        ledger.record("classification", input_count=3, output_count=2)
        ledger.record("classification", input_count=2, output_count=2)
        self.assertTrue(any("nhiều lần" in error for error in ledger.validate()))

    def test_permissions_keep_sheet_writes_inside_delivery_role(self):
        self.assertIn("GoogleSheets", PIPELINE_ROLES["delivery"]["writes"])
        self.assertNotIn("GoogleSheets", PIPELINE_ROLES["source_collection"]["writes"])
        self.assertNotIn("GoogleSheets", PIPELINE_ROLES["classification"]["writes"])

    def test_specialists_have_separate_input_and_output_contracts(self):
        self.assertIn("detail_page_evidence", PIPELINE_ROLES["date_verification"]["reads"])
        self.assertIn("date_decision", PIPELINE_ROLES["date_verification"]["writes"])
        self.assertIn("document_metadata", PIPELINE_ROLES["classification"]["reads"])
        self.assertIn("document_category", PIPELINE_ROLES["classification"]["writes"])
        self.assertIn("persistent_seen_index", PIPELINE_ROLES["deduplication"]["reads"])
        self.assertIn("identity_decision", PIPELINE_ROLES["deduplication"]["writes"])


if __name__ == "__main__":
    unittest.main()
