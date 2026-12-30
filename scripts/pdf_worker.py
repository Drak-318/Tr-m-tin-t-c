"""Verify an isolated snapshot. Only the serialized publisher touches shared state."""
import json, sys, time
from pathlib import Path
from scanner.pdf_completion import load_queue, save_queue, process_queue, triage_pdf_backlog

def verification_changes(before,after,now=None):
    """Transport newly verified proof, never an isolated terminal decision.

    process_queue may discover an older original and classify it in the
    isolated checkout. Dropping its change loses the verified bytes/attempt
    and makes the next worker search again. Stage that exact proof as ready;
    the serialized publisher must apply its own age/conflict triage before
    any delivery. Date-only exclusions and alias resolutions are not staged.
    """
    from datetime import datetime,timezone
    from copy import deepcopy
    from scanner.pdf_completion import verified_old_pdf,HISTORICAL_PDF_TRIAGE_REASON
    now=now or datetime.now(timezone.utc)
    changes={}
    for ref,row in after.items():
        prior=before.get(ref)
        if not prior or prior.get("status")!="pending" or row==prior:
            continue
        if row.get("status") in ("pending","ready"):
            changes[ref]=[prior,row]
        elif (row.get("status")=="excluded_old" and row.get("doc_number")==ref
                and row.get("triage_reason")==HISTORICAL_PDF_TRIAGE_REASON
                and verified_old_pdf(ref,row,now)):
            staged=deepcopy(row)
            staged["status"]="ready"
            # Recompute terminal reason and any newly discovered distinct
            # reference in the shared queue instead of publishing stale decisions.
            for field in ("triage_reason","conflicting_new_reference"):
                if field in prior:
                    staged[field]=prior[field]
                else:
                    staged.pop(field,None)
            changes[ref]=[prior,staged]
    return changes


def merge(queue, changes):
    accepted=0
    stamps={"updated_at","last_discovered_at"}
    def evidence(record):
        return {k:v for k,v in record.items() if k not in stamps}
    for ref, (before, after) in changes.items():
        current=queue["items"].get(ref)
        if not current or before.get("status")!="pending" or after.get("status") not in ("ready","pending"):
            continue
        if evidence(current)!=evidence(before):
            continue
        merged=dict(after)
        for key in stamps:
            if current.get(key) and current[key]>(merged.get(key) or ""):
                merged[key]=current[key]
        queue["items"][ref]=merged
        accepted+=1
    return accepted

def bounded_lookup(row,timeout=45):
    import subprocess
    result=subprocess.run([sys.executable,"-m","scripts.pdf_worker","one"],
        input=json.dumps(row),capture_output=True,text=True,timeout=timeout,check=True)
    updated,proof=json.loads(result.stdout)
    if updated.get("doc_number")!=row.get("doc_number"):
        raise ValueError("reference changed")
    row.update(updated)
    return proof

def deliver_ready(queue):
    from scanner.pdf_completion import eligible_ready_delivery, reconcile_consolidated_subjects, reconcile_audited_subjects
    from scanner.persistent_memory import load_state
    from scanner.document_trace import flush_document_trace
    # The publisher already owns the shared lock, even when there are no
    # eligible PDFs. Close audited subject misroutes without running a search.
    state=None
    if any(r.get("status")=="pending" for r in queue.get("subjects",{}).values()):
        state=load_state()
        closed=reconcile_consolidated_subjects(queue,state.get("documents",{}).values())
        closed+=reconcile_audited_subjects(queue)
        if closed:
            save_queue(queue)
            print("[PDF-SUBJECT-AUDIT] resolved",closed,"exact catalogue subjects")
    eligible=eligible_ready_delivery(queue)
    if not eligible:
        print("[PDF-PUBLISH] No eligible ready PDF")
        return
    stats=process_queue(queue,state if state is not None else load_state(),limit=0,delivery_limit=min(len(eligible),6),
                        deadline=time.monotonic()+45)
    flush_document_trace()
    print("[PDF-PUBLISH]",stats)
    return stats

def refresh_backlog_snapshot(queue,delivery_stats=None):
    """Reflect the latest serialized queue in Sheets even after triage-only runs.

    This publishes the dedicated backlog tab, not a partial operations summary
    that would overwrite unrelated scanner counters. The receiver must confirm
    the exact row count; snapshot failure never undoes a delivery receipt.
    """
    from scanner.pdf_backlog_report import publish_snapshot
    from scanner.sheets import check_receiver_version
    try:
        if delivery_stats is None:
            receiver=check_receiver_version("15.5",timeout=10)
        else:
            receiver={"pdf_backlog_snapshot":delivery_stats.get("pdf_backlog_snapshot",0)}
        saved=publish_snapshot(queue,receiver)
        print("[PDF-SNAPSHOT]", "confirmed" if saved else "receiver unsupported")
        return saved
    except Exception as exc:
        print("[PDF-SNAPSHOT] pending:",type(exc).__name__)
        return False

def main():
    if sys.argv[1]=="one":
        from contextlib import redirect_stdout
        from scanner.pdf_completion import find_pdf
        row=json.load(sys.stdin)
        with redirect_stdout(sys.stderr):
            proof=find_pdf(row)
        json.dump([row,proof],sys.stdout)
        return
    path=Path("changes.json")
    queue=load_queue()
    if sys.argv[1]=="deliver":
        stats=deliver_ready(queue)
        refresh_backlog_snapshot(queue,stats)
        return
    if sys.argv[1]=="verify":
        from copy import deepcopy
        before=deepcopy(queue["items"])
        queue["subjects"]={}
        stats=process_queue(queue,{},limit=12,delivery_limit=0,deadline=time.monotonic()+150,lane="backlog",verify_only=True,lookup=bounded_lookup)
        changes=verification_changes(before,queue["items"])
        path.write_text(json.dumps(changes))
        print("checked",stats["checked"],"changes",len(changes),"timeouts",sum(v.get("last_error")=="TimeoutExpired" for _,v in changes.values()),"ready",sum(v.get("status")=="ready" for _,v in changes.values()))
    else:
        changes=json.loads(path.read_text())
        count=merge(queue,changes)
        # Re-evaluate audited historical exclusions against the current queue
        # under the serialized publisher lock. Never publish a stale snapshot
        # as a terminal exclusion or drop a newly scheduled reference.
        triage=triage_pdf_backlog(queue)
        if count or triage["excluded_old"] or triage["number_conflict"]: save_queue(queue)
        print("accepted",count,"stale",len(changes)-count,"triage",triage)

if __name__=="__main__": main()
