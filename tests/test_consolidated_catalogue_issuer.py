"""Exact Government catalogue evidence for the consolidating issuer."""
import unittest
from scanner.normalizer import resolve_document_agency

class ConsolidatedCatalogueIssuerTests(unittest.TestCase):
    def test_actual_verified_catalogue_series(self):
        for i,n,agency in [
            *[(220888+i,f"{36+i}/2026/VBHN-TT-BKHCN","Bộ Khoa học và Công nghệ") for i in range(5)],
            (220897,"82/2026/VBHN-TT-BQP","Bộ Quốc phòng"),
        ]:
            row={"doc_number":n,"issue_date":"24/12/2026","structured_number_evidence":True,
                 "structured_issue_date_evidence":True,"source_url":f"https://chinhphu.vn/?pageid=27160&docid={i}"}
            self.assertEqual(resolve_document_agency("Quy định về nội dung được hợp nhất",n,"Văn bản hợp nhất","Hệ thống Văn bản Chính phủ",evidence=row),(agency,"document_number"))

    def test_reject_unverified_or_conflicting_catalogue_evidence(self):
        n="36/2026/VBHN-TT-BKHCN"
        row={"doc_number":n,"issue_date":"24/12/2026","structured_number_evidence":True,
             "structured_issue_date_evidence":True,"source_url":"https://chinhphu.vn/?pageid=27160&docid=220888"}
        source="Hệ thống Văn bản Chính phủ"
        for override in [
            {"structured_number_evidence":False},{"structured_issue_date_evidence":False},
            {"doc_number":"37/2026/VBHN-TT-BKHCN"},{"issue_date":"24/12/2025"},
            {"issue_date":"không rõ"},{"detail_identity_conflict":True},
            {"source_url":"https://news.example.invalid/?pageid=27160&docid=220888"},
            {"source_url":"https://chinhphu.vn/?pageid=27160&docid=220888&docid=220889"},
            {"source_url":"https://chinhphu.vn/tin-tuc?pageid=27160&docid=220888"},
        ]:
            self.assertEqual(resolve_document_agency("Quy định về nội dung được hợp nhất",n,"Văn bản hợp nhất",source,evidence={**row,**override}),(source,"unverified_source_or_agency"))
        self.assertEqual(resolve_document_agency("Dự thảo văn bản hợp nhất",n,"Văn bản hợp nhất",source,evidence=row),(source,"unverified_source_or_agency"))

    def test_verified_consolidated_law_catalogue_and_specific_mapping(self):
        from scanner.normalizer import issuer_from_document_number
        for docid,number in [(220899,223),(220900,224),(220901,225),(220902,227),(220903,229)]:
            n=f"{number}/2026/VBHN-LQ-VPQH"
            row={"doc_number":n,"issue_date":"23/12/2026","structured_number_evidence":True,
                 "structured_issue_date_evidence":True,"source_url":f"https://chinhphu.vn/?pageid=27160&docid={docid}"}
            self.assertEqual(resolve_document_agency("Luật đã hợp nhất",n,"Văn bản hợp nhất","Hệ thống Văn bản Chính phủ",evidence=row),("Văn phòng Quốc hội","document_number"))
            for bad in [{"structured_issue_date_evidence":False},{"detail_identity_conflict":True},{"issue_date":"23/12/2025"},
                        {"source_url":"https://example.invalid/?pageid=27160&docid=220899"},{"doc_number":"222/2026/VBHN-LQ-VPQH"}]:
                self.assertEqual(resolve_document_agency("Luật đã hợp nhất",n,"Văn bản hợp nhất","Nguồn",evidence={**row,**bad}),("Nguồn","unverified_source_or_agency"))
        for n in ("223/VBHN-LQ-VPQH","223/2026/LQ-VPQH","223/2026/VBHN-LQ-BYT","223/2026/VBHN-LQ-QH"):
            self.assertEqual(issuer_from_document_number(n),"")

if __name__=="__main__":
    unittest.main()
