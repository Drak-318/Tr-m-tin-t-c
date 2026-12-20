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


if __name__ == "__main__":
    from mcp.server.fastmcp import FastMCP
    server = FastMCP("TramTinTuc")
    server.tool()(scan_health)
    server.tool()(delivery_health)
    server.run(transport="stdio")
