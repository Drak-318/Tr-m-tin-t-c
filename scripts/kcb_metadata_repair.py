"""Manual KCB metadata repair: one exact URL, preview/readback first.

No scheduled writes. The GitHub workflow holds the same concurrency group
as normal scanner writers and publishes only the owned state file.
"""
import argparse
import copy
import hashlib
import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from scanner.deduplication import document_identity
from scanner.document_header import cached_header_bytes
from scanner.lamdong_attachment_audit import KCB_URL, LEGACY
from scanner.normalizer import make_fingerprint
from scanner.persistent_memory import load_state, _write_json, STATE_PATH
from scanner.sheets import check_receiver_version, _post

ROOT = Path(__file__).resolve().parents[1]
REF = "4031/QĐ-BYT"
PROOF = "68aa2bf19fd28f5cf0c4ef5c5e47ca15745edb155a5a7d99845690c752788f58"


def load_repair():
    e=json.loads((ROOT/"kcb_metadata_repair_manifest.json").read_text(encoding="utf-8"))["repair"]
    header_title="Về việc ban hành tài liệu chuyên môn Hướng dẫn chẩn đoán và điều trị đái tháo đường típ 2"
    if (e["url"]!=KCB_URL or (e["old_number"],e["old_fingerprint"])!=LEGACY[KCB_URL]
            or e["ref"]!=REF or e["agency"]!="Bộ Y tế" or e["pdf_sha256"]!=PROOF
            or e["old_agency"]!="BỘ Y TẾ" or e["doc_type"]!="Quyết định" or e["category"]!="Văn bản khác"
            or e["pdf_pages"]!=94 or e["issue_date"]!="2026-12-25" or e["title"]!=header_title
            or e["old_memory_title"]!=e["old_title"].lower() or e["memory_title"]!=e["title"].lower()
            or e["old_fingerprint"]!=make_fingerprint(e["old_number"],e["old_title"])
            or e["fingerprint"]!=make_fingerprint(REF,e["title"])
            or e["old_identity"]!=document_identity(e["old_number"],e["old_title"],e["old_agency"],KCB_URL,"2026")
            or e["identity"]!=document_identity(REF,e["title"],e["agency"],KCB_URL,"2026")):
        raise ValueError("Audited KCB manifest changed")
    return e


def validate_state(state,e):
    docs=state.get("documents",{});urls=state.get("urls",{})
    old=docs.get(e["old_identity"]);new=docs.get(e["identity"])
    for key,row in docs.items():
        if key in (e["old_identity"],e["identity"]):continue
        if (row.get("doc_number") in (e["ref"],e["old_number"])
                or row.get("link")==e["url"] or row.get("fingerprint") in (e["fingerprint"],e["old_fingerprint"])):
            raise RuntimeError("Another matching KCB document exists; inspect manually")
    if (old is None)==(new is None):
        raise RuntimeError("Exactly one original or repaired KCB key required")
    before=old is not None
    key=e["old_identity"] if before else e["identity"]
    number=e["old_number"] if before else e["ref"]
    agency=e["old_agency"] if before else e["agency"]
    title=e["old_title"] if before else e["title"]
    fingerprint=e["old_fingerprint"] if before else e["fingerprint"]
    row=old if before else new
    expected={"doc_number":number,"agency":agency,"title":title,"fingerprint":fingerprint,
        "doc_type":e["doc_type"],"category":e["category"],"document_date":e["issue_date"],"date_basis":"issue_date",
        "link":e["url"],"source_url":e["url"],"attachment_url":e["url"],"attachment_kind":"pdf",
        "date_source":"document_first_page","sheets_receipt":[number,agency,e["url"]]}
    if (any(row.get(k)!=v for k,v in expected.items()) or urls.get(e["url"])!=key
            or any(v==(e["identity"] if before else e["old_identity"]) for v in urls.values())
            or (before and {u for u,k in urls.items() if k==key}!={e["url"]})):
        raise RuntimeError("Current state differs from exact KCB audit")
    return "old" if before else "new"


