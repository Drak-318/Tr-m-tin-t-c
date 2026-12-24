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
