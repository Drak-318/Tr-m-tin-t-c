import unittest
from scanner.fallback_policy import should_try_browser_fallback


class BrowserFallbackPolicyTests(unittest.TestCase):
    def test_automatic_browser_fallback_for_tls_and_timeout(self):
        self.assertTrue(should_try_browser_fallback({}, "SSL"))
        self.assertTrue(should_try_browser_fallback({}, "TIMEOUT"))

    def test_automatic_browser_fallback_skips_network_unreachable(self):
        self.assertFalse(should_try_browser_fallback({}, "CONNECTION"))

    def test_explicit_source_override_can_try_browser_on_connection_error(self):
        self.assertTrue(should_try_browser_fallback({"browser_fallback": True}, "CONNECTION"))

    def test_access_denials_are_never_bypassed(self):
        self.assertFalse(should_try_browser_fallback({"browser_fallback": True}, "HTTP", 403))
        self.assertFalse(should_try_browser_fallback({"browser_fallback": True}, "HTTP", 429))

    def test_auto_fallback_can_be_disabled_per_source(self):
        self.assertFalse(should_try_browser_fallback({"browser_fallback_auto": False}, "TIMEOUT"))


if __name__ == "__main__":
    unittest.main()
