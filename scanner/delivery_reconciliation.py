"""Optional receiver readback; repair verified deliveries without trusting memory alone."""
from datetime import datetime, timezone
from .normalizer import (is_too_old, classify_and_score, has_verified_original_attachment, is_legal_news_article,
    normalize_document_number, reconcile_listing_number, danang_number_only_title, local_pdf_missing_subject, canonicalize_url)
from .date_verifier import parse_date
from .session_watch import active_law_scope as law_scope
from .sheets import _post, check_receiver_version

def audit(documents):
    if not documents:
        return {}
    requested_docs=[]
    for d in documents:
        item={k:d.get(k,"") for k in ("identity","link","doc_number","title","agency")}
        # A verified issue date is relevant to scoped identity aliases. A
        # source posting/vote date is not the date of the signed instrument.
        if str(d.get("date_basis") or "").startswith("issue_date") and d.get("document_date"):
            item["issue_date"]=d["document_date"]
        requested_docs.append(item)
    reply=_post({"action":"delivery_audit","documents":requested_docs},timeout=45,attempts=1)
    rows=reply.get("results")
    from .normalizer import canonicalize_url
    from urllib.parse import urlsplit,urlunsplit
    def receiver_key(link):
        # Apps Script strips trailing slashes on the path before echoing URLs.
        # Do this ONLY for receipt matching, never global document deduplication.
        parts=urlsplit(canonicalize_url(link))
        if parts.hostname=="dbndthanhhoa.gov.vn":
            from .deduplication import document_url_key
            return document_url_key(link)
        return urlunsplit((parts.scheme,parts.netloc,parts.path.rstrip("/") or "/",parts.query,""))
    requested={}
    for d in documents:
        original=(d["identity"],canonicalize_url(d["link"]))
        key=(original[0],receiver_key(original[1]))
        if key in requested:
            raise RuntimeError("Định danh đối soát trùng sau chuẩn hóa")
        requested[key]=original
    if reply.get("status")!="delivery_audit" or not isinstance(rows,list) or len(rows)!=len(requested):
        raise RuntimeError("Phản hồi đối soát thiếu hồ sơ")
    found={}
    for r in rows:
        if not isinstance(r,dict):
            raise RuntimeError("Phản hồi đối soát không đúng định dạng")
        key=(r.get("identity"),receiver_key(r.get("link","")))
        original=requested.get(key)
        if original is None or original in found or r.get("status") not in {"visible","alias_visible","archived","missing"}:
            raise RuntimeError("Phản hồi đối soát không khớp hồ sơ")
        found[original]=r["status"]
    return found

def retired_pdf_catalogues(pdf_queue):
    """A confirmed replacement retires only that exact old catalogue URL/number.

    Keep the historical memory and let the current PDF row remain eligible for
    readback. Never infer a replacement from verification or a pending receipt.
    """
    from urllib.parse import urlsplit
    retired=set()
    for key,item in (pdf_queue or {}).get("items",{}).items():
        proof=item.get("proof") or {}
        number=normalize_document_number(key)
        previous=canonicalize_url(item.get("previous_link",""))
        original=canonicalize_url(proof.get("attachment_url",""))
        if (item.get("status")=="delivered" and item.get("receipt_status")=="pdf_updated"
                and number and normalize_document_number(proof.get("doc_number"))==number
                and proof.get("date_source")=="document_first_page" and proof.get("agency")
                and parse_date(proof.get("date")) and previous!=original
                and all(urlsplit(link).scheme in {"http","https"} and urlsplit(link).hostname for link in (previous,original))):
            retired.add((number,previous))
    return retired


def replay_block_reason(row, retired):
    from .document_header import audited_ocop_certificate_row
    from .lamdong_attachment_audit import stale_legacy_metadata
    if stale_legacy_metadata(row):
        return "audited_attachment_metadata_pending_repair"

    from .angiang_detail import audited_legacy_alias,audited_date_conflict_row
    if audited_date_conflict_row(row):
        return "audited_angiang_legacy_date_conflict"
    if audited_legacy_alias(row):
        return "audited_angiang_legacy_metadata"  # keep the old row for explicit guarded repair
    if audited_ocop_certificate_row(row):
        # Do not resurrect a verified historic false attribution after
        # manual reconciliation. Retain all existing memory/Sheet records.
        return "audited_reference_certificate"
    raw=normalize_document_number(row.get("doc_number"))
    number=reconcile_listing_number(row.get("title",""),raw)
    # A legacy number known to contradict its exact own-title cannot be
    # replayed as a valid new document. Preserve it for explicit repair.
    if raw and number!=raw:
        return "truncated_own_number"
    if (number,canonicalize_url(row.get("link",""))) in retired:
        return "replaced_pdf_catalogue"
    if (danang_number_only_title(row.get("title",""),raw,row.get("link",""))
            or local_pdf_missing_subject(row.get("title",""),row.get("doc_type",""),raw,row.get("attachment_url") or row.get("link"))):
        return "missing_subject"
    return ""


def eligible(row):
    date=row.get("document_date")
    if not date or not all(row.get(k) for k in ("identity","link","doc_type","title","agency","category","fingerprint","date_basis")):
        return False
    if is_legal_news_article(row["link"]) and not has_verified_original_attachment(row):
        return False
    if law_scope(row["title"],row.get("doc_number",""),row["doc_type"]) in {"outside","unresolved"}:
        return False
    issue=date if str(row["date_basis"]).startswith("issue_date") else None
    if is_too_old(row["title"],row.get("doc_number",""),60,date,issue_date=issue):
        return False
    return bool(classify_and_score(row["title"],row["agency"],row["doc_type"],row.get("doc_number",""),"",date,issue_date=issue)[0])

def reconcile(state, limit=100, pdf_queue=None):
    """Scan a rotating bounded window of previously confirmed recent documents."""
    health=check_receiver_version(timeout=10)
    if health.get("delivery_audit")!=1:
        print("[DELIVERY-AUDIT] Receiver chưa triển khai giao thức đối soát; giữ nguyên bộ nhớ.")
        return []
    retired=retired_pdf_catalogues(pdf_queue)
    blocked={}
    rows=[]
    for key,row in state.get("documents",{}).items():
        candidate={"identity":key,**row}
        reason=replay_block_reason(candidate,retired)
        if reason:
            blocked[reason]=blocked.get(reason,0)+1
        elif eligible(candidate):
            rows.append(candidate)
    if blocked:
        print(f"[DELIVERY-AUDIT] held_historical={blocked}")
    rows.sort(key=lambda d:d["identity"])
    if not rows:
        return []
    offset=(int(datetime.now(timezone.utc).timestamp())//300*limit)%len(rows)
    selected=(rows[offset:]+rows[:offset])[:limit]
    receipts=audit(selected)
    from .normalizer import canonicalize_url
    missing=[d for d in selected if receipts.get((d["identity"],canonicalize_url(d["link"])))=="missing"]
    print(f"[DELIVERY-AUDIT] checked={len(selected)} missing={len(missing)}")
    return missing
