"""Retry durable delivery without a full network collection pass."""
import time
import sys
from scanner.config import WEB_APP_URL
from scanner.sheets import check_receiver_version,save_results_in_batches
from scanner.persistent_memory import load_state,load_sheets_export_queue,acknowledge_sheets_exports,update_review_document
from scanner.normalizer import is_personal_or_one_off_document
from scanner.pdf_completion import load_queue,process_queue,eligible_ready_delivery,triage_pdf_backlog,save_queue
from scanner.document_trace import record_document_trace,flush_document_trace

def drain_urgent(state,pending,queue):
    """Send fresh documents first, then a small ready-PDF batch before scan.
    
    The existing priority job holds the shared scanner lock, so this is a
    bounded delivery-only checkpoint, not another network collection pass.
    """
    from scanner.export_lane import is_fresh_package,drain_fresh
    from scanner.pdf_backlog_report import publish_snapshot
    fresh=any(map(is_fresh_package,pending))
    due=eligible_ready_delivery(queue)
    if not (fresh or due):
        return
    deadline=time.monotonic()+60
    health=check_receiver_version(timeout=10)
    if fresh:
        stats=drain_fresh(state,health,deadline=min(deadline,time.monotonic()+25),max_batches=2)
        print("[URGENT-RETRY]",stats)
        # If new documents remain unacknowledged, preserve the priority scan
        # budget instead of spending it on older PDF upgrades.
        if any(map(is_fresh_package,load_sheets_export_queue())):
            flush_document_trace()
            return
    due=eligible_ready_delivery(queue)
    if due and deadline-time.monotonic()>=12:
        stats=process_queue(queue,state,limit=0,delivery_limit=min(4 if not fresh else 2,len(due)),
                            deadline=deadline,receiver_health=health)
        print("[URGENT-PDF-READY]",stats)
        # Do not leave a stale backlog tab after acknowledged delivery. The
        # regular scan will refresh it if this short readback fails.
        if stats.get("delivery_attempted") and deadline-time.monotonic()>=8:
            try:
                saved=publish_snapshot(queue,health,timeout=12)
                print("[URGENT-PDF-SNAPSHOT]", "confirmed" if saved else "receiver unsupported")
            except Exception as exc:
                print("[URGENT-PDF-SNAPSHOT] pending:",type(exc).__name__)
    flush_document_trace()


def main():
    if not WEB_APP_URL:raise RuntimeError("Receiver not configured")
    urgent="--urgent" in sys.argv
    quick=urgent or "--quick" in sys.argv
    state=load_state();pending=load_sheets_export_queue()
    queue=load_queue()
    if urgent:
        drain_urgent(state,pending,queue)
        return
    if quick and not pending and not eligible_ready_delivery(queue):return
    health=check_receiver_version(timeout=15 if quick else 25)
    deadline=time.monotonic()+(55 if quick else 180)
    from scanner.export_lane import drain_fresh
    drain_fresh(state,health,deadline=time.monotonic()+(25 if quick else 55),max_batches=2 if quick else 6)
    pending=load_sheets_export_queue()
    completed=0
    for payload in pending[:1 if quick else 6]:
        if time.monotonic()>=deadline:break
        for key in ("new_docs","review_docs"):
            kept=[]
            for doc in payload.get(key,[]):
                if is_personal_or_one_off_document(doc.get("title",""),doc.get("doc_type",""),doc.get("doc_number","")):
                    record_document_trace(doc,"classification","excluded_by_filter","Hồ sơ cá biệt trong gói chờ gửi cũ.")
                    update_review_document(doc.get("source_url") or doc.get("link",""),{"status":"excluded_by_filter","verification_status":"excluded_by_filter"})
                else:kept.append(doc)
            payload[key]=kept
        try:
            r=save_results_in_batches(payload.get("new_docs",[]),payload.get("source_status",[]),50,payload.get("review_docs",[]),payload.get("review_updates",[]),receiver=health,request_timeout=22 if quick else 90,request_attempts=1 if quick else 3,refresh_radar=payload.get("refresh_radar"))
            acknowledge_sheets_exports(state,[payload],prefix_count=1)
        except Exception as exc:
            print("[DELIVERY] Retained legacy package:",type(exc).__name__)
            break
        completed+=1
        print("[DELIVERY]",r)
    # Old PDF search must not consume the document-delivery time budget.
    if quick and time.monotonic()<deadline and eligible_ready_delivery(queue):
        stats=process_queue(queue,state,limit=0,delivery_limit=1,deadline=deadline,receiver_health=health)
        print("[PDF-READY]",stats)
    if not quick:
        from scripts.reviewed_files import deliver
        from scanner.catalog_recovery import recover_reported
        recover_reported(state,queue,health)
        deliver(state,queue,health)
        triage=triage_pdf_backlog(queue)
        if triage["excluded_old"] or triage["number_conflict"]:save_queue(queue)
        stats=process_queue(queue,state,limit=0,delivery_limit=8,deadline=time.monotonic()+120,receiver_health=health)
        print("[PDF]",stats)
        from scanner.pdf_backlog_report import publish_snapshot
        try:publish_snapshot(queue,health)
        except Exception as exc:print("[PDF-BACKLOG]",type(exc).__name__)
    flush_document_trace()
    print("[DELIVERY] confirmed packages:",completed,"remaining:",len(load_sheets_export_queue()))
if __name__=="__main__":main()
