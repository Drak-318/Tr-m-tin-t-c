"""Specialist service for legal-document date parsing and provenance.

This module owns date interpretation only. It never substitutes scan time for
an issuance/publication date and keeps the date basis explicit.
"""
import re
from datetime import datetime

def parse_date(value):
    if not value: return None
    s=str(value).strip()
    for fmt in ("%Y-%m-%d","%d/%m/%Y","%d-%m-%Y","%Y-%m-%dT%H:%M:%S%z","%Y-%m-%dT%H:%M:%S","%a, %d %b %Y %H:%M:%S %z"):
        try: return datetime.strptime(s[:35],fmt).replace(tzinfo=None)
        except (ValueError,TypeError): pass
    m=re.search(r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?!\d)",s)
    if m:
        try: return datetime(int(m.group(3)),int(m.group(2)),int(m.group(1)))
        except ValueError: pass
    return None

def extract_issue_date(title):
    m=re.search(r"\b(?:ngày|ngay)\s*(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b",title,re.I)
    return parse_date("/".join(m.groups())) if m else None

def _clean_title(value):
    """Normalize whitespace locally to keep this specialist independent."""
    return re.sub(r"\s+", " ", str(value or "")).strip()


def resolve_document_date(title, source_date=None, issue_date=None):
    """Prefer an explicit issuance-date field, then title evidence, then source publication."""
    explicit_issue_date = parse_date(issue_date)
    if explicit_issue_date:
        return explicit_issue_date, "issue_date"
    issue_date_from_title = extract_issue_date(_clean_title(title))
    if issue_date_from_title:
        return issue_date_from_title, "issue_date"
    posted_date = parse_date(source_date)
    if posted_date:
        return posted_date, "source_posted_date"
    return None, "unknown"

def has_document_date(title,published_date=None,issue_date=None):
    """True only when an issuance date or source publication date is available."""
    return bool(parse_date(issue_date) or extract_issue_date(_clean_title(title)) or parse_date(published_date))
