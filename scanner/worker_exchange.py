"""Authenticated exchange with the supplemental Apps Script worker.
Only discovery leads enter GitHub. No reported date is trusted.
Acknowledge inbox rows only against state loaded at the start of a run.
"""
import hashlib
import re
from urllib.parse import urlsplit
from .normalizer import (canonicalize_url, extract_doc_info, normalize_document_number,
    document_type_from_number, issuer_from_document_number, document_identity, is_draft_title, is_too_old, is_local_scope, clean_title, is_personal_or_one_off_document)
from .persistent_memory import (pending_source_retries, load_review_queue, update_review_document,
    _write_json, _read_json, STATE_PATH, SOURCE_RETRY_QUEUE_PATH)
from .sheets import _post
from .pdf_completion import pdf_reference, schedule
from .deduplication import document_url_key

def safe_url(value):
    from urllib.parse import parse_qsl
    try:
        p=urlsplit(str(value or ""))
        return (p.scheme=="https" and p.hostname and not p.username and not p.password
                and p.port in (None,443) and not any(x.isspace() or x=="\\" for x in str(value))
                and not any(any(t in k.lower() for t in ("token","secret","password","signature","auth","session","api_key")) or k.lower() in {"key","sig"} for k,v in parse_qsl(p.query)))
    except ValueError:
        return False

def worker_host(url):
    h=urlsplit(url).hostname or ""
    return any(h==d or h.endswith("."+d) for d in ("gov.vn","chinhphu.vn","thuvienphapluat.vn","luatvietnam.vn","vbpl.vn","edu.vn","nhandan.vn","giaoducthoidai.vn"))

def source_jobs(registry,fixed=()):
    result=[]
    for row in sorted(pending_source_retries(10000),key=lambda r:(str(r.get("worker_a",{}).get("observed_at","")),str(r.get("last_failed_at","")))):
        url=canonicalize_url(row.get("url",""))
        if url not in registry or url in fixed or not safe_url(url) or not worker_host(url):
            continue
        error=str(row.get("last_error") or row.get("last_status") or "")
        low=error.casefold()
        if row.get("http_status") in (401,403,407,429) or any(x in low for x in ("captcha","403","401","407","429","access denied","forbidden")):
            continue
        job_id=hashlib.sha256((url+"|"+str(row.get("last_failed_at",""))[:13]).encode()).hexdigest()
        result.append({"id":job_id,"url":url,"error":"Nguồn GitHub chưa truy cập được; thử theo quyền truy cập công khai."})
    return result[:15]

def overflow_jobs(registry, excluded, history, now=None, limit=5):
    """Assign a bounded number of recent budget deferrals without dropping GitHub ownership."""
    from datetime import datetime, timezone, timedelta
    now=now or datetime.now(timezone.utc)
    jobs=[];seen=set(excluded)
    for run in reversed(history):
        try:
            stamp=datetime.strptime(run["finished_at"],"%Y-%m-%d %H:%M:%S UTC").replace(tzinfo=timezone.utc)
        except (KeyError,ValueError,TypeError):continue
        if not timedelta(0)<=now-stamp<=timedelta(hours=2):continue
        for raw in run.get("budget_deferred_urls",[]):
            url=canonicalize_url(raw)
            if url in seen or url not in registry or not safe_url(url) or not worker_host(url):continue
            seen.add(url)
            job_id=hashlib.sha256((url+"|overflow|"+stamp.strftime("%Y-%m-%dT%H")).encode()).hexdigest()
            jobs.append({"id":job_id,"url":url,"error":"GitHub tạm hoãn do ngân sách thời gian; bổ sung theo quyền truy cập công khai."})
            if len(jobs)>=limit:return jobs
    return jobs

