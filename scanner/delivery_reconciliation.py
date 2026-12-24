"""Optional receiver readback; repair verified deliveries without trusting memory alone."""
from datetime import datetime, timezone
from .normalizer import is_too_old, classify_and_score, has_verified_original_attachment, is_legal_news_article
from .session_watch import active_law_scope as law_scope
from .sheets import _post, check_receiver_version

def audit(documents):
    if not documents:
        return {}
    reply=_post({"action":"delivery_audit","documents":[{k:d.get(k,"") for k in ("identity","link","doc_number","title","agency")} for d in documents]},timeout=45,attempts=1)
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

def reconcile(state, limit=100):
    """Scan a rotating bounded window of previously confirmed recent documents."""
    health=check_receiver_version(timeout=10)
    if health.get("delivery_audit")!=1:
        print("[DELIVERY-AUDIT] Receiver chưa triển khai giao thức đối soát; giữ nguyên bộ nhớ.")
        return []
    rows=[{"identity":key,**row} for key,row in state.get("documents",{}).items() if eligible({"identity":key,**row})]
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
