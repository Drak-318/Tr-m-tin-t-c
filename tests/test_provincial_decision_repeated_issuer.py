"""First-page subject boundary regression from two independently read public PDFs."""
import json
from pathlib import Path
import unittest

from scanner.document_header import parse_header, needs_header_subject_refresh, needs_deep_header_refresh, provincial_decision_repeat_refresh
from scanner.deduplication import document_identity
from scanner.persistent_memory import RunSeenIndex

FIXTURES=json.loads((Path(__file__).parent/"fixtures/provincial_decision_repeated_issuer_20261231.json").read_text())

class ProvincialDecisionRepeatedIssuerTests(unittest.TestCase):
    def test_two_real_pdfs_both_layout_engines(self):
        for item in FIXTURES:
            for engine in ("primary","layout"):
                with self.subTest(pdf=item["name"],engine=engine):
                    result=parse_header(item[engine])
                    self.assertEqual(result["doc_number"],item["doc_number"])
                    self.assertEqual(result["issue_date"],item["issue_date"])
                    self.assertEqual(result["agency"],item["agency"])
                    self.assertEqual(result["title"],item["subject"])
                    self.assertTrue(result["issuer_masthead_evidence"])
                    self.assertFalse(needs_header_subject_refresh(result))
                    self.assertFalse(needs_deep_header_refresh(result))

    def test_exact_old_cache_refresh_does_not_change_old_identity(self):
        for item in FIXTURES:
            old={"doc_type":"Quyết định","doc_number":item["doc_number"],"header_evidence":True,
                 "agency":item["agency"],"title":item["subject"]+" "+item["agency"],
                 "link":item["url"],"document_date":item["issue_date"],"decision_subject_parser":1,
                 "fingerprint":item["old_fingerprint"]}
            self.assertTrue(needs_header_subject_refresh(old))
            self.assertTrue(needs_deep_header_refresh(old))
            self.assertFalse(needs_header_subject_refresh({**old,"decision_repeat_checked":1}))
            self.assertFalse(needs_deep_header_refresh({**old,"decision_repeat_checked":1}))
            updated=parse_header(item["primary"])
            key=document_identity(old["doc_number"],old["title"],old["agency"],old["link"],old["document_date"][:4])
            new_key=document_identity(updated["doc_number"],updated["title"],updated["agency"],old["link"],updated["issue_date"][:4])
            self.assertEqual(new_key,key)
            idx=RunSeenIndex({"documents":{key:old}})
            self.assertTrue(idx.contains(new_key,old["link"]))

    def test_conflicting_or_nonisolated_post_heading_authority_is_not_trimmed(self):
        x=FIXTURES[0]
        base=x["primary"]
        label=x["agency"]
        conflict=base.replace(label,"ỦY BAN NHÂN DÂN TỈNH NINH BÌNH")
        self.assertFalse(parse_header(conflict))
        # Without the actual separate-block layout, do not strip an otherwise
        # legitimate authority mention merely because it appears at the end.
        no_gap=base.replace("\n\n\n           "+label,"\n           "+label)
        self.assertTrue(parse_header(no_gap)["title"].endswith(label))
        inline=base.replace("\n\n\n           "+label," "+label)
        self.assertTrue(parse_header(inline)["title"].endswith(label))
        # A lower-case authority mention is not an uppercase operative label.
        lower=base.replace(label,label.title())
        self.assertTrue(parse_header(lower)["title"].endswith(label.title()))
        # A missing pre-serial regional masthead cannot prove a repeated issuer.
        unknown=base.replace("TỈNH QUẢNG NGÃI            Độc lập","                   Độc lập")
        self.assertTrue(parse_header(unknown)["title"].endswith(label))

    def test_old_cache_predicate_requires_own_province_and_number(self):
        x=FIXTURES[0]
        item={"doc_type":"Quyết định","doc_number":x["doc_number"],"agency":x["agency"],
              "title":x["subject"]+" "+x["agency"],"header_evidence":True,"decision_subject_parser":1}
        for other in ({"doc_number":"1360/QĐ-CTUBND"},{"doc_number":"1360/QĐ-BTC"},
                      {"agency":"ỦY BAN NHÂN DÂN TỈNH NINH BÌNH"},{"title":x["subject"]+" "+x["agency"].title()}):
            self.assertFalse(provincial_decision_repeat_refresh({**item,**other}))