def browser_retry_sources(registry,fixed=(),limit=15,require_observation=False):
    """Separate browser assignments from A: prioritize public sources that A
    already tried without finding candidates; do not retry access denials."""
    ranked=[]
    for row in pending_source_retries(10000):
        url=canonicalize_url(row.get("url",""))
        if url not in registry or url in fixed or not safe_url(url) or not worker_host(url):
            continue
        low=str(row.get("last_error") or row.get("last_status") or "").casefold()
        if row.get("http_status") in (401,403,407,429) or any(x in low for x in ("captcha","403","401","407","429","access denied","forbidden")):
            continue
        observed=row.get("worker_a",{})
        if require_observation and (not observed or int(observed.get("count") or 0)):
            continue
        rank=0 if observed and not int(observed.get("count") or 0) else 1
        ranked.append((rank,str(row.get("last_failed_at","")),url))
    return list(dict.fromkeys(r[2] for r in sorted(ranked)))[:limit]

def deep_file_allowed(source,article,link):
    if not all(safe_url(v) for v in (source,article,link)) or not worker_host(source) or not worker_host(article):
        return False
    a,b,h=(urlsplit(v).hostname for v in (source,article,link))
    if not (a==b or a.endswith("."+b) or b.endswith("."+a)):
        return False
    base=b.removeprefix("www.")
    allowed={b}
    if base in {"nhandan.vn","giaoducthoidai.vn"}:
        allowed.add("cdn."+base)
    if base=="ninhbinh.gov.vn":
        allowed.add("storage-vnportal.vnpt.vn")
    return h in allowed and bool(re.search(r"\.(?:pdf|docx?|zip|rar)$",urlsplit(link).path,re.I))

def lead_from_row(row,registry):
    source=canonicalize_url(row.get("source",""))
    link=canonicalize_url(row.get("link",""))
    if row.get("worker")=="Manual" and safe_url(link) and worker_host(link):
        # Match the exact registered host, not a similar name or another locality.
        source=next((u for u in registry if urlsplit(u).hostname==urlsplit(link).hostname and safe_url(u)),"")
        # Official signed files use a dedicated public CDN, not a list page.
        if not source and urlsplit(link).hostname=="datafiles.chinhphu.vn" and urlsplit(link).path.startswith("/cpp/files/vbpq/"):
            source=next((u for u in registry if urlsplit(u).hostname=="chinhphu.vn" and safe_url(u)),"")
    deep=row.get("worker")=="Browser B" and row.get("deep_file") is True
    article=canonicalize_url(row.get("article_url","")) if deep else ""
    if source not in registry or not safe_url(source) or not safe_url(link) or (not deep and not worker_host(link)):
        return None
    if deep and not deep_file_allowed(source,article,link):
        return None
    # A worker may report only links from the same host or registered host family.
    a,b=urlsplit(source).hostname,urlsplit(link).hostname
    if not deep and not (a==b or a.endswith("."+b) or b.endswith("."+a)):
        return None
    title=clean_title(row.get("title"))[:500]
    kind,number=extract_doc_info(title)
    explicit=normalize_document_number(row.get("doc_number"))
    # The supplied number is only a hint, not a verified number.
    own=normalize_document_number(number)
    number=own or explicit
    if own and explicit and own.startswith(explicit) and own!=explicit and (own.endswith("/NĐ-CP") or own.endswith("/TT-BGDĐT")):
        number=own
    # Education catalogue headings frequently omit their own number and cite
    # a decree or an older circular. Do not use a cited number as identity.
    # A separate structured hint is retained only as unverified evidence.
    if (b.removeprefix("www.")=="moet.gov.vn" and not deep
            and re.match(r"^\s*Thông tư\b", title, re.I)):
        immediate=re.match(r"^\s*Thông tư\s+(?:số\s*[:：]?\s*)?(\d{1,7}/20\d{2}/TT-BGD(?:ĐT|DT))(?![\w/-])",title,re.I)
        actual=normalize_document_number(immediate[1]) if immediate else ""
        separate=(explicit if re.fullmatch(r"\d{1,7}/20\d{2}/TT-BGDĐT",explicit)
                  and explicit not in title.upper() and explicit.replace("Đ","D") not in title.upper().replace("Đ","D") else "")
        number=actual or separate
        kind="Thông tư"
    if not number:
        number=normalize_document_number(title)
    if is_draft_title(title):
        kind,number="Dự thảo",""
    kind=kind or document_type_from_number(number)
    if deep and row.get("conflict"):
        number=""
        kind="Văn bản khác"
    if deep and not kind:
        kind="Văn bản khác"
    if not kind or not title or (not deep and is_too_old(title,number,60,None)):
        return None
    if is_personal_or_one_off_document(title,kind,number):
        return None
    src=registry[source]
    agency=src.get("name","") if is_local_scope(src.get("group",""),src.get("name",""),source) else issuer_from_document_number(number) or src.get("name","")
    origin="Browser B" if row.get("worker")=="Browser B" else "Manual" if row.get("worker")=="Manual" else "Apps Script A"
    return {"title":title,"doc_number":number,"doc_type":kind,"agency":agency,"link":link,
            "worker_origin":origin,
            "worker_inbox_id":str(row.get("id") or ""),"verification_priority":45,
            "source_url":link,"source_group":src.get("group",""),"date_basis":"unknown",
            "published_date":"","reason":origin+" phát hiện; chưa xác minh ngày hoặc tệp.",
            "identity":document_identity(number,title,agency,link),
            **({"deep_file":True,"discovery_article_url":article,"deep_number_conflict":bool(row.get("conflict")),"attachment_status":"pending_header"} if deep else {})}

