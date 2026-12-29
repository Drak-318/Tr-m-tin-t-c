"""Specialist classification for legal-document category labels."""
import re

LOCAL_KEYWORDS = ["ubnd","ủy ban nhân dân","hđnd","hội đồng nhân dân","qđ-ubnd","nq-hđnd","ct-ubnd","kh-ubnd","tỉnh ","thành phố ","sở "]


def _is_draft_title(title):
    low = re.sub(r"\s+", " ", str(title or "")).strip().casefold()
    # The approved digital two-way communication project names public
    # consultation tools as part of its subject. This is not an invitation
    # to comment on the instrument. Match the observed complete subject
    # (catalogue and header variants), never a generic "phê duyệt" prefix.
    # This removes a false draft signal only; it supplies no number/date.
    if re.fullmatch(
        r"(?:quyết định\s+(?:số\s*)?\d{1,7}/qđ-ttg\s+(?:của thủ tướng chính phủ:\s*)?)?"
        r"(?:về việc\s+)?phê duyệt đề án\s+[“\"']?"
        r"thiết lập và vận hành hiệu quả hệ thống thông tin hai chiều giữa nhà nước và người dân "
        r"thông qua các nền tảng số, các công cụ lấy ý kiến nhân dân[”\"']?"
        r"(?:\s+thủ tướng chính phủ)?[.]?", low
    ):
        return False
    return any(term in low for term in ("dự thảo", "du thao", "lấy ý kiến", "lay y kien", "hồ sơ dự thảo"))


def classify_document(title,agency="",doc_type="",doc_number="",source_url="",*,issued_instrument=False):
    s=f"{title} {agency} {doc_number} {source_url}".casefold()
    if _is_draft_title(title) and not issued_instrument: return "Dự thảo"
    # Office-specific Party identifiers have a type code before the issuer,
    # not /TW. Require the exact observed own series and issuing body rather
    # than a Party word in the subject or the posting portal name.
    party_offices=((r"\d+-HD/BTCTW","Ban Tổ chức Trung ương","Hướng dẫn"),
                   (r"\d+-(?:QĐ|QD)/BTCTW","Ban Tổ chức Trung ương","Quyết định"),
                   (r"\d+-HD/BTGTW","Ban Tuyên giáo Trung ương","Hướng dẫn"),
                   (r"\d+-(?:QĐ|QD)/VPTW","Văn phòng Trung ương Đảng","Quyết định"),
                   (r"\d+-TB/CQTTBCĐ","Văn phòng Trung ương Đảng","Thông báo"))
    office=re.sub(r"\s+"," ",str(agency or "")).strip().casefold()
    if any(office==issuer.casefold() and doc_type==kind and re.fullmatch(pattern,str(doc_number or "").strip(),re.I)
           for pattern,issuer,kind in party_offices):
        return "Văn bản Đảng"
    if any(x in str(agency).casefold() for x in ("văn kiện đảng","ban chấp hành trung ương","ban bí thư","bộ chính trị","đảng cộng sản","đảng bộ","tỉnh ủy","tỉnh uỷ","thành ủy","thành uỷ")) or re.search(r"(?:NQ|CT|KL|QĐ|QD|HD|HĐ|CV)(?:-|/)(?:TW|TU)(?:$|/)",str(doc_number),re.I): return "Văn bản Đảng"
    if doc_type=="Công văn" or re.search(r"(?:^|/)CV-|/VPCP-|/BTC-|/BTP-|/BXD-",str(doc_number),re.I): return "Công văn"
    # Local HĐND/UBND instruments are kept distinct from central normative documents.
    if re.search(r"(?:QĐ|QD)-(?:CT)?UBND|CT-UBND",str(doc_number),re.I):
        return "Văn bản địa phương"
    if doc_type in {"Luật","Nghị định","Thông tư","Văn bản hợp nhất","Nghị quyết liên tịch"}:
        return "Văn bản quy phạm pháp luật"
    if doc_type=="Nghị quyết" and (
        re.search(r"(?:^|/)(?:NQ-(?:CP|QH|UBTVQH|HĐND|HDND|LT)|QH\d+)(?:$|/)",str(doc_number),re.I)
        or any(x in s for x in ("quốc hội","chính phủ","ủy ban thường vụ quốc hội","hội đồng nhân dân","hđnd"))
    ):
        return "Văn bản quy phạm pháp luật"
    if any(x in str(agency).casefold() for x in LOCAL_KEYWORDS): return "Văn bản địa phương"
    return "Văn bản khác"

