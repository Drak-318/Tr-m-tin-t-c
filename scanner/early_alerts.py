"""Bounded early discovery notices; never mark unverified documents as delivered."""
from .normalizer import canonicalize_url, clean_title, extract_doc_info, normalize_document_number, is_draft_title, is_personal_or_one_off_document
from .persistent_memory import enqueue_review_documents, enqueue_sheets_export, load_review_queue
from .sheets import _post
from .pdf_completion import public_url
from urllib.parse import urlsplit

def law_review_leads(items):
    from .session_watch import LAW_DOMAINS
    from .attachments import allowed_host
    out=[]
    for item in items:
        url=item.get("source_url") or item.get("link","")
        title=clean_title(item.get("title"))
        kind,own=extract_doc_info(title)
        number=normalize_document_number(item.get("doc_number") or own)
        if not number or is_draft_title(title) or not allowed_host(url,LAW_DOMAINS):continue
        out.append({"link":url,"title":title,"doc_number":number,"doc_type":"Luật",
            "agency":"Quốc hội","reason":"Phát hiện luật qua nguồn công khai; chưa xác minh ngày hoặc bản gốc.","verification_priority":45})
    return out

def select_early_reviews(rows,state,seen,existing,limit=20):
    from .session_watch import LAW_DOMAINS
    from .attachments import allowed_host
    out=[]
    for row in rows:
        if is_personal_or_one_off_document(row.get("title",""),row.get("doc_type",""),row.get("doc_number","")):continue
        url=canonicalize_url(row.get("link",""));p=urlsplit(url)
        if p.scheme!="https" or not p.hostname or p.username or p.password:continue
        if not (public_url(url) or allowed_host(url,LAW_DOMAINS)):continue
        if url in seen or url in state.get("urls",{}) or row.get("identity") and row["identity"] in state.get("documents",{}):continue
        if existing.get(url,{}).get("exported_to_sheets"):continue
        if not row.get("title") or not row.get("doc_number") and not row.get("doc_type"):continue
        seen.add(url)
        out.append({**row,"link":url})
        if len(out)>=limit:break
    return out

def publish_early_reviews(rows,state,seen,limit=20):
    try:
        batch=select_early_reviews(rows,state,seen,load_review_queue(),limit)
        if not batch:return 0
        # Persist first. Ordinary delivery retries and clears the queue only on confirmation.
        enqueue_review_documents(batch)
        enqueue_sheets_export({"new_docs":[],"source_status":[],"review_docs":batch,"review_updates":[]})
        result=_post({"action":"early_review","review_docs":batch},timeout=30,attempts=1)
        count=result.get("added")
        if (result.get("status")!="early_review_saved" or result.get("received")!=len(batch)
                or result.get("links")!=[row["link"] for row in batch]
                or type(count) is not int or not 0<=count<=len(batch)):
            raise RuntimeError("No valid early review receipt")
        print(f"[EARLY-ALERT] Sheets xác nhận {count}/{len(batch)} hồ sơ mới; chưa xác minh bản gốc.")
        return count
    except Exception as exc:
        print(f"[EARLY-ALERT] Chưa xác nhận ({type(exc).__name__}); tiếp tục luồng đồng bộ thường.")
        return 0