def expected_readback(e):
    return {k:e[k] for k in ("ref","url","agency","identity","fingerprint")}


def apply_verified_memory(state,e,verified):
    status=validate_state(state,e)
    if verified!=expected_readback(e):raise RuntimeError("KCB readback does not match audited correction")
    if status=="new":return state
    result=copy.deepcopy(state);docs=result["documents"];urls=result["urls"]
    row=docs.pop(e["old_identity"])
    row.update(doc_number=e["ref"],agency=e["agency"],title=e["title"],fingerprint=e["fingerprint"],
               sheets_receipt=[e["ref"],e["agency"],e["url"]],
               legacy_identity_repair={"old_identity":e["old_identity"],"old_number":e["old_number"],
                   "old_agency":e["old_agency"],"old_title":e["old_title"],"old_fingerprint":e["old_fingerprint"],
                   "proof_sha256":e["pdf_sha256"],"old_url":e["url"]})
    docs[e["identity"]]=row;urls[e["url"]]=e["identity"]
    validate_state(result,e)
    return result


def reconcile_observed_sheet_readback(state, *, now=None, readback=None):
    """Repair only the stale GitHub key after an independently read-back Sheet repair.

    No receiver write or new acknowledgement is attempted. The exact main and
    hidden-memory cells were independently checked as a unique matching pair.
    Reuse the same audited manifest and full old-state validator; after the
    one-day evidence window, fail closed rather than inventing a receipt.
    The serialized scanner owns persistence, never an isolated verifier.
    """
    try:
        e=load_repair()
        if e["old_identity"] not in state.get("documents",{}):
            return state
        if readback is None:
            readback=json.loads((ROOT/"kcb_metadata_repair_manifest.json").read_text(encoding="utf-8")).get("verified_sheet_readback")
    except (OSError,ValueError,KeyError,TypeError):
        return state
    if not isinstance(readback,dict):
        return state
    try:
        observed=datetime.fromisoformat(readback.get("observed_at",""))
        current=now or datetime.now(timezone.utc)
        if not timedelta(0)<=current-observed<=timedelta(hours=24):
            return state
    except (TypeError,ValueError,OverflowError):
        return state
    if (readback.get("basis")!="independent_main_and_hidden_memory_readback"
            or type(readback.get("main_matches")) is not int or readback["main_matches"]!=1
            or type(readback.get("memory_matches")) is not int or readback["memory_matches"]!=1
            or readback.get("main")!=[e[k] for k in ("doc_type","agency","title","ref","url","fingerprint")]
            or readback.get("memory")!=[e[k] for k in ("url","ref","memory_title","fingerprint","doc_type","identity")]):
        return state
    try:
        repaired=apply_verified_memory(state,e,expected_readback(e))
    except RuntimeError:
        return state  # exact stale snapshot no longer matches: never guess
    if repaired is not state:
        repaired["documents"][e["identity"]]["legacy_identity_repair"]["readback_basis"]=readback["basis"]
        repaired["documents"][e["identity"]]["legacy_identity_repair"]["readback_at"]=observed.isoformat()
    return repaired


def reconcile_merged_repair(state):
    """Never resurrect the exact old key when snapshot union restores it.

    Require the persisted audited replacement including independently observed
    readback marker, full old and new records, and exactly one URL mapping.
    Reconstruct the expected replacement from the old row rather than allowing
    a marker to authorize arbitrary deletion. Every other old field must be
    identical; if anything has changed, retain both for manual review.
    """
    docs=state.get("documents",{})
    old_key="number:4031/QĐ-BYT11|issuer:QĐ-BYT11|locality:|authority:"
    new_key="number:4031/QĐ-BYT|issuer:QĐ-BYT|locality:|authority:"
    if old_key not in docs or new_key not in docs:
        return state
    try:
        e=load_repair()
        evidence=json.loads((ROOT/"kcb_metadata_repair_manifest.json").read_text(encoding="utf-8")).get("verified_sheet_readback",{})
        observed=datetime.fromisoformat(evidence["observed_at"])
        marker=docs[new_key].get("legacy_identity_repair",{})
        if (marker.get("readback_at")!=observed.isoformat()
                or marker.get("readback_basis")!="independent_main_and_hidden_memory_readback"):
            return state
        if {url for url,key in state.get("urls",{}).items() if key in (old_key,new_key)}!={e["url"]}:
            return state
        before=copy.deepcopy(state)
        del before["documents"][new_key]
        before["urls"][e["url"]]=old_key
        # Reconstruct the readback that was already successfully applied at
        # the recorded time, not a fresh application of an expired snapshot.
        expected=reconcile_observed_sheet_readback(before,now=observed,readback=evidence)
        if expected is before or expected["documents"].get(new_key)!=docs[new_key]:
            return state
        validate_state(expected,e)
        return expected
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,AttributeError):
        return state


