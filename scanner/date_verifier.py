"""Specialist service for legal-document date parsing and provenance.

This module owns date interpretation only. It never substitutes scan time for
an issuance/publication date and keeps the date basis explicit.
"""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

def parse_date(value):
    if not value: return None
    s=str(value).strip()
    # ISO timestamps can include fractions and timezone offsets. Convert
    # timestamp dates to Vietnam time rather than dropping the offset.
    try:
        parsed=datetime.fromisoformat(s.replace("Z","+00:00"))
        return parsed.astimezone(VIETNAM_TZ).replace(tzinfo=None) if parsed.tzinfo else parsed
    except ValueError:
        pass
    dotted = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s)
    if dotted:
        try: return datetime(int(dotted[3]), int(dotted[2]), int(dotted[1]))
        except ValueError: return None
    natural=re.fullmatch(r"(?:ngày\s+)?(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})",s,re.I)
    if natural:
        try: return datetime(int(natural[3]),int(natural[2]),int(natural[1]))
        except ValueError: return None
    for fmt in ("%Y-%m-%d","%d/%m/%Y","%d-%m-%Y","%Y-%m-%dT%H:%M:%S%z","%Y-%m-%dT%H:%M:%S","%a, %d %b %Y %H:%M:%S %z"):
        try:
            parsed=datetime.strptime(s[:35],fmt)
            return parsed.astimezone(VIETNAM_TZ).replace(tzinfo=None) if parsed.tzinfo else parsed
        except (ValueError,TypeError): pass
    m=re.search(r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?!\d)",s)
    if m:
        try: return datetime(int(m.group(3)),int(m.group(2)),int(m.group(1)))
        except ValueError: pass
    return None

def extract_issue_date(title):
    """Extract a date stated as issuance, not an effective/application date."""
    text = _clean_title(title)
    text = re.sub(r"(?i)\b(ngày|ngay)\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})\b",
                  r"\1 \2/\3/\4", text)
    pattern = re.compile(r"\b(?:ngày|ngay)\s*(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", re.I)
    # A date directly following a legal reference belongs to that instrument.
    # E.g. "Thông tư 111/... quy định chi tiết ... Nghị định 88/... ngày
    # 28/3/2026" is not a March issuance of the circular. Compare against
    # the instrument's own leading number; no number means no date evidence.
    number = r"\d{1,7}\s*/\s*(?:20\d{2}\s*/\s*)?[A-ZĐƯƠĂÂÊÔ][A-ZĐƯƠĂÂÊÔ0-9-]*(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*"
    label = r"(?:Bộ luật|Luật|Nghị định|Thông tư|Nghị quyết(?: liên tịch)?|Quyết định|Chỉ thị|Công văn|Thông báo|Kế hoạch|Báo cáo|Hướng dẫn|Văn bản hợp nhất|Pháp lệnh|Công điện)"
    own = re.match(r"^\s*(?:" + label + r"\s+(?:số\s*[:：]?\s*)?)?(" + number + r")(?![\w/&-])", text, re.I)
    # Only a leading metadata field or one immediately after the document's
    # own number can supply a labelled date. Ignore labels in citations.
    field = text[own.end():] if own else text
    label_date = re.match(
        r"^[\s,;|]*(?:ngày\s+(?:ban hành|ký)|ban hành ngày)\s*[:：]\s*"
        r"(?:ngày\s+)?(\d{1,2})([./-])(\d{1,2})\2(\d{4})(?=$|[\s,;|])",
        field, re.I)
    if label_date:
        return parse_date("/".join(label_date.group(1, 3, 4)))
    normalized = lambda value: re.sub(r"\s+", "", value).upper()
    for match in pattern.finditer(text):
        before = text[:match.start()]
        attached = re.search(r"(?<![\w/])(" + number + r")\s*[,;:]?\s*$", before, re.I)
        if attached and (not own or normalized(attached[1]) != normalized(own[1])):
            continue
        prefix = text[max(0, match.start() - 90):match.start()].casefold()
        # Dates attached to cited/amended instruments or implementation
        # events are not the issuance date of the instrument being indexed.
        if re.search(r"\b(?:sửa đổi|bổ sung|thay thế|bãi bỏ|hướng dẫn|thực hiện|triển khai|căn cứ|theo|quy định tại)\b",prefix):
            continue
        if re.search(r"(?:kỳ họp|hội nghị|cuộc họp|tổ chức|diễn ra)(?:\s+\w+){0,5}\s*$",prefix):
            continue
        # Date ranges in warnings/plans describe their period, not issuance.
        if re.search(r"(?:\btừ|\bđến|\bkể từ)\s*$",prefix):
            continue
        if re.search(r"(?:thời hạn|hạn cuối|hạn nộp|hạn chót)(?:\s+\w+){0,6}\s*[:：,-]?\s*$", prefix):
            continue
        # A future or past effective date is not the instrument's issuance date.
        if re.search(r"(?:hiệu lực|áp dụng|thi hành)(?:\s+\w+){0,3}\s*[:：,-]?\s*$", prefix):
            continue
        if re.search(r"(?:đăng|cập nhật|công bố|đăng tải|ký số lúc)\s*[:,-]?\s*$",prefix):
            continue
        return parse_date("/".join(match.groups()))
    return None

def _clean_title(value):
    """Normalize whitespace locally to keep this specialist independent."""
    return re.sub(r"\s+", " ", str(value or "")).strip()


def resolve_document_date(title, source_date=None, issue_date=None, today=None):
    """Prefer issuance evidence; reject future dates rather than treating an effective date as a published date."""
    current_day = today or datetime.now(VIETNAM_TZ).date()
    explicit_issue_date = parse_date(issue_date)
    if explicit_issue_date and explicit_issue_date.date() <= current_day:
        return explicit_issue_date, "issue_date"
    issue_date_from_title = extract_issue_date(_clean_title(title))
    if issue_date_from_title and issue_date_from_title.date() <= current_day:
        return issue_date_from_title, "issue_date"
    posted_date = parse_date(source_date)
    if posted_date and posted_date.date() <= current_day:
        return posted_date, "source_posted_date"
    return None, "unknown"

def has_document_date(title,published_date=None,issue_date=None,today=None):
    """True only when a non-future issuance or source-publication date is available."""
    return resolve_document_date(
        title, published_date, issue_date=issue_date, today=today
    )[0] is not None


def official_posted_date(text, number, today=None):
    """Accept one unambiguous publication label, never an effective date."""
    current=today or datetime.now(VIETNAM_TZ).date()
    if re.search(r"ngày\s+(?:ký|ban hành)|dự thảo",text,re.I):
        return ""
    labels=set(re.findall(r"ngày\s+đăng(?:\s+tải)?\s*:?\s*(\d{1,2}/\d{1,2}/20\d{2})\b",text,re.I))
    if len(labels)!=1:
        return ""
    date=parse_date(labels.pop())
    if not date or not 0<=(current-date.date()).days<=60 or f"/{date.year}/" not in number:
        return ""
    return date.date().isoformat()


