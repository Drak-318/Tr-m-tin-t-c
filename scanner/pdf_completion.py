"""Independent, bounded completion of original public PDFs for central NĐ/TT."""
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
import re
from .persistent_memory import DATA_DIR, _read_json, _write_json, record_documents
from .normalizer import (normalize_document_number, canonicalize_url,
    document_type_from_number, issuer_from_document_number, is_draft_title,
    is_local_scope, make_fingerprint, document_identity, classify_document,
    has_verified_original_attachment)
from .date_verifier import parse_date

QUEUE_PATH=DATA_DIR/"pdf_completion_queue.json"
DOMAINS=("chinhphu.vn","baochinhphu.vn","cdnchinhphu.vn","vbpl.vn","moet.gov.vn","moh.gov.vn",
         "mof.gov.vn","moj.gov.vn","moha.gov.vn","moit.gov.vn","moc.gov.vn",
         "sbv.gov.vn","mae.gov.vn","bvhttdl.gov.vn","mst.gov.vn","mps.gov.vn",
         "mod.gov.vn","thanhtra.gov.vn","bdttg.gov.vn","bocongan.gov.vn","thuvienphapluat.vn","luatvietnam.vn")

def pdf_reference(row):
    n=normalize_document_number(row.get("doc_number"))
    n=re.sub(r"/TT-BGDDT$","/TT-BGDĐT",n)
    if not re.fullmatch(r"\d+/20\d{2}/(?:NĐ-CP|TT-(?:BTC|BTP|BYT|BXD|BCT|BNV|BGDĐT|BCA|BQP|TTCP|BKHCN|BNNMT|BNN|BTNMT|BTTTT|NHNN|BDTTG|BVHTTDL|KTNN|TANDTC|VPCP))",n):
        return ""
    kind=document_type_from_number(n)
    if row.get("doc_type") and row["doc_type"]!=kind:
        return ""
    if is_draft_title(row.get("title","")) or is_local_scope("",row.get("agency","")):
        return ""
    return n

def lead_reference(title,link,number=""):
    """A public editorial slug is a lead only, never evidence of a signed file."""
    from .normalizer import extract_doc_info
    from urllib.parse import unquote
    kind,own=extract_doc_info(title)
    explicit=pdf_reference({"doc_number":number or own,"title":title,"doc_type":kind or ""})
    if explicit:
        return explicit
    if is_draft_title(title):
        return ""
    p=urlsplit(link or "")
    if (p.hostname or "").lower().removeprefix("www.")!="thuvienphapluat.vn":
        return ""
    slug=unquote(p.path.rsplit("/",1)[-1]).casefold()
    m=re.match(r"^(?:thong-tu|nghi-dinh)-(\d{1,5})(20\d{2})(?:tt-([a-z0-9]+)|nd-cp)(?:-|$)",slug)
    if not m:
        return ""
    suffix=("TT-"+m[3].upper()) if m[3] else "NĐ-CP"
    return pdf_reference({"doc_number":f"{m[1]}/{m[2]}/{suffix}","title":title})


def verified_pdf(row):
    return bool(row.get("attachment_kind")=="pdf" and has_verified_original_attachment(row))

def public_url(value):
    from .attachments import allowed_host
    value=str(value or "")
    try:
        p=urlsplit(value)
        if p.scheme!="https" or p.username or p.password or re.search(r"(?:token|secret|password|api[_-]?key|signature|session)=",p.query,re.I):
            return ""
        return canonicalize_url(value) if allowed_host(value,DOMAINS) else ""
    except ValueError:
        return ""

def load_queue():
    return _read_json(QUEUE_PATH,{"version":1,"items":{}})

def save_queue(queue):
    _write_json(QUEUE_PATH,queue)

def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def schedule(queue,row,existing=False):
    ref=pdf_reference(row)
    if not ref:
        ref=lead_reference(row.get("title",""),row.get("link",""))
    if not ref:
        return False
    entries=queue.setdefault("items",{})
    entry=entries.setdefault(ref,{"status":"pending","attempts":0,"created_at":now_iso(),"sources":[]})
    if entry.get("status")=="delivered":
        return False
    if row.get("operator_reported"):
        entry["operator_reported"]=True
    for v in (row.get("source_url"),row.get("link"),row.get("attachment_url"),row.get("pdf_url")):
        url=public_url(v)
        if url and url not in entry["sources"] and len(entry["sources"])<8:
            entry["sources"].append(url)
    if existing:
        old=public_url(row.get("link"))
        if old and not entry.get("previous_link"):
            entry["previous_link"]=old
    entry.update({"doc_number":ref,"updated_at":now_iso()})
    if row.get("title") and not entry.get("title"):
        entry["title"]=str(row["title"])[:500]
    # Only first-page proof establishes readiness; a file suffix alone does not.
    if entry.get("status")!="ready" and verified_pdf(row) and public_url(row.get("attachment_url")):
        day=parse_date(row.get("issue_date") or row.get("document_date") or row.get("verified_date"))
        if day:
            entry["proof"]={"date":day.date().isoformat(),"attachment_url":public_url(row["attachment_url"]),
                "attachment_kind":"pdf","date_source":"document_first_page","doc_number":ref,
                "title":str(row.get("title") or ref)[:500]}
            entry["status"]="ready"
    return True

