"""Conservative early delivery: one coordinator, same policy and durable receipts."""
from datetime import datetime
from zoneinfo import ZoneInfo
import re
import time
from uuid import uuid4
from .normalizer import (
    canonicalize_url, extract_doc_info, reconcile_listing_number,
    normalize_document_number, document_type_from_number, resolve_ambiguous_dispatch_type,
    resolve_document_agency, is_draft_title, is_draft_feedback_report, is_personal_or_one_off_document,
    is_local_scope, is_local_central_rollout, is_legal_news_article, has_verified_original_attachment,
    classify_and_score, classify_document, document_identity, make_fingerprint,
)
from .date_verifier import parse_date
from .deduplication import delivery_match_urls
from .pdf_completion import public_url, pdf_reference, verified_pdf, document_delivery_link
from .session_watch import active_law_scope as law_scope
from .persistent_memory import RunSeenIndex, enqueue_sheets_export, acknowledge_sheets_exports, load_sheets_export_queue
from .subject_dedup import SubjectIndex
from .sheets import check_receiver_version, save_results_in_batches, empty_delivery_receipts, accumulate_delivery_receipts
from .document_trace import record_document_trace, flush_document_trace


def prepare_fast_document(source, item, pdf_queue, today=None):
    """Strict subset of normal delivery; the ordinary pipeline handles all other rows."""
    from .mst_consolidated import unverified_reference
    from .official_subject_original import pending as subject_pending
    if unverified_reference(item) or subject_pending(item):
        return None
    title=str(item.get("title") or "").strip()
    source_link=public_url(item.get("source_url") or item.get("link"))
    link=public_url(item.get("attachment_url") or item.get("pdf_url") or item.get("link"))
    group=source.get("group","")
    name=source.get("name","")
    if not title or not source_link or not link or is_draft_title(title) or is_draft_feedback_report(title):
        return None
    from .provincial_mirrors import verified_central_mirror, effective_group
    mirror=verified_central_mirror(item)
    if is_local_scope(group,name,source_link) and not mirror:
        return None
    group=effective_group(item,group)
    header=bool(item.get("date_source")=="document_first_page" and has_verified_original_attachment(item)
                and public_url(item.get("attachment_url")))
    signed=bool(item.get("official_signing_statement") and item.get("date_source")=="government_signing_statement"
                and str(item.get("discovery_article_url","")).startswith("https://baochinhphu.vn/"))
    catalog=bool((signed or item.get("structured_issue_date_evidence")) and
                 (item.get("catalog_number_evidence") or item.get("structured_number_evidence")))
    # A source-posted date or a date merely cited in a headline is not fast-lane proof.
    day=parse_date(item.get("issue_date"))
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    if not (header or catalog) or not day or not 0<=(today-day.date()).days<=60:
        return None
    if not header:
        if is_legal_news_article(source_link) or link!=source_link:
            return None
    title_type,title_number=extract_doc_info(title)
    number=normalize_document_number(item.get("doc_number")) if header else reconcile_listing_number(title,item.get("doc_number"))
    if not header and not item.get("doc_number"):
        return None
    if not number or (title_number and normalize_document_number(title_number)!=number and not header):
        return None
    kind=item.get("doc_type") or title_type
    inferred=document_type_from_number(number)
    kind=resolve_ambiguous_dispatch_type(title,number,inferred or kind)
    if title_type in {"Luật","Nghị quyết"} and normalize_document_number(title_number)==number and re.fullmatch(r"\d+/20\d{2}/QH\d+",number):
        kind=title_type
    from .normalizer import requires_land_case_header, government_resolution_catalogue_status
    if government_resolution_catalogue_status(title,number,kind,item,day)=="pending":
        return None
    from .angiang_detail import catalogue_status as angiang_catalogue_status
    if angiang_catalogue_status(title,number,kind,item,day)=="pending":
        return None
    if not kind or requires_land_case_header(title,kind,number) or is_personal_or_one_off_document(title,kind,number):
        return None
    agency,_=resolve_document_agency(title,number,kind,item.get("agency"),name,item)
    if not agency or is_local_scope(group,agency,source_link) or not normalize_document_number(number):
        return None
    if law_scope(title,number,kind) in {"outside","unresolved"}:
        return None
    keep,priority=classify_and_score(title,agency,kind,number,group,issue_date=day.date().isoformat())
    if not keep:
        return None
    candidate={**item,"doc_number":number,"doc_type":kind,"agency":agency,"source_url":source_link,"link":link}
    ref=pdf_reference(candidate)
    if ref and pdf_queue.get("items",{}).get(ref,{}).get("previous_link"):
        return None  # upgrades use the existing explicit complete_pdf receipt
    if ref and not verified_pdf(candidate):
        # Publish a verified catalogue detail page without waiting for the PDF.
        # The PDF lane independently upgrades the exact existing row.
        provisional=document_delivery_link(candidate)
        if not catalog or not provisional or provisional!=source_link:
            return None
        link=provisional
        candidate["attachment_status"]="Chưa xác minh PDF - hậu kiểm"
    urls=delivery_match_urls(source_link,link,header)
    identity=document_identity(number,title,agency,urls[0],issue_year=str(day.year))
    return {"priority":priority,"doc_type":kind,"agency":agency,"title":title,"doc_number":number,
            "link":link,"source_url":source_link,"fingerprint":make_fingerprint(number,title),
            "category":classify_document(title,agency,kind,number,source_link),"identity":identity,
            "published_date":item.get("published_date") or "","document_date":day.date().isoformat(),
            "date_basis":"issue_date_attachment" if header else "issue_date",
            "source_published_date":item.get("source_published_date") or "",
            "attachment_status":candidate.get("attachment_status") or "",
            "attachment_url":link if header else "","attachment_kind":item.get("attachment_kind","") if header else "",
            "date_source":item.get("date_source","") if header or signed else "",
            "discovery_article_url":item.get("discovery_article_url") or ""}


