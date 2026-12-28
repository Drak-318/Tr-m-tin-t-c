"""Read-only review of exact Government catalogue route duplicates in a Sheet snapshot.

Input JSON: {"visible": [header, ...display rows from Văn Bản Mới],
             "hidden": [header, ...display rows from _Bộ Nhớ Văn Bản]}.
No network, Apps Script deployment, row modification or inferred PDF receipt.
By default print aggregate counts, not row content. --details prints only
the duplicate groups with exact URL and historical memory evidence locally.
A repeated detail ID is URL-level evidence, not proof of a legal instrument's
own number/date, not a deletion recommendation, and not overall miss rate.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

VISIBLE_HEADER = (
    "Thời gian quét", "Loại văn bản", "Cơ quan ban hành", "Trích yếu",
    "Số hiệu", "Link văn bản", "Mã chống trùng",
)
HIDDEN_HEADER = (
    "Link", "Số hiệu", "Tiêu đề chuẩn hóa", "Fingerprint", "Loại", "Ngày ghi", "Định danh",
)
_ROUTE = re.compile(
    r"https?://(?:chinhphu\.vn|vanban\.chinhphu\.vn|www\.chinhphu\.vn)/?\?([^#\s]+)",
    re.I,
)
_PARAMS = {"pageid", "docid", "classid", "orggroupid"}


def strict_government_detail_id(value):
    """Only existing public detail routes, exact numeric navigation parameters.

    In particular do not conflate listing pages, foreign hosts, downloads,
    ambiguous repeated keys, arbitrary query parameters or fragments.
    """
    match = _ROUTE.fullmatch(str(value or ""))
    if not match:
        return ""
    params = {}
    for part in match[1].split("&"):
        name, sep, val = part.partition("=")
        if not sep or name not in _PARAMS or name in params or not re.fullmatch(r"[0-9]+", val):
            return ""
        params[name] = val
    if params.get("pageid") != "27160" or not params.get("docid"):
        return ""
    return params["docid"]


def _table(snapshot, key, header):
    table = snapshot.get(key)
    if not isinstance(table, list) or not table or not isinstance(table[0], list) or tuple(table[0][:7]) != header:
        raise ValueError(f"Invalid {key} display table header")
    rows = []
    for row in table[1:]:
        if not isinstance(row, list) or any(not isinstance(v, (str, int, float, type(None))) for v in row):
            raise ValueError(f"Invalid {key} display row")
        rows.append(tuple("" if v is None else str(v) for v in (row + [""] * 8)[:8]))
    return rows


def _hidden_outcome(visible, partners):
    if not partners:
        return "missing"
    if len(partners) != 1:
        return "multiple"
    h = partners[0]
    if h[7]:
        return "archived_or_other_marker"
    if h[1] != visible[4]:
        return "reference_mismatch"
    if not visible[6] or h[3] != visible[6]:
        return "fingerprint_mismatch_or_missing"
    if h[2] != visible[3].lower() or h[4] != visible[1] or not h[6]:
        return "other_metadata_mismatch"
    return "exact_pair"


def audit_snapshot(snapshot, *, details=False):
    """No mutation; group only strict route IDs, never by number alone."""
    if not isinstance(snapshot, dict):
        raise ValueError("Expected a visible/hidden snapshot object")
    visible = _table(snapshot, "visible", VISIBLE_HEADER)
    hidden = _table(snapshot, "hidden", HIDDEN_HEADER)
    by_link, by_id = defaultdict(list), defaultdict(list)
    for h in hidden:
        if h[0]:
            by_link[h[0]].append(h)
    for row in visible:
        if docid := strict_government_detail_id(row[5]):
            by_id[docid].append(row)

    outcomes, refs = Counter(), Counter()
    groups = []
    for docid, rows in sorted(by_id.items()):
        if len(rows) < 2:
            continue
        observed_refs = sorted({row[4] for row in rows})
        ref_status = ("conflicting_observed_refs" if len(observed_refs) > 1 else
                      "same_nonempty_observed_ref" if observed_refs[0] else "missing_observed_ref")
        refs[ref_status] += 1
        detail_rows = []
        for row in rows:
            partners = by_link.get(row[5], [])
            outcome = _hidden_outcome(row, partners)
            outcomes[outcome] += 1
            if details:
                detail_rows.append({
                    "link": row[5], "observed_ref": row[4], "visible_fingerprint": row[6],
                    "hidden_outcome": outcome,
                    "hidden": [{"ref": h[1], "fingerprint": h[3], "historical_key": h[6],
                                "marker": h[7]} for h in partners],
                })
        if details:
            groups.append({"docid": docid, "row_count": len(rows), "reference_status": ref_status,
                           "observed_refs": observed_refs, "rows": detail_rows})

    dup_rows = sum(len(rows) for rows in by_id.values() if len(rows) > 1)
    dup_groups = sum(len(rows) > 1 for rows in by_id.values())
    report = {
        "visible_rows": len(visible), "hidden_rows": len(hidden),
        "strict_detail_rows": sum(map(len, by_id.values())),
        "distinct_detail_ids": len(by_id),
        "duplicate_detail_groups": dup_groups, "rows_in_duplicate_groups": dup_rows,
        "excess_detail_rows": dup_rows - dup_groups,
        "group_reference_status": dict(refs),
        "duplicate_row_hidden_status": dict(outcomes),
        "duplicate_rows_needing_metadata_review": dup_rows - outcomes["exact_pair"],
        "scope": "strict catalogue URL equivalence only; no assertion of legal identity, document issue date, or deletion eligibility",
    }
    if details:
        report["groups"] = groups
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True, type=Path, help="Local JSON display-value snapshot (with both headers)")
    parser.add_argument("--details", action="store_true", help="Include private exact URL/key evidence; do not publish this output")
    args = parser.parse_args()
    with args.snapshot.open(encoding="utf-8") as f:
        report = audit_snapshot(json.load(f), details=args.details)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
