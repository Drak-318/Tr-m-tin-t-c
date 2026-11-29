import unittest
from scanner.browser_collector import fetch_rendered_html


class BrowserCollectorTests(unittest.TestCase):
    def test_rejects_non_http_urls_before_launching_browser(self):
        with self.assertRaises(ValueError):
            fetch_rendered_html("javascript:alert(1)", {})

    def test_rejects_empty_url(self):
        with self.assertRaises(ValueError):
            fetch_rendered_html("", {})


if __name__ == "__main__":
    unittest.main()