def seed_existing(queue,documents,now=None):
    now=now or datetime.now(timezone.utc)
    count=0
    for row in documents:
        if not pdf_reference(row) or verified_pdf(row):
            continue
        link=str(row.get("link") or "")
        if urlsplit(link).path.lower().endswith(".pdf"):
            continue  # historical PDFs need a separate audit, not automatic replacement
        stamp=parse_date(row.get("document_date") or str(row.get("first_seen",""))[:10])
        if not stamp or not 0<=(now.date()-stamp.date()).days<=60:
            continue
        count+=int(schedule(queue,row,existing=True))
    return count

def select_due(queue,limit=2,now=None):
    now=now or datetime.now(timezone.utc)
    due=[]
    for ref,row in queue.get("items",{}).items():
        if row.get("status") not in {"pending","ready"}:
            continue
        try:
            if datetime.fromisoformat(row.get("retry_after",""))>now:
                continue
        except (ValueError,TypeError):
            pass
        due.append((ref,row))
    # Prioritize fresh detections but retry older tasks instead of starving them.
    return sorted(due,key=lambda pair:(not pair[1].get("operator_reported"),pair[1].get("status")!="ready",int(pair[1].get("attempts",0)),pair[1].get("created_at","")))[:limit]

def find_pdf(entry):
    from .collectors import search_central_reference_web
    from .review_evidence import verify_review_evidence
    ref=entry["doc_number"]
    candidates=list(entry.get("sources",[]))
    hits,error=search_central_reference_web(ref,DOMAINS,max_results=5)
    for hit in hits:
        url=public_url(hit.get("link"))
        if url and url not in candidates:
            candidates.insert(0,url)
    for url in candidates[:2]:
        evidence=verify_review_evidence({"link":url,"doc_number":ref},allowed_domains=DOMAINS)
        if evidence.get("attachment_kind")=="pdf" and evidence.get("date_source")=="document_first_page" and normalize_document_number(evidence.get("doc_number"))==ref and public_url(evidence.get("attachment_url")):
            return evidence
    return {}

def completion_document(entry,now=None):
    now=now or datetime.now(timezone.utc)
    proof=entry.get("proof",{})
    ref=entry["doc_number"]
    day=parse_date(proof.get("date"))
    url=public_url(proof.get("attachment_url"))
    if not day or not url or proof.get("attachment_kind")!="pdf" or proof.get("date_source")!="document_first_page" or proof.get("doc_number")!=ref:
        return None
    if not 0<=(now.date()-day.date()).days<=60:
        return None
    kind=document_type_from_number(ref)
    agency=issuer_from_document_number(ref) or {"TT-BVHTTDL":"Bộ Văn hóa, Thể thao và Du lịch","TT-TANDTC":"Tòa án nhân dân tối cao"}.get(ref.split("/")[-1],"")
    if not agency:
        return None
    title=proof.get("title") or entry.get("title") or ref
    return {"doc_number":ref,"doc_type":kind,"agency":agency,"title":title,
        "link":url,"source_url":url,"attachment_url":url,"attachment_kind":"pdf",
        "date_source":"document_first_page","date_basis":"issue_date_attachment",
        "document_date":day.date().isoformat(),"published_date":day.date().isoformat(),
        "identity":document_identity(ref,title,agency,url,issue_year=str(day.year)),
        "fingerprint":make_fingerprint(ref,title),"category":classify_document(title,agency,kind,ref,url),
        "previous_link":entry.get("previous_link",""),"priority":1}

def process_queue(queue,state,limit=2,deadline=None):
    import time
    from .sheets import complete_pdf
    stats={"checked":0,"delivered":0,"pending":0}
    for ref,row in select_due(queue,limit):
        if deadline is not None and time.monotonic()>=deadline:
            break
        stats["checked"]+=1
        row["attempts"]=int(row.get("attempts",0))+1
        row["updated_at"]=now_iso()
        try:
            if row.get("status")!="ready":
                proof=find_pdf(row)
                if proof:
                    row["proof"]=proof
                    row["status"]="ready"
                    save_queue(queue)  # persist evidence before attempting Sheets
            if row.get("status")=="ready":
                doc=completion_document(row)
                if doc:
                    receipt=complete_pdf(doc)
                    # Only the explicit PDF receipt may finalize this task.
                    record_documents(state,[doc])
                    state["documents"][doc["identity"]]["link"]=doc["link"]
                    from .persistent_memory import STATE_PATH
                    _write_json(STATE_PATH,state)
                    row["status"]="delivered"
                    row["receipt_status"]=receipt["status"]
                    stats["delivered"]+=1
                else:
                    row["status"]="manual_review"
                    row["last_error"]="Bằng chứng ngày/tệp không đạt bộ lọc hoặc cơ quan chưa rõ."
        except Exception as exc:
            # Don't include endpoint URLs or response bodies in durable state.
            row["last_error"]=type(exc).__name__
        if row.get("status") in {"pending","ready"}:
            row["retry_after"]=(datetime.now(timezone.utc)+timedelta(minutes=30 if row["status"]=="ready" else 120)).isoformat(timespec="seconds")
        save_queue(queue)
    stats["pending"]=sum(r.get("status") in {"pending","ready","manual_review"} for r in queue.get("items",{}).values())
    return stats
