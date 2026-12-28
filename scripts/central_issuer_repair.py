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

BATCH_SIZES={"original":12,"additional-ministry":4,"additional-vpqh":10}
ADDITIONAL_CATALOGUE_IDS={
    "142/2026/VBHN-NĐ-BXD":"220859","126/2026/VBHN-TT-BNNMT":"220873",
    "117/2026/TT-BGDĐT":"220850","63/2026/TT-BYT":"220845",
    **{f"{n}/2026/VBHN-LQ-VPQH":docid for n,docid in {
        222:"220875",221:"220874",220:"220863",219:"220862",218:"220861",
        217:"220860",216:"220831",215:"220830",214:"220829",213:"220828"}.items()}
}
ADDITIONAL_PDFS={
    "142/2026/VBHN-NĐ-BXD":("142-vbhn-bxd.signed.pdf","caa5467afc72625578d0dd477ff4428489ea8ce303707e0d0f53c89c569efc0d","official_catalogue_pdf_link"),
    "117/2026/TT-BGDĐT":("117-bgddt.signed.pdf","9abed20b1c145f31df61cd152fe3f7a5eec2c7c85ff205f10925314f2574f28a","verified_pdf_header"),
    "63/2026/TT-BYT":("63-byt.signed.pdf","f2979341b9f5c0a242a38f935b79f7c881ad1de065bc62b02ce988fbc5fa8b27","verified_pdf_header"),
}
POSTED_BASIS_REFS={f"{n}/2026/VBHN-LQ-VPQH" for n in (218,219,220)}


def catalogue_params(url):
    u=urlsplit(url);pairs=parse_qsl(u.query,keep_blank_values=True);q=dict(pairs)
    if (u.scheme!="https" or u.hostname not in {"chinhphu.vn","vanban.chinhphu.vn"}
            or u.username or u.password or u.port not in (None,443) or u.path!="/" or u.fragment
            or len(pairs)!=len(q) or q.get("pageid")!="27160" or not re.fullmatch(r"[1-9]\d*",q.get("docid",""))):
        raise ValueError("Invalid catalogue URL")
    return q


def load_repairs(batch="original"):
    if batch not in BATCH_SIZES:
        raise ValueError("Unknown repair batch")
    original=batch=="original"
    if original:
        repairs=json.loads((ROOT/"central_issuer_repair_manifest.json").read_text(encoding="utf-8"))["repairs"]
    else:
        repairs=json.loads((ROOT/"central_issuer_repair_additional_manifest.json").read_text(encoding="utf-8"))["batches"][batch]
    count=BATCH_SIZES[batch]
    if len(repairs)!=count or len({e["ref"] for e in repairs})!=count or len({e["url"] for e in repairs})!=count:
        raise ValueError("Invalid repair scope")
    if not original:
        expected={n for n in ADDITIONAL_CATALOGUE_IDS if n.endswith("LQ-VPQH")== (batch=="additional-vpqh")}
        if {e["ref"] for e in repairs}!=expected:
            raise ValueError("Invalid additional batch")
    for e in repairs:
        ref=e["ref"];kind=document_type_from_number(ref);issuer=issuer_from_document_number(ref)
        q=catalogue_params(e["catalog_url"])
        if (not issuer or issuer!=e["agency"] or kind!=e["doc_type"]
                or not re.fullmatch(r"\d{1,7}/2026/(?:TT-(?:BYT|BGDĐT)|VBHN-(?:TT-(?:BKHCN|BQP|BNNMT)|NĐ-BXD|LQ-VPQH))",ref)
                or not e["title"] or e["memory_title"]!=e["title"].lower()
                or not e["old_agency"].casefold().startswith("hệ thống văn bản chính phủ")
                or e["memory_identity"]!=f"number:{ref}|issuer:{ref.split('/')[-1]}|locality:|authority:"
                or not re.fullmatch(r"[a-f0-9]{64}",e["fingerprint"])
                or not re.fullmatch(r"2026-12-(?:23|24|25)",e["issue_date"])
                or e.get("state_date_basis")!=("source_posted_date" if ref in POSTED_BASIS_REFS and not original else None)):
            raise ValueError("Repair manifest evidence invalid: "+ref)
        if original:
            if set(q)!={"pageid","docid"} or not re.fullmatch(r"\d{1,7}/2026/(?:TT-BYT|VBHN-(?:TT-BKHCN|TT-BQP|LQ-VPQH))",ref):
                raise ValueError("Invalid original catalogue")
            if e["proof_kind"]=="verified_pdf_header":
                if ref!="66/2026/TT-BYT" or e["url"]!=PDF66 or e["pdf_sha256"]!=SHA66 or q["docid"]!="220886":
                    raise ValueError("Invalid PDF evidence")
            elif e["proof_kind"]!="official_catalogue" or kind!="Văn bản hợp nhất" or e["url"]!=e["catalog_url"] or e["pdf_sha256"]:
                raise ValueError("Invalid catalogue evidence")
        else:
            if q!={"pageid":"27160","docid":ADDITIONAL_CATALOGUE_IDS[ref],"classid":"0"}:
                raise ValueError("Additional official catalogue ID changed")
            if ref in ADDITIONAL_PDFS:
                filename,digest,proof_kind=ADDITIONAL_PDFS[ref]
                if (e["url"]!="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/"+filename
                        or e["pdf_sha256"]!=digest or e["proof_kind"]!=proof_kind):
                    raise ValueError("Invalid additional PDF evidence")
            else:
                current=catalogue_params(e["url"])
                expected={"pageid":"27160","docid":ADDITIONAL_CATALOGUE_IDS[ref]}
                if ref=="218/2026/VBHN-LQ-VPQH":expected["classid"]="2629"
                if current!=expected or e["proof_kind"]!="official_catalogue" or kind!="Văn bản hợp nhất" or e["pdf_sha256"]:
                    raise ValueError("Invalid additional catalogue evidence")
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
                or (row.get("date_basis")!="source_posted_date" if e["ref"] in POSTED_BASIS_REFS and e.get("state_date_basis")=="source_posted_date"
                    else not str(row.get("date_basis","")).startswith("issue_date"))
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

def run(apply=False,batch="original"):
    repairs=load_repairs(batch)
    state=load_state()
    validate_state(state,repairs)
    health=check_receiver_version("15.18")
    if health.get("central_issuer_repair")!=1:
        raise RuntimeError("Live receiver does not advertise central issuer repair; no changes made")
    if batch!="original" and health.get("central_issuer_repair_batches")!=1:
        raise RuntimeError("Live receiver does not advertise additional audited batches; no changes made")
    preview=_post({"action":"central_issuer_repair_preview","repairs":repairs},timeout=90,attempts=1)
    count,digest=preview.get("count"),preview.get("digest")
    if (preview.get("status")!="central_issuer_repair_preview" or type(count) is not int
            or not 0<=count<=len(repairs) or not re.fullmatch(r"[a-f0-9]{64}",str(digest))):
        raise RuntimeError("Invalid preview; no changes made")
    print(f"[CENTRAL ISSUER] batch={batch} {count} scoped rows pending repair; apply={apply}")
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
    parser.add_argument("--batch",choices=tuple(BATCH_SIZES),default="original",help="Select one exact audited batch; preview remains the default")
    args=parser.parse_args()
    run(args.apply,args.batch)