def manual_feedback(row,state,reviews):
    link=canonicalize_url(row.get("link",""))
    choice=str(row.get("choice",""))
    target=canonicalize_url(row.get("target",""))
    current=reviews.get(link)
    if not current:
        return "Chưa có hồ sơ tương ứng trong GitHub."
    if choice=="Đã có văn bản – trùng":
        identity=state.get("urls",{}).get(target)
        known=state.get("documents",{}).get(identity)
        if not known:
            return "Chưa xác nhận trùng: link đối chiếu chưa có trong bộ nhớ đã đồng bộ."
        expected=document_identity(current.get("doc_number",""),current.get("title",""),current.get("agency",""),link)
        if not expected or expected!=identity or not normalize_document_number(current.get("doc_number")):
            return "Chưa xác nhận trùng: cần khớp số hiệu và cơ quan ban hành."
        if link in state.get("urls",{}) and state["urls"][link]!=identity:
            return "Xung đột định danh; không thay đổi bộ nhớ."
        # Only add an alias to an already delivered record, never a new document.
        state["urls"][link]=identity
        _write_json(STATE_PATH,state)
        update_review_document(link,{"status":"already_seen","verification_status":"already_seen",
            "manual_choice":choice,"manual_target":target})
        return "Đã xác nhận trùng và lưu liên kết vào bộ nhớ GitHub."
    if choice=="Chưa có file gốc":
        update_review_document(link,{"manual_choice":choice})
        return "Đã ghi nhận; tiếp tục xác minh, không loại bỏ hồ sơ."
    if choice=="Đã tìm được file gốc":
        # Never fetch arbitrary operator-supplied URLs through this bridge.
        update_review_document(link,{"manual_choice":choice,"manual_target":target})
        return "Đã ghi nhận đề xuất; cần xác minh tệp và ngày qua bộ xử lý gốc."
    update_review_document(link,{"manual_choice":choice,"manual_target":target})
    return "Đã ghi nhận ý kiến; chưa tự động loại hồ sơ khi chưa đối chiếu."

def same_inbox_record(lead, existing, same_title):
    # Shared catalogue URLs can refer to different issuing authorities.
    if not lead.get("doc_number") and not existing.get("doc_number"):
        return bool(same_title and lead.get("agency") and lead["agency"] == existing.get("agency"))
    return bool(lead.get("doc_number") and lead.get("identity")
                and lead["identity"] == existing.get("identity")
                and normalize_document_number(existing.get("doc_number")) == lead["doc_number"])


