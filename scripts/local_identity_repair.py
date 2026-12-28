"""Manual exact local identity repair, preview first and confirmed readback only."""
import argparse
import copy
import json
import hashlib
import requests
import re
from pathlib import Path
from scanner.normalizer import make_fingerprint,canonicalize_url
from scanner.deduplication import document_identity,collective_comparison_key
from scanner.persistent_memory import load_state,_write_json,STATE_PATH
from scanner.sheets import check_receiver_version,_post

ROOT=Path(__file__).resolve().parents[1]
OLD_URL="https://snnmt.angiang.gov.vn/node/6059"
PDF_URL="https://angiang.gov.vn/sites/default/files/2026/11/tap-tin-dinh-kem/nq-bang-gia-dat-1003signedsignedsignedsigned.pdf"
PDF_SHA="f67cb808a4260a7903fd06636bd59e66f30b52bcdb7bce65311dd4c963498f7a"
REF="74/2026/NQ-HĐND"
AGENCY="HĐND tỉnh An Giang"


def load_repair():
    e=json.loads((ROOT/"local_identity_repair_manifest.json").read_text(encoding="utf-8"))["repair"]
    if (e["old_url"]!=OLD_URL or e["old_identity"]!="url:"+OLD_URL or e["old_number"]!="16/2025/NQ-HĐND"
            or e["ref"]!=REF or e["agency"]!=AGENCY or e["pdf_url"]!=PDF_URL or e["pdf_sha256"]!=PDF_SHA
            or e["pdf_bytes"]!=934317 or e["pdf_pages"]!=3 or e["issue_date"]!="2026-10-30"
            or e["old_date_basis"]!="source_posted_date" or e["doc_type"]!="Nghị quyết"
            or e["identity"]!=document_identity(REF,e["title"],AGENCY,PDF_URL,"2026")
            or e["old_memory_title"]!=e["old_title"].lower() or e["memory_title"]!=e["title"].lower()
            or e["old_fingerprint"]!=make_fingerprint(e["old_number"],e["old_title"])
            or e["fingerprint"]!=make_fingerprint(REF,e["title"])):
        raise ValueError("Exact audited An Giang identity manifest changed")
    return e


def validate_state(state,e):
    docs=state.get("documents",{});urls=state.get("urls",{})
    old=docs.get(e["old_identity"]);new=docs.get(e["identity"])
    comparison=collective_comparison_key(e["identity"])
    for key,row in docs.items():
        if key in (e["old_identity"],e["identity"]):continue
        if (collective_comparison_key(key)==comparison or
                row.get("link")==e["alternate_pdf_url"] or
                (row.get("doc_number")==e["ref"] and "bảng giá đất lần đầu tỉnh an giang" in str(row.get("title","")).casefold())):
            raise RuntimeError("Another matching provincial record already exists; reconcile manually")

    if old is not None:
        expected={"doc_number":e["old_number"],"doc_type":e["doc_type"],"title":e["old_title"],
                  "agency":e["old_agency"],"link":e["old_url"],"source_url":e["old_url"],
                  "fingerprint":e["old_fingerprint"],"document_date":e["issue_date"],"date_basis":e["old_date_basis"],
                  "category":e["category"],"sheets_receipt":[e["old_number"],e["old_agency"],e["old_url"]]}
        if (new is not None or urls.get(e["old_url"])!=e["old_identity"] or e["pdf_url"] in urls
                or any(old.get(k)!=v for k,v in expected.items())):
            raise RuntimeError("Current original row/identity no longer matches exact audit")
        return "old"
    expected={"doc_number":e["ref"],"doc_type":e["doc_type"],"title":e["title"],"agency":e["agency"],
              "link":e["pdf_url"],"source_url":e["old_url"],"fingerprint":e["fingerprint"],
              "document_date":e["issue_date"],"date_basis":"issue_date_attachment","category":e["category"],
              "attachment_url":e["pdf_url"],"attachment_kind":"pdf","date_source":"document_first_page",
              "sheets_receipt":[e["ref"],e["agency"],e["pdf_url"]]}
    if (new is None or urls.get(e["old_url"])!=e["identity"] or urls.get(e["pdf_url"])!=e["identity"]
            or any(new.get(k)!=v for k,v in expected.items())):
        raise RuntimeError("Repaired state incomplete; inspect actual rows and backup")
    return "new"


