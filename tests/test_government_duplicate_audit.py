import copy
import unittest

from scripts.government_duplicate_audit import (
    VISIBLE_HEADER, HIDDEN_HEADER, strict_government_detail_id, audit_snapshot,
)


class GovernmentDuplicateAuditTests(unittest.TestCase):
    a = "https://chinhphu.vn/?pageid=27160&docid=220414"
    b = "https://vanban.chinhphu.vn/?docid=220414&classid=1&orggroupid=4&pageid=27160"
    c = "https://vanban.chinhphu.vn/?pageid=27160&docid=220415"
    ref = "75/2026/TT-BCT"

    def row(self, link, ref=None):
        return ["", "Thông tư", "Bộ Công Thương", "Tiêu đề", ref or self.ref, link, "fp", ""]

    def memory(self, link, ref=None, fp="fp", marker=""):
        return [link, ref or self.ref, "tiêu đề", fp, "Thông tư", "", "url:"+link, marker]

    def snapshot(self, visible, hidden):
        return {"visible":[list(VISIBLE_HEADER), *visible], "hidden":[list(HIDDEN_HEADER), *hidden]}

    def test_scoped_navigation_only(self):
        self.assertEqual(strict_government_detail_id(self.a), "220414")
        self.assertEqual(strict_government_detail_id(self.b), "220414")
        for url in (self.a+"&docid=220414",self.a+"&pageid=27160", self.a+"&classid=1&classid=0",
                    self.a+"&other=1", self.a+"&classid=abc", self.a+"#fragment",
                    self.a.replace("27160","123"),self.a.replace("chinhphu.vn","other.gov.vn"),
                    self.a.replace("/?","/other?"),self.a.replace("chinhphu.vn","chinhphu.vn:443"),
                    self.a.replace("docid=220414","docid=")):
            with self.subTest(url=url):
                self.assertEqual(strict_government_detail_id(url), "")

    def test_counts_and_no_mutation(self):
        snapshot=self.snapshot([self.row(self.a),self.row(self.b),self.row(self.c),
                                self.row("https://example.gov.vn/same-ref")],
                               [self.memory(self.a),self.memory(self.b),self.memory(self.c)])
        before=copy.deepcopy(snapshot)
        out=audit_snapshot(snapshot)
        self.assertEqual(snapshot,before)
        self.assertEqual((out["strict_detail_rows"],out["distinct_detail_ids"],
                          out["duplicate_detail_groups"],out["rows_in_duplicate_groups"],
                          out["excess_detail_rows"]),(3,2,1,2,1))
        self.assertEqual(out["duplicate_row_hidden_status"],{"exact_pair":2})
        self.assertNotIn("groups",out)
        detailed=audit_snapshot(snapshot,details=True)
        self.assertEqual(detailed["groups"][0]["rows"][0]["link"],self.a)
        self.assertEqual(detailed["groups"][0]["rows"][1]["hidden"][0]["historical_key"],"url:"+self.b)

    def test_conflicts_preserved_and_hidden_mismatch(self):
        out=audit_snapshot(self.snapshot([self.row(self.a),self.row(self.b,"114/2018/NĐ-CP")],
                             [self.memory(self.a,"28/11/2026"),self.memory(self.b,"114/2018/NĐ-CP","bad")]),details=True)
        self.assertEqual(out["group_reference_status"],{"conflicting_observed_refs":1})
        self.assertEqual(out["duplicate_row_hidden_status"],{"reference_mismatch":1,"fingerprint_mismatch_or_missing":1})
        self.assertEqual(out["duplicate_rows_needing_metadata_review"],2)

    def test_missing_multiple_and_marker_fail_closed(self):
        out=audit_snapshot(self.snapshot([self.row(self.a),self.row(self.b)],[self.memory(self.a),self.memory(self.a)]))
        self.assertEqual(out["duplicate_row_hidden_status"],{"multiple":1,"missing":1})
        out=audit_snapshot(self.snapshot([self.row(self.a),self.row(self.b)],
                           [self.memory(self.a,marker="archived:old"),self.memory(self.b)]))
        self.assertEqual(out["duplicate_row_hidden_status"],{"archived_or_other_marker":1,"exact_pair":1})

    def test_unexpected_snapshot_schema_rejected(self):
        with self.assertRaises(ValueError):
            audit_snapshot({"visible":[["wrong"]],"hidden":[list(HIDDEN_HEADER)]})
        with self.assertRaises(ValueError):
            audit_snapshot({"visible":[list(VISIBLE_HEADER),{"not":"row"}],"hidden":[list(HIDDEN_HEADER)]})