class FastDelivery:
    """The scan coordinator is the sole writer. Failed packages stay retryable."""
    def __init__(self,state,seen,pending,pdf_queue,started,enabled=True,max_batches=6,batch_size=8):
        self.state=state
        self.seen=seen
        self.pending=pending
        self.pdf_queue=pdf_queue
        self.started=started
        self.enabled=enabled
        self.max_batches=max_batches
        self.batch_size=batch_size
        self.blocked=False
        self.receiver=None
        self.subjects=SubjectIndex(state.get("documents",{}).values())
        for p in load_sheets_export_queue():
            for doc in p.get("new_docs",[]):
                self.subjects.add(doc)
        self.stats={"eligible":0,"queued":0,"acknowledged":0,"added":0,"batches":0,
                    "failed_batches":0,"first_ack_seconds":None,"last_ack_seconds":None,
                    "source_to_ack_seconds":[], **empty_delivery_receipts()}

    def offer(self,source,result):
        if not self.enabled or self.blocked or self.stats["batches"]>=self.max_batches:
            return []
        discovered=time.monotonic()
        docs=[]
        batch_index=RunSeenIndex()
        for item in result.get("items",[]):
            doc=prepare_fast_document(source,item,self.pdf_queue)
            if not doc:
                continue
            self.stats["eligible"]+=1
            args=(doc["identity"],*delivery_match_urls(doc["source_url"],doc["link"],has_verified_original_attachment(doc)))
            if self.seen.contains(*args) or batch_index.contains(*args):
                continue
            match=self.subjects.match(doc)
            if match and match["status"]=="confirmed":
                continue  # normal path still performs the complete subject audit
            docs.append(doc)
            batch_index.add(*args)
            if len(docs)>=self.batch_size:
                break
        if not docs:
            return []
        package={"package_id":"fast-"+uuid4().hex,"new_docs":docs,"source_status":[],
                 "review_docs":[],"review_updates":[]}
        enqueue_sheets_export(package)
        self.stats["queued"]+=len(docs)
        self.stats["batches"]+=1
        # The normal pass sees queued records, not falsely delivered records.
        for doc in docs:
            args=(doc["identity"],*delivery_match_urls(doc["source_url"],doc["link"],has_verified_original_attachment(doc)))
            self.seen.add(*args)
            self.pending.add(*args)
            self.subjects.add(doc)
            record_document_trace(doc,"fast_delivery","queued","Lô ưu tiên đã lưu vào hàng đợi trước khi gửi.")
        try:
            if self.receiver is None:
                self.receiver=check_receiver_version(timeout=10)
            receipt=save_results_in_batches(docs,[],self.batch_size,receiver=self.receiver,request_timeout=12,request_attempts=1,refresh_radar=False)
            acknowledge_sheets_exports(self.state,[package],package_id=package["package_id"],defer_radar=True)
            self.stats["acknowledged"]+=len(docs)
            self.stats["added"]+=receipt["added"]
            accumulate_delivery_receipts(self.stats, receipt)
            now=time.monotonic()
            elapsed=round(now-self.started,2)
            if self.stats["first_ack_seconds"] is None:
                self.stats["first_ack_seconds"]=elapsed
            self.stats["last_ack_seconds"]=elapsed
            self.stats["source_to_ack_seconds"].append(round(now-discovered,2))
            for doc in docs:
                record_document_trace(doc,"delivery","sheets_acknowledged","Apps Script xác nhận lô ưu tiên.")
            flush_document_trace()
            print(f"[FAST-DELIVERY] {source.get('name','')}: nhận {len(docs)}, thêm {receipt['added']}, sau {elapsed}s từ đầu lượt.")
            return docs
        except Exception as exc:
            self.stats["failed_batches"]+=1
            self.blocked=True  # no repeated network delays; ordinary queue retries later
            print(f"[FAST-DELIVERY] Giữ lô {len(docs)} hồ sơ chờ gửi lại ({type(exc).__name__}).")
            return []