def exchange(registry_rows,state,pdf_queue):
    registry={canonicalize_url(s["url"]):s for s in registry_rows}
    import json
    from pathlib import Path
    routing=json.loads(Path("apps_script/worker_sources.json").read_text(encoding="utf-8"))
    fixed_order=[canonicalize_url(v) for v in routing["fixed_sources"]]
    fixed=set(fixed_order)
    browser_fixed=[canonicalize_url(v) for v in routing.get("browser_fixed_sources",fixed_order)]
    held={canonicalize_url(v) for v in routing.get("hold_sources",[])}
    restricted=set()
    for row in pending_source_retries(10000):
        error=str(row.get("last_error") or row.get("last_status") or "").casefold()
        if row.get("http_status") in (401,403,407,429) or any(x in error for x in ("captcha","403","401","407","429","access denied","forbidden")):
            restricted.add(canonicalize_url(row.get("url","")))
    # Public legal catalogues are explicit assignments, not an escalation of
    # a denied URL. Any access-restricted catalogue is excluded as before.
    browser_catalogs=["https://thuvienphapluat.vn/van-ban-moi/Luat"]
    browser_sources=list(dict.fromkeys(u for u in browser_catalogs+browser_fixed+browser_retry_sources(registry,fixed|held,require_observation=True) if u in registry and u not in restricted|held|fixed and safe_url(u) and worker_host(u)))
    excluded=fixed|held|restricted|set(browser_fixed)|set(browser_sources)
    from .persistent_memory import recent_scan_history
    recent=recent_scan_history(10)
    pressure=len({u for run in recent for u in run.get("budget_deferred_urls",[])})
    overflow=overflow_jobs(registry,excluded,recent,limit=8 if pressure>=10 else 5)
    failure_jobs=source_jobs(registry,excluded|{j["url"] for j in overflow})
    jobs=overflow+failure_jobs[:15-len(overflow)]
    print(f"[WORKER-OVERFLOW] {len(overflow)} nguồn hoãn ngân sách được giao bổ sung; GitHub vẫn giữ nhiệm vụ.")
    reviews=load_review_queue()
    # Older deployed receivers may not implement this optional action yet.
    data=_post({"action":"worker_exchange","jobs":jobs,"browser_sources":browser_sources,"a_fixed":sorted(fixed-restricted),"a_excluded":sorted(fixed|held|restricted|set(browser_fixed)|set(browser_sources))},timeout=75,attempts=1)
    if data.get("status")!="worker_exchange":
        return []
    # Worker observations are independent of the primary HTTP/Chromium verdict.
    retry_state=_read_json(SOURCE_RETRY_QUEUE_PATH,{"version":1,"items":{}})
    changed=False
    from datetime import datetime, timezone
    for observation in data.get("job_results",[])[:100]:
        url=canonicalize_url(observation.get("url","")); entry=retry_state.get("items",{}).get(url)
        if url not in registry or not entry or entry.get("worker_a",{}).get("id")==observation.get("id"):continue
        entry["worker_a"]={"id":str(observation.get("id",""))[:64],"status":str(observation.get("status",""))[:100],"count":max(0,min(100,int(observation.get("count") or 0))),"observed_at":datetime.now(timezone.utc).isoformat(timespec="seconds")}
        changed=True
    if changed:_write_json(SOURCE_RETRY_QUEUE_PATH,retry_state)
    leads=[];acks=[];responses=[];rejected=[]
    delivered_urls={}
    for u,identity in state.get("urls",{}).items():
        delivered_urls.setdefault(document_url_key(u),set()).add(identity)
    browser_imported=browser_acked=0
    for row in data.get("items",[])[:110]:
        lead=lead_from_row(row,registry)
        if not lead:
            # Preserve rejected inputs visibly; never label as accepted.
            rejected.append(row.get("id"))
            continue
        link=lead["link"];ref=pdf_reference(lead)
        existing=reviews.get(link,{})
        is_browser=row.get("worker")=="Browser B"
        # Snapshot was read before processing; a matching inbox id proves durable
        # handoff, not verification or successful final Sheets delivery.
        durable=bool(row.get("id") and row["id"] in set(existing.get("worker_inbox_ids",[])+[existing.get("worker_inbox_id")]))
        same_number=bool(lead.get("doc_number") and normalize_document_number(existing.get("doc_number"))==lead["doc_number"])
        same_title=clean_title(existing.get("title")).casefold()==clean_title(lead["title"]).casefold()
        same_record = same_inbox_record(lead, existing, same_title)
        delivered_identities=delivered_urls.get(document_url_key(link),set())
        if (delivered_identities=={lead["identity"]} or (same_record and (existing.get("exported_to_sheets")
                or existing.get("status") in {"already_seen","excluded_old","excluded_by_filter"}))
                or durable):
            acks.append(row["id"])
            browser_acked+=int(is_browser)
        else:
            if existing and existing.get("doc_number") and lead.get("doc_number") and (not same_number or (existing.get("identity") and not same_record)):
                rejected.append(row.get("id"))
                continue
            if ref and not lead.get("deep_file"):schedule(pdf_queue,lead)
            leads.append(lead)
            browser_imported+=int(is_browser)
    for row in data.get("manual",[])[:100]:
        link=canonicalize_url(row.get("link",""))
        choice=str(row.get("choice","")); target=canonicalize_url(row.get("target",""))
        current=reviews.get(link,{})
        signature=hashlib.sha256((choice+"|"+target+"|"+str(row.get("note",""))).encode()).hexdigest()
        if current.get("manual_signature")==signature and current.get("manual_message"):
            message=current["manual_message"]
        else:
            message=manual_feedback(row,state,reviews)
            if current:
                update_review_document(link,{"manual_signature":signature,"manual_message":message,"manual_note":str(row.get("note",""))[:500]})
                continue  # acknowledge after a subsequent run sees committed state
        responses.append({"link":row.get("link"),"choice":row.get("choice"),"target":row.get("target"),"note":row.get("note"),"message":message})
    if acks or responses or rejected:
        try:
            _post({"action":"worker_exchange","acks":acks,"rejected":rejected,"manual_responses":responses},timeout=35,attempts=1)
        except Exception:
            print("[WORKER-A] Chưa xác nhận phản hồi; sẽ thử lại, vẫn giữ hồ sơ vừa nhận.")
    worker_state=str(data.get("worker_state") or "unknown")
    if worker_state not in {"missing_tables","not_started","recent","stale","invalid_timestamp"}:worker_state="unknown"
    print(f"[WORKER-A] available={data.get('available')} worker_state={worker_state} imported={len(leads)} acknowledged={len(acks)} manual={len(responses)} assigned={data.get('added',0)}")
    print(f"[WORKER-ROUTING] restricted={len(restricted)} held={len(held)} fixed_A={len(fixed-restricted)} assigned_B={len(browser_sources)}")
    print(f"[WORKER-B] assigned={len(browser_sources)} received={browser_imported} acknowledged={browser_acked} total_rejected={len(rejected)} deep_files={sum(bool(x.get('deep_file')) for x in leads)} state={data.get('browser_state','unknown')}")
    return leads

