"""Never equate historical memory or pending work with recorded delivery receipts."""
from datetime import datetime
import unittest
from zoneinfo import ZoneInfo

from scanner.fast_lane import observed_reference_coverage


class ReceiptEvidenceCoverageTests(unittest.TestCase):
    def test_multisource_sample_distinguishes_exact_ack_memory_pending_gap(self):
        today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        numbers=[f"{n}/{today.year}/TT-BYT" for n in (80,81,82,83)]
        sources={}
        for i,host in enumerate(("moh.gov.vn","luatvietnam.vn")):
            source={"name":host,"url":"https://"+host+"/catalogue","group":"Văn Bản TW"}
            items=[{"doc_number":n,"doc_type":"Thông tư","title":"Thông tư số "+n+" về quản lý y tế",
                    "issue_date":today.isoformat(),"agency":"Bộ Y tế","header_evidence":True,
                    "link":"https://"+host+"/doc/"+n.replace("/","-")} for n in numbers]
            sources[i]=(source,{"items":items})
        link="https://moh.gov.vn/doc/a"
        def row(n,receipt):
            return {"doc_number":n,"agency":"Bộ Y tế","link":link,"sheets_receipt":receipt}
        state={"documents":{"confirmed":row(numbers[0],[numbers[0],"Bộ Y tế",link]),
                            "legacy":row(numbers[1],[numbers[1],"Bộ Y tế",link+"-wrong"])}}
        queue={"items":{numbers[2]:{"status":"pending"}}}
        result=observed_reference_coverage(sources,state,{},queue,[])
        expected={"sample_size":4,"recorded_exact_receipt":1,"memory_without_exact_receipt":1,
                  "pending_without_memory":1,"unaccounted":1,"exact_receipt_pct":25.0,"accounted_pct":75.0}
        self.assertEqual(result["receipt_evidence"],expected)
        self.assertEqual(result["dated_multi_publisher_receipt_evidence"],expected)
        self.assertEqual(result["in_acknowledged_memory"],2) # legacy compatibility
        self.assertEqual(result["dated_multi_publisher_gap_pct"],25.0)
        self.assertEqual(len(result["by_source"]),2)
        for source in result["by_source"]:
            self.assertEqual(source["receipt_evidence"],expected)
            self.assertEqual(source["dated_independent_receipt_evidence"],expected)

    def test_empty_sample_is_not_hundred_percent(self):
        result=observed_reference_coverage({},{"documents":{}},{},{"items":{}},[])
        for key in ("receipt_evidence","dated_multi_publisher_receipt_evidence"):
            self.assertEqual(result[key]["sample_size"],0)
            self.assertIsNone(result[key]["exact_receipt_pct"])
            self.assertIsNone(result[key]["accounted_pct"])


class LegacyExactSheetAuditTests(unittest.TestCase):
    def setUp(self):
        from datetime import date
        self.today=date(2026,12,25)
        self.number="9589/BCT-TTTN"
        self.key="number:9589/BCT-TTTN|issuer:BCT-TTTN|locality:"
        self.url="https://moit.gov.vn/van-ban-phap-luat/van-ban-dieu-hanh/cong-van-so-9589-bct-tttn-thong-bao-dieu-hanh-gia-ban-xang-dau.html"
        self.registry={self.number:{"agency":"Bộ Công Thương","issue_date":"2026-11-12","checked_on":"2026-12-25",
            "link":self.url,"fingerprint":"230b64037538c641c37d615b37e1aa51e012855b0139e2dbff562331a7cfc33a","legacy_key":self.key}}
        self.state={"documents":{self.key:{"doc_number":"","category":"legacy_sheet_record","migrated_from":"Google Sheets"}},
                    "urls":{self.url:"legacy_sheet_url:"+self.url}}
    def test_exact_legacy_observation_only(self):
        from scanner.fast_lane import scoped_legacy_sheet_coverage
        from datetime import date
        self.assertEqual(len(scoped_legacy_sheet_coverage({self.number:{self.url}},{},self.state,self.today,self.registry)),1)
        for urls,dates in (({self.number:{self.url,self.url+"-2027"}},{}),({self.number:{self.url+"-other"}},{}),
                           ({self.number:{self.url}},{self.number:{date(2026,11,13)}})):
            self.assertEqual(scoped_legacy_sheet_coverage(urls,dates,self.state,self.today,self.registry),[])
        self.assertEqual(scoped_legacy_sheet_coverage({self.number:{self.url}},{},self.state,date(2027,1,5),self.registry),[])
        self.assertEqual(scoped_legacy_sheet_coverage({self.number:{self.url}},{},{"documents":{},"urls":{}},self.today,self.registry),[])
    def test_accounting_keeps_exact_receipt_zero(self):
        from unittest.mock import patch
        from scanner.fast_lane import scoped_legacy_sheet_coverage
        row={"doc_number":self.number,"doc_type":"Công văn","title":"Công văn số 9589/BCT-TTTN thông báo điều hành giá bán xăng dầu",
             "link":self.url,"agency":"Bộ Công Thương","structured_number_evidence":True}
        source={"url":"https://moit.gov.vn/van-ban-phap-luat/van-ban-dieu-hanh","group":"Văn Bản TW","name":"Bộ Công Thương"}
        with patch("scanner.fast_lane.scoped_legacy_sheet_coverage",side_effect=lambda urls,dates,state,today:scoped_legacy_sheet_coverage(urls,dates,state,self.today,self.registry)):
            result=observed_reference_coverage({0:(source,{"items":[row]})},self.state,{},{"items":{}},[])
        self.assertEqual(result["receipt_evidence"]["memory_without_exact_receipt"],1)
        self.assertEqual(result["receipt_evidence"]["recorded_exact_receipt"],0)
        self.assertEqual(result["not_accounted_for"],0)
        self.assertEqual(result["legacy_sheet_audited_refs"][0]["number"],self.number)