def _publisher_family(item):
    """Use the actual publisher, never an aggregator or the number of paths."""
    from urllib.parse import urlsplit
    for raw in (item.get("discovery_article_url"),item.get("source_url"),item.get("link")):
        host=(urlsplit(raw or "").hostname or "").lower().removeprefix("www.")
        if not host or host in {"news.google.com","news.googleusercontent.com"}:
            continue
        parts=host.split(".")
        if host.endswith((".gov.vn",".edu.vn",".dcs.vn")) and len(parts)>=3:
            return ".".join(parts[-3:])
        # Government newspaper, portal and CDN are one publishing group.
        if host=="baochinhphu.vn" or host.endswith((".chinhphu.vn",".cdnchinhphu.vn")) or host in {"chinhphu.vn","cdnchinhphu.vn"}:
            return "chinhphu.vn"
        return ".".join(parts[-2:]) if not host.endswith(".vn") else (".".join(parts[-3:]) if host.endswith(".com.vn") else ".".join(parts[-2:]))
    return ""


def historical_coverage_audit(gaps, dates, today, registry=None):
    """Report exact year-qualified official catalogue date audits separately.

    No delivery proof, queue removal or global exclusion. Keep raw gaps and
    never resolve a conflict between an observed own issue date and the audit.
    Bare dispatch numbers can recur in different years, so are not eligible.
    """
    import json
    from pathlib import Path
    from urllib.parse import urlsplit
    from .normalizer import issuer_from_document_number
    from .pdf_completion import official_catalog_key
    if registry is None:
        try:
            registry=json.loads((Path(__file__).resolve().parents[1]/"coverage_historical_audits.json").read_text(encoding="utf-8"))
        except (OSError,ValueError):
            registry={}
    result=[]
    if not isinstance(registry,dict):
        return result
    for n in sorted(gaps):
        match=re.fullmatch(r"\d{1,7}/(20\d{2})/(?:NĐ-CP|QĐ-TTG|QH(?:15|16)|TT-(?:BGDĐT|BCT|BNNMT|BXD|BTC|BKHCN))",n)
        row=registry.get(n)
        if not match or not isinstance(row,dict) or row.get("agency")!=issuer_from_document_number(n):
            continue
        stamp=row.get("date")
        if not isinstance(stamp,str) or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}",stamp):
            continue
        day=parse_date(stamp)
        if not day or day.year!=int(match[1]) or (today-day.date()).days<=60:
            continue
        if dates.get(n) and dates[n]!={day.date()}:
            continue
        catalogue=row.get("catalogue")
        if not isinstance(catalogue,str):
            continue
        try:
            parts=urlsplit(catalogue)
            if (parts.scheme!="https" or parts.username or parts.password
                    or parts.port is not None or not official_catalog_key(catalogue)):
                continue
        except ValueError:
            continue
        result.append({"number":n,"date":stamp,"catalogue":catalogue})
    return result