def verify_pdf_bytes(e):
    data=bytearray()
    with requests.get(e["url"],stream=True,allow_redirects=False,timeout=(5,20)) as r:
        if r.status_code!=200:raise RuntimeError("Exact KCB original unavailable")
        for chunk in r.iter_content(65536):
            if len(data)+len(chunk)>32*1024*1024:raise RuntimeError("KCB PDF exceeds proof limit")
            data.extend(chunk)
    if not data.startswith(b"%PDF-") or hashlib.sha256(data).hexdigest()!=e["pdf_sha256"]:
        raise RuntimeError("KCB original changed; obtain new first-page proof")
    import pymupdf
    with pymupdf.open(stream=bytes(data),filetype="pdf") as doc:
        if len(doc)!=e["pdf_pages"]:raise RuntimeError("KCB page count changed")
    header=cached_header_bytes(bytes(data),"pdf",enable_ocr=False)
    if any(header.get(k)!=v for k,v in {"doc_number":e["ref"],"agency":e["agency"],"doc_type":e["doc_type"],
            "title":e["title"],"issue_date":e["issue_date"],"header_evidence":True}.items()):
        raise RuntimeError("KCB first-page proof no longer matches")


def run(apply=False):
    if apply and datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).hour<6:
        raise RuntimeError("Outside Vietnam write window")
    e=load_repair()
    state=load_state(); status=validate_state(state,e)
    health=check_receiver_version("15.18")
    if health.get("kcb_metadata_repair")!=1:
        raise RuntimeError("Live receiver does not advertise KCB metadata repair; no changes made")
    verify_pdf_bytes(e)
    preview=_post({"action":"kcb_metadata_repair_preview","repair":e},timeout=90,attempts=1)
    digest=preview.get("digest");count=preview.get("count")
    if (preview.get("status")!="kcb_metadata_repair_preview" or type(count) is not int or count not in (0,1)
            or (status=="new" and count!=0) or not re.fullmatch(r"[a-f0-9]{64}",str(digest))):
        raise RuntimeError("Invalid KCB preview; no changes made")
    print(f"[KCB METADATA] {count} audited rows pending; apply={apply}")
    if not apply:return preview
    # Do not retry a timed-out mutation. If Sheet succeeded but state
    # publishing failed, a fresh count-zero readback can recover local state.
    if datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).hour<6:
        raise RuntimeError("Vietnam write window ended before apply")
    result=_post({"action":"kcb_metadata_repair_apply","repair":e,"confirm":"REPAIR_KCB_METADATA","digest":digest},timeout=90,attempts=1)
    if result.get("status")!="kcb_metadata_repair_applied" or result.get("count")!=count or result.get("digest")!=digest:
        raise RuntimeError("Unconfirmed correction; inspect Sheets/journal before another attempt")
    repaired=apply_verified_memory(state,e,result.get("verified"))
    if repaired!=state:_write_json(STATE_PATH,repaired)
    print("[KCB METADATA] Existing same-URL row and hidden memory verified; not a new document receipt.")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true",help="Apply exact fresh preview only after verified backup")
    run(parser.parse_args().apply)
