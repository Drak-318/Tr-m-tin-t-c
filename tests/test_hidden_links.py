import unittest
from bs4 import BeautifulSoup
from scanner.deep_document_discovery import discover_candidates

class HiddenFiles(unittest.TestCase):
    def files(self,html):
        return [x["url"] for x in discover_candidates(BeautifulSoup(html,"html.parser"),"https://ninhbinh.gov.vn/news/abc-123",["ninhbinh.gov.vn"],literal_files=True)]
    def test_multiple(self):
        result=self.files("""<article><a href="/a.pdf">tại đây</a><button onclick="window.open('/b.docx', '_blank')">xem</button></article>
        <div class="attachments"><span data-file-path="/c.pdf"></span><a href="/a.pdf">lặp</a></div>""")
        self.assertEqual(result,["https://ninhbinh.gov.vn/"+v for v in ["a.pdf","b.docx","c.pdf"]])
    def test_viewer(self):
        self.assertEqual(self.files('<iframe src="https://docs.google.com/gview?url=https%3A%2F%2Fninhbinh.gov.vn%2Fa.pdf"></iframe>'),["https://ninhbinh.gov.vn/a.pdf"])
    def test_unapproved(self):
        self.assertFalse(self.files("""<button onclick="window.open('https://bad.example/a.pdf')"></button><div data-pdf="/a.pdf?token=1"></div><a onclick="window.open('/x.pdf'+other)">x</a>"""))