def expected_receipt(e):
    return {k:e[k] for k in ("ref","agency","identity","fingerprint","old_url","pdf_url")}


def apply_verified_memory(state,e,receipt):
    status=validate_state(state,e)
    if receipt!=expected_receipt(e):
        raise RuntimeError("Unconfirmed local identity readback")
    if status=="new":
        return state
    result=copy.deepcopy(state)
    docs=result["documents"];urls=result["urls"]
    row=docs.pop(e["old_identity"])
    row.update(doc_number=e["ref"],title=e["title"],agency=e["agency"],link=e["pdf_url"],source_url=e["old_url"],
               fingerprint=e["fingerprint"],document_date=e["issue_date"],date_basis="issue_date_attachment",
               attachment_url=e["pdf_url"],attachment_kind="pdf",date_source="document_first_page",
               sheets_receipt=[e["ref"],e["agency"],e["pdf_url"]],
               legacy_identity_repair={"old_identity":e["old_identity"],"old_number":e["old_number"],"old_fingerprint":e["old_fingerprint"],
                                       "proof_sha256":e["pdf_sha256"],"old_url":e["old_url"]})
    docs[e["identity"]]=row
    for alias,key in list(urls.items()):
        if key==e["old_identity"]:urls[alias]=e["identity"]
    urls[e["old_url"]]=urls[e["pdf_url"]]=e["identity"]
    validate_state(result,e)
    return result


def verify_pdf_bytes(e):
    """Revalidate the exact independently audited original only after live capability."""
    digest=hashlib.sha256();total=0;prefix=b""
    with requests.get(e["pdf_url"],stream=True,allow_redirects=False,timeout=(5,15)) as r:
        if r.status_code!=200:
            raise RuntimeError("Original PDF no longer accessible at the audited public URL")
        for chunk in r.iter_content(65536):
            if len(prefix)<8:prefix=(prefix+chunk)[:8]
            total+=len(chunk)
            if total>e["pdf_bytes"]:raise RuntimeError("Original PDF size changed")
            digest.update(chunk)
    if total!=e["pdf_bytes"] or digest.hexdigest()!=e["pdf_sha256"] or not prefix.startswith(b"%PDF-"):
        raise RuntimeError("Original PDF bytes changed; obtain a new independent audit")


def run(apply=False):
    e=load_repair()
    state=load_state()
    validate_state(state,e)
    health=check_receiver_version("15.18")
    if health.get("local_identity_repair")!=1:
        raise RuntimeError("Live receiver does not advertise exact local identity repair; no changes made")
    verify_pdf_bytes(e)
    preview=_post({"action":"local_identity_repair_preview","repair":e},timeout=90,attempts=1)
    digest=preview.get("digest");count=preview.get("count")
    if (preview.get("status")!="local_identity_repair_preview" or type(count) is not int or count not in (0,1)
            or not re.fullmatch(r"[a-f0-9]{64}",str(digest))):
        raise RuntimeError("Invalid local identity preview; no changes made")
    print(f"[LOCAL IDENTITY] {count} audited row pending; apply={apply}")
    if not apply:return preview
    # Always perform a fresh readback, including an idempotent repaired row.
    result=_post({"action":"local_identity_repair_apply","repair":e,"confirm":"REPAIR_LOCAL_IDENTITY","digest":digest},timeout=90,attempts=1)
    if result.get("status")!="local_identity_repair_applied" or result.get("count")!=count or result.get("digest")!=digest:
        raise RuntimeError("Unconfirmed correction; inspect results, memory and journal before another attempt")
    repaired=apply_verified_memory(state,e,result.get("verified"))
    _write_json(STATE_PATH,repaired)
    print("[LOCAL IDENTITY] Existing row and both URL aliases verified; state reconciled. Not a PDF worker receipt.")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true",help="Apply exact fresh preview with full backup and readback")
    run(parser.parse_args().apply)