def scoped_legacy_sheet_coverage(observed_urls,dates,state,today,registry=None):
    """Only recent exact Sheet observations of legacy bootstrap entries.

    Bare refs are not globally equivalent across years or URLs. The exact
    observed source URL and both historical Sheet keys must match the audited
    row. Report as memory without exact receipt; never fabricate a receipt.
    """
    import json
    from pathlib import Path
    from .normalizer import issuer_from_document_number
    if registry is None:
        try:
            registry=json.loads((Path(__file__).resolve().parents[1]/"coverage_legacy_sheet_audits.json").read_text(encoding="utf-8"))
        except (OSError,ValueError):
            return []
    if not isinstance(registry,dict):
        return []
    found=[]
    for n,row in registry.items():
        if not isinstance(row,dict) or n not in observed_urls:
            continue
        agency=issuer_from_document_number(n)
        link=row.get("link")
        day=parse_date(row.get("issue_date"))
        checked=parse_date(row.get("checked_on"))
        key=row.get("legacy_key")
        memory=state.get("documents",{}).get(key,{})
        if not (isinstance(link,str) and public_url(link)==link and agency and agency==row.get("agency")
                and day and checked and 0<=(today-day.date()).days<=60 and 0<=(today-checked.date()).days<=7
                and re.fullmatch(r"[a-f0-9]{64}",str(row.get("fingerprint","")))
                and key=="number:"+n+"|issuer:"+n.rsplit("/",1)[-1]+"|locality:"
                and isinstance(memory,dict) and memory.get("migrated_from")=="Google Sheets" and memory.get("category")=="legacy_sheet_record"
                and not memory.get("doc_number") and state.get("urls",{}).get(link)=="legacy_sheet_url:"+link):
            continue
        if observed_urls[n]!={link} or (dates.get(n) and dates[n]!={day.date()}):
            continue
        found.append({"number":n,"link":link,"date":day.date().isoformat(),"checked_on":checked.date().isoformat()})
    return found


def scoped_received_alias_coverage(observed_urls,dates,state,today):
    """Account for one independently verified legacy number without inventing an ACK.

    The ministry's *received* short number and the own number on both original
    PDFs are not identical strings. The actual Sheet fingerprint and receipt,
    official observed detail and own issue date must all match. This only
    annotates coverage; it neither repairs Sheets nor promotes an exact receipt.
    """
    from datetime import date
    from .pdf_completion import official_catalog_key
    from .persistent_memory import _mst_vbhn_41_alias
    ref="41/2026/VBHN-TT-BKHCN"
    issued=date(2026,12,24)
    if ref not in observed_urls or dates.get(ref)!={issued} or not 0<=(today-issued).days<=60:
        return []
    # Exact independently read Government page, never a URL slug inference.
    if not any(public_url(link)==link and official_catalog_key(link)=="gov:220893"
               for link in observed_urls[ref] if isinstance(link,str) and link):
        return []
    key="number:41/VBHN-BKHCN|issuer:VBHN-BKHCN|locality:|authority:"
    row=state.get("documents",{}).get(key,{})
    if (not isinstance(row,dict) or not _mst_vbhn_41_alias(row)
            or row.get("fingerprint")!="73bff091624744199b101ddc828448880f88b29cc6d139f4b5b9e0ea89a1ce5f"
            or row.get("title")!="Xem chi tiết văn bản 41/VBHN-BKHCN"):
        return []
    return [{"number":ref,"received_number":row["doc_number"],"date":issued.isoformat(),
             "link":row["link"],"catalogue":"https://vanban.chinhphu.vn/?pageid=27160&docid=220893",
             "metadata_repair_pending":True}]


