import unittest
from unittest.mock import patch
from scanner.session_watch import active_law_scope, session_tracking_enabled


class RetiredSessionScopeTests(unittest.TestCase):
    def test_special_tracking_retired(self):
        self.assertFalse(session_tracking_enabled())

    def test_general_law_not_in_old_catalog(self):
        self.assertEqual(active_law_scope("Luật mới số 999/2026/QH16", "999/2026/QH16", "Luật"), "allowed")
        self.assertEqual(active_law_scope("Luật mới số 12/2027/QH16", "12/2027/QH16", "Luật"), "allowed")
        self.assertEqual(active_law_scope("Luật mới số 12/2027/QH16", "13/2027/QH16", "Luật"), "unresolved")
        self.assertEqual(active_law_scope("Tin mới về Luật số 12/2027/QH16", "12/2027/QH16", "Luật"), "unresolved")
        self.assertEqual(active_law_scope("Dự thảo Luật mới", "", "Luật"), "not_law")
        self.assertEqual(active_law_scope("Thông tư mới", "12/2026/TT-BTC", "Thông tư"), "not_law")
