"""Exact Government catalogue rows must exclude nested menu/other documents."""
import unittest
from scanner.config import config_for_source, load_source_config
from scanner.collectors import parse_html_items
from scanner.normalizer import parse_date

ROUTES = [
    'https://vanban.chinhphu.vn/',
    'https://chinhphu.vn/he-thong-van-ban',
    *('https://vanban.chinhphu.vn/he-thong-van-ban?classid=1&mode=1&'+x for x in
      ('orggroupid=2','orggroupid=4','typegroupid=3','typegroupid=4','typegroupid=6')),
]
HTML = '''<table><tr><td>Trang chủ</td><td>Cơ quan ban hành: chọn bộ</td><td>
<table class="table search-result"><tbody>
<tr><td><a href="/?pageid=27160&amp;docid=220939"><span class="code">461/2026/NĐ-CР</span><span class="issue-v2">29/12/2026</span></a></td>
<td><span class="issued-date">29/12/2026</span></td>
<td><a href="/?pageid=27160&amp;docid=220939">Sửa đổi, bổ sung một số điều của Nghị định số 87/2009/NĐ-CP ngày 19 tháng 10 năm 2009</a>
<div><a href="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/461_2026_ndcp_29122026_1-signed.signed.pdf">Tài liệu đính kèm</a></div></td></tr>
<tr><td><a href="/?pageid=27160&amp;docid=220916"><span class="code">460/2026/NĐ-CP</span><span class="issue-v2">28/12/2026</span></a></td>
<td><span class="issued-date">28/12/2026</span></td>
<td><a href="/?pageid=27160&amp;docid=220916">Quy định chi tiết Luật Dự trữ quốc gia</a>
<div><a href="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/460_2026_ndcp_28122026-signed.signed.pdf">Tài liệu đính kèm</a></div></td></tr>
</tbody></table></td></tr></table>'''

class ExactGovernmentListingTests(unittest.TestCase):
    def test_nested_layout_excludes_outer_menu_and_cross_document_files(self):
        for url in ROUTES:
            with self.subTest(url=url):
                c=config_for_source({'url':url},load_source_config())
                rows,_=parse_html_items(HTML,url,c)
                self.assertEqual([r['doc_number'] for r in rows],
                                 ['461/2026/NĐ-CP','460/2026/NĐ-CP'])
                for row,n,day in zip(rows,('461','460'),('2026-12-29','2026-12-28')):
                    self.assertTrue(row['structured_number_evidence'])
                    self.assertTrue(row['structured_issue_date_evidence'])
                    self.assertEqual(parse_date(row['issue_date']).date().isoformat(),day)
                    self.assertEqual(len(row['attachment_candidates']),1)
                    self.assertIn('/'+n+'_2026_',row['attachment_candidates'][0]['url'])
                    self.assertNotIn('87/2009',row['doc_number'])
