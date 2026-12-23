import unittest
from bs4 import BeautifulSoup
from scanner.catalog_recovery import corroborate
from scanner.press_search import pending_topics
class Recovery(unittest.TestCase):
    def test_exact(self):
        ref="449/2026/NĐ-CP"
        r=dict(status="pending",doc_number=ref,title="Nghị định "+ref+" về xuất xứ hàng hóa",
               sources=["https://luatvietnam.vn/thuong-mai/nghi-dinh-449-2026-nd-cp-ve-to-chuc-thi-hanh-luat-quan-ly-ngoai-thuong-461803-d1.html"])
        url="https://baochinhphu.vn/example.htm"
        def page(t):return BeautifulSoup("<h2>"+t+"</h2>","html.parser")
        text="đã ký Nghị định số "+ref+" ngày 22/12/2026"
        self.assertEqual(corroborate(r,url,page(text))["issue_date"],"2026-12-22")
        self.assertFalse(corroborate(r,url,page(text.replace("449","448"))))
        self.assertFalse(corroborate(r,url,page(text+" "+text.replace("22/","23/"))))
        self.assertFalse(corroborate(r,url,page(text.replace("đã ký",""))))
        self.assertFalse(corroborate(r,url+".bad",page("Ngày đăng 23/12/2026")))
        self.assertFalse(corroborate(r,"https://baochinhphu.vn.bad/",page(text)))
        self.assertFalse(pending_topics({"items":{ref:r}},{"NĐ-CP":{449}},2026))
        self.assertIn(ref,pending_topics({"items":{ref:r}},{},2026))
