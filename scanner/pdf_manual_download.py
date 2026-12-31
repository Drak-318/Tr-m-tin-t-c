"""Public browser-download evidence is not an automatically deliverable PDF.

The registry records independently downloaded original bytes and a human-facing
download page, never a guessed API endpoint, authenticated URL or receiver
receipt. Keep the original pending until direct first-page proof is available.
"""
from datetime import date, datetime, timezone, timedelta
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from .normalizer import issuer_from_document_number
from .date_verifier import VIETNAM_TZ

CATALOGUE_DOWNLOAD=re.compile(
    r"/van-ban/chi-tiet/[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")

def load_manual_download_audits():
    path=Path(__file__).resolve().parents[1]/"pdf_manual_download_audits.json"
    try:
        data=json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):
        return {}

def reviewed_download(ref,row,audits,now=None):
    """Validate only the exact unresolved reference; never promote to ready."""
    a=audits.get(ref)
    if (not isinstance(a,dict) or row.get("status")!="pending" or row.get("doc_number")!=ref
            or any(row.get(k) for k in ("proof","receipt_status","delivery_error","resolution"))
            or a.get("doc_number")!=ref or not issuer_from_document_number(ref)
            or a.get("agency")!=issuer_from_document_number(ref)
            or a.get("verification")!="public_download_button_visual_first_page"
            or a.get("discovered_from")!="https://portal.moj.gov.vn/"
            or a.get("direct_pdf_url") is not None
            or a.get("direct_http_status")!=403
            or not re.fullmatch(r"[a-f0-9]{64}",str(a.get("sha256","")))
            or not str(a.get("file_name","")).lower().endswith(".pdf")
            or not str(a.get("subject","")).strip()
            or type(a.get("pages")) is not int or a["pages"]<2
            or type(a.get("size_bytes")) is not int or not 10000<a["size_bytes"]<=32*1024*1024):
        return {}
    try:
        page=urlsplit(a["download_page"])
        if (page.scheme!="https" or page.netloc!="vbpl.vn" or page.fragment
                or page.query!="tabs=tai-ve" or not CATALOGUE_DOWNLOAD.fullmatch(page.path)):
            return {}
        today=(now or datetime.now(timezone.utc)).astimezone(VIETNAM_TZ).date()
        issue=date.fromisoformat(a["issue_date"])
        checked=date.fromisoformat(a["checked_at"])
        if not (timedelta(0)<=today-issue<=timedelta(days=60)
                and issue<=checked and timedelta(0)<=today-checked<=timedelta(days=7)):
            return {}
    except (TypeError,ValueError,KeyError):
        return {}
    return a
