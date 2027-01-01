# -*- coding: utf-8 -*-
"""Trạm Tin Tức - quét toàn bộ hoặc nhóm nguồn ưu tiên, tối đa 5 nguồn đồng thời."""
import concurrent.futures
from scanner.provincial_detail_issuer import issuer_pending as provincial_issuer_pending
import json
from pathlib import Path
import os
import re
import sys
import time
from urllib.parse import quote, urlsplit
from datetime import datetime, timezone

from scanner.config import load_source_config, config_for_source, WEB_APP_URL
from scanner.collectors import (scan_source, verify_document_detail_date,
    search_central_reference_web, is_original_central_document_result)
from scanner.normalizer import (
    government_resolution_catalogue_status,
    is_local_central_rollout, local_dispatch_body, local_dispatch_agency_matches, land_case_review_lead, requires_land_case_header, local_pdf_missing_subject, verified_local_policy_plan,
    extract_doc_info, classify_for_delivery, classify_and_score, make_fingerprint, canonicalize_url,
    classify_document, document_identity, is_too_old, has_document_date, resolve_document_date,
    is_local_scope, extract_central_references, document_type_from_number, issuer_from_document_number, normalize_document_number, resolve_ambiguous_dispatch_type, reconcile_listing_number, resolve_document_agency,
)
from scanner.sheets import save_results_in_batches, check_receiver_version, empty_delivery_receipts, accumulate_delivery_receipts
from scanner.source_registry import load_sources_from_csv, filter_priority_sources, filter_non_priority_sources
from scanner.source_discovery import record_candidates, pending_candidates, update_candidate, blocked_validation_hosts
from scanner.persistent_memory import (confirmed_delivery, load_state, RunSeenIndex, record_documents, append_history, recent_scan_history,
    enqueue_review_documents, enqueue_sheets_export, load_sheets_export_queue, clear_sheets_export_queue, load_review_queue, pending_review_documents, update_review_document, pending_source_retries, record_source_scan_results, filter_sources_due_for_retry,
    load_sequence_audit_state, record_sequence_audit_result)
from scanner.relationship_tracer import collect_local_document_relations, merge_relationships, resolve_reference_candidates
from scanner.run_health import validate_run_outcome, build_quality_warnings, summarize_source_counts
from scanner.quality_audit import audit_source_outcomes, primary_source_failed, summarize_source_quality, select_empty_recovery_sources
from scanner.document_trace import record_document_trace, document_trace_counts, flush_document_trace
from scanner.pipeline_roles import StageLedger
from scanner.admin_routing import assign_sources, source_route
from scanner.normalizer import is_personal_or_one_off_document, is_draft_feedback_report, is_draft_title, is_legal_news_article, has_verified_original_attachment, extract_government_announcement, unverified_listing_citation
from scanner.date_verifier import parse_date
from scanner.deduplication import delivery_match_urls, register_review_leads
from scanner.angiang_detail import catalogue_status as angiang_catalogue_status,own_prefix as angiang_own_prefix
from scanner.gap_scheduler import select_gap_candidates, SecondarySearchGate, gap_search_outcome, SECONDARY_DEFERRED
from scanner.session_watch import active_law_scope as law_scope, session_tracking_enabled

MAX_WORKERS=5  # Tổng ngân sách: priority 2 + full/remaining 3, tối đa 5 nguồn đồng thời.
SAVE_BATCH_SIZE=50
MAX_AGE_DAYS=60

def is_tayninh_menu_banner(item):
    """Exclude only the observed rotating menu, preserving document links."""
    from urllib.parse import urlsplit, parse_qs
    if " ".join(str(item.get("title") or "").lower().split()) != "góp ý văn bản dự thảo":
        return False
    if any(item.get(k) for k in ("doc_number", "issue_date", "attachment_url", "pdf_url")):
        return False
    try:
        url = urlsplit(str(item.get("link") or ""))
        params = parse_qs(url.query, keep_blank_values=True)
        return (url.hostname == "hdnd.tayninh.gov.vn" and url.path == "/vi/banners/click/"
                and params.get("id") == ["140"] and set(params) <= {"id", "s"})
    except ValueError:
        return False


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

def append_step_summary(lines):
    path=os.getenv("GITHUB_STEP_SUMMARY")
    if path:
        with open(path,"a",encoding="utf-8") as f: f.write("\n".join(lines)+"\n")

