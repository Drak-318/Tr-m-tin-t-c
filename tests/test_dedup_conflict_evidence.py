import unittest
from scanner.deduplication import document_identity, abstract_similarity
from scanner.persistent_memory import RunSeenIndex

class ConflictEvidenceTests(unittest.TestCase):
    def test_law_resolution_distinct(self):
        n="52/2026/QH16"
        self.assertNotEqual(document_identity(n,"Luật số "+n,"Quốc hội","https://example.org/a"),document_identity(n,"Nghị quyết số "+n,"Quốc hội","https://example.org/b"))

    def test_subject_conflict_and_alias(self):
        n="98/2026/TT-BGDĐT"
        a={"title":"Quy định kiểm định chất lượng chương trình đào tạo đại học","doc_number":n,"doc_type":"Thông tư","agency":"Bộ Giáo dục và Đào tạo"}
        b={**a,"title":"Quy định tuyển dụng giáo viên và tiền lương nhà giáo"}
        key=document_identity(n,a["title"],a["agency"],"https://example.org/a")
        index=RunSeenIndex()
        index.add(key,"https://example.org/a",candidate=a)
        self.assertFalse(index.contains(key,"https://example.org/b",candidate=b))
        self.assertTrue(index.contains(key,"https://example.org/c",candidate=a))
        self.assertTrue(index.contains(key,"https://example.org/a",candidate=b))
        index.add("url:https://example.org/b","https://example.org/b",candidate=b)
        self.assertTrue(index.contains(key,"https://example.org/d",candidate=b))

    def test_issue_date_conflict(self):
        a={"title":"Quy định kiểm định chất lượng chương trình đào tạo đại học","doc_type":"Thông tư","document_date":"2026-11-26","date_basis":"issue_date"}
        index=RunSeenIndex()
        index.add("number:test","https://example.org/a",candidate=a)
        self.assertFalse(index.contains("number:test","https://example.org/b",candidate={**a,"document_date":"2026-11-27"}))

    def test_short_subject_not_evidence(self):
        self.assertIsNone(abstract_similarity("98/2026/TT-BGDĐT","Quy định kiểm định chất lượng","98/2026/TT-BGDĐT"))

if __name__=="__main__":
    unittest.main()
