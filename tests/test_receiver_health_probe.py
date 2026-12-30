"""Exercise the actual read-only workflow script without network or real secrets."""
import contextlib
import io
import json
import os
from pathlib import Path
import textwrap
import unittest
from unittest.mock import patch

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/delivery_receiver_health.yml"
SCRIPT = textwrap.dedent(WORKFLOW.read_text(encoding="utf-8").split("python - <<'PY'\n", 1)[1].split("\n          PY", 1)[0])
BASE = {"status": "ok", "service": "Tram Tin Tuc API", "version": "15.17",
        "delivery_audit": 1, "pdf_backlog_snapshot": 1, "browser_notifications": 1}


class LiveReceiverHealthProbeTests(unittest.TestCase):
    def probe(self, health, audit=None):
        output = io.StringIO()
        responses = [io.BytesIO(json.dumps(health).encode()),
                     io.BytesIO(json.dumps(audit if audit is not None else
                                           {"status": "delivery_audit", "results": []}).encode())]
        code = 0
        with patch.dict(os.environ, {"SHEETS_WEB_APP_URL": "https://example.invalid/receiver",
                                     "SHEETS_API_TOKEN": "test-private-token"}), \
             patch("urllib.request.urlopen", side_effect=responses) as request, \
             contextlib.redirect_stdout(output):
            try:
                exec(compile(SCRIPT, "<read-only-receiver-probe>", "exec"), {})
            except SystemExit as error:
                code = error.code
        text = output.getvalue()
        self.assertNotIn("test-private-token", text)
        self.assertNotIn("example.invalid", text)
        return code, text, request.call_count

    def test_legacy_readback_is_healthy_but_upgrade_pending(self):
        code, text, calls = self.probe(BASE)
        self.assertEqual((code, calls), (0, 2))
        self.assertIn("Live delivery_audit endpoint verified", text)
        self.assertIn("Upgrade acceptance: PENDING", text)
        self.assertIn("pdf_identity_repair, party_menu_alias", text)

    def test_new_capabilities_are_not_live_feature_acceptance(self):
        code, text, calls = self.probe({**BASE, "version": "15.18",
                                        "pdf_identity_repair": 1, "party_menu_alias": 1, "central_issuer_repair": 1, "central_issuer_repair_batches": 1, "local_identity_repair": 1, "kcb_metadata_repair": 1})
        self.assertEqual((code, calls), (0, 2))
        self.assertIn("live feature-specific readback/repair preview still required", text)
        self.assertNotIn("Upgrade acceptance: PENDING", text)

    def test_existing_local_repair_is_not_kcb_metadata_acceptance(self):
        code,text,calls=self.probe({**BASE,"version":"15.18","pdf_identity_repair":1,"party_menu_alias":1,
            "central_issuer_repair":1,"central_issuer_repair_batches":1,"local_identity_repair":1})
        self.assertEqual((code,calls),(0,2))
        self.assertIn("Upgrade acceptance: PENDING",text)
        self.assertIn("kcb_metadata_repair",text)

    def test_central_batches_alone_do_not_prove_local_identity_repair(self):
        code,text,calls=self.probe({**BASE,"version":"15.18","pdf_identity_repair":1,"party_menu_alias":1,
            "central_issuer_repair":1,"central_issuer_repair_batches":1})
        self.assertEqual((code,calls),(0,2))
        self.assertIn("Upgrade acceptance: PENDING",text)
        self.assertIn("local_identity_repair",text)

    def test_single_batch_receiver_is_not_additional_batch_acceptance(self):
        code,text,calls=self.probe({**BASE,"version":"15.18","pdf_identity_repair":1,
            "party_menu_alias":1,"central_issuer_repair":1})
        self.assertEqual((code,calls),(0,2))
        self.assertIn("Upgrade acceptance: PENDING",text)
        self.assertIn("central_issuer_repair_batches",text)

    def test_existing_upgrade_without_central_repair_stays_pending(self):
        code, text, calls = self.probe({**BASE, "version": "15.18",
                                        "pdf_identity_repair": 1, "party_menu_alias": 1})
        self.assertEqual((code, calls), (0, 2))
        self.assertIn("Upgrade acceptance: PENDING", text)
        self.assertIn("central_issuer_repair", text)

    def test_version_alone_does_not_prove_new_capabilities(self):
        code, text, calls = self.probe({**BASE, "version": "15.19"})
        self.assertEqual((code, calls), (0, 2))
        self.assertIn("Upgrade acceptance: PENDING", text)

    def test_wrong_service_or_missing_baseline_fails_before_post(self):
        for health in ({**BASE, "service": "unexpected"}, {**BASE, "delivery_audit": 0},
                       {**BASE, "version": "malformed"}):
            with self.subTest(health=health):
                code, text, calls = self.probe(health)
                self.assertEqual((code, calls), (1, 1))
                self.assertNotIn("Live delivery_audit endpoint verified", text)

    def test_invalid_readback_fails_closed(self):
        code, text, calls = self.probe(BASE, {"status": "delivery_audit", "results": [{}]})
        self.assertEqual((code, calls), (1, 2))
        self.assertNotIn("Upgrade acceptance", text)


if __name__ == "__main__":
    unittest.main()