def select_browser_reviews(rows,index,year,limit,watchlist=()):
    """Reserve bounded verification capacity for session laws, B and other records."""
    from .sequence_signals import review_order
    from .session_watch import law_scope
    if limit<=0:
        return []
    laws=[r for r in rows if law_scope(r.get("title",""),r.get("doc_number",""),r.get("doc_type",""))=="allowed"]
    # Use the oldest attempt first to avoid repeatedly selecting the same laws.
    laws.sort(key=lambda r:(int(r.get("attempts") or 0),str(r.get("last_checked") or ""),str(r.get("link") or "")))
    selected=laws[:max(1,limit//3)]
    used={r.get("link") for r in selected}
    browser=[r for r in rows if r.get("worker_origin")=="Browser B" and r.get("link") not in used]
    ordinary=[r for r in rows if r.get("worker_origin")!="Browser B" and r.get("link") not in used]
    remaining=limit-len(selected)
    reserved=min(len(browser),max(1,remaining//2)) if remaining>0 else 0
    selected+=review_order(browser,index,year,reserved,watchlist)
    selected+=review_order(ordinary,index,year,limit-len(selected),watchlist)
    used={r.get("link") for r in selected}
    selected+=review_order([r for r in rows if r.get("link") not in used],index,year,limit-len(selected),watchlist)
    return selected