def observed_reference_coverage(results,state,reviews,pdf_queue,exports):
    """Observed exact-number accounting and independent-publisher corroboration.

    Not web-wide recall: references may be leads and unobserved documents have no
    denominator. Count distinct publishers only where own-number evidence exists.
    """
    from .normalizer import issuer_from_document_number
    def number(row):
        return normalize_document_number(row.get("doc_number"))
    central_memory=[r for r in state.get("documents",{}).values()
                    if isinstance(r,dict) and not is_local_scope("",r.get("agency",""))]
    known={number(r) for r in central_memory}
    # Historical/bootstrap memory may have come from Sheets but need not have
    # an exact per-document ACK. Do not count a mismatched or missing receipt
    # as equivalent to a current, recorded successful delivery.
    receipt_backed=set()
    for row in central_memory:
        raw_number=row.get("doc_number")
        agency=row.get("agency")
        link=row.get("link")
        if not (isinstance(raw_number,str) and raw_number and isinstance(agency,str)
                and agency and isinstance(link,str) and link):
            continue
        try:
            canonical=canonicalize_url(link)
        except (ValueError,TypeError,AttributeError):
            continue
        if canonical and row.get("sheets_receipt")==[raw_number,agency,canonical]:
            receipt_backed.add(number(row))
    waiting={number(r) for r in reviews.values() if r.get("status") in {"pending","manual_review","needs_manual_review","date_found","not_found","fetch_error"}}
    waiting.update(number(r) for p in exports for r in p.get("new_docs",[]))
    waiting.update(ref for ref,r in pdf_queue.get("items",{}).items() if r.get("status") in {"pending","ready","manual_review"})
    observed=set()
    observed_urls={}
    dates={}
    publishers={}
    source_refs={}
    for source,result in results.values():
        from .provincial_mirrors import verified_central_mirror
        local=is_local_scope(source.get("group",""),source.get("name",""),source.get("url",""))
        for item in result.get("items",[])+result.get("document_leads",[]):
            if local and not (verified_central_mirror(item) or item.get("provincial_mirror")):
                continue
            n=number(item)
            if not n or not issuer_from_document_number(n):
                continue
            title=item.get("title","")
            if is_draft_title(title) or is_personal_or_one_off_document(title,item.get("doc_type",""),n):
                continue
            kind,own=extract_doc_info(title)
            direct_title=bool(kind and normalize_document_number(own)==n and re.match(r"^\s*"+re.escape(kind)+r"\s+(?:số\s*)?\d",title,re.I))
            explicit=bool(item.get("header_evidence") or item.get("structured_number_evidence") or item.get("catalog_number_evidence") or direct_title)
            if not (explicit or item.get("review_lead") or item.get("rss_discovery")):
                continue
            from .normalizer import is_too_old
            if is_too_old(title,n,60,item.get("published_date"),issue_date=item.get("issue_date")):
                continue
            observed.add(n)
            observed_urls.setdefault(n,set()).add(public_url(item.get("source_url") or item.get("link")) or "")
            if source.get("url"):
                source_refs.setdefault(source["url"],set()).add(n)
            issued=parse_date(item.get("issue_date"))
            if explicit and issued:
                dates.setdefault(n,set()).add(issued.date())
            if explicit and (family:=_publisher_family(item)):
                publishers.setdefault(n,set()).add(family)
    today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    legacy_audited=scoped_legacy_sheet_coverage(observed_urls,dates,state,today)
    known.update(r["number"] for r in legacy_audited)
    alias_audited=[r for r in scoped_received_alias_coverage(observed_urls,dates,state,today)
                   if r["number"] not in receipt_backed]
    alias_refs={r["number"] for r in alias_audited}
    known.update(alias_refs)
    missing=sorted(observed-known-waiting)
    independent={n for n,families in publishers.items() if len(families)>=2}
    independent_missing=sorted(independent-known-waiting)
    eligible={n for n in independent if len(dates.get(n,()))==1
              and 0<=(today-next(iter(dates[n]))).days<=60}
    unresolved=eligible-known-waiting
    historical=historical_coverage_audit(missing,dates,today)
    historical_refs={r["number"] for r in historical}

    def evidence_partition(refs):
        total=len(refs)
        ack=len(refs&receipt_backed)
        memory_only=len((refs&known)-receipt_backed)
        pending=len((refs-known)&waiting)
        unaccounted=len(refs-known-waiting)
        return {"sample_size":total,"recorded_exact_receipt":ack,
                "memory_without_exact_receipt":memory_only,
                "pending_without_memory":pending,"unaccounted":unaccounted,
                "exact_receipt_pct":round(100*ack/total,2) if total else None,
                "accounted_pct":round(100*(total-unaccounted)/total,2) if total else None}

    from hashlib import sha256
    per_source=[]
    unsampled=[]
    for source,result in results.values():
        url = source.get("url")
        if not url or url in source_refs:
            continue
        unsampled.append({"source":url.split("?")[0][:200],"source_id":sha256(url.encode()).hexdigest()[:16],
                           "observed":0,"gap_pct":None,"unaccounted":0,
                           "sample_status":"unavailable" if result.get("primary_access_ok") is False else "no_eligible_reference",
                           "receipt_evidence":evidence_partition(set())})
    for url,refs in source_refs.items():
        gaps=refs-known-waiting
        corroborated=refs&eligible
        per_source.append({"source":url.split("?")[0][:200],"source_id":sha256(url.encode()).hexdigest()[:16],"observed":len(refs),
                           "waiting":len((refs-known)&waiting),
                           "receipt_evidence":evidence_partition(refs),
                           "dated_independent_receipt_evidence":evidence_partition(corroborated),
                           "audited_received_aliases":len(refs&alias_refs),
                           "unacknowledged_pct":round(100*len(refs-known)/len(refs),1),
                           "corroborated_unacknowledged":sorted(corroborated-known)[:10],
                           "unaccounted":len(gaps),"audited_historical_gaps":len(gaps&historical_refs),
                           "unaccounted_after_historical_audit":len(gaps-historical_refs),"gap_pct":round(100*len(gaps)/len(refs),1),
                           "dated_independent":len(corroborated),
                           "dated_independent_gap_pct":round(100*len(corroborated&unresolved)/len(corroborated),1) if corroborated else None,
                           "sample":sorted(gaps)[:5]})
    return {"by_source":per_source,"unsampled_sources":unsampled,"observed":len(observed),"in_acknowledged_memory":len(observed & known),
            # Legacy memory-based counters above remain for dashboards. The
            # explicit partitions distinguish accounting from receipt evidence.
            # Neither is a live Sheet readback or web-wide completeness proof.
            "receipt_evidence":evidence_partition(observed),
            "legacy_sheet_audited_refs":legacy_audited,
            "audited_received_aliases":alias_audited,
            "dated_multi_publisher_receipt_evidence":evidence_partition(eligible),
            "in_pending_queues":len((observed-known)&waiting),"not_accounted_for":len(missing),
            "not_accounted_for_sample":missing[:30],
            "audited_historical_gaps":historical,
            "unaccounted_after_historical_audit":len(set(missing)-historical_refs),
            "unaccounted_after_historical_audit_sample":sorted(set(missing)-historical_refs)[:30],
            "missing_no_single_issue_date":[n for n in missing if len(dates.get(n,()))!=1][:30],
            "dated_multi_publisher_count":len(eligible),
            "dated_multi_publisher_unaccounted":sorted(unresolved)[:30],
            "dated_multi_publisher_gap_pct":round(100*len(unresolved)/len(eligible),2) if eligible else None,
            "independently_observed":len(independent),
            "independent_in_memory":len(independent & known),
            "independent_pending":len((independent-known)&waiting),
            "independent_unaccounted":len(independent_missing),
            "independent_unaccounted_percent":round(100*len(independent_missing)/len(independent),1) if independent else None,
            "independent_unaccounted_sample":[{"number":n,"publishers":sorted(publishers[n])} for n in independent_missing[:30]]}
