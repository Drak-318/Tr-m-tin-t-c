"""Local read-only diagnostics. No scanner imports or network access."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"


def read(name):
    path = DATA / (name + ".json")
    if path.is_symlink() or path.resolve().parent != DATA.resolve():
        raise ValueError("Unexpected data path")
    return json.loads(path.read_text(encoding="utf-8"))


def scan_health() -> dict:
    """Recent scan counters in file order, without document content."""
    history = read("scan_history")
    keys = ("run_id", "started_at", "finished_at", "scan_profile", "sources",
            "collected", "recognized", "unknown_date", "duplicates", "new_to_sheets")
    return {"runs": [{k: row[k] for k in keys if isinstance(row.get(k), (int, str))}
                     for row in history[-5:]]}


def delivery_health() -> dict:
    """Queue sizes and receipt count. Missing files never count as zero."""
    result = {}
    for name in ("review_queue", "pdf_completion_queue", "sheets_export_queue", "seen_documents"):
        try:
            rows = read(name)["documents" if name == "seen_documents" else "items"]
            if not isinstance(rows, (dict, list)):
                raise TypeError
            result[name] = len(rows)
            if name == "seen_documents":
                result["receipts"] = sum(bool(row.get("sheets_receipt")) for row in rows.values())
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            result[name] = "unavailable"
    return result


def source_health(domain: str = "") -> dict:
    """Latest observed source faults by name and host, without query strings."""
    from urllib.parse import urlsplit
    history=read("scan_history")
    seen=set()
    faults=[]
    for run in reversed(history[-10:]):
        for row in run.get("source_outcome_audit",{}).get("sources",[]):
            url=row.get("url","")
            host=urlsplit(url).hostname or ""
            if url in seen or domain.lower() not in host or row.get("status","").startswith("deferred"):
                continue
            seen.add(url)
            if row.get("status") in ("failed","accessible_no_items") or row.get("coverage_warning"):
                faults.append(dict(host=host, name=row.get("name","")[:100],run=run.get("run_id"),
                                   status=row.get("status"),http=row.get("http_status"),
                                   browser=row.get("browser_status"),count=row.get("item_count")))
    return {"observed":len(seen),"issues":faults}


def trace_document(number: str) -> dict:
    """Trace an exact number. Multiple agencies remain separate."""
    import re
    def key(v):
        return re.sub(r"\s+","",str(v)).upper()
    target=key(number)
    if not target or len(target)>90:
        raise ValueError("Invalid document number")
    hits=[]
    unavailable=[]
    for name in ("seen_documents","review_queue","pdf_completion_queue","sheets_export_queue"):
        try:
            rows=read(name)["documents" if name=="seen_documents" else "items"]
            entries=((None,d) for package in rows for d in package.get("new_docs",[])) if name=="sheets_export_queue" else rows.items()
            for ref,row in entries:
                if key(row.get("doc_number") or ref)==target:
                    hits.append(dict(stage=name,agency=row.get("agency"),status=row.get("status"),
                                     date=row.get("document_date") or row.get("issue_date"),
                                     basis=row.get("date_basis"),receipt=bool(row.get("sheets_receipt"))))
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            unavailable.append(name)
    return {"matches":hits,"unavailable":unavailable}


def duplicate_candidates(title: str, agency: str, number: str) -> dict:
    """Review only. Similarity never suppresses delivery."""
    from rapidfuzz.fuzz import ratio
    clean=lambda v: " ".join(str(v or "").casefold().split())
    if not all(map(clean,(title,agency,number))):
        raise ValueError("Title, issuer and number required")
    matches=[]
    for row in read("seen_documents")["documents"].values():
        if clean(row.get("agency"))!=clean(agency) or clean(row.get("doc_number"))!=clean(number):
            continue
        score=ratio(clean(title)[:500],clean(row.get("title"))[:500])
        matches.append(dict(score=round(score,1),date=row.get("document_date"),receipt=bool(row.get("sheets_receipt"))))
    return {"review_only":True,"candidates":sorted(matches,key=lambda r:-r["score"])[:15]}


def coverage_report() -> dict:
    """Dated multi-publisher sample and unresolved references, not global recall."""
    return {"interpretation":"Observed sample only. Exact receipts are historical recorded ACKs, not live Sheet readback. Legacy in_acknowledged_memory may include rows without exact receipts; accounted includes pending. Neither proves web-wide recall.",
            "reports":[dict(run=r.get("run_id"),finished_at=r.get("finished_at"),coverage=r.get("observed_reference_coverage"))
                       for r in read("scan_history")[-5:]]}


if __name__ == "__main__":
    from mcp.server.fastmcp import FastMCP
    server = FastMCP("TramTinTuc")
    server.tool()(scan_health)
    server.tool()(delivery_health)
    for func in (source_health,trace_document,duplicate_candidates,coverage_report):
        server.tool()(func)
    server.run(transport="stdio")