def main():
    started=time.monotonic()
    started_at=utc_now()
    stage_ledger=StageLedger()
    profile=os.getenv("SCAN_PROFILE","full").strip().lower() or "full"
    if profile not in {"full","priority","remaining"}:
        raise RuntimeError(f"SCAN_PROFILE không hợp lệ: {profile}")
    # Both scanner jobs share a global workflow lock; use the full configured
    # five-worker budget inside the currently active job.
    max_workers = MAX_WORKERS
    print("="*70); print(f"TRẠM TIN TỨC | BẮT ĐẦU: {started_at} | PROFILE: {profile} | WORKERS: {max_workers}"); print("="*70)
    config_data=load_source_config()
    sources=load_sources_from_csv()
    worker_registry=list(sources)
    if not sources: raise RuntimeError("Không có nguồn đang bật trong danh_sach_nguon.csv trên GitHub.")
    stage_ledger.record("source_registry", input_count=len(sources), output_count=len(sources),
                        details={"profile":profile,"registry":"danh_sach_nguon.csv"})
    priority_path=Path("priority_sources.json")
    if not priority_path.exists():
        raise RuntimeError("Thiếu priority_sources.json; không thể phân chia nhóm nguồn.")
    priority_data=json.loads(priority_path.read_text(encoding="utf-8"))
    priority_urls=priority_data.get("urls",[]) if isinstance(priority_data,dict) else priority_data
    mirror_backfill_urls=priority_data.get("provincial_backfill_urls",[]) if isinstance(priority_data,dict) else []
    core_retry_urls=priority_data.get("core_urls",[]) if isinstance(priority_data,dict) else []
    if profile == "priority":
        sources,missing_priority=filter_priority_sources(sources,priority_urls)
        if missing_priority:
            print(f"[PRIORITY-WARNING] {len(missing_priority)} URL ưu tiên chưa có trong danh sách nguồn: " +
                  "; ".join(missing_priority[:8]))
        if not sources:
            raise RuntimeError("Không tìm thấy nguồn ưu tiên hoặc nguồn lỗi cần quét bù.")
    elif profile == "remaining":
        # A bounded deeper revisit complements, rather than replaces, priority
        # scanning of the same three provincial catalogues.
        from scanner.source_registry import include_backfill_sources
        sources=include_backfill_sources(sources,priority_urls,mirror_backfill_urls)
        if not sources:
            raise RuntimeError("Không còn nguồn ngoài nhóm ưu tiên để quét.")

    # Keep every source registered, but throttle repeated failures so 403,
    # timeout and SSL endpoints are not hammered on every 5/30-minute cycle.
    sources,deferred_sources=filter_sources_due_for_retry(sources, priority_retry_urls=core_retry_urls)
    if deferred_sources:
        print(f"[RETRY-BACKOFF] Tạm hoãn {len(deferred_sources)} nguồn lỗi chưa đến hạn thử lại.")
        for deferred in deferred_sources[:5]:
            print(f"[RETRY-BACKOFF] {deferred.get('name')}: thử lại sau {deferred.get('retry_after')}")
    if not sources:
        raise RuntimeError(
            "[RETRY-BACKOFF] Không có nguồn đến hạn trong lượt này. "
            "Không ghi nhận lượt quét rỗng là thành công; giữ nguyên danh sách và bộ nhớ."
        )
    worker_deferred=[]
    worker_metrics={}
    if WEB_APP_URL:
        from scanner.worker_routing import get_worker_coverage, defer_covered_sources, summarize_worker_observations
        worker_observations=get_worker_coverage()
        worker_metrics=summarize_worker_observations(worker_registry,worker_observations)
        print("[WORKER-METRICS] "+json.dumps(worker_metrics,ensure_ascii=False))
    if WEB_APP_URL and profile != "priority":
        sources,worker_deferred=defer_covered_sources(sources,priority_urls,worker_observations)
        deferred_sources.extend(worker_deferred)
        print(f"[WORKER-COVERAGE] Hoãn {len(worker_deferred)} nguồn đã có bộ phụ trách quét gần đây; không hoãn nguồn ưu tiên.")
    run_history=recent_scan_history(100)
    school_archive_deferred=[]
    if profile in {"full","remaining"}:
        from scanner.source_registry import rotate_school_page_sources
        sources,school_archive_deferred=rotate_school_page_sources(sources,run_history)
        deferred_sources.extend(school_archive_deferred)
        if school_archive_deferred:
            print(f"[SCHOOL-ARCHIVE-ROTATION] Hoãn {len(school_archive_deferred)} trang danh mục cũ; giữ tối đa 1 trang bổ sung đến hạn, không thay đổi nguồn gốc hoặc lịch retry.")
    sources=list(assign_sources(sources))
    from scanner.scan_budget import prioritize_deferred_sources, collect_with_budget, repeated_connect_probe_url, chronic_connect_probe_policy
    from scanner.persistent_memory import load_source_retry_queue
    # Read retry observations once before workers run. Never change cooldowns
    # or prioritize a failure merely because its next probe will be cheaper.
    source_retry_snapshot=load_source_retry_queue()
    protected_probe_urls={canonicalize_url(u) for u in [*priority_urls,*core_retry_urls]}
    previous_profile=next((row for row in reversed(run_history) if row.get("scan_profile")==profile),{})
    # A badly starved previous broad pass warrants staggered chronic-only
    # browser recovery; healthy sources and urgent priority retain existing probes.
    stagger_chronic_browser=profile in {"full","remaining"} and len(previous_profile.get("budget_deferred_urls",[]))>=20
    sources=prioritize_deferred_sources(sources,previous_profile.get("budget_deferred_urls",[]),priority_data.get("core_urls",[]) if profile=="priority" and isinstance(priority_data,dict) else mirror_backfill_urls if profile=="remaining" else [])
    registry_scanned_count = len(sources)
    registry_deferred_count = len(deferred_sources)

    state=load_state()
    # Serialized writer: the old KCB key is stale after an independently
    # verified, already completed Sheet/hidden-memory metadata repair.
    from scripts.kcb_metadata_repair import reconcile_observed_sheet_readback, reconcile_merged_repair
    repaired_state=reconcile_merged_repair(state)
    if repaired_state is state:
        repaired_state=reconcile_observed_sheet_readback(state)
    if repaired_state is not state:
        state=repaired_state
        record_documents(state, [])
        print("[KCB-STATE-READBACK] Reconciled exact existing Sheet and hidden-memory row; no new delivery.")
    from scanner.pdf_completion import load_queue as load_pdf_queue, save_queue as save_pdf_queue, seed_existing, schedule as schedule_pdf, pdf_reference, verified_pdf, document_delivery_link, process_queue as process_pdf_queue
    pdf_queue=load_pdf_queue()
    seed_existing(pdf_queue,state.get("documents",{}).values())
    # A user-reported public article is a lead, not a verified instrument.
    from scanner.pdf_completion import pdf_reference, schedule_subject
    completed_pdf_refs={pdf_reference(row) for row in state.get("documents",{}).values() if verified_pdf(row)}
    # Operator examples remain regression fixtures, not an active discovery feed.
    save_pdf_queue(pdf_queue)
    from scanner.provincial_mirrors import verified_central_mirror, effective_group
    worker_leads=[]
    if profile=="priority" and WEB_APP_URL:
        try:
            from scanner.worker_exchange import exchange
            worker_leads=exchange(worker_registry,state,pdf_queue)
            save_pdf_queue(pdf_queue)
            # Persist incoming leads before source collection or optional searches.
            if worker_leads:
                enqueue_review_documents(worker_leads)
        except Exception as exc:
            print(f"[WORKER-A] Trao đổi chưa thành công ({type(exc).__name__}); giữ dữ liệu tại kho bổ sung.")
    # Operator-confirmed public attachment URLs: discovery evidence only.
    # Do not re-enqueue a document already recorded or reviewed.
    seed_path=Path("public_attachment_leads.json")
    if seed_path.exists():
        known_reviews=load_review_queue()
        existing_urls=set(state.get("urls",{}))
        seed_data=json.loads(seed_path.read_text(encoding="utf-8")).get("items",[])
        for row in seed_data:
            if pdf_reference(row): schedule_pdf(pdf_queue,row)
        save_pdf_queue(pdf_queue)
        seed_rows=[row for row in seed_data
                   if canonicalize_url(row.get("link","")) not in known_reviews and canonicalize_url(row.get("link","")) not in existing_urls]
        if seed_rows:
            for row in seed_rows:
                row.setdefault("identity",document_identity(row.get("doc_number",""),row.get("title",""),row.get("agency",""),row.get("link","")))
            enqueue_review_documents(seed_rows)
            worker_leads.extend(seed_rows)
    from scanner.early_alerts import publish_early_reviews
    early_review_saved=0
    early_urls=set()
    if WEB_APP_URL and worker_leads:
        early_review_saved+=publish_early_reviews([lead for lead in worker_leads if not lead.get("deep_file")],state,early_urls)
    # GitHub persistent memory is the sole source of truth for deduplication.
    from scanner.persistent_memory import acknowledge_sheets_exports
    seen_index=RunSeenIndex(state)
    pending_delivery_index=RunSeenIndex()
    # Pending exports suppress repeated collection, but are not confirmed memory.
    for pending in load_sheets_export_queue():
        for doc in pending.get("new_docs",[]):
            seen_index.add(doc.get("identity",""),doc.get("link",""),doc.get("source_url",""))
            pending_delivery_index.add(doc.get("identity",""),doc.get("link",""),doc.get("source_url",""))
    output_index=RunSeenIndex()
    from scanner.fast_lane import FastDelivery
    fast_delivery=FastDelivery(state,seen_index,pending_delivery_index,pdf_queue,started,enabled=bool(WEB_APP_URL))
    dispatch_review_urls=set(load_review_queue())
    dispatch_discovered=0
    print(f"[INIT] Nguồn: GitHub/danh_sach_nguon.csv | Profile: {profile} | Tổng nguồn: {len(sources)} | Đồng thời: {max_workers}")
    print(f"[INIT] Bộ nhớ GitHub: {len(state['documents'])} văn bản | {len(state['urls'])} URL")

    quality_history=run_history[-50:]
    recent_quality=summarize_source_quality(quality_history,{},window=10)
    retry_empty=select_empty_recovery_sources(recent_quality,sources,time.time(),
        config_for=lambda source:config_for_source(source,config_data))
    print("[EMPTY-SOURCE-RECOVERY] "+json.dumps({"profile":profile,"selected":retry_empty},ensure_ascii=False))

    def scan_one(source):
        source_config=config_for_source(source,config_data)
        from urllib.parse import urlsplit as split_source
        host=split_source(source["url"]).hostname or ""
        province=next((d for d in ("ninhbinh.gov.vn","lamdong.gov.vn","bacninh.gov.vn")
                       if host==d or host.endswith("."+d)),None)
        if source_config.get("parser")!="ninhbinh_hdnd" and (province or source["url"] in retry_empty):
            source_config.setdefault("browser_fallback",True)
            source_config["network_documents"]=True
            source_config.setdefault("browser_settle_ms",2200)
            if province=="ninhbinh.gov.vn":
                source_config.update(deep_document_discovery=True,collect_linked_references=True)
            elif province:
                source_config.update(detail_metadata_enrichment=True,collect_linked_references=True)
        source_config["_deep_memory_source"]=source["url"]
        if source_config.get("parser")!="ninhbinh_hdnd" and source.get("owner_group","").startswith("Địa phương/"):
            source_config.setdefault("collect_linked_references",True)
            source_config.setdefault("deep_document_discovery",True)
            source_config.setdefault("deep_max_articles",5)
            source_config.setdefault("deep_budget_seconds",25)
            source_config.setdefault("detail_metadata_enrichment",True)
            source_config.setdefault("max_detail_enrichment",12)
        from scanner.provincial_mirrors import configure_backfill
        if source_config.get("parser")!="ninhbinh_hdnd" and profile in {"full","remaining"} and source.get("url") in mirror_backfill_urls:
            source_config=configure_backfill(source_config)
        if profile == "priority":
            source_config["max_pages"]=min(max(1,int(source_config.get("max_pages",1))),5 if source_config.get("priority_deep_scan") else 2)
            source_config["max_items"]=min(max(1,int(source_config.get("max_items",200))),250 if source_config.get("priority_deep_scan") else 120)
            source_config["max_header_checks"]=min(int(source_config.get("max_header_checks",30)),8)
            # Keep enough runner time for classification, delivery and state persistence.
            source_config.setdefault("optional_work_budget_seconds",35)
            source_config["timeout_connect"]=min(max(3,int(source_config.get("timeout_connect",8))),6)
            source_config["timeout_read"]=min(max(5,int(source_config.get("timeout_read",18))),12)
        source_config.pop("_repeated_connect_probe_url",None)
        source_config.pop("_chronic_connect_probe",None)
        probe=""
        if profile!="priority" and canonicalize_url(source["url"]) not in protected_probe_urls:
            probe=repeated_connect_probe_url(source,source_config,source_retry_snapshot.get(canonicalize_url(source["url"]),{}))
            if probe:
                source_config["_repeated_connect_probe_url"]=probe
            if source["url"] not in retry_empty:
                policy=chronic_connect_probe_policy(source,source_config,source_retry_snapshot.get(canonicalize_url(source["url"]),{}),stagger=stagger_chronic_browser)
                if policy:
                    source_config["_chronic_connect_probe"]=policy
        result=scan_source(source,source_config)
        if probe:
            result["repeated_connect_probe"]=True
        return result

    results_by_index={}
    def on_source_complete(i,s,result):
        nonlocal dispatch_discovered
        results_by_index[i]=(s,result)
        # Persist discovery as each source completes, including when attachment gate returns zero.
        fresh_reviews=[]
        case_reviews=[lead for item in result.get("items",[]) if (lead:=land_case_review_lead(item,s))]
        for lead in [*result.get("document_leads",[]),*case_reviews]:
            if lead.get("review_lead"):
                url=canonicalize_url(lead.get("link",""))
                # A verified issuance announcement is still a review lead, not
                # delivery. A legacy unnumbered news row cannot suppress the
                # new own-number search; already received own identity can.
                identity_seen=seen_index.contains(lead.get("identity"),"" if lead.get("kcb_announcement") is True else url)
                if url and url not in dispatch_review_urls and not identity_seen:
                    dispatch_review_urls.add(url)
                    fresh_reviews.append(lead)
                continue
            if pdf_reference(lead) not in completed_pdf_refs:
                if not schedule_pdf(pdf_queue,lead):
                    schedule_subject(pdf_queue,lead)
        if result.get("document_leads"):
            save_pdf_queue(pdf_queue)
        if fresh_reviews:
            enqueue_review_documents(fresh_reviews)
            worker_leads.extend(fresh_reviews)
            dispatch_discovered+=len(fresh_reviews)
        fast_docs=fast_delivery.offer(s,result)
        if fast_docs:
            seed_existing(pdf_queue,fast_docs)
            completed_pdf_refs.update(pdf_reference(row) for row in fast_docs if verified_pdf(row))
            save_pdf_queue(pdf_queue)
        detail=f" | Chi tiết: {result['error']}" if result.get("error") else ""
        fallback=" | Có dùng nguồn dự phòng" if result.get("fallback_used") else ""
        feed_note=" | Có bổ sung RSS" if result.get("feed_supplement_used") else ""
        print(f"[SOURCE-OWNER] job={i+1} owner={s.get('owner_group','unassigned')} url={s.get('url','')} method={result.get('retrieval_method','direct')} browser={result.get('browser_status','not_needed')} status={result.get('status','unknown')}")
        print(f"[{i+1}/{len(sources)}] {s.get('name')}: {len(result['items'])} mục | {result['status']} | {result['duration']}s{fallback}{feed_note}{detail}")

    # Do not start another source after the collection budget expires.
    # In-flight work drains normally; downstream classification/export still runs.
    collect_budget=float(os.getenv("SCAN_COLLECTION_BUDGET_SECONDS","270" if profile=="priority" else "1100"))
    attempted,budget_remaining=collect_with_budget(sources,scan_one,on_source_complete,max_workers,started+max(30,collect_budget))
    budget_deferred_urls=[row["url"] for row in [*budget_remaining,*school_archive_deferred]]
    host_transport_deferred=[row for row in budget_remaining if row.get("defer_reason")=="host_transport"]
    collection_budget_deferred=len(budget_remaining)-len(host_transport_deferred)
    if budget_remaining:
        print(f"[SCAN-BUDGET] {collection_budget_deferred} nguồn hết thời gian; {len(host_transport_deferred)} hoãn cùng máy chủ lỗi kết nối; ưu tiên lượt kế tiếp.")
        deferred_sources.extend({**row,"defer_reason":row.get("defer_reason","collection_budget")} for row in budget_remaining)
    sources=attempted
    registry_scanned_count=len(sources)
    registry_deferred_count=len(deferred_sources)

    collected_items=sum(len(result.get("items",[])) for _source,result in results_by_index.values())
    collection_errors=sum(1 for _source,result in results_by_index.values() if primary_source_failed(result))
    source_audit=audit_source_outcomes([
        {"source": source, "result": result}
        for source, result in results_by_index.values()
    ], deferred_sources=deferred_sources)
    stage_ledger.record("source_collection", input_count=len(sources)+len(deferred_sources), output_count=collected_items,
                        rejected_count=collection_errors, error_count=collection_errors,
                        details={"sources_processed":len(results_by_index),
                                 "sources_deferred":len(deferred_sources),
                                 "sources_with_fallback":sum(1 for _s,r in results_by_index.values() if r.get("fallback_used")),
                                 "source_outcome_audit":source_audit["counts"]})

    # Deliver bounded discovery notices before slower lookup/verification work.
    if WEB_APP_URL:
        from scanner.pdf_completion import pending_original_reviews
        early=pending_original_reviews(pdf_queue,load_review_queue(),worker_leads,limit=20)
        early.extend(row for row in worker_leads if row.get("require_original_header") and not row.get("deep_file"))
        early_review_saved+=publish_early_reviews([lead for lead in early if not lead.get("deep_file")],state,early_urls)
    # Reserve time after collection for classification, Sheets delivery and memory.
    # Never mark a deferred lookup as a failed or completed lookup.
    # Reserve a protected window for old review work; optional searches cannot consume it.
    review_deadline=started+(475 if profile=="priority" else 1650)
    supplement_deadline=started+(360 if profile=="priority" else 1350)
    gap_deadline=min(supplement_deadline,time.monotonic()+(75 if profile=="priority" else 120))
    supplemental_deferred={}

    def supplemental_allowed(stage,deadline=None):
        base_deadline=review_deadline if stage=="date_review" else supplement_deadline
        limit=base_deadline if deadline is None else min(base_deadline,deadline)
        if time.monotonic()<limit:
            return True
        supplemental_deferred[stage]=True
        print(f"[DELIVERY-BUDGET] Hoãn {stage}; ưu tiên đồng bộ dữ liệu đã thu thập.")
        return False

    if profile in {"full","remaining"}:
        # Validate existing durable leads before expensive optional lookups.
        # New candidates from this run are admitted later, after all optional
        # recovery sources have returned, so no late-discovered lead is lost.
        registered_urls={canonicalize_url(s["url"]) for s in worker_registry}
        discovered_added=0
        discovery_activated=0
        # A small post-collection slot precedes expensive optional lookups.
        # Require at least 45 seconds remaining in the supplemental budget,
        # and do not borrow the protected date-review/delivery window.
        blocked_hosts=blocked_validation_hosts([*deferred_sources,
            *({**result,"url":source["url"]} for source,result in results_by_index.values())])
        candidates_to_check=pending_candidates(limit=2,excluded_hosts=blocked_hosts) if supplemental_allowed("source_discovery",supplement_deadline-45) else []
        discovery_checked=len(candidates_to_check)
    
        def validate_source_candidate(candidate):
            candidate_source={
                "name":candidate.get("name","Nguồn tự phát hiện"),
                "url":candidate["url"],
                "group":candidate.get("group","Văn Bản TW"),
            }
            candidate_config=config_for_source(candidate_source,config_data)
            candidate_config.update({"max_pages":1,"max_items":40,"follow_pagination":False,
                "fallback_feed_urls":[],"source_validation_only":True,"optional_work_budget_seconds":12,
                "timeout_connect":4,"timeout_read":6,"browser_timeout_ms":12000,"apps_script_fallback":False})
            validation=scan_source(candidate_source,candidate_config)
            recognized_items=[]
            for candidate_item in validation.get("items",[]):
                candidate_type=candidate_item.get("doc_type") or extract_doc_info(candidate_item.get("title",""))[0]
                candidate_number=candidate_item.get("doc_number") or extract_doc_info(candidate_item.get("title",""))[1]
                if candidate_type and candidate_number and candidate_number!="Đang cập nhật":
                    recognized_items.append(candidate_item)
            return candidate,validation,recognized_items
    
        # Two probes only; the primary collection has already finished.
        # Preserve the existing live-document threshold before activation.
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(2,max_workers)) as pool:
            for candidate,validation,recognized_items in pool.map(validate_source_candidate,candidates_to_check):
                attempts=int(candidate.get("attempts",0))+1
                child_candidates = validation.get("discovered_candidates", [])
                unique_links={canonicalize_url(x.get("link","")) for x in recognized_items if x.get("link")}
                if validation.get("primary_access_ok") is True and len(unique_links)>=3:
                    update_candidate(candidate["url"],{
                        "status":"active","attempts":attempts,
                        "validated_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "validated_document_count":len(recognized_items),
                        "sample_titles":[x.get("title","") for x in recognized_items[:3]],
                        "last_error":"",
                    })
                    discovery_activated+=1
                elif validation.get("primary_access_ok") is True and child_candidates:
                    # A directory/homepage is a discovery bridge, not a scan source.
                    # Extract its same-site document-listing links and queue those.
                    children_added = record_candidates([c for c in child_candidates if canonicalize_url(c.get("url","")) not in registered_urls])
                    discovered_added+=children_added
                    update_candidate(candidate["url"],{
                        "status":"hub","attempts":attempts,
                        "hub_checked_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "child_candidates_found":len(child_candidates),
                        "child_candidates_added":children_added,
                        "last_error":"",
                    })
                else:
                    reason=validation.get("error") or (
                        f"Chỉ nhận diện {len(recognized_items)} văn bản có số hiệu; cần ít nhất 3."
                    )
                    update_candidate(candidate["url"],{
                        "attempts":attempts,"last_error":str(reason)[:350],
                        "last_validation_status":validation.get("status",""),
                        **({"status":"rejected"} if candidate.get("operator_candidate") and attempts>=3 else {}),
                    })
    else:
        discovered_added=0
        discovery_activated=0
        discovery_checked=0

    # Explore public RSS feeds for deferred provincial portals without resetting
    # their primary-access cooldown or counting them as recovered.
    from scanner.provincial_recovery import select_recovery_feeds
    provincial_recovery=[]
    for probe in select_recovery_feeds(deferred_sources,worker_registry,run_history[-10:],limit=2):
        if not supplemental_allowed("provincial_recovery"):
            break
        lookup=probe["source"]
        result=scan_source(lookup,probe["config"])
        provincial_recovery.append({"host":probe["host"],"primary_url":probe["primary_url"],
                                  "items":len(result.get("items",[])),"leads":len(result.get("document_leads",[])),
                                  "error":str(result.get("error",""))[:150]})
        if result.get("items") or result.get("document_leads"):
            sources.append(lookup)
            on_source_complete(max(results_by_index.keys(),default=-1)+1,lookup,result)
    print("[PROVINCIAL-RECOVERY] "+json.dumps(provincial_recovery,ensure_ascii=False))

    # Audit sequence gaps for central decrees and circulars. A numeric gap is only
    # a candidate: it may predate this scanner or have been missed by all feeds.
    # Search exact references on official central domains; never infer that a
    # document does not exist merely because it is absent from persistent memory.
    gap_audit_stats={"candidates":0,"queried":0,"found":0,"no_result":0,"errors":0,"deferred":0,"references":[]}
    secondary_search=SecondarySearchGate()
    def original_memory_record(row):
        title=row.get("title","")
        host=(urlsplit(row.get("source_url") or row.get("link","")).hostname or "").lower()
        return bool(host and host not in {"news.google.com","news.googleusercontent.com"}
            and not is_local_scope("",row.get("agency",""))
            and not is_local_central_rollout(title,row.get("doc_type",""),row.get("doc_number",""))
            and not is_draft_title(title))

    from scanner.sequence_signals import WINDOW, sequence_key, build_sequence_index, review_hint, review_order
    known_sequences={}
    previous_series=set()
    from zoneinfo import ZoneInfo
    current_year=str(datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).year)
    sequence_index=build_sequence_index(state.get("documents",{}).values(),current_year)
    sequence_watchlist=[]
    sequence_review_stats={}
    for stored_document in (state.get("documents") or {}).values():
        if not original_memory_record(stored_document): continue
        if is_legal_news_article(stored_document.get("source_url") or stored_document.get("link","")) and not has_verified_original_attachment(stored_document): continue
        raw_number=normalize_document_number(stored_document.get("doc_number"))
        raw_number=re.sub(r"/TT-BGDDT$", "/TT-BGDĐT", raw_number)
        match=re.match(r"^(\d+)/(\d{4})/(NĐ-CP|TT-[A-ZĐƯƠĂÂÊÔ0-9-]+|QH\d+)$",raw_number)
        if match and match.group(2)==current_year:
            known_sequences.setdefault(match.group(3),set()).add(int(match.group(1)))
        elif match and match.group(2)==str(int(current_year)-1):
            previous_series.add(match.group(3))
    audit_state=load_sequence_audit_state()
    audit_attempts=audit_state.get("references",{})
    now_utc=datetime.now(timezone.utc)
    gap_candidates=[]
    # Include references observed by the operator, but never treat them as confirmed documents.
    watchlist_path=Path("priority_document_watchlist.json")
    if watchlist_path.exists():
        sequence_watchlist=json.loads(watchlist_path.read_text(encoding="utf-8")).get("active_references",[])
        for raw in sequence_watchlist:
            match=re.fullmatch(r"(\d+)/(\d{4})/(NĐ-CP|TT-[A-ZĐƯƠĂÂÊÔ0-9-]+|QH\d+)",str(raw).upper())
            if match and match.group(2)==current_year and int(match.group(1)) not in known_sequences.get(match.group(3),set()):
                gap_candidates.append((match.group(3),int(match.group(1)),"observed",0))
    # Bootstrap new-year serials from 1, not the previous maximum.
    for suffix in sorted(previous_series-set(known_sequences)):
        for number in range(1,4):
            gap_candidates.append((suffix,number,"frontier",number))
    for suffix,numbers in known_sequences.items():
        if not numbers:
            continue
        max_number=max(numbers)
        # Interior gaps in the recent window.
        for gap_number in range(max(1,max_number-(WINDOW if suffix=="NĐ-CP" or suffix.startswith("TT-") else 10)),max_number):
            if gap_number not in numbers:
                gap_candidates.append((suffix,gap_number,"interior",max_number-gap_number))
        # Probe a wider current-year frontier each run. The former
        # one-number-per-series policy delayed later new instruments by a day.
        for offset in range(1,(WINDOW if suffix=="NĐ-CP" or suffix.startswith("TT-") else 12)+1):
            frontier_number=max_number+offset
            if frontier_number not in numbers:
                gap_candidates.append((suffix,frontier_number,"frontier",offset))
    reviewed_references={normalize_document_number(row.get("doc_number")) for row in load_review_queue().values() if original_memory_record(row) and row.get("verified_date") and (not is_legal_news_article(row.get("link","")) or has_verified_original_attachment(row)) and row.get("status") not in {"excluded_by_filter","manual_review"}}
    eligible=[]
    queued_references=set()
    for suffix,gap_number,gap_kind,distance in gap_candidates:
        reference=f"{gap_number}/{current_year}/{suffix}"
        if reference in queued_references:
            continue
        queued_references.add(reference)
        if reference in reviewed_references:
            continue
        previous=audit_attempts.get(reference,{})
        from scanner.gap_scheduler import gap_retry_due
        if not gap_retry_due(previous,gap_kind,distance,now_utc):
            continue
        # Check the newest frontier first. Older interior gaps remain in
        # the audit queue but must not starve newly issued documents.
        suffix_rank=0 if suffix=="NĐ-CP" else 1
        kind_rank=-1 if gap_kind=="observed" else (0 if gap_kind=="frontier" and distance<=2 else 1 if gap_kind=="interior" else 2)
        eligible.append((suffix_rank,kind_rank,distance,suffix,gap_number,gap_kind))
    gap_candidates=select_gap_candidates(eligible,limit=18,per_series=6)
    gap_audit_stats["candidates"]=len(gap_candidates)
    if profile!="priority" and supplemental_allowed("press_search",supplement_deadline-25):
        from scanner.press_search import search as press_search,pending_topics
        refs=[f"{num}/{current_year}/{suffix}" for _,num,suffix,_ in gap_candidates]
        edu=known_sequences.get("TT-BGDĐT",set())
        if edu:
            refs.insert(0,f"{max(edu)+1}/{current_year}/TT-BGDĐT")
        try:
            topics=pending_topics(pdf_queue,known_sequences,current_year)
            if topics:
                pool=list(topics)[:12]
                refs.insert(0,pool[int(time.time()//1800)%len(pool)])
                topics={refs[0]:topics[refs[0]]}
            verified,waiting=press_search(list(dict.fromkeys(refs))[:3],min(supplement_deadline,time.monotonic()+35),seen_index,topics,(pdf_queue,fast_delivery))
            if verified:
                fast_delivery.offer({"name":"Đối chiếu PDF báo chí","group":"Văn Bản TW"},{"items":verified})
            for row in verified:
                if not seen_index.contains("",row["link"]):
                    waiting.append({"url":row["link"],"title":row.get("title",""),"doc_number":row["doc_number"],
                                    "article_url":row.get("discovery_article_url","")})
            pending_files=[{"link":x["url"],"title":x.get("title") or "Tệp báo chí chờ xác minh trang đầu",
                "doc_number":x.get("doc_number",""),
                "discovery_article_url":x["article_url"],"deep_file":True,"require_original_header":True,
                "verification_priority":35,"review_lead":True} for x in waiting if x.get("url") and not x.get("non_instrument") and not seen_index.contains("",x["url"])]
            if pending_files:enqueue_review_documents(pending_files)
        except Exception as exc:
            print("[PRESS-SEARCH] isolated failure",type(exc).__name__)

    gap_domains=["quochoi.vn","luatvietnam.vn","thuvienphapluat.vn","vanban.chinhphu.vn","chinhphu.vn","baochinhphu.vn",
                 "xaydungchinhsach.chinhphu.vn","vbpl.vn","phapluat.gov.vn",
                 "mof.gov.vn","moj.gov.vn","moet.gov.vn","moh.gov.vn",
                 "mae.gov.vn","moit.gov.vn","sbv.gov.vn","moha.gov.vn","moc.gov.vn"]
    # Bounded title-based session audit. The catalog is a search plan, not
    # evidence of promulgation. Final candidates still enter date verification.
    from scanner.session_watch import law_search_batches,law_search_url,law_candidate,numbered_law_targets,known_law_candidates,search_session_law_web,LAW_DOMAINS
    session_path=Path("session_law_watchlist.json")
    catalog=None
    entries=[]
    if session_tracking_enabled() and session_path.exists():
        catalog=json.loads(session_path.read_text(encoding="utf-8"))
        entries=catalog.get("entries",[])
        # Prefer unresolved laws, but preserve rotation among all titles.
        from scanner.google_alerts import collect_alerts
        if profile=="priority" and supplemental_allowed("google_alerts"):
            alert_hits=collect_alerts(entries,catalog["year"])
            if alert_hits:
                from scanner.early_alerts import law_review_leads
                alerts=law_review_leads(alert_hits)
                enqueue_review_documents(alerts)
                worker_leads.extend(alerts)
                if WEB_APP_URL: early_review_saved+=publish_early_reviews(alerts,state,early_urls)
        exact_targets=numbered_law_targets(entries,limit=5 if profile=="priority" else 8)
        title_entries=[row for row in entries if not row.get("expected_number")]
        title_batches=law_search_batches(title_entries,batch_size=1,max_batches=4 if profile=="priority" else 6)
        # Reserve a search for unknown numbers before repetitive exact-reference searches.
        batches=[]
        # Interleave missing-number and exact-number searches before the time budget runs out.
        for i in range(max(len(title_batches),len(exact_targets))):
            if i<len(title_batches): batches.append(title_batches[i])
            if i<len(exact_targets): batches.append([exact_targets[i]])
        if WEB_APP_URL:
            from scanner.early_alerts import law_review_leads
            early_review_saved+=publish_early_reviews(law_review_leads(known_law_candidates(entries,catalog["year"])),state,early_urls)
        law_audit={"targeted":len(exact_targets),"queried":0,"found":0,"no_result":0,"errors":0,"deferred":0}
        for batch in batches:
            if not supplemental_allowed("session_law_lookup"):
                break
            reference=batch[0].get("expected_number") if len(batch)==1 else None
            if reference: law_audit["queried"]+=1
            lookup={"name":"Truy tìm luật "+reference if reference else "Theo dõi luật mới kỳ họp - "+",".join(str(x["id"]) for x in batch),
                    "url":law_search_url(batch),"group":"Văn Bản TW","row":None}
            cfg={"mode":"rss","max_items":15,"max_pages":1,"timeout_connect":5,"timeout_read":10,
                 "allowed_final_domains":list(LAW_DOMAINS),"apps_script_fallback":False}
            try:
                result=scan_source(lookup,cfg)
                matched=[item for item in result.get("items",[]) if law_candidate(item,batch,catalog["year"])]
                search_error=result.get("error","")
                if not matched:
                    web_items,web_error=secondary_search.search(search_session_law_web,batch,catalog["year"],
                        allowed=supplemental_allowed("session_law_title_web") and time.monotonic()+12<supplement_deadline)
                    matched=web_items
                    search_error=search_error or web_error
                if reference and not matched:
                    web_items,web_error=secondary_search.search(search_central_reference_web,reference,list(LAW_DOMAINS),
                        max_results=10,context_title=batch[0].get("query_title",""),expected_type="Luật",
                        allowed=supplemental_allowed("session_law_exact_web") and time.monotonic()+12<supplement_deadline)
                    matched=[item for item in web_items if law_candidate(item,batch,catalog["year"])]
                    search_error=search_error or web_error
                # Preserve publicly observed catalogue URLs even when external search
                # is unavailable. They still require normal detail/date verification.
                hints=known_law_candidates(batch,catalog["year"])
                seen_links={canonicalize_url(item.get("link","")) for item in matched}
                added_hints=[item for item in hints if canonicalize_url(item["link"]) not in seen_links]
                if added_hints:
                    print(f"[SESSION-LAW-LEAD] {reference}: {len(added_hints)} catalogue hints; not a live fetch or verified original.")
                # Do not let aggregator leads bypass the law identity checks.
                result["document_leads"]=[]
                if reference:
                    outcome="found" if matched else "deferred" if search_error==SECONDARY_DEFERRED else "errors" if search_error else "no_result"
                    law_audit[outcome]+=1
                    print(f"[SESSION-LAW-EXACT] {reference}: {outcome}; {len(matched)} ứng viên bản gốc.")
                matched.extend(added_hints)
                for item in matched:
                    item["source_published_date"]=item.get("source_published_date") or item.get("published_date")
                    item["published_date"]=None
                    item["date_source"]="session_watch_needs_verification"
                print(f"[SESSION-LAW] {lookup['name']}: {len(matched)} ứng viên có số hiệu; cần xác minh ngày và bản gốc.")
                if matched:
                    if WEB_APP_URL:
                        from scanner.early_alerts import law_review_leads
                        early_review_saved+=publish_early_reviews(law_review_leads(matched),state,early_urls)
                    result["items"]=matched
                    results_by_index[max(results_by_index.keys(),default=-1)+1]=(lookup,result)
                    sources.append(lookup)
            except Exception as exc:
                if reference: law_audit["errors"]+=1
                print(f"[SESSION-LAW] Chưa xác minh được nhóm luật: {type(exc).__name__}: {str(exc)[:180]}")
        print(f"[SESSION-LAW-EXACT] Tổng hợp: {json.dumps(law_audit,ensure_ascii=False)}")

    gap_deadline=min(supplement_deadline,time.monotonic()+(75 if profile=="priority" else 120))
    for _distance,gap_number,suffix,_gap_kind in gap_candidates:
        if not supplemental_allowed("gap_lookup",gap_deadline):
            break
        reference=f"{gap_number}/{current_year}/{suffix}"
        gap_audit_stats["queried"]+=1
        query=f'"{reference}"'
        lookup_url="https://news.google.com/rss/search?q="+quote(query)+"&hl=vi&gl=VN&ceid=VN:vi"
        lookup_source={"name":f"Truy tìm số hiệu chưa thấy {reference}",
                       "url":lookup_url,"group":"Văn Bản TW","row":None}
        lookup_config={"mode":"rss","max_items":12,"max_pages":1,
                       "timeout_connect":6,"timeout_read":15,
                       "allowed_final_domains":gap_domains,"apps_script_fallback":False}
        try:
            lookup_result=scan_source(lookup_source,lookup_config)
            matched=[item for item in lookup_result.get("items",[])
                     if is_original_central_document_result(item.get("title",""),item.get("link",""),reference)]
            # Google News RSS can miss a freshly published instrument. Use a
            # second exact-reference search restricted to official central hosts
            # before recording a negative result.
            web_error=""
            if not matched:
                web_matches,web_error=secondary_search.search(search_central_reference_web,reference,gap_domains,max_results=10,
                    allowed=time.monotonic()+12<gap_deadline)
                if web_matches:
                    matched=web_matches
                    lookup_result["items"]=web_matches
                    print(f"[GAP-AUDIT] Exact-reference fallback found {reference} on an official central host.")
                elif web_error:
                    print(f"[GAP-AUDIT] Secondary search unavailable for {reference}: {web_error}")
            outcome=gap_search_outcome(matched,lookup_result.get("error"),web_error)
            if outcome=="found":
                # Keep the RSS date as provenance only. Force the official detail page
                # through the existing review queue so the issuance date is preferred.
                for item in matched:
                    item["source_published_date"]=item.get("published_date") or item.get("source_published_date","")
                    item["published_date"]=None
                    item["date_source"]="Google News publication date; fallback only after official detail-page verification"
                gap_audit_stats["found"]+=1
                gap_audit_stats["references"].append(reference)
                record_sequence_audit_result(reference,"found",retry_days=1,detail="Đã tìm thấy nguồn chính thức; chờ xác minh ngày và chống trùng.")
                lookup_result["items"]=matched
                next_index=max(results_by_index.keys(),default=-1)+1
                sources.append(lookup_source)
                results_by_index[next_index]=(lookup_source,lookup_result)
                print(f"[GAP-AUDIT] Found official result for {reference}; sending it through date verification and deduplication.")
            elif outcome=="error":
                gap_audit_stats["errors"]+=1
                detail=" | ".join(str(x) for x in (lookup_result.get("error"),web_error) if x)
                record_sequence_audit_result(reference,"error",retry_days=1,detail=detail)
                print(f"[GAP-AUDIT] Could not verify {reference}: {detail}")
            elif outcome=="deferred":
                gap_audit_stats["deferred"]+=1
                record_sequence_audit_result(reference,"deferred",retry_minutes=60,
                    detail="RSS chưa có kết quả; tra cứu bổ sung tạm hoãn do ngân sách hoặc lỗi dịch vụ. Không kết luận âm tính.")
                print(f"[GAP-AUDIT] Secondary search deferred for {reference}; retry no earlier than 60 minutes.")
            else:
                gap_audit_stats["no_result"]+=1
                record_sequence_audit_result(reference,"no_result",retry_days=1,detail="Chưa thấy trong nguồn tìm kiếm tự động; không kết luận văn bản không tồn tại; kiểm tra lại sau 1 ngày.")
                print(f"[GAP-AUDIT] No official result found for {reference}; keep it pending verification, do not conclude it does not exist.")
        except Exception as exc:
            gap_audit_stats["errors"]+=1
            record_sequence_audit_result(reference,"error",retry_days=1,detail=f"{type(exc).__name__}: {exc}")
            print(f"[GAP-AUDIT] Lookup error for {reference}: {type(exc).__name__}: {exc}")

    # Use local portals as reference-discovery channels: extract exact central
    # instrument numbers from local notices, then search only official central
    # domains for the original instrument. Never export the local rollout letter
    # as a substitute for the cited decree/circular.
    central_reference_stats={"found":0,"queried":0,"matched":0,"ddgs_fallbacks":0,"limit":12}
    if profile in {"full","remaining"}:
        local_references=[]
        direct_reference_links={}
        known_central_references=set()
        for _source,_result in results_by_index.values():
            # Reset per item: refs only belongs to a local rollout item.
            # Without this, non-rollout items can reuse an old value or raise
            # UnboundLocalError when the first item is not a local rollout.
            refs=[]
            local_source=is_local_scope(
                _source.get("group",""),_source.get("name",""),_source.get("url","")
            )
            for _item in _result.get("items",[]):
                if is_too_old(
                    _item.get("title",""),_item.get("doc_number",""),
                    MAX_AGE_DAYS,_item.get("published_date"),
                    issue_date=_item.get("issue_date")
                ):
                    continue
                for linked in _item.get("linked_references",[]):
                    local_references.append(linked["doc_number"])
                    direct_reference_links.setdefault(linked["doc_number"],[]).append(linked)
                material=f"{_item.get('title','')} {_item.get('doc_number','')}"
                if local_source and is_local_central_rollout(
                    _item.get("title",""), _item.get("doc_type",""), _item.get("doc_number","")
                ):
                    refs=extract_central_references(material)
                    local_references.extend(refs)
                else:
                    own_number=normalize_document_number(_item.get("doc_number") or extract_doc_info(_item.get("title",""))[1])
                    if own_number and not local_source: known_central_references.add(own_number)
        # Persistent memory prevents repeated lookups for central instruments
        # already collected successfully in an earlier run.
        for stored_document in (state.get("documents") or {}).values():
            own_number=normalize_document_number(stored_document.get("doc_number"))
            stored_host=(urlsplit(stored_document.get("source_url") or stored_document.get("link","")).hostname or "").lower()
            stored_title=stored_document.get("title","")
            if own_number and original_memory_record(stored_document):
                known_central_references.add(own_number)
        unique_references=[]
        seen_references=set()
        for ref in local_references:
            if ref not in seen_references and ref not in known_central_references:
                seen_references.add(ref)
                unique_references.append(ref)
        central_reference_stats["found"]=len(unique_references)
        lookup_domains=[
            "quochoi.vn","vanban.chinhphu.vn","chinhphu.vn","vbpl.vn",
            "phapluat.gov.vn","moj.gov.vn","mof.gov.vn","moet.gov.vn",
            "moh.gov.vn","mae.gov.vn","moit.gov.vn","sbv.gov.vn",
            "moha.gov.vn","moc.gov.vn","mps.gov.vn","baochinhphu.vn",
            "sav.gov.vn","baohiemxahoi.gov.vn","luatvietnam.vn","thuvienphapluat.vn"
        ]
        for ref in unique_references[:central_reference_stats["limit"]]:
            if not supplemental_allowed("central_reference_lookup"):
                break
            central_reference_stats["queried"]+=1
            # Search the exact number broadly; final URLs are still restricted
            # to central authorities below. Google News' multi-site OR query
            # missed known official records in the live run.
            query=f'"{ref}" when:60d'
            lookup_url="https://news.google.com/rss/search?q="+quote(query)+"&hl=vi&gl=VN&ceid=VN:vi"
            lookup_source={
                "name":f"Tra cứu văn bản Trung ương theo số hiệu {ref}",
                "url":lookup_url,"group":"Văn Bản TW","row":None
            }
            lookup_config={
                "mode":"rss","max_items":10,"max_pages":1,
                "timeout_connect":5,"timeout_read":12,
                "allowed_final_domains":lookup_domains,
                "apps_script_fallback":False
            }
            lookup_result=scan_source(lookup_source,lookup_config)
            matched=[
                item for item in lookup_result.get("items",[])
                if is_original_central_document_result(
                    item.get("title",""),item.get("link",""),ref
                )
            ]
            lookup_method="Google News RSS"
            # Preserve directly linked original-document candidates for date verification.
            for linked in direct_reference_links.get(ref,[]):
                host=(urlsplit(linked["link"]).hostname or "").lower()
                path=urlsplit(linked["link"]).path.lower()
                if (any(host==d or host.endswith("."+d) for d in lookup_domains)
                    and ("/van-ban/" in path or "-d1.html" in path or "docid=" in linked["link"].lower())):
                    matched.append({**linked,"title":document_type_from_number(ref)+" "+ref,
                        "published_date":None,"doc_type":document_type_from_number(ref),
                        "date_source":"linked_reference_needs_verification"})
            ddgs_error=""
            if not matched:
                web_items,ddgs_error=secondary_search.search(search_central_reference_web,
                    ref,lookup_domains,max_results=8,allowed=time.monotonic()+12<supplement_deadline
                )
                if web_items:
                    matched=web_items
                    lookup_method="DDGS"
                    central_reference_stats["ddgs_fallbacks"]+=1
            if matched:
                for item in matched:
                    item.setdefault("doc_number",ref)
                    item.setdefault("doc_type",document_type_from_number(ref))
                    item.setdefault("agency",issuer_from_document_number(ref))
                lookup_result["items"]=matched
                lookup_result["status"]=f"Hoạt động qua {lookup_method}"
                lookup_result["error"]=""
                sources.append(lookup_source)
                results_by_index[len(sources)-1]=(lookup_source,lookup_result)
                central_reference_stats["matched"]+=len(matched)
                print(f"[CENTRAL-REFERENCE] {ref}: tìm thấy {len(matched)} kết quả từ nguồn Trung ương qua {lookup_method}.")
            else:
                rss_detail=lookup_result.get("error") or lookup_result.get("status","không có kết quả")
                fallback_detail=f" | DDGS: {ddgs_error}" if ddgs_error else ""
                print(
                    f"[CENTRAL-REFERENCE] {ref}: chưa tìm thấy bản gốc. "
                    f"RSS: {rss_detail}; số mục RSS: {len(lookup_result.get('items',[]))}{fallback_detail}"
                )
        if central_reference_stats["queried"]:
            print(
                "[CENTRAL-REFERENCE] "
                f"Phát hiện {central_reference_stats['found']} số hiệu; "
                f"đã tra cứu {central_reference_stats['queried']}; "
                f"nhận được {central_reference_stats['matched']} kết quả; "
                f"có {central_reference_stats['ddgs_fallbacks']} lượt dùng DDGS."
            )

    print("[SECONDARY-SEARCH] "+json.dumps(secondary_search.metrics(),ensure_ascii=False))
    if profile in {"full","remaining"}:
        # Admit discovered listings only after all collection/recovery work,
        # including late fallback results. Validation happens on a later
        # existing ordinary scan, not by forcing a new run.
        discovered_candidates=[]
        for _source,_result in results_by_index.values():
            discovered_candidates.extend(_result.get("discovered_candidates",[]))
        operator_path=Path("operator_source_candidates.json")
        if operator_path.exists():
            discovered_candidates.extend(json.loads(operator_path.read_text(encoding="utf-8")).get("sources",[]))
        discovered_added+=record_candidates([c for c in discovered_candidates if canonicalize_url(c.get("url","")) not in registered_urls])
        if discovered_added or discovery_checked:
            print(f"[SOURCE-DISCOVERY] Đưa {discovered_added} nguồn mới vào hàng chờ | "
                  f"Kiểm tra {discovery_checked} | Kích hoạt {discovery_activated} nguồn. "
                  "Nguồn mới sẽ tham gia từ lượt quét tiếp theo.")
    if profile == "full":
        # Trace references from a bounded sample of local authority detail pages.
        local_candidates=[]
        for source,result in results_by_index.values():
            if str(source.get("group","")).strip().casefold() in {"địa phương","công an"}:
                for item in result.get("items",[]):
                    item_type,item_number=extract_doc_info(item.get("title",""))
                    # Exclude local news posts; trace only identifiable legal-document titles.
                    if item_type and item_number and item_number != "Đang cập nhật":
                        local_candidates.append({"title":item.get("title",""),"link":item.get("link",""),
                                                 "agency":source.get("name",""),"doc_type":item_type,
                                                 "doc_number":item_number})
        local_candidates.sort(key=lambda row: row.get("link",""))
        relation_path=Path("data/document_relationships.json")
        cursor_path=Path("data/relationship_scan_state.json")
        try:
            existing_relations=json.loads(relation_path.read_text(encoding="utf-8")) if relation_path.exists() else []
            if not isinstance(existing_relations,list): existing_relations=[]
            existing_relations=[
                row for row in existing_relations
                if row.get("source_doc_number") and row.get("source_doc_number") != "Đang cập nhật"
            ]
        except Exception:
            existing_relations=[]
        try:
            cursor_state=json.loads(cursor_path.read_text(encoding="utf-8")) if cursor_path.exists() else {}
            cursor=max(0,int(cursor_state.get("next_candidate",0)))
        except Exception:
            cursor_state={}; cursor=0
        if local_candidates:
            cursor %= len(local_candidates)
            rotated=local_candidates[cursor:]+local_candidates[:cursor]
            selected=rotated[:8] if supplemental_allowed("relationship_trace") else []
            next_cursor=(cursor+len(selected)) % len(local_candidates)
        else:
            selected=[]; next_cursor=0
        discovered_relations=collect_local_document_relations(
            selected,
            limit=8,
        )
        known_documents=list(state.get("documents",{}).values())
        for source,result in results_by_index.values():
            for item in result.get("items",[]):
                doc_type,doc_number=extract_doc_info(item.get("title",""))
                if doc_type and doc_number and doc_number != "Đang cập nhật":
                    known_documents.append({"title":item.get("title",""),"doc_type":doc_type,
                                            "doc_number":doc_number,"agency":source.get("name",""),
                                            "link":item.get("link","")})
        relation_rows=resolve_reference_candidates(
            merge_relationships(existing_relations,discovered_relations),known_documents
        )
        relation_path.parent.mkdir(parents=True,exist_ok=True)
        relation_path.write_text(json.dumps(relation_rows,ensure_ascii=False,indent=2),encoding="utf-8")
        cursor_path.write_text(json.dumps({"next_candidate":next_cursor},indent=2),encoding="utf-8")
        relation_matched=sum(1 for row in relation_rows if row.get("resolution_status")=="found_in_scan_index")
        relation_ambiguous=sum(1 for row in relation_rows if row.get("resolution_status")=="ambiguous_multiple_matches")
        print(f"[RELATIONS] Kiểm tra {len(selected)} trang địa phương (luân phiên); phát hiện {len(discovered_relations)} quan hệ mới; tổng lưu {len(relation_rows)}; tìm thấy trong kho quét {relation_matched}; số hiệu còn mơ hồ {relation_ambiguous}.")
    else:
        relation_path=Path("data/document_relationships.json")
        try:
            relation_rows=json.loads(relation_path.read_text(encoding="utf-8")) if relation_path.exists() else []
            if not isinstance(relation_rows,list):
                relation_rows=[]
        except Exception:
            relation_rows=[]
        relation_matched=sum(1 for row in relation_rows if row.get("resolution_status")=="found_in_scan_index")
        relation_ambiguous=sum(1 for row in relation_rows if row.get("resolution_status")=="ambiguous_multiple_matches")
    new_docs=[]; review_docs=list(worker_leads); source_status=[]; accepted_for_memory=[]
    retry_observations=[(source,result) for source,result in results_by_index.values()
                        if not source.get("provincial_recovery")]
    retry_batch_started=time.monotonic()
    record_source_scan_results(retry_observations)
    print(f"[SOURCE-RETRY-BATCH] observations={len(retry_observations)} duration={time.monotonic()-retry_batch_started:.3f}s")
    from scanner.receipt_review import reconcile
    receipt_updates = reconcile(state) if WEB_APP_URL else []
    existing_review=load_review_queue()
    existing_review_urls=set(existing_review)
    # Undated documents are tracked by identity in the review queue as well as
    # by URL, so a second portal cannot re-add the same item on later scans.
    review_identity_seen=set()
    for review_url, review_row in existing_review.items():
        review_identity_seen.add(document_identity(
            review_row.get("doc_number",""), review_row.get("title",""),
            review_row.get("agency",""), review_url
        ))
    existing_review_identity=set(review_identity_seen)
    register_review_leads(worker_leads, existing_review_urls, review_identity_seen)
    backfilled_review_docs=0
    from scanner.mst_consolidated import unverified_reference as mst_short_reference, review_lead as mst_review_lead
    from scanner.official_subject_original import pending as official_subject_pending, review_lead as subject_review_lead
    # Đưa các hồ sơ chưa rõ ngày đã tích lũy từ những lượt quét trước vào
    # bảng kết quả một lần; không để chúng chỉ nằm trong hàng đợi nội bộ.
    for review_url,row in existing_review.items():
        status=row.get("status","pending")
        if row.get("exported_to_sheets"):
            continue
        title=row.get("title","")
        if mst_short_reference(row) or official_subject_pending(row):
            if status not in {"excluded_old","already_seen","excluded_by_filter"} and not row.get("mst_original_recheck"):
                update_review_document(review_url,{"status":"pending","verification_status":"pending",
                    "require_original_header":True,"verification_priority":42,"mst_original_recheck":True})
            continue
        if is_draft_feedback_report(title): continue
        if is_legal_news_article(review_url) and not has_verified_original_attachment(row):
            continue
        agency=row.get("agency","")
        number="" if is_draft_title(title,row) else row.get("doc_number","")
        # Old unverified review rows may have a truncated education suffix.
        # Use the same exact own-title reconciliation as the collecting lane.
        if (re.fullmatch(r"\d+/20\d{2}/TT-BGD",normalize_document_number(number))
                and row.get("date_source")!="document_first_page" and not row.get("header_evidence")):
            number=reconcile_listing_number(title,number)
        verified_date=row.get("verified_date","")
        # Undated items stay in the verification queue; they are not "new".
        if not verified_date:
            continue
        if status in {"excluded_old","already_seen","excluded_by_filter","manual_review"}:
            continue
        if is_too_old(title,number,MAX_AGE_DAYS,verified_date,issue_date=verified_date if str(row.get("date_basis","")).startswith("issue_date") else None,evidence=row):
            update_review_document(review_url,{"status":"excluded_old","verification_status":"excluded_old"})
            continue
        doc_type,_=extract_doc_info(title)
        doc_type=row.get("doc_type") or doc_type or document_type_from_number(number)
        doc_type=resolve_ambiguous_dispatch_type(title,number,doc_type)
        agency,agency_basis=resolve_document_agency(title,number,doc_type,agency,"",row)
        if is_draft_title(title,row,number,doc_type):
            doc_type="Dự thảo"
        if angiang_catalogue_status(title,number,doc_type,row,verified_date)=="pending":
            if not row.get("angiang_metadata_recheck"):
                update_review_document(review_url,{"status":"pending","verification_status":"pending",
                    "angiang_metadata_recheck":True,"verification_priority":45})
            continue
        gov_status=government_resolution_catalogue_status(title,number,doc_type,row,verified_date)
        if gov_status=="pending":
            if seen_index.matches_received_audited_catalogue(review_url):
                update_review_document(review_url,{"status":"already_seen","verification_status":"already_seen",
                    "date_evidence":"Danh mục Chính phủ đã khớp PDF gốc và biên nhận trước đó."})
                continue
            if not row.get("gov_metadata_recheck"):
                update_review_document(review_url,{"status":"pending","verification_status":"pending",
                    "gov_metadata_recheck":True,"verification_priority":45})
            continue
        if not doc_type:
            # A date alone does not establish document identity or type.
            continue
        delivery_link=canonicalize_url(row.get("attachment_url") if has_verified_original_attachment(row) else review_url)
        match_urls=delivery_match_urls(review_url,delivery_link,has_verified_original_attachment(row))
        identity=document_identity(number,title,agency,match_urls[0],issue_year=str(verified_date)[:4] if str(row.get("date_basis","")).startswith("issue_date") else "")
        # Historical imports alone do not establish successful delivery.
        if confirmed_delivery(state,identity,number,agency,delivery_link):
            continue
        if output_index.contains(identity,*match_urls) or pending_delivery_index.contains(identity,*match_urls):
            continue
        keep,priority=classify_for_delivery(title,agency,doc_type,number,"Văn Bản TW" if gov_status=="verified" else row.get("source_group",""),verified_date,issue_date=verified_date if str(row.get("date_basis","")).startswith("issue_date") else None,evidence=row)
        if not keep:
            continue
        record_document_trace({"title":title,"doc_number":number,"link":review_url,"category":classify_document(title,agency,doc_type,number,review_url,evidence=row)},
                              "deduplication","ready_for_delivery","Hồ sơ đã xác minh ngày từ hàng chờ cũ.")
        new_docs.append({"priority":priority,"doc_type":doc_type,"agency":agency,"title":title,
                         "doc_number":number,"link":delivery_link,"source_url":review_url,
                         "fingerprint":make_fingerprint(number,title),
                         "category":classify_document(title,agency,doc_type,number,review_url,evidence=row),
                         "identity":identity,"published_date":verified_date,
                         "document_date":verified_date,"date_basis":row.get("date_basis","unknown"),
                         "date_status":"Đã xác minh ngày" if verified_date else "Chưa xác minh ngày - giữ lại hậu kiểm",
                         "attachment_url":row.get("attachment_url","") if has_verified_original_attachment(row) else "", "attachment_kind":row.get("attachment_kind","") if has_verified_original_attachment(row) else "", "date_source":row.get("date_source","") if has_verified_original_attachment(row) else ""})
        output_index.add(identity,*match_urls)
        backfilled_review_docs+=1
    if backfilled_review_docs:
        print(f"[BACKFILL] Đưa {backfilled_review_docs} hồ sơ chờ xác minh cũ vào bảng kết quả.")
    totals={"items":0,"recognized":0,"old":0,"unknown_date":0,"unverified_issuer":0,"duplicate":0,"kept":0,"failed":0,"fallback_sources":0,"feed_supplements":0,"central_reference_queries":central_reference_stats["queried"],"central_reference_hits":central_reference_stats["matched"]}
    recognized_by_source={}
    for i in range(len(sources)):
        source,result=results_by_index[i]; name=source.get("name","Nguồn không tên"); group=source.get("group","Văn Bản TW")
        totals["items"]+=len(result["items"])
        if result.get("fallback_used"): totals["fallback_sources"]+=1
        if result.get("feed_supplement_used"): totals["feed_supplements"]+=1
        recognized=0
        for item in result["items"]:
            if is_tayninh_menu_banner(item):
                totals["menu_banners_skipped"] = totals.get("menu_banners_skipped", 0) + 1
                continue
            title=item["title"]; link=canonicalize_url(item["link"]); source_link=canonicalize_url(item.get("source_url") or link)
            mst_lead=mst_review_lead(item,source) or subject_review_lead(item,source)
            if mst_lead:
                if source_link not in existing_review_urls and not seen_index.contains("",source_link):
                    review_docs.append(mst_lead)
                    existing_review_urls.add(source_link)
                    review_identity_seen.add(mst_lead["identity"])
                continue
            pub=item.get("published_date")
            issue_date=item.get("issue_date")
            doc_type,number=extract_doc_info(title)
            # Structured source rows may provide the official number/type in
            # separate table columns instead of embedding them in the link text.
            doc_type=item.get("doc_type") or doc_type
            structured_number=(normalize_document_number(item.get("doc_number")) if item.get("date_source")=="document_first_page" else reconcile_listing_number(title,item.get("doc_number")))
            number=structured_number or normalize_document_number(number)
            if not (item.get("structured_number_evidence") or item.get("catalog_number_evidence") or item.get("header_evidence") or item.get("date_source")=="document_first_page"):
                official=extract_government_announcement(title)
                if official and is_legal_news_article(source_link) and (urlsplit(source_link).hostname or "") in {"baochinhphu.vn","cms.baochinhphu.vn","xaydungchinhsach.chinhphu.vn","vpcp.chinhphu.vn"}:
                    # Announcements are only leads; the article gate still
                    # requires a verified original before publishing.
                    structured_number=number=official["doc_number"]
                    doc_type=official["doc_type"]
                    issue_date=official["issue_date"]
                elif unverified_listing_citation(title,number,item):
                    doc_type=extract_doc_info(title)[0]
                    structured_number=number=""
            if (re.match(r"^\s*v\s*/\s*v(?:\b|:)",title,re.I)
                    and not (item.get("structured_number_evidence") or item.get("header_evidence") or item.get("date_source")=="document_first_page")
                    and number and document_type_from_number(number) in {"Nghị quyết","Nghị định","Thông tư","Quyết định","Luật"}):
                # A cited instrument must not become the dispatch's own identity.
                structured_number=number=""
                doc_type="Công văn"
            if structured_number and document_type_from_number(structured_number):
                doc_type=document_type_from_number(structured_number)
            doc_type=resolve_ambiguous_dispatch_type(title,number,doc_type)
            # QH identifiers alone cannot distinguish a law from a resolution.
            title_type, title_number=extract_doc_info(title)
            if title_type in {"Luật","Nghị quyết"} and normalize_document_number(title_number)==number and number and re.fullmatch(r"\d+/\d{4}/QH\d+",number,re.I):
                doc_type=title_type
            trace_doc={"title":title,"doc_number":number,"link":source_link,"pdf_url":item.get("pdf_url","")}
            record_document_trace(trace_doc,"collection","collected",
                                  metadata={"source_name":name})
            agency,agency_basis=resolve_document_agency(title,number,doc_type,item.get("agency"),name,item)
            from scanner.school_law import internal_monthly_work_plan
            if internal_monthly_work_plan(title,number,doc_type,{**item,"source_url":source_link}):
                record_document_trace(trace_doc,"classification","excluded_by_filter","Kế hoạch công tác tháng nội bộ của nhà trường.")
                continue
            if is_personal_or_one_off_document(title,doc_type,number):
                record_document_trace(trace_doc,"classification","excluded_by_filter","Kết quả cá biệt hoặc hồ sơ hành chính riêng lẻ.")
                continue
            # A direct Government resolution linked by a local portal must
            # never be exported using that portal's name and posting date.
            # Verify on the existing bounded review lane, or reuse exact URL
            # memory. Do not guess an identity from the source's citation.
            govt_status=government_resolution_catalogue_status(title,number,doc_type,
                {**item,"source_url":source_link},issue_date)
            if govt_status=="pending":
                if seen_index.contains("",source_link) or output_index.contains("",source_link) or pending_delivery_index.contains("",source_link):
                    totals["duplicate"]+=1
                    record_document_trace(trace_doc,"deduplication","duplicate","Liên kết chi tiết Chính phủ đã có.")
                    continue
                totals["unverified_issuer"]+=1
                identity=document_identity("",title,"",source_link)
                reason="Chờ khớp số hiệu, ngày và cơ quan trên chi tiết Chính phủ."
                record_document_trace(trace_doc,"date_verification","pending_date_verification",reason)
                if source_link not in existing_review_urls and identity not in review_identity_seen:
                    from scanner.normalizer import government_number_only_title
                    missing_subject=government_number_only_title(title,number,source_link)
                    review_docs.append({"title":title,"doc_number":number,"doc_type":doc_type,
                        "link":source_link,"identity":identity,"source_group":"Văn Bản TW",
                        "verification_priority":45,"reason":reason,
                        **({"deep_file":True,"require_original_header":True}
                           if missing_subject and urlsplit(source_link).path.lower().endswith(".pdf") else {})})
                    review_identity_seen.add(identity)
                    existing_review_urls.add(source_link)
                continue
            ag_status=angiang_catalogue_status(title,number,doc_type,{**item,"source_url":source_link},issue_date)
            if ag_status=="pending":
                if seen_index.contains("",source_link) or output_index.contains("",source_link) or pending_delivery_index.contains("",source_link):
                    totals["duplicate"]+=1
                    continue
                reason="Chờ số ký hiệu/ngày/cơ quan trên chi tiết An Giang; không lấy số dẫn chiếu."
                identity=document_identity("",title,"",source_link)
                record_document_trace(trace_doc,"date_verification","pending_date_verification",reason)
                if source_link not in existing_review_urls and identity not in review_identity_seen:
                    review_docs.append({"title":title,"doc_type":doc_type,"doc_number":angiang_own_prefix(title),
                        "link":source_link,"identity":identity,"source_group":"Địa phương",
                        "verification_priority":45,"reason":reason})
                    review_identity_seen.add(identity)
                    existing_review_urls.add(source_link)
                totals["unverified_issuer"]+=1
                continue
            pdf_candidate={**item,"doc_number":number,"doc_type":doc_type,"agency":agency,"source_url":source_link,"link":link}
            # Capture incomplete numbered originals before deduplication can hide them.
            ref=pdf_reference(pdf_candidate)
            if ref and ref in completed_pdf_refs and not verified_pdf(pdf_candidate):
                continue
            if ref and not is_too_old(title,number,MAX_AGE_DAYS,pub,issue_date=issue_date,evidence=item) and (not verified_pdf(pdf_candidate) or pdf_queue.get("items",{}).get(ref,{}).get("previous_link")):
                if schedule_pdf(pdf_queue,pdf_candidate):
                    record_document_trace(trace_doc,"attachment_verification","pending_original_pdf","Đã phát hiện số hiệu; tiếp tục hậu kiểm PDF.")
                # Verified catalog pages may be delivered before PDF completion.
                provisional=document_delivery_link(pdf_candidate)
                if not provisional:
                    continue
                if not verified_pdf(pdf_candidate) and not has_verified_original_attachment(item):
                    item["attachment_status"]="Chưa xác minh PDF - hậu kiểm"
                    for field in ("pdf_url","attachment_url","attachment_kind"):
                        item.pop(field,None)
                    link=provisional
            if is_legal_news_article(source_link) and not has_verified_original_attachment(item):
                record_document_trace(trace_doc,"classification","excluded_by_filter","Bài tin pháp luật chưa có bằng chứng tệp văn bản gốc.")
                continue
            if is_draft_feedback_report(title):
                record_document_trace(trace_doc,"classification","excluded_by_filter","Tài liệu tổng hợp/tiếp thu/giải trình ý kiến; không phải bản dự thảo chính.")
                continue
            if is_draft_title(title,item,number,doc_type):
                doc_type="Dự thảo"
                number=""
            item_group="Văn Bản TW" if govt_status=="verified" else effective_group(item,group)
            if (not verified_central_mirror(item) and (is_local_scope(group,name,source_link) or is_local_scope("",agency)) and is_local_central_rollout(title,doc_type,number)
                    and not verified_local_policy_plan(title,doc_type,number,agency,item)):
                record_document_trace(trace_doc,"classification","excluded_by_filter","Thông báo triển khai địa phương; số hiệu Trung ương được chuyển sang truy tìm bản gốc.")
                continue
            if not doc_type:
                record_document_trace(trace_doc,"classification","unrecognized",
                                      "Không trích xuất được loại văn bản từ tiêu đề.")
                continue
            agency,agency_basis=resolve_document_agency(title,number,doc_type,item.get("agency"),name,item)
            recognized+=1; totals["recognized"]+=1
            category=classify_document(title,agency,doc_type,number,source_link,evidence=item)
            record_document_trace({"title":title,"doc_number":number,"link":source_link,"category":category},
                                  "classification","classified",f"Phân loại: {category}.",
                                  metadata={"agency":agency,"agency_basis":agency_basis,"source_name":name})
            # Reject clearly historical instruments before the undated branch.
            # Their own identifier year is reliable for years before the current
            # year, even when the listing page omits a publication/issue date.
            if is_too_old(title,number,MAX_AGE_DAYS,pub,issue_date=issue_date,evidence=item):
                totals["old"]+=1
                record_document_trace({**trace_doc,"category":category},"date_verification",
                                      "excluded_old",f"Quá thời hạn lọc {MAX_AGE_DAYS} ngày.")
                continue
            from scanner.normalizer import danang_number_only_title
            opaque_pdf=local_pdf_missing_subject(title,doc_type,number,item.get("attachment_url") or link)
            opaque_subject=opaque_pdf or danang_number_only_title(title,number,source_link)
            issuer_pending=bool((local_dispatch_body(number) and not local_dispatch_agency_matches(number,agency))
                                or provincial_issuer_pending(number,{**item,"source_url":source_link}))
            if issuer_pending or opaque_subject or not has_document_date(title,pub,issue_date=issue_date):
                # Keep undated documents for review, but deduplicate by identity
                # across all sources in this run and across prior review-queue URLs.
                if issuer_pending: totals["unverified_issuer"]+=1
                if opaque_subject or not has_document_date(title,pub,issue_date=issue_date): totals["unknown_date"]+=1
                hint=review_hint({"title":title,"agency":agency,"doc_type":doc_type,"doc_number":number},sequence_index,current_year)
                sequence_review_stats[hint["kind"]]=sequence_review_stats.get(hint["kind"],0)+1
                record_document_trace({**trace_doc,"category":category},"date_verification",
                                      "pending_date_verification","Chưa xác minh cơ quan ban hành; giữ lại để hậu kiểm." if issuer_pending else "Chưa xác định trích yếu; giữ lại để hậu kiểm." if opaque_subject else "Chưa xác định được ngày ban hành; giữ lại để hậu kiểm.")
                identity=document_identity(number,title,agency,source_link)
                if (opaque_pdf or issuer_pending) and seen_index.contains(identity,source_link,link):
                    continue  # Historical row retained; no duplicate delivery/review flood.
                if source_link not in existing_review_urls and identity not in review_identity_seen:
                    review_docs.append({"agency":agency,"title":title,"doc_number":number,"link":source_link,
                                    "pdf_url":item.get("pdf_url",""),
                                    "attachment_url":item.get("attachment_url",""),
                                    "attachment_kind":item.get("attachment_kind",""),
                                    "identity":identity,"doc_type":doc_type,"published_date":"",
                                    "source_published_date":item.get("source_published_date",""),
                                    "date_basis":"unknown","date_source":item.get("date_source",""),
                                        "reason":("Chưa xác minh cơ quan ban hành; giữ lại để hậu kiểm." if issuer_pending else "Chưa xác minh trích yếu; giữ lại để hậu kiểm." if opaque_subject else "Chưa có ngày xác minh; giữ lại để hậu kiểm.")+(" Ưu tiên số hiệu gần hoặc vượt mốc đã xác minh." if hint["priority"] else ""),
                                        "sequence_hint":hint,"source_group":group,
                                        **({"catalog_number_evidence":True} if item.get("catalog_number_evidence") is True and normalize_document_number(item.get("doc_number"))==number else {}),
                                        **({"deep_file":True,"require_original_header":True} if opaque_pdf else {"require_original_header":True} if issuer_pending else {})})
                    review_identity_seen.add(identity)
                # Do not export an undated item to the main results sheet.
                # It remains visible only in the dedicated date-verification queue.
                existing_review_urls.add(source_link)
                continue
            keep,priority=classify_for_delivery(title,agency,doc_type,number,item_group,pub,issue_date=issue_date,evidence=item)
            if not keep:
                record_document_trace({**trace_doc,"category":category},"classification",
                                      "excluded_by_filter","Không đạt điều kiện giữ lại của bộ lọc hiện hành.")
                continue
            if priority==40:
                record_document_trace(trace_doc,"classification","verified_local_outside_keywords","Văn bản địa phương đã xác minh số hiệu/ngày; từ khóa chỉ dùng để xếp ưu tiên.")
            totals["kept"]+=1
            own_date=parse_date(issue_date)
            delivery_link=canonicalize_url(item.get("attachment_url") or item.get("pdf_url") or link)
            match_urls=delivery_match_urls(source_link,delivery_link,has_verified_original_attachment(item))
            identity=document_identity(number,title,agency,match_urls[0],
                issue_year=str(own_date.year) if own_date else "")
            if seen_index.contains(identity,*match_urls) or output_index.contains(identity,*match_urls):
                totals["duplicate"]+=1
                record_document_trace({**trace_doc,"category":category},"deduplication",
                                      "duplicate","Đã tồn tại theo URL chuẩn hóa hoặc định danh văn bản.",
                                      {"matched_identity":identity})
                continue
            resolved_date,date_basis=resolve_document_date(title,pub,issue_date=issue_date)
            doc={"priority":priority,"doc_type":doc_type,"agency":agency,"title":title,"doc_number":number,
                 "link":delivery_link,"source_url":source_link,
                 "fingerprint":make_fingerprint(number,title),"category":category,
                 "identity":identity,"published_date":pub or "",
                 "document_date":resolved_date.strftime("%Y-%m-%d") if resolved_date else "",
                 "date_basis":date_basis,"source_published_date":item.get("source_published_date",""),
                 "attachment_status":item.get("attachment_status",""),"attachment_url":item.get("attachment_url",""),"attachment_kind":item.get("attachment_kind",""),"date_source":item.get("date_source",""),"discovery_article_url":item.get("discovery_article_url",""),"issue_date":issue_date,"structured_issue_date_evidence":item.get("structured_issue_date_evidence",False),"structured_number_evidence":item.get("structured_number_evidence",False),"catalog_number_evidence":item.get("catalog_number_evidence",False)}
            new_docs.append(doc); accepted_for_memory.append({**doc,"identity":identity})
            record_document_trace(doc,"deduplication","ready_for_delivery",
                                  "Vượt qua xác minh ngày, phân loại và chống trùng.")
            output_index.add(identity,*match_urls)
        recognized_by_source[i]=recognized
        if primary_source_failed(result): totals["failed"]+=1
        status=result["status"]
        if not result["error"] and result["items"]: status="Hoạt động" if recognized else "Đã truy cập, chưa nhận diện văn bản"
        if result.get("attachment_missing_count"): status="Đã truy cập, có mục chưa xác minh tệp"
        elif result.get("pdf_missing_count"): status="Đã truy cập, không có tệp PDF"
        if result.get("fallback_used"): status="Hoạt động qua nguồn dự phòng"
        source_status.append({
            "url": source.get("url", ""),
            "name": source.get("name", ""),
            "group": source.get("group", ""),
            "count": recognized,
            "status": status[:45],
        })

    flush_document_trace()

    # Recheck a small, bounded batch of previously undated documents on their detail pages.
    # This is deliberately limited per run so source collection remains the priority.
    # Newly collected undated records must enter verification in this same run,
    # not wait behind yesterday's backlog. Persist first so interruption is safe.
    if review_docs:
        enqueue_review_documents(review_docs)
    review_limit=20 if profile == "priority" else 60
    from scanner.worker_exchange import select_browser_reviews
    due_reviews=pending_review_documents(limit=100000,max_attempts=3,retry_manual_after_days=7,session_law_retry_hours=6,worker_retry_hours=12)
    fresh_links={d.get("link") for d in review_docs}
    fresh_reviews=[r for r in due_reviews if r.get("link") in fresh_links and int(r.get("attempts") or 0)==0]
    fresh_selected=select_browser_reviews(fresh_reviews,sequence_index,current_year,review_limit//2,sequence_watchlist)
    fresh_used={r.get("link") for r in fresh_selected}
    review_candidates=(fresh_selected+select_browser_reviews([r for r in due_reviews if r.get("link") not in fresh_used],sequence_index,current_year,review_limit-len(fresh_selected),sequence_watchlist)) if supplemental_allowed("date_review") else []
    review_updates=list(receipt_updates)
    detail_stats={"checked":0,"dated":0,"new":0,"old":0,"errors":0,"isolated_errors":0}
    from scanner.review_evidence import verify_review_safely
    # Every candidate gets date verification; only a small rotating batch
    # receives the heavier public PDF/Word header validation this run.
    deep_review_limit=4 if profile=="priority" else 10
    if supplemental_allowed("date_review"):
        # Work on exact city catalogue files nearing the age cutoff without
        # adding new network requests or displacing all other review sources.
        from scanner.hcm_gazette import expiring_review_batch
        expiring=expiring_review_batch(due_reviews,deep_review_limit)
        expiring_urls={row["link"] for row in expiring}
        remaining_deep=deep_review_limit-len(expiring)
        if expiring:
            print(f"[HCM-GAZETTE-EXPIRING] {len(expiring)} hồ sơ gần hết cửa sổ 60 ngày, giữ giới hạn {deep_review_limit} tệp/lượt.")
        # One independently reviewed original may use a remaining deep slot;
        # preserve expiring cases and the existing review/cooldown limit.
        from scanner.document_header import reviewed_1013_candidate
        reviewed_exact=[row for row in due_reviews if row.get("link") not in expiring_urls
                        and reviewed_1013_candidate(row)][:min(1,remaining_deep)]
        reviewed_urls={row["link"] for row in reviewed_exact}
        remaining_deep-=len(reviewed_exact)
        if reviewed_exact:
            print("[REVIEWED-ORIGINAL] 1 hồ sơ đúng tệp đã đối chiếu, trong giới hạn hậu kiểm.")
        # Reserve at most half of the remaining slots for fresh provincial originals.
        mirror_due=[row for row in due_reviews if (row.get("provincial_mirror") or row.get("ninhbinh_catalogue")) and int(row.get("attempts") or 0)==0 and row.get("link") not in (expiring_urls|reviewed_urls)]
        mirror_due.sort(key=lambda row:(-int(row.get("verification_priority") or 0),row.get("first_seen","")))
        mirror_selected=mirror_due[:min(remaining_deep,max(1,remaining_deep//2))]
        selected_deep=expiring+reviewed_exact+mirror_selected
        selected_deep_urls={row["link"] for row in selected_deep}
        deep_candidates=selected_deep+select_browser_reviews(
            [row for row in due_reviews if (row.get("deep_file") or row.get("require_original_header")) and row.get("link") not in selected_deep_urls],
            sequence_index,current_year,deep_review_limit-len(selected_deep),sequence_watchlist)
        selected_urls={row["link"] for row in deep_candidates}
        ordinary_due=[row for row in due_reviews if not (row.get("deep_file") or row.get("require_original_header")) and row["link"] not in selected_urls]
        ordinary_limit=max(0,review_limit-len(deep_candidates))
        fresh_ordinary=select_browser_reviews(
            [row for row in ordinary_due if row.get("link") in fresh_links and int(row.get("attempts") or 0)==0],
            sequence_index,current_year,ordinary_limit//2,sequence_watchlist)
        used={row["link"] for row in fresh_ordinary}
        ordinary=fresh_ordinary+select_browser_reviews(
            [row for row in ordinary_due if row.get("link") not in used],
            sequence_index,current_year,ordinary_limit-len(fresh_ordinary),sequence_watchlist)
        review_candidates=deep_candidates+ordinary
        deep_urls={row["link"] for row in deep_candidates}
        deep_urls.update(row["link"] for row in ordinary[:deep_review_limit-len(deep_candidates)])
    else:
        deep_urls=set()
    resolved_deep_urls=set()
    def check_review_item(row):
        return row,verify_review_safely(row,check_attachments=row.get("link") in deep_urls)
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        for row,result in pool.map(check_review_item,review_candidates):
            detail_stats["checked"]+=1
            if result.get("isolated_error"):
                detail_stats["isolated_errors"]+=1
                print("[REVIEW-ISOLATED] "+result.get("error","")[:160])
            attempts=int(row.get("attempts",0))+1
            update={"attempts":attempts,"last_error":result.get("error",""),
                    "date_evidence":result.get("evidence","")}
            from scanner.document_header import non_instrument_kind
            reference_kind=non_instrument_kind(result)
            if reference_kind:
                reason="Tệp đã xác minh là tài liệu tham chiếu, không phải văn bản có số hiệu được trích dẫn."
                detail_stats["filtered"]=detail_stats.get("filtered",0)+1
                record_document_trace(row,"classification","excluded_by_filter",reason)
                update.update({"status":"excluded_by_filter","verification_status":"excluded_by_filter",
                               "non_instrument":reference_kind,"date_evidence":reason})
            elif result.get("date"):
                # Carry exact-number first-page proof into classification,
                # review persistence, and delivery, not just the date.
                verified_fields={k:result[k] for k in ("attachment_url","attachment_kind","date_source","doc_number","doc_type","agency","title","header_evidence","catalog_number_evidence","structured_number_evidence","structured_agency_evidence","structured_issue_date_evidence","government_catalogue_detail_evidence","angiang_catalogue","central_public_detail_evidence") if result.get(k)}
                if result.get("land_case_specific") is True:
                    verified_fields["land_case_specific"]=True
                if verified_fields:
                    row={**row,**verified_fields}
                    update.update(verified_fields)
                detail_stats["dated"]+=1
                date_value=result["date"]
                # The review result proved this date from the file's own header.
                row={**row,"verified_date":date_value}
                basis=result.get("basis","unknown")
                title=row.get("title","")
                number=row.get("doc_number","")
                if (re.fullmatch(r"\d+/20\d{2}/TT-BGD",normalize_document_number(number))
                and row.get("date_source")!="document_first_page" and not row.get("header_evidence")):
                    number=reconcile_listing_number(title,number)
                    row={**row,"doc_number":number}
                    update["doc_number"]=number
                agency=row.get("agency","")
                doc_type,extracted_number=extract_doc_info(title)
                doc_type=row.get("doc_type") or doc_type or document_type_from_number(number)
                if is_draft_title(title,row,number,doc_type):
                    doc_type="Dự thảo"
                    number=""
                elif (not number or number=="Đang cập nhật") and extracted_number:
                    number=extracted_number
                doc_type=resolve_ambiguous_dispatch_type(title,number,doc_type)
                agency,agency_basis=resolve_document_agency(title,number,doc_type,agency,"",row)
                update.update({"agency":agency,"doc_type":doc_type,"verified_date":date_value,"date_basis":basis,
                               "verification_status":"date_found"})
                # Preserve matching first-page proof before historical seen checks.
                if verified_pdf(row) and pdf_reference({**row,"doc_number":number,"doc_type":doc_type}):
                    schedule_pdf(pdf_queue,{**row,"doc_number":number,"doc_type":doc_type,
                                           "issue_date":date_value})
                record_document_trace({**row,"doc_number":number},"date_verification","date_verified",
                                      "Đã tìm thấy ngày trên trang chi tiết.",
                                      {"date_basis":basis})
                if is_too_old(title,number,MAX_AGE_DAYS,date_value,issue_date=date_value if str(basis).startswith("issue_date") else None,evidence=row):
                    detail_stats["old"]+=1
                    record_document_trace(row,"date_verification","excluded_old",
                                          f"Ngày xác minh vượt bộ lọc {MAX_AGE_DAYS} ngày.")
                    update.update({"status":"excluded_old","verification_status":"excluded_old"})
                elif is_legal_news_article(row.get("link","")) and not has_verified_original_attachment(row):
                    record_document_trace(row,"classification","excluded_by_filter","Bài tin pháp luật chưa xác minh được tệp văn bản gốc.")
                    update.update({"status":"excluded_by_filter","verification_status":"excluded_by_filter"})
                elif is_draft_feedback_report(title):
                    record_document_trace(row,"classification","excluded_by_filter","Tài liệu tổng hợp ý kiến, không phải dự thảo chính.")
                    update.update({"status":"excluded_by_filter","verification_status":"excluded_by_filter"})
                elif not doc_type:
                    record_document_trace(row,"classification","needs_manual_review",
                                          "Đã xác minh ngày nhưng chưa nhận diện được loại văn bản.")
                    update.update({"status":"manual_review","verification_status":"needs_manual_review"})
                else:
                    category=classify_document(title,agency,doc_type,number,row.get("link",""),evidence=row)
                    gov_status=government_resolution_catalogue_status(title,number,doc_type,row,date_value)
                    group_for_review="Văn Bản TW" if gov_status=="verified" else effective_group(row,row.get("source_group",""))
                    keep,priority=classify_for_delivery(title,agency,doc_type,number,group_for_review,date_value,issue_date=date_value if str(basis).startswith("issue_date") else None,evidence=row)
                    delivery_link=canonicalize_url(row.get("attachment_url") if has_verified_original_attachment(row) else row.get("link",""))
                    match_urls=delivery_match_urls(row.get("link",""),delivery_link,has_verified_original_attachment(row))
                    identity=document_identity(number,title,agency,match_urls[0],issue_year=str(date_value)[:4] if str(basis).startswith("issue_date") else "")
                    if not keep and local_pdf_missing_subject(title,doc_type,number,row.get("attachment_url") or row.get("link")):
                        record_document_trace(row,"classification","needs_manual_review","Tệp gốc đã xác minh số/ngày nhưng thiếu trích yếu.")
                        update.update({"status":"manual_review","verification_status":"needs_manual_review"})
                    elif gov_status=="pending":
                        if seen_index.matches_received_audited_catalogue(row.get("link","")):
                            record_document_trace(row,"deduplication","duplicate","Danh mục Chính phủ đã khớp PDF gốc và biên nhận.")
                            update.update({"status":"already_seen","verification_status":"already_seen"})
                        else:
                            record_document_trace(row,"classification","needs_manual_review","Chưa xác minh đủ dữ liệu chi tiết Chính phủ.")
                            update.update({"status":"manual_review","verification_status":"manual_review"})
                    elif not keep and ((local_dispatch_body(number) and not local_dispatch_agency_matches(number,agency))
                                       or provincial_issuer_pending(number,row)):
                        record_document_trace(row,"classification","needs_manual_review",
                                              "Đã xác minh ngày nhưng chưa xác minh đúng cơ quan ban hành địa phương.")
                        update.update({"status":"manual_review","verification_status":"needs_manual_review"})
                    elif not keep and requires_land_case_header(title,doc_type,number) and row.get("land_case_specific") is not True:
                        record_document_trace(row,"classification","needs_manual_review",
                                              "Thông báo thu hồi đất chưa xác minh phạm vi áp dụng.")
                        update.update({"status":"manual_review","verification_status":"needs_manual_review"})
                    elif not keep:
                        detail_stats["filtered"]=detail_stats.get("filtered",0)+1
                        record_document_trace({**row,"doc_number":number,"category":category},
                                              "classification","excluded_by_filter",
                                              "Không đạt điều kiện giữ lại của bộ lọc hiện hành.")
                        update.update({"status":"excluded_by_filter","verification_status":"excluded_by_filter","date_evidence":"Không đạt bộ lọc nội dung/phân loại; không phải kết luận quá 60 ngày."})
                    elif seen_index.contains(identity,*match_urls) or output_index.contains(identity,*match_urls):
                        record_document_trace({**row,"doc_number":number,"category":category},
                                              "deduplication","duplicate",
                                              "Đã tồn tại theo URL chuẩn hóa hoặc định danh văn bản.",
                                              {"matched_identity":identity})
                        update.update({"status":"already_seen","verification_status":"already_seen"})
                    else:
                        doc={"priority":priority,"doc_type":doc_type,"agency":agency,"title":title,
                             "doc_number":number,"link":canonicalize_url(row.get("attachment_url") if has_verified_original_attachment(row) else row.get("link","")),"source_url":row.get("link",""),
                             "fingerprint":make_fingerprint(number,title),"category":category,
                             "identity":identity,"published_date":date_value,
                             "document_date":date_value,"date_basis":basis,
                             "date_evidence":result.get("evidence",""),"discovery_article_url":row.get("discovery_article_url",""),"attachment_url":row.get("attachment_url","") if has_verified_original_attachment(row) else "","attachment_kind":row.get("attachment_kind","") if has_verified_original_attachment(row) else "","date_source":row.get("date_source","") if has_verified_original_attachment(row) else ""}
                        new_docs.append(doc)
                        record_document_trace(doc,"deduplication","ready_for_delivery",
                                              "Trang chi tiết đã xác minh ngày; vượt qua phân loại và chống trùng.")
                        accepted_for_memory.append(doc)
                        output_index.add(identity,*match_urls)
                        detail_stats["new"]+=1
                        update.update({"status":"verified_included","verification_status":"verified_included"})
            else:
                detail_stats["errors"]+=1 if result.get("error") else 0
                state_name="fetch_error" if result.get("error") else "not_found"
                final_status="manual_review" if attempts>=3 else state_name
                record_document_trace(row,"date_verification","pending_date_verification",
                                      result.get("error") or "Trang chi tiết chưa cung cấp ngày xác minh.")
                update.update({"status":final_status,"verification_status":"manual_review" if attempts>=3 else state_name})
                if not update["date_evidence"] and not update["last_error"]:
                    update["date_evidence"]="Chưa tìm thấy ngày ban hành hoặc ngày đăng có căn cứ trên trang chi tiết."
            if row.get("deep_file") and update.get("status") in {"verified_included","already_seen","excluded_old","excluded_by_filter"}:
                resolved_deep_urls.add(row["link"])
            update_review_document(row.get("link",""),update)
            review_updates.append({
                "link":row.get("link",""),
                "status":update.get("status","pending"),
                "verified_date":update.get("verified_date",""),
                "date_basis":update.get("date_basis",""),
                "attempts":attempts,
                "reason":update.get("date_evidence") or update.get("last_error") or "",
            })
    review_docs=[row for row in review_docs if row.get("link") not in resolved_deep_urls]
    flush_document_trace()
    if detail_stats["checked"]:
        print(f"[DATE-RECHECK] Kiểm tra {detail_stats['checked']} trang chi tiết | "
              f"Tìm thấy ngày {detail_stats['dated']} | Đưa vào danh sách mới {detail_stats['new']} | "
              f"Quá hạn {detail_stats['old']} | Lỗi/chưa rõ {detail_stats['errors']}.")

    stage_ledger.record("date_verification",
                        input_count=totals["unknown_date"]+detail_stats["checked"],
                        output_count=detail_stats["dated"], rejected_count=detail_stats["old"],
                        error_count=detail_stats["errors"], details=detail_stats)
    for _source,result in results_by_index.values():
        for lead in result.get("document_leads",[]):
            if lead.get("review_lead"):
                continue
            if pdf_reference(lead) not in completed_pdf_refs:
                if not schedule_pdf(pdf_queue,lead):
                    schedule_subject(pdf_queue,lead)
    # Persist original-file tasks before any normal Sheets delivery.
    # Backfilled date-review records must also pass the PDF gate.
    eligible_docs=[]
    for doc in new_docs:
        if is_personal_or_one_off_document(doc.get("title",""),doc.get("doc_type",""),doc.get("doc_number","")):
            record_document_trace(doc,"classification","excluded_by_filter","Kết quả cá biệt hoặc hồ sơ hành chính riêng lẻ.")
            continue
        scope=law_scope(doc.get("title",""),doc.get("doc_number",""),doc.get("doc_type",""))
        if scope in {"outside","unresolved"}:
            reason=("Luật ngoài danh sách kỳ họp theo dõi: khác năm/khóa hoặc số hiệu đã thuộc văn bản cũ." if scope=="outside" else "Chờ xác minh tên chính thức và số hiệu của luật.")
            url=doc.get("source_url") or doc.get("link","")
            record_document_trace(doc,"session_law_filter",scope,reason)
            if scope=="unresolved":
                review_docs.append({**doc,"link":url,"reason":reason,"status":"manual_review","verification_status":"manual_review"})
            if url in existing_review:
                status="excluded_by_filter" if scope=="outside" else "manual_review"
                update_review_document(url,{"status":status,"verification_status":status,"date_evidence":reason})
                review_updates.append({"link":url,"status":status,"verified_date":doc.get("document_date",""),"date_basis":doc.get("date_basis",""),"reason":reason})
            continue
        ref=pdf_reference(doc)
        if ref and (not verified_pdf(doc) or pdf_queue.get("items",{}).get(ref,{}).get("previous_link")):
            schedule_pdf(pdf_queue,doc)
            provisional=document_delivery_link(doc)
            if not provisional:
                continue
            if not verified_pdf(doc) and not has_verified_original_attachment(doc):
                doc["link"]=provisional
                doc["attachment_status"]="Chưa xác minh PDF - hậu kiểm"
        eligible_docs.append(doc)
    new_docs=eligible_docs
    # Publish independent pending-original discoveries, including leads captured
    # before the attachment gate. Use real public source links only.
    from scanner.pdf_completion import pending_original_reviews
    review_docs.extend(pending_original_reviews(pdf_queue,load_review_queue(),review_docs,
                        limit=15 if profile=="priority" else 40))
    save_pdf_queue(pdf_queue)
    # Secondary subject check covers all delivery paths, including date backfill.
    # The original identity gate still runs first. Compare against both durable
    # delivered records and pending exports, then index accepted records in order.
    from scanner.subject_dedup import SubjectIndex, proven_detail_parent_matches
    delivered_rows=list(state.get("documents",{}).values())
    pending_rows=[doc for pending in load_sheets_export_queue() for doc in pending.get("new_docs",[])]
    subject_index=SubjectIndex(delivered_rows)
    for doc in pending_rows:
        subject_index.add(doc)
    wrapper_matches=proven_detail_parent_matches(new_docs,delivered_rows+pending_rows)
    subject_stats={"confirmed":0,"suspected":0,"verified_detail_wrappers":0,"examples":[]}
    filtered_docs=[]
    for i,doc in enumerate(new_docs):
        if i in wrapper_matches:
            subject_stats["verified_detail_wrappers"]+=1
            totals["duplicate"]+=1
            record_document_trace(doc,"subject_deduplication","verified_detail_wrapper",
                "Trang danh mục không số hiệu cùng trích yếu với PDF gốc xác minh từ chính trang đó.",wrapper_matches[i])
            continue
        match=subject_index.match(doc)
        if match:
            subject_stats[match["status"]]+=1
            record_document_trace(doc,"subject_deduplication",match["status"],
                "Trích yếu tương đồng; đối chiếu số hiệu, cơ quan và ngày ban hành.",match)
            if len(subject_stats["examples"])<30:
                subject_stats["examples"].append({"doc_number":doc.get("doc_number",""),
                    "link":doc.get("source_url") or doc.get("link",""),**match})
            if match["status"]=="confirmed":
                totals["duplicate"]+=1
                continue
        filtered_docs.append(doc)
        subject_index.add(doc)
    new_docs=filtered_docs
    print("[SUBJECT-DEDUP] "+json.dumps({k:v for k,v in subject_stats.items() if k!="examples"},ensure_ascii=False))
    stage_ledger.record("classification", input_count=totals["recognized"],
                        output_count=len(new_docs), rejected_count=totals["old"],
                        details={"recognized":totals["recognized"],"kept_after_filters":totals["kept"]})
    stage_ledger.record("deduplication", input_count=totals["kept"]+detail_stats["new"],
                        output_count=len(new_docs), rejected_count=totals["duplicate"],
                        details={"duplicates":totals["duplicate"],"unique_output":len(new_docs)})
    new_docs.sort(key=lambda d:(d["priority"],d["title"].casefold()))
    print(f"[RESULT] Thu thập {totals['items']} | Nhận diện {totals['recognized']} | Quá 60 ngày {totals['old']} | Chưa rõ ngày {totals['unknown_date']} | Trùng {totals['duplicate']} | Gửi mới {len(new_docs)} | Nguồn danh mục lỗi {source_audit['counts']['failed']} | Nguồn danh mục dùng dự phòng {source_audit['counts']['fallback_used']}")
    # Queue export and review work before marking documents as seen. This prevents
    # a crash between memory-write and export-queue-write from losing new records.
    review_docs=[d for d in review_docs if not is_personal_or_one_off_document(d.get("title",""),d.get("doc_type",""),d.get("doc_number",""))]
    review_total=enqueue_review_documents(review_docs) if review_docs else len(load_review_queue())
    export_payload={"new_docs":new_docs,"source_status":source_status,"review_docs":review_docs,
                    "review_updates":review_updates}
    if new_docs or source_status or review_docs or review_updates:
        from scanner.export_lane import enqueue_scan_exports
        enqueue_scan_exports(export_payload)
    # Reconcile historical, verified records against the actual visible table.
    # Never overwrite the normal queue or clear it on a failed readback.
    if WEB_APP_URL and profile=="priority":
        try:
            from scanner.delivery_reconciliation import reconcile
            repair_docs=reconcile(state,pdf_queue=pdf_queue)
            queued={d.get("identity") for p in load_sheets_export_queue() for d in p.get("new_docs",[])}
            repair_docs=[d for d in repair_docs if d["identity"] not in queued]
            if repair_docs:
                enqueue_sheets_export({"new_docs":repair_docs,"source_status":[],"review_docs":[],"review_updates":[]})
        except Exception as exc:
            print(f"[DELIVERY-AUDIT] Chưa đối soát được; giữ nguyên dữ liệu ({type(exc).__name__}).")
    saved=fast_delivery.stats['added']
    delivery_receipts=empty_delivery_receipts()
    accumulate_delivery_receipts(delivery_receipts,fast_delivery.stats)
    review_saved=early_review_saved
    review_updated=0
    pending_exports=load_sheets_export_queue()
    delivery_snapshot=list(pending_exports)
    receiver_health=fast_delivery.receiver
    acknowledged_packages=0
    if WEB_APP_URL and pending_exports:
        try:
            receiver_health=receiver_health or check_receiver_version()
            from scanner.export_lane import drain_fresh, legacy_request_timeout
            fresh_result=drain_fresh(state,receiver_health,deadline=time.monotonic()+60,max_batches=6)
            saved+=fresh_result["added"]
            accumulate_delivery_receipts(delivery_receipts,fresh_result)
            review_saved+=fresh_result["review_added"]
            review_updated+=fresh_result["review_updated"]
            # Reload after ID-based acknowledgements. Keep legacy packages FIFO;
            # the scan's metadata must not overwrite newer status out of order.
            pending_exports=load_sheets_export_queue()
            # Preserve the historic personal-document filter on the retry lane.
            for payload in pending_exports:
                for key in ("new_docs","review_docs"):
                    kept=[]
                    for doc in payload.get(key,[]):
                        if is_personal_or_one_off_document(doc.get("title",""),doc.get("doc_type",""),doc.get("doc_number","")):
                            record_document_trace(doc,"classification","excluded_by_filter","Hồ sơ cá biệt trong gói chờ gửi cũ.")
                            update_review_document(doc.get("source_url") or doc.get("link",""),{"status":"excluded_by_filter","verification_status":"excluded_by_filter"})
                        else:
                            kept.append(doc)
                    payload[key]=kept
            legacy_deadline=time.monotonic()+(60 if profile=="priority" else 90)
            for payload in pending_exports:
                remaining=legacy_deadline-time.monotonic()
                if remaining<2:
                    break
                export_result=save_results_in_batches(
                    payload.get("new_docs",[]),payload.get("source_status",[]),SAVE_BATCH_SIZE,
                    payload.get("review_docs",[]),payload.get("review_updates",[]),receiver=receiver_health,
                    request_timeout=legacy_request_timeout(payload,remaining),request_attempts=1,
                    refresh_radar=payload.get("refresh_radar")
                )
                # Checkpoint after EACH explicit receiver receipt. A failure
                # in a later package must not requeue all earlier deliveries.
                acknowledge_sheets_exports(state,[payload],prefix_count=1)
                acknowledged_packages+=1
                saved+=export_result["added"]
                review_saved+=export_result["review_added"]
                review_updated+=export_result.get("review_updated",0)
                accumulate_delivery_receipts(delivery_receipts,export_result)
                for doc in payload.get("new_docs",[]):
                    record_document_trace(doc,"delivery","sheets_acknowledged","Apps Script xác nhận lưu gói dữ liệu.")
                for doc in payload.get("review_docs",[]):
                    record_document_trace(doc,"delivery","date_review_queue_acknowledged","Apps Script xác nhận tiếp nhận hồ sơ chờ xác minh ngày.")
            print(f"[SHEETS] Đã xác nhận {acknowledged_packages} gói FIFO và {fresh_result['confirmed']} gói nhanh: "
                  f"{saved} văn bản mới, {review_saved} hồ sơ xác minh ngày mới, "
                  f"{review_updated} hồ sơ cũ cập nhật trạng thái.")
        except Exception as exc:
            for payload in pending_exports[acknowledged_packages:]:
                for doc in payload.get("new_docs",[]):
                    record_document_trace(doc,"delivery","delivery_retry",
                                          f"Chưa nhận được xác nhận lưu; giữ hàng đợi để thử lại: {type(exc).__name__}.")
                for doc in payload.get("review_docs",[]):
                    record_document_trace(doc,"delivery","delivery_retry",
                                          f"Chưa nhận được xác nhận lưu hồ sơ chờ ngày; giữ hàng đợi để thử lại: {type(exc).__name__}.")
            print(f"[SHEETS] Chưa xuất được dữ liệu; đã giữ hàng đợi trên GitHub để thử lại: {type(exc).__name__}: {exc}")
    else:
        print(f"[SHEETS] Bỏ qua xuất dữ liệu; hàng đợi GitHub còn {len(pending_exports)} gói.")
    flush_document_trace()
    # Independent quotas: newly discovered files are checked first, then bounded backlog.
    # Keep a single writer so PDF completion cannot race normal Sheet delivery.
    from scanner.pdf_completion import process_pdf_lanes, eligible_ready_delivery
    pdf_stats=process_pdf_lanes(pdf_queue,state,profile,started,receiver_health) if WEB_APP_URL else {"checked":0,"delivered":0,"pending":len(pdf_queue.get("items",{}))}
    print("[PDF-COMPLETION] "+json.dumps(pdf_stats,ensure_ascii=False))
    if WEB_APP_URL and ((receiver_health or {}).get("pdf_backlog_snapshot")==1 or pdf_stats.get("pdf_backlog_snapshot")==1):
        try:
            from scanner.pdf_backlog_report import publish_snapshot
            publish_snapshot(pdf_queue,{"pdf_backlog_snapshot":1})
        except Exception as exc:
            print(f"[PDF-BACKLOG] Chưa cập nhật bảng theo dõi: {type(exc).__name__}")
    if WEB_APP_URL:
        try:
            from scanner.sheets import _post
            report=_post({"action":"operations_summary","metrics":{"scanned":registry_scanned_count,"failed":source_audit["counts"]["failed"],"deferred":len(worker_deferred),"early":early_review_saved,"saved":saved,"review":review_saved,"pdf_pending":pdf_stats.get("pending",0),"pdf_ready":len(eligible_ready_delivery(pdf_queue)),"pdf_conflicts":pdf_stats.get("delivery_conflicts",0),"pdf_delivered":pdf_stats.get("delivered",0),"export_pending":len(load_sheets_export_queue()),**delivery_receipts}},timeout=12,attempts=1)
            print("[OPERATIONS-SUMMARY] "+str(report.get("status","unknown")))
        except Exception as exc:
            print(f"[OPERATIONS-SUMMARY] Chưa xác nhận bảng tổng quan ({type(exc).__name__}); không ảnh hưởng đồng bộ chính.")
    delivery_inputs=fast_delivery.stats["acknowledged"]+sum(len(payload.get("new_docs",[])) for payload in delivery_snapshot)
    review_update_inputs=sum(len(payload.get("review_updates",[])) for payload in delivery_snapshot)
    # A retry acknowledged as already visible is successful delivery, not
    # rejection. Archive and alias receipts remain separately identifiable.
    print("[DELIVERY-RECEIPT-METRICS] "+json.dumps({"added":saved,**delivery_receipts},ensure_ascii=False))
    delivery_outputs=delivery_receipts["acknowledged_docs"]+review_updated
    stage_ledger.record("delivery", input_count=delivery_inputs+review_update_inputs,
                        output_count=delivery_outputs,
                        rejected_count=max(0,delivery_inputs+review_update_inputs-delivery_outputs),
                        error_count=len(load_sheets_export_queue()),
                        details={"confirmed_new_documents":saved,"confirmed_fast_documents":fast_delivery.stats["acknowledged"],"confirmed_review_records":review_saved,
                                 "confirmed_review_updates":review_updated,
                                 "delivery_receipts":delivery_receipts,
                                 "pending_export_packages":len(load_sheets_export_queue()),
                                 "sheets_configured":bool(WEB_APP_URL)})
    source_counts = summarize_source_counts(
        registry_scanned_count, registry_deferred_count,
        supplemental_lookup_sources=max(0, len(sources) - registry_scanned_count),
    )
    registry_quality_totals = dict(totals)
    registry_quality_totals["failed"] = source_audit["counts"]["failed"]
    registry_quality_totals["fallback_sources"] = source_audit["counts"]["fallback_used"]
    quality_warnings=build_quality_warnings(
        totals=registry_quality_totals, source_count=registry_scanned_count,
        discovered_added=discovered_added,
        discovery_activated=discovery_activated,
        detail_stats=detail_stats,
    )
    if totals["unverified_issuer"]:
        quality_warnings.append(f"{totals['unverified_issuer']} công văn có số hiệu địa phương nhưng chưa xác minh cơ quan ban hành; giữ hậu kiểm.")
    if detail_stats["isolated_errors"]:
        quality_warnings.append(f"{detail_stats['isolated_errors']} hồ sơ xác minh gặp lỗi riêng lẻ; đã cách ly, giữ lại để thử lại và tiếp tục đồng bộ các hồ sơ khác.")
    if source_audit["counts"]["coverage_warnings"]:
        quality_warnings.append(f"{source_audit['counts']['coverage_warnings']} nguồn cần đối chiếu độ đầy đủ (0 mục, lỗi bổ sung hoặc tệp chưa xác minh).")
    if source_audit["counts"]["attachments_pending"]:
        quality_warnings.append(f"{source_audit['counts']['attachments_pending']} mục tệp chưa xác minh; không đồng nghĩa nguồn bị chặn.")
    source_quality=summarize_source_quality(quality_history,source_audit,window=10)
    attempted_urls={r.get("url") for r in source_audit["sources"] if not r["status"].startswith("deferred_")}
    empty_streaks=[m for url,m in source_quality.items() if url in attempted_urls and m["consecutive_empty"]>=3]
    if empty_streaks:
        quality_warnings.append(f"{len(empty_streaks)} nguồn trả về 0 mục trong ít nhất 3 lần truy cập liên tiếp; cần kiểm tra độ bao phủ.")
    if collection_budget_deferred:
        quality_warnings.append(f"{collection_budget_deferred} nguồn chưa quét vì ngân sách thời gian; ưu tiên ở lượt cùng nhóm tiếp theo.")
    if host_transport_deferred:
        quality_warnings.append(f"{len(host_transport_deferred)} nguồn hoãn trong lượt do lỗi kết nối cùng máy chủ; thử lại lượt cùng nhóm tiếp theo, không đánh dấu nguồn đã quét.")
    if school_archive_deferred:
        quality_warnings.append(f"{len(school_archive_deferred)} trang danh mục Pháp chế TP.HCM được xoay vòng; chưa quét trong lượt, không kết luận nguồn đã phục hồi.")
    if supplemental_deferred:
        quality_warnings.append("Công việc bổ sung hoãn để bảo vệ thời gian đồng bộ: "+", ".join(sorted(supplemental_deferred)))
    recent_delivery=run_history[-2:]
    if (len(recent_delivery)>=2 and saved+pdf_stats.get("delivered",0)==0
            and all(row.get("new_to_sheets")==0 and row.get("pdf_completion",{}).get("delivered",0)==0 for row in recent_delivery)
            and pdf_stats.get("pending",0)>0):
        quality_warnings.append(f"3 lượt liên tiếp không có số thêm mới được phản hồi; còn {pdf_stats['pending']} hồ sơ chờ PDF. Đối chiếu biên nhận hiện diện, không kết luận nguồn không có văn bản hoặc chưa ghi.")
    if pdf_stats.get("delivery_conflicts",0):
        quality_warnings.append(f"{pdf_stats['delivery_conflicts']} PDF đã có bằng chứng nhưng xung đột dữ liệu Sheets; cần đối chiếu, không ghi đè tự động.")
    if not pdf_stats.get("receiver_compatible",False) and pdf_stats.get("pending",0)>0:
        quality_warnings.append("Chưa xác nhận Apps Script tương thích hoàn thiện PDF (yêu cầu 15.5 trở lên).")
    trace_summary=document_trace_counts()
    stage_ledger.record("quality_audit", input_count=len(stage_ledger.as_dict()),
                        output_count=len(stage_ledger.as_dict()),
                        details={"quality_warnings":quality_warnings,
                                 "document_trace":trace_summary},
                        status="completed_with_warnings" if quality_warnings else "completed")
    duration=round(time.monotonic()-started,2)
    failed_source_details=[]
    for i in range(registry_scanned_count):
        source,result=results_by_index[i]
        if primary_source_failed(result):
            failed_source_details.append({
                "name":source.get("name",""),
                "url":source.get("url",""),
                "status":result.get("status",""),
                "http_status":result.get("http_status"),
                "fallback_used":bool(result.get("fallback_used")),
                "feed_supplement_used":bool(result.get("feed_supplement_used")),
                "browser_attempted":bool(result.get("browser_attempted")),
                "browser_status":result.get("browser_status","not_reported"),
                "retrieval_method":result.get("retrieval_method","unknown"),
                "error":str(result.get("error",""))[:240],
            })
    owner_stats={}
    sitemap_by_source={}
    access_review=[]
    for source,result in results_by_index.values():
        if result.get("sitemap_metrics"):
            sitemap_by_source[source["url"]]=result["sitemap_metrics"]
        owner=source.get("owner_group") or source_route(source)
        row=owner_stats.setdefault(owner,{"sources":0,"items":0,"failed":0,"empty":0,"headers_verified":0})
        row["sources"]+=1
        row["items"]+=len(result.get("items",[]))
        row["failed"]+=int(primary_source_failed(result))
        row["empty"]+=int(not result.get("items") and not primary_source_failed(result))
        row["headers_verified"]+=int(result.get("header_verified_count",0))
        access_review.extend({**entry,"source":source.get("name","")} for entry in result.get("access_review",[]))
    probe_results=[result for _source,result in results_by_index.values() if result.get("repeated_connect_probe")]
    connect_probe_metrics={"sources":len(probe_results),
        "primary_access_ok":sum(bool(result.get("primary_access_ok")) for result in probe_results),
        "fallback_used":sum(bool(result.get("fallback_used")) for result in probe_results),
        "duration_seconds":round(sum(float(result.get("duration",0) or 0) for result in probe_results),2)}
    print("[CONNECT-PROBE-METRICS] "+json.dumps(connect_probe_metrics,ensure_ascii=False))
    print("[ADMIN-HEALTH] "+json.dumps(owner_stats,ensure_ascii=False))
    print("[FAST-DELIVERY-METRICS] "+json.dumps(fast_delivery.stats,ensure_ascii=False))
    from scanner.fast_lane import observed_reference_coverage
    reference_coverage=observed_reference_coverage(results_by_index,state,load_review_queue(),pdf_queue,load_sheets_export_queue())
    print("[REFERENCE-COVERAGE] "+json.dumps(reference_coverage,ensure_ascii=False))
    summary={"started_at":started_at,"finished_at":utc_now(),"scan_profile":profile,
             "trigger":os.getenv("SCAN_TRIGGER",os.getenv("GITHUB_EVENT_NAME","manual")),
             "run_id":os.getenv("GITHUB_RUN_ID",""),"run_attempt":os.getenv("GITHUB_RUN_ATTEMPT",""),
             "sources":source_counts["scanned_registry_sources"],
             "registered_sources":source_counts["registered_sources"],
             "supplemental_lookup_sources":source_counts["supplemental_lookup_sources"],
             "retrieval_tasks":source_counts["retrieval_tasks"],
             "successful_sources":source_audit["counts"]["accessible_with_items"]+source_audit["counts"]["accessible_no_items"],
             "failed_source_details":failed_source_details,"source_outcome_audit":source_audit,
             "administrative_source_audit":owner_stats,"access_review":access_review[:100],
             "sitemap_by_source":sitemap_by_source,
             "empty_recovery_selected":retry_empty,"empty_streak_sources_in_run":len(empty_streaks),
             "source_quality_top_warnings":[{"url":u,**m} for u,m in sorted(source_quality.items(),key=lambda pair:(-pair[1]["consecutive_empty"],pair[1]["reachability_percent"],-pair[1]["mean_duration_seconds"]))[:30]],
             "provincial_recovery":provincial_recovery,
             "collected":totals["items"],"recognized":totals["recognized"],
             "older_than_60_days":totals["old"],"unknown_date":totals["unknown_date"],"unverified_issuer":totals["unverified_issuer"],"duplicates":totals["duplicate"],
             "subject_deduplication":subject_stats,"pdf_completion":pdf_stats,
             "fast_delivery":fast_delivery.stats,"dispatch_review_discovered":dispatch_discovered,"observed_reference_coverage":reference_coverage,
             "new_to_sheets":saved,"delivery_receipts":delivery_receipts,"review_to_sheets":review_saved,"review_updates_to_sheets":review_updated,
             "pending_sheets_exports":len(load_sheets_export_queue()),"review_queue_total":review_total,"source_retry_queue_pending":len(pending_source_retries(limit=10000)),
             "source_retries_deferred":len(deferred_sources)-len(budget_deferred_urls)-len(worker_deferred),
             "worker_coverage_deferred":len(worker_deferred),"worker_observation_metrics":worker_metrics,"early_review_to_sheets":early_review_saved,
             "budget_deferred_urls":budget_deferred_urls,"budget_deferred_count":len(budget_deferred_urls),
             "collection_budget_deferred_count":collection_budget_deferred,"host_transport_deferred_count":len(host_transport_deferred),
             "connect_probe_metrics":connect_probe_metrics,
             "school_archive_deferred_count":len(school_archive_deferred),
             "supplemental_deferred":sorted(supplemental_deferred),
             "failed_sources":source_audit["counts"]["failed"],
             "fallback_sources":source_audit["counts"]["fallback_used"],"feed_supplements":totals["feed_supplements"],
             "relationship_candidates":len(relation_rows),"relationship_matched_in_scan_index":relation_matched,
             "relationship_ambiguous":relation_ambiguous,
             "sequence_review_signals":sequence_review_stats,"sequence_window":WINDOW,
             "gap_audit_candidates":gap_audit_stats["candidates"],"gap_audit_queried":gap_audit_stats["queried"],
             "gap_audit_found":gap_audit_stats["found"],"gap_audit_no_result":gap_audit_stats["no_result"],
             "gap_audit_errors":gap_audit_stats["errors"],"gap_audit_deferred":gap_audit_stats["deferred"],"secondary_search":secondary_search.metrics(),"gap_audit_references":gap_audit_stats["references"],
             "quality_warnings":quality_warnings,"document_trace":trace_summary,
             "discovered_source_candidates_added":discovered_added,
             "discovered_sources_checked":discovery_checked,
             "discovered_sources_activated":discovery_activated,
             "discovered_sources_pending":len(pending_candidates(limit=500)),
             "duration_seconds":duration,"pipeline_stages":stage_ledger.as_dict()}
    append_history(summary)
    report=["## Kết quả quét Trạm Tin Tức",f"- Profile: **{profile}**",
             f"- Trigger: **{os.getenv('SCAN_TRIGGER',os.getenv('GITHUB_EVENT_NAME','manual'))}**",
             f"- Run ID: **{os.getenv('GITHUB_RUN_ID','local')}**",
             f"- Bắt đầu: **{started_at}**",f"- Hoàn tất: **{utc_now()}**",
              f"- Nguồn trong danh mục: **{source_counts['registered_sources']}**",
              f"- Nguồn danh mục được quét lượt này: **{source_counts['scanned_registry_sources']}**",
              f"- Nguồn hoãn theo lịch thử lại: **{len(deferred_sources)-len(budget_deferred_urls)-len(worker_deferred)}**",
              f"- Nguồn đã được bộ phụ trách quét gần đây: **{len(worker_deferred)}**",
              f"- Hồ sơ thông báo sớm đã được Sheets xác nhận: **{early_review_saved}**",
              f"- Nguồn hoãn do ngân sách thời gian: **{collection_budget_deferred}**",
              f"- Nguồn hoãn do lỗi kết nối cùng máy chủ: **{len(host_transport_deferred)}**",
              f"- Lượt tra cứu bổ sung theo số hiệu/dẫn chiếu: **{source_counts['supplemental_lookup_sources']}**",
            f"- Tổng mục thu thập: **{totals['items']}**",f"- Nhận diện văn bản: **{totals['recognized']}**",
            f"- Loại do quá 60 ngày: **{totals['old']}**",f"- Chuyển sang danh sách cần xác minh ngày: **{totals['unknown_date']}**",
            f"- Loại do trùng: **{totals['duplicate']}**",f"- Văn bản mới được Google Sheets xác nhận: **{saved}**",
             f"- Hồ sơ xác minh ngày mới được Google Sheets xác nhận: **{review_saved}**",
             f"- Hồ sơ chờ ngày cũ đã cập nhật trạng thái: **{review_updated}**",
             f"- Gói chờ xuất sang Sheets trên GitHub: **{len(load_sheets_export_queue())}**",
             f"- Hồ sơ chờ xác minh ngày trên GitHub: **{review_total}**",
            f"- Nguồn đang chờ quét bù: **{len(pending_source_retries(limit=10000))}**",
            f"- Tổng nguồn tạm hoãn: **{len(deferred_sources)}**",
            f"- Bộ nhớ GitHub: **{len(state['documents'])} văn bản**",
            f"- Nguồn danh mục lỗi: **{source_audit['counts']['failed']}/{source_counts['scanned_registry_sources']}**",
            f"- Nguồn danh mục có dùng dự phòng: **{source_audit['counts']['fallback_used']}**",
            f"- Nguồn mới phát hiện: **{discovered_added}**",
            f"- Nguồn mới đã kiểm tra: **{discovery_checked}**",
            f"- Nguồn mới được kích hoạt cho lượt sau: **{discovery_activated}**",
            f"- Nguồn mới còn chờ kiểm tra: **{len(pending_candidates(limit=500))}**",
            f"- Quan hệ văn bản địa phương đã ghi nhận: **{len(relation_rows)}**",
            f"- Dẫn chiếu tìm thấy trong kho quét: **{relation_matched}**",
            f"- Dẫn chiếu có nhiều văn bản trùng số hiệu: **{relation_ambiguous}**",
            f"- Thời gian: **{duration} giây**","",
            "| Nguồn | Mục thu thập | Văn bản nhận diện | Trạng thái |","|---|---:|---:|---|"]
    if access_review:
        report.extend(["","### Tệp cần xác minh truy cập (không đồng nghĩa bị chặn)"])
        for entry in access_review[:30]:
            report.append(f"- {entry.get('title','')} | {entry.get('status','')} | {entry.get('error','')} | {entry.get('url','')}")
    if failed_source_details:
        report.extend(["","### Chi tiết nguồn lỗi"])
        for failure in failed_source_details:
            report.append(
                f"- {failure['name']} | {failure['status']} | HTTP {failure['http_status']} | {failure['error'][:160]}"
            )
    for i in range(len(sources)):
        s,r=results_by_index[i]; report.append(f"| {s.get('name','')[:50]} | {len(r['items'])} | {recognized_by_source[i]} | {r['status']} |")
    if quality_warnings:
        report.extend(["","### Cảnh báo chất lượng dữ liệu"])
        report.extend([f"- {warning}" for warning in quality_warnings])
    if sitemap_by_source:
        report.extend(["","### Sitemap theo từng nguồn","| Nguồn | URL mới | Lỗi |","|---|---:|---:|"])
        for url,m in sorted(sitemap_by_source.items()):
            report.append(f"| {url} | {m.get('leads',0)} | {m.get('errors',0)} |")
    if catalog is not None:
        from scanner.session_watch import law_status_report
        report.extend(law_status_report(entries,state,load_review_queue(),catalog["year"]))
    append_step_summary(report)
    print(f"[DONE] Hoàn tất xử lý trong {duration} giây.")
    for warning in quality_warnings:
        print(f"[DATA-QUALITY-WARNING] {warning}")

    # A scan is not successful merely because Python reached the end:
    # require at least one source to respond and every queued Sheets export
    # to be acknowledged before GitHub Actions can mark the job green.
    pending_export_count = len(load_sheets_export_queue())
    health_errors = validate_run_outcome(
        total_sources=registry_scanned_count,
        failed_sources=source_audit["counts"]["failed"],
        pending_exports=pending_export_count,
        sheets_configured=bool(WEB_APP_URL),
    )
    health_errors.extend(stage_ledger.validate(required_stages=[
        "source_registry",
        "source_collection",
        "date_verification",
        "classification",
        "deduplication",
        "delivery",
        "quality_audit",
    ]))
    if health_errors:
        for message in health_errors:
            print(f"[RUN-HEALTH-ERROR] {message}", file=sys.stderr)
        raise RuntimeError("Lượt quét chưa đạt điều kiện thành công: " + "; ".join(health_errors))
    if budget_deferred_urls:
        print("[RUN-EXECUTION-HEALTH] Đã đồng bộ phần quét hoàn thành; còn nguồn hoãn vì ngân sách, xoay vòng danh mục hoặc lỗi kết nối cùng máy chủ, không phải lượt quét đầy đủ.")
    else:
        print("[RUN-EXECUTION-HEALTH] Quét đã hoàn tất và các gói đồng bộ được Google Sheets xác nhận; chất lượng dữ liệu được đánh giá riêng bằng các cảnh báo phía trên.")

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print(f"[FATAL] {type(exc).__name__}: {exc}",file=sys.stderr); raise
