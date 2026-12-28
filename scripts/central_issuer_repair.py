"""Explicit, audited central issuer repair. Preview only unless authorized apply."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit, parse_qsl

from scanner.normalizer import issuer_from_document_number, document_type_from_number, canonicalize_url
from scanner.persistent_memory import load_state, _write_json, STATE_PATH
from scanner.sheets import check_receiver_version, _post

ROOT=Path(__file__).resolve().parents[1]
PDF66="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/66-byt.signed.pdf"
SHA66="8c6ccc1f73ad1253e8df4f6209b4b2357d2f3283b739515cfd09b3429a6d65b2"

def load_repairs():
    repairs=json.loads((ROOT/"central_issuer_repair_manifest.json").read_text(encoding="utf-8"))["repairs"]
    if len(repairs)!=12 or len({e["ref"] for e in repairs})!=12 or len({e["url"] for e in repairs})!=12:
        raise ValueError("Invalid repair scope")
    for e in repairs:
        ref=e["ref"];kind=document_type_from_number(ref);issuer=issuer_from_document_number(ref)
        u=urlsplit(e["catalog_url"]);pairs=parse_qsl(u.query,keep_blank_values=True);q=dict(pairs)
        if (not issuer or issuer!=e["agency"] or kind!=e["doc_type"]
                or not re.fullmatch(r"\d{1,7}/2026/(?:TT-BYT|VBHN-(?:TT-BKHCN|TT-BQP|LQ-VPQH))",ref)
                or not e["title"] or e["memory_title"]!=e["title"].lower()
                or not e["old_agency"].casefold().startswith("hệ thống văn bản chính phủ")
                or e["memory_identity"]!=f"number:{ref}|issuer:{ref.split('/')[-1]}|locality:|authority:"
                or not re.fullmatch(r"[a-f0-9]{64}",e["fingerprint"])
                or not re.fullmatch(r"2026-12-(?:23|24|25)",e["issue_date"])
                or u.scheme!="https" or u.hostname not in {"chinhphu.vn","vanban.chinhphu.vn"}
                or u.username or u.password or u.port not in (None,443) or u.path!="/" or u.fragment
                or len(pairs)!=len(q) or set(q)!={"pageid","docid"} or q.get("pageid")!="27160" or not re.fullmatch(r"[1-9]\d*",q.get("docid",""))):
            raise ValueError("Repair manifest evidence invalid: "+ref)
        if e["proof_kind"]=="verified_pdf_header":
            if ref!="66/2026/TT-BYT" or e["url"]!=PDF66 or e["pdf_sha256"]!=SHA66 or q["docid"]!="220886":
                raise ValueError("Invalid PDF evidence")
        elif e["proof_kind"]!="official_catalogue" or kind!="Văn bản hợp nhất" or e["url"]!=e["catalog_url"] or e["pdf_sha256"]:
            raise ValueError("Invalid catalogue evidence")
    return repairs

def validate_state(state,repairs):
    # Exact existing central identity and acknowledged link. No bootstrap guesses,
    # row creation, changes to aliases/keys or acceptance of an altered subject.
    docs=state.get("documents",{});urls=state.get("urls",{})
    for e in repairs:
        key=e["memory_identity"];row=docs.get(key,{})
        url=canonicalize_url(e["url"])
        if (row.get("doc_number")!=e["ref"] or row.get("link")!=url
                or row.get("title")!=e["title"] or row.get("fingerprint")!=e["fingerprint"]
                or row.get("doc_type")!=e["doc_type"] or row.get("document_date")!=e["issue_date"]
                or not str(row.get("date_basis","")).startswith("issue_date")
                or urls.get(url)!=key or row.get("agency") not in {e["agency"],e["old_agency"]}
                or row.get("sheets_receipt") not in ([e["ref"],e["agency"],url],[e["ref"],e["old_agency"],url])):
            raise RuntimeError("Runtime memory no longer matches audited row: "+e["ref"])

def apply_verified_memory(state,repairs,verified):
    validate_state(state,repairs)
    fields=("ref","url","agency","identity","fingerprint")
    expected={(e["ref"],e["url"],e["agency"],e["memory_identity"],e["fingerprint"]) for e in repairs}
    if not isinstance(verified,list) or len(verified)!=len(expected) or any(not isinstance(v,dict) for v in verified):
        raise RuntimeError("Incomplete verified metadata receipt")
    got={tuple(v.get(k) for k in fields) for v in verified}
    if got!=expected:
        raise RuntimeError("Metadata receipt mismatch")
    for e in repairs:
        row=state["documents"][e["memory_identity"]]
        row["agency"]=e["agency"]
        row["sheets_receipt"]=[e["ref"],e["agency"],canonicalize_url(e["url"])]
    return state

def run(apply=False):
    repairs=load_repairs()
    state=load_state()
    validate_state(state,repairs)
    health=check_receiver_version("15.18")
    if health.get("central_issuer_repair")!=1:
        raise RuntimeError("Live receiver does not advertise central issuer repair; no changes made")
    preview=_post({"action":"central_issuer_repair_preview","repairs":repairs},timeout=90,attempts=1)
    count,digest=preview.get("count"),preview.get("digest")
    if (preview.get("status")!="central_issuer_repair_preview" or type(count) is not int
            or not 0<=count<=len(repairs) or not re.fullmatch(r"[a-f0-9]{64}",str(digest))):
        raise RuntimeError("Invalid preview; no changes made")
    print(f"[CENTRAL ISSUER] {count} scoped rows pending repair; apply={apply}")
    if not apply:
        return preview
    # No blind mutation retry. A fresh idempotent preview+apply reads all
    # actual agency cells even if a previous apply succeeded before a timeout.
    result=_post({"action":"central_issuer_repair_apply","repairs":repairs,
                  "confirm":"REPAIR_CENTRAL_ISSUER","digest":digest},timeout=90,attempts=1)
    if (result.get("status")!="central_issuer_repair_applied" or result.get("count")!=count or result.get("digest")!=digest):
        raise RuntimeError("Unconfirmed metadata repair; inspect live rows/journal")
    state=apply_verified_memory(state,repairs,result.get("verified"))
    _write_json(STATE_PATH,state)
    print(f"[CENTRAL ISSUER] {count} corrected; {len(repairs)} exact agency cells verified, memory reconciled. Not PDF deliveries.")
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true",help="Apply current exact preview then reconcile verified existing memory")
    run(parser.parse_args().apply)
