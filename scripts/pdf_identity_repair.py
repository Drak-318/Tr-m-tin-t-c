"""Manual audited legacy number repair: preview first, no automatic write retry."""
import argparse
import json
from pathlib import Path
import re

from scanner.sheets import _post, check_receiver_version
from scanner.normalizer import issuer_from_document_number, document_type_from_number

ROOT = Path(__file__).resolve().parents[1]

def load_repairs():
    repairs = json.loads((ROOT / "pdf_identity_repair_manifest.json").read_text(encoding="utf-8"))["repairs"]
    hints = json.loads((ROOT / "pdf_candidate_hints.json").read_text(encoding="utf-8"))
    if not 1 <= len(repairs) <= 10 or len({r["url"] for r in repairs}) != len(repairs):
        raise ValueError("Duplicate or invalid repair manifest")
    for e in repairs:
        h = hints[e["ref"]]
        a = h["first_page_audit"]
        kind = document_type_from_number(e["ref"])
        if (kind not in {"Nghị định","Thông tư"} or not issuer_from_document_number(e["ref"])
                or a["doc_number"] != e["ref"] or a["agency"] != issuer_from_document_number(e["ref"])
                or a["title"] != e["verified_title"] or a["date"] != e["issue_date"]
                or h["url"] != e["pdf_url"] or h["date"] != e["issue_date"]
                or h["catalog_url"] != e["catalog_url"] or h["sha256"] != e["pdf_sha256"]
                or not 0 < a["size_bytes"] <= 32*1024*1024 or a["pages"] < 1):
            raise ValueError("Manifest proof does not match independent audit")
    return repairs

def run(apply=False):
    repairs = load_repairs()
    health = check_receiver_version("15.18")
    if health.get("pdf_identity_repair") != 1:
        raise RuntimeError("Live receiver does not advertise audited identity repair; no changes made")
    preview = _post({"action":"pdf_identity_repair_preview","repairs":repairs}, timeout=90, attempts=1)
    count, digest = preview.get("count"), preview.get("digest")
    if (preview.get("status") != "pdf_identity_repair_preview" or not isinstance(count,int)
            or not 0 <= count <= len(repairs) or not re.fullmatch(r"[a-f0-9]{64}",str(digest))):
        raise RuntimeError("Invalid preview; no changes made")
    print(f"[PDF IDENTITY] {count} exact rows pending repair; apply={apply}; digest={digest}")
    if not apply or count == 0:
        return preview
    # The server rechecks the exact preview and backs up both tables under its
    # script lock before applying. Never retry a timed-out mutation blindly.
    result = _post({"action":"pdf_identity_repair_apply","repairs":repairs,
                    "confirm":"REPAIR_PDF_IDENTITY","digest":digest}, timeout=90, attempts=1)
    if (result.get("status") != "pdf_identity_repair_applied" or result.get("count") != count
            or result.get("digest") != digest):
        raise RuntimeError("Repair not confirmed; read live rows and journal before any retry")
    print(f"[PDF IDENTITY] {count} identity repairs confirmed by receiver; not PDF delivery receipts")
    return result

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true",help="Apply exact preview after backup and readback")
    run(parser.parse_args().apply)
