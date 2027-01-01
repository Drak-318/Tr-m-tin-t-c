"""Extract conservative identity evidence from a document's first page."""
from datetime import date
import io
import json
import os
import hashlib
import time
from pathlib import Path
from threading import RLock
import re
import shutil
import subprocess
import unicodedata
import zipfile
from xml.etree import ElementTree as ET
from urllib.parse import urljoin, urlsplit, unquote

import requests
from .normalizer import normalize_document_number, document_type_from_number, issuer_from_document_number, requires_land_case_header, local_dispatch_body, local_dispatch_agency_matches

def fold(value):
    return "".join(c for c in unicodedata.normalize("NFD",value.lower().replace("đ","d")) if unicodedata.category(c)!="Mn")

def canonical_number(value):
    n=normalize_document_number(value)
    # Only normalize known instrument codes, not arbitrary issuer abbreviations.
    return re.sub(r"(?<=/)ND-CP$", "NĐ-CP", re.sub(r"(?<=/)QD-", "QĐ-", re.sub(r"(?<=/)NQ-HDND$", "NQ-HĐND", n)))


def plan_subject(text):
    """Extract only the heading's subject block, not the plan's opening body.

    A plan may begin with 'Thực hiện Quyết định số ...' rather than 'Căn cứ'.
    The body is not part of the subject. Preserve wrapped subject lines,
    using the original blank-line boundary and explicit section markers.
    """
    raw=[" ".join(line.split()) for line in unicodedata.normalize("NFC",text or "").splitlines()]
    heading=next((i for i,line in enumerate(raw[:55]) if fold(line).strip(" .:;–—-")=="ke hoach"),None)
    if heading is None:
        return ""
    collected=[]
    for line in raw[heading+1:heading+18]:
        if not line:
            if collected:
                break
            continue
        label=fold(line).lstrip(" _–—-")
        if re.match(r"^(?:can cu|theo de nghi|noi nhan|kinh gui|dieu\s+\d+|[ivxlcdm]+[.)]\s+[a-z]+|\d+[.)]\s+(?:muc dich|yeu cau|muc tieu|noi dung))\b",label):
            break
        # Some text layers omit blank lines. A second issuance-reference
        # sentence starting the body cannot extend the heading's subject.
        if collected and re.match(r"^(?:thuc hien|trien khai thuc hien)\s+(?:quyet dinh|nghi quyet|chi thi|ke hoach|thong tu|nghi dinh)\s+so\s+\d",label):
            break
        collected.append(line)
        if len(" ".join(collected))>600:
            return ""
    subject=" ".join(collected).strip()
    return subject if 12<=len(subject)<=600 else ""


def needs_plan_subject_refresh(result):
    return (result.get("doc_type")=="Kế hoạch" and result.get("plan_subject_parser")!=2
            and (result.get("plan_subject_parser")!=1 or not result.get("title")))

def consolidated_heading(head):
    """A VBHN masthead is not the underlying instrument's heading.

    Require the printed own number before a matching underlying instrument
    label. Do not let cited original numbers or dates establish identity.
    """
    masthead=next((i for i,line in enumerate(head[:12])
                   if re.match(r"^van ban hop nhat(?:\s+doc lap\b|$)",fold(line))),None)
    if masthead is None:
        return None
    for i,line in enumerate(head[masthead+1:20],masthead+1):
        own=re.match(r"^(?:số|so)\s*[:：]?\s*(\d[^\n]+)",line,re.I)
        number=canonical_number(own[1]) if own else ""
        match=re.fullmatch(r"\d+(?:/20\d{2})?/VBHN-(NĐ|ND|TT)-[A-ZĐ0-9]+",number)
        if not match:
            continue
        label="nghi dinh" if match[1] in {"NĐ","ND"} else "thong tu"
        for j in range(i+1,min(i+5,len(head))):
            if fold(head[j]).strip(" .:;–—-")==label:
                return j
    return None


def consolidated_subject(head,boundary):
    """Only the subject above the first cited original instrument."""
    collected=[]
    for line in head[boundary+1:boundary+12]:
        if re.match(r"^(?:nghi dinh|thong tu|luat|nghi quyet|quyet dinh)\s+(?:so\s*)?\d+\s*/|^(?:can cu|dieu\s+\d+)\b",fold(line)):
            break
        collected.append(line)
        if len(" ".join(collected))>600:
            return ""
    title=" ".join(collected).strip()
    return title if 12<=len(title)<=600 else ""


def needs_local_dispatch_issuer_refresh(result):
    return bool(local_dispatch_body(result.get("doc_number")) and not local_dispatch_agency_matches(result.get("doc_number"),result.get("agency")))


def local_organizer_masthead(number,identity_head,subject_head,authority_line):
    """BTC can be Ban Tổ chức, not Bộ Tài chính. Read the printed local parent
    and repeated issuing committee, never just a province in the subject."""
    if not re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-BTC",number):
        return ""
    from .admin_routing import PROVINCES
    regions={"tỉnh "+p:p for p in PROVINCES.values()}
    regions.update({"thành phố "+p:p for p in ("Hà Nội","Hồ Chí Minh","Hải Phòng","Huế","Đà Nẵng","Cần Thơ")})
    labels=[]
    for line in identity_head[:16]:
        if re.search(r"(?i)(?:^|\s)(?:số|so)\s*[:：]?\s*\d",line):
            break
        visible=authority_line(line)
        if visible:
            labels.append(visible)
    if len(labels)<2 or len(labels)>6:
        return ""
    parent=fold(labels[0])
    region=next((r for r in regions if parent in {"ubnd "+fold(r),"uy ban nhan dan "+fold(r)}),"")
    if not region:
        return ""
    committee=" ".join(labels[1:])
    name=fold(committee)
    if not re.fullmatch(r"ban to chuc\s+[\w ,().–-]{5,180}",name):
        return ""
    if not re.search(r"(?:^|\s)"+re.escape(name)+r"$",fold(" ".join(subject_head))):
        return ""
    return committee+" (UBND "+region+")"



def needs_ttr_header_refresh(result):
    """Refresh only a Tờ trình whose old header retained a rule or motto."""
    own=canonical_number(result.get("doc_number"))
    return bool(re.fullmatch(r"\d{1,7}/TTR-UBND",own)
                and (re.search(r"\bdoc_+lap\b",fold(str(result.get("agency",""))))
                     or re.search(r"\s_{3,}\s*$",str(result.get("title","")))))



def _provincial_ubnd_label(value):
    """A printed provincial authority, not a bare province or cited subject."""
    from .admin_routing import PROVINCES
    cities={"Hà Nội","TP.HCM","Hải Phòng","Huế","Đà Nẵng","Cần Thơ"}
    regions={fold(("thành phố" if p in cities else "tỉnh")+" "+("Hồ Chí Minh" if p=="TP.HCM" else p))
             for p in PROVINCES.values()}
    label=" ".join(fold(value or "").split())
    match=re.fullmatch(r"(?:uy ban nhan dan|ubnd) (.+)",label)
    return match[1] if match and match[1] in regions else ""


def provincial_decision_repeat_refresh(result):
    """Only an old provincial decision subject ending in its uppercase issuer."""
    if (result.get("doc_type")!="Quyết định" or result.get("decision_repeat_checked")==1
            or not re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-UBND",canonical_number(result.get("doc_number")))):
        return False
    title=str(result.get("title") or "")
    # This check triggers a re-read, never a direct string deletion.
    match=re.search(r"\s((?:ỦY BAN NHÂN DÂN|UBND) (?:TỈNH|THÀNH PHỐ) [^\n]+)$",title)
    return bool(match and match[1]==match[1].upper()
                and _provincial_ubnd_label(match[1])
                and _provincial_ubnd_label(match[1])==_provincial_ubnd_label(result.get("agency")))


def provincial_decision_subject(text,number,identity_head,authority_line):
    """Separate a repeated operative authority from the actual subject.

    The two observed signed decisions have an upper-case body label isolated
    by blank lines between the subject and legal bases. Require the matching
    provincial masthead before its own serial; no title suffix heuristic or
    issuer inference from a subject. Reject a conflicting operative authority.
    Return (subject, agency, conflict), empty subject for unproven layouts.
    """
    if not re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-UBND",number):
        return "","",False
    labels=[]
    for line in identity_head[:18]:
        if re.search(r"(?i)(?:^|\s)(?:số|so)\s*[:：]?\s*\d",line):break
        visible=authority_line(line)
        if visible:labels.append(visible)
    candidates={}
    for i,part in enumerate(labels):
        if fold(part) in {"uy ban nhan dan","ubnd"} and i+1<len(labels):
            part+=" "+labels[i+1]
        if (region:=_provincial_ubnd_label(part)):candidates[region]=part
    if len(candidates)!=1:return "","",False
    region,agency=next(iter(candidates.items()))
    raw=[" ".join(line.split()) for line in unicodedata.normalize("NFC",text or "").splitlines()]
    formal=[i for i,line in enumerate(raw[:45]) if fold(line)=="quyet dinh"]
    if len(formal)!=1:return "","",False
    h=formal[0]
    bases=next((i for i in range(h+1,min(len(raw),h+25)) if re.match(r"^can cu\b",fold(raw[i]))),None)
    if bases is None:return "","",False
    j=bases-1
    while j>h and not raw[j]:j-=1
    repeated=raw[j]
    other=_provincial_ubnd_label(repeated)
    if (not other or repeated!=repeated.upper() or j<=h+2 or j+1>=bases
            or raw[j-1] or raw[j+1]):
        return "","",False
    subject=" ".join(line for line in raw[h+1:j-1] if line)
    if not 12<=len(subject)<=800 or not any(c.islower() for c in subject):
        return "","",False
    if region!=other:return "","",True
    return subject,agency,False


def needs_header_subject_refresh(result,kind="pdf"):
    if provincial_decision_repeat_refresh(result):return True
    from .local_vbhn import needs_review
    if kind=="pdf" and needs_review(result):return True
    from .pdf_layout import missing_printed_agency
    if kind=="pdf" and missing_printed_agency(result) and result.get("layout_masthead_checked")!=1 and shutil.which("pdftotext"):
        return True
    if needs_ttr_header_refresh(result):
        return True
    own=canonical_number(result.get("doc_number"))
    if (re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-BTC",own)
            and result.get("organizer_masthead_parser")!=1
            and "ban tổ chức" in str(result.get("title","")).casefold()):
        return True
    if re.fullmatch(r"\d{1,7}/SGDĐT-QLCL",own) and result.get("education_masthead_parser")!=1:
        return True
    if re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-CTUBND",own) and not result.get("agency") and result.get("chair_wrap_masthead_parser")!=1:
        return True
    if (re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-CTUBND",own) and result.get("chair_masthead_parser")!=1
            or re.fullmatch(r"\d{1,7}/(?:C[ĐD]-CT|CT-PC)",own) and result.get("tax_masthead_parser")!=1):
        return True
    return needs_local_dispatch_issuer_refresh(result) or needs_plan_subject_refresh(result) or (
        result.get("doc_type")=="Văn bản hợp nhất"
        and bool(re.fullmatch(r"\d+(?:/20\d{2})?/VBHN-(?:NĐ|ND|TT)-[A-ZĐ0-9]+",str(result.get("doc_number",""))))
        and result.get("consolidated_subject_parser")!=1 and (not result.get("title") or not result.get("agency"))
    ) or (
        result.get("doc_type")=="Quyết định" and str(result.get("doc_number","")).endswith("/QĐ-UBND")
        and not result.get("title") and result.get("decision_subject_parser")!=1)


def signed_resolution_number_conflicts(url, result):
    """A tightly scoped filename is a contradiction signal, never identity proof."""
    u=urlsplit(url)
    if u.scheme!="https" or u.hostname!="datafiles.chinhphu.vn":
        return False
    m=re.fullmatch(r"/cpp/files/vbpq/20\d{2}/(?:0?[1-9]|1[0-2])/(\d{1,7})_nq-cp_\d{8}-signed\.signed\.pdf",u.path,re.I)
    own=canonical_number(result.get("doc_number",""))
    if not m or not own:
        return False
    n=re.fullmatch(r"(\d{1,7})(?:/20\d{2})?/NQ-CP",own)
    return not n or int(n[1])!=int(m[1])


PRESS_RELEASE_AUDIT_URL="https://dongnai.gov.vn/uploads/binhphuoc/news/2026_12/7441-thongcaobaochi_nq_hotro_baoho_tstt_2030signedsigned.pdf"
PRESS_RELEASE_AUDIT_SHA="b0dd743170ba0626d7f5efce0062d0c73aa52af811280f934a46aa60e32bad95"
NON_INSTRUMENT_PRESS_RELEASE="ATTACHMENT_HEADER_NON_INSTRUMENT_PRESS_RELEASE"
NON_INSTRUMENT_OCOP_CERTIFICATE="ATTACHMENT_HEADER_NON_INSTRUMENT_OCOP_CERTIFICATE"
NON_INSTRUMENT_REVIEWED_APPENDIX="ATTACHMENT_HEADER_NON_INSTRUMENT_REVIEWED_APPENDIX"
NON_INSTRUMENT_ERRORS={"press_release":NON_INSTRUMENT_PRESS_RELEASE,
                       "ocop_certificate":NON_INSTRUMENT_OCOP_CERTIFICATE,
                       "reviewed_appendix":NON_INSTRUMENT_REVIEWED_APPENDIX}

# The actual 28 Dec official article published the decision and ten
# individual certificates. Only those exact public bytes are audited.
OCOP_CERTIFICATE_ROOT="https://snn.quangngai.gov.vn/upload/2006768/20261228/"
OCOP_CERTIFICATE_REFERENCE="3026/QĐ-UBND"
OCOP_CERTIFICATE_ARTICLE="https://snn.quangngai.gov.vn/chi-dao-dieu-hanh/van-ban-ubnd-tinh/cong-nhan-ket-qua-danh-gia-cap-giay-chung-nhan-san-pham-ocop-dat-3-sao-4-sao-dot-2-nam-2026-tren-dia-ban-tinh-quang-ngai.html"
OCOP_CERTIFICATE_AUDITS={OCOP_CERTIFICATE_ROOT+name:digest for name,digest in {
    "1__Ca_phe_ESPRESSO_PRO_aeecf.pdf":"1b0db09034acafc2b32563b8cf97d0c4deb932ce67aab97252ccb097ca972708",
    "2__Nam_linh_chi_Giang_Phong_8b2c3.pdf":"fb8c305d9c670062557348b1c33befe27da02d11bdd46e6ac1615bf7aa3ffcea",
    "3__Tra_linh_chi_thao_moc_51234.pdf":"b3f86c74a6fc5d8ac7bdf2e6ccf3b66be8e4adefa5fc3826cdc1055b8723a9fa",
    "4__Tra_gao_lut_An_Tra_05079.pdf":"02628d936e5445a7ea83a8241084692c90db7d4579cf1379ca311652b5e4a8a5",
    "5__Bo_gao_lut_An_Tra__tim__do__aed7b.pdf":"040334effda5b90a565308a805f2e60c43996f9477433fc57faba630b4d231d0",
    "6__Hang_thu_cong_my_nghe_tu_vo_que_64c86.pdf":"710fab90ed2b593af81c5100477cd1817cd96198251e02ae673852b434bc65a6",
    "7__Tinh_dau_que_9ff5f.pdf":"fdcd69bb9080f5826b4bc358e9c3873c5632874e827fdd14ea866e079d439b9e",
    "8__Vien_ngam_sam_gung_mat_ong_ac462.pdf":"9dafb7fcd24f25f53394bc5db637b5aeb986dca3e71e0848172c36da6fb2d8de",
    "9__Cao_sam_day_TP_ec004.pdf":"297e1ad9aa3d17ec2513342561b4e5aead2526359c6a3f5ea4d29a3048fd5356",
    "10__Yen_Kids_Kon_Tum_679df.pdf":"94774bc98b1580676d7e897ef3169d61ce4e8fb2ff7980894832e5b960667783",
}.items()}


# Independently downloaded official certified copy, exact matching bytes
# on three public mirrors. The 64-page appendix is a separate reference.
BDTTG_1013_NUMBER="1013/QĐ-BDTTG"
BDTTG_1013_SHA="15518a0e4ae3b16acde6508ddd740c953488e29d7f8ac3df0b279515f17b2925"
BDTTG_1013_APPENDIX_SHA="9cb8477ce0638944fdc7f4d98ebf29b4ab449d22f6e0a90b1e8b6872c454214c"
BDTTG_1013_URLS={
    "https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/1013-QĐ-BDTTG.pdf",
    "https://storage-vnportal.vnpt.vn/gov-tnn/10158/FileQuanTriTinTuc/1013-QĐ - BDTTG_11122026.pdf",
    "https://cdn.haiphong.gov.vn/gov-hpg/6833/tintuc/2026/12/qd-1013-qd-bdttg-cong-bo-tthc-nam-2026639335443402583969.pdf",
}
BDTTG_1013_APPENDIX_URLS={
    "https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/1013-QĐ-BDTTG PL.pdf",
    "https://cdn.haiphong.gov.vn/gov-hpg/6833/tintuc/2026/12/phu-luc-qd-1013-cong-bo-tthc-nam-2026-phu-luc-639335443518844371.pdf",
}


def reviewed_1013_candidate(row):
    """Only the existing exact public original may use one ordinary deep slot."""
    return (canonical_number(row.get("doc_number"))==BDTTG_1013_NUMBER
            and unquote(str(row.get("link") or "")) in BDTTG_1013_URLS
            and not str(row.get("title") or "").casefold().startswith("dự thảo"))


def non_instrument_kind(result, error=""):
    for kind,code in NON_INSTRUMENT_ERRORS.items():
        if result.get("non_instrument")==kind or error==code:
            return kind
    return ""


def audited_ocop_certificate_row(row):
    """Identify a stale historical attribution, not the contents of a new file."""
    return (canonical_number(row.get("doc_number"))==OCOP_CERTIFICATE_REFERENCE
            and row.get("discovery_article_url")==OCOP_CERTIFICATE_ARTICLE
            and any(row.get(field) in OCOP_CERTIFICATE_AUDITS
                    for field in ("link","attachment_url","discovery_candidate_url")))


def ocop_certificate_reference(head):
    """A printed product certificate references, but is not, its decision.

    Require ordered, independent positive form cues, not a filename or the
    words OCOP/giấy chứng nhận inside a genuine instrument subject.
    """
    lines=[fold(line) for line in head[:40]]
    product=next((i for i,line in enumerate(lines) if re.match(r"^san pham\s*:\s*\S",line)),None)
    unit=next((i for i,line in enumerate(lines) if re.match(r"^don vi\s*:\s*\S",line)),None)
    grade=next((i for i,line in enumerate(lines) if re.fullmatch(r"dat hang ocop\s+[345]\s+sao\s+nam\s+20\d{2}",line)),None)
    expiry=next((i for i,line in enumerate(lines) if re.match(r"^giay chung nhan nay co gia tri den het ngay\s+\d{1,2}\s*/\s*\d{1,2}\s*/\s*20\d{2}\b",line)),None)
    if None in (product,unit,grade,expiry) or not product<unit<grade<expiry:
        return ""
    if any(re.match(r"^so\s*[:：]?\s*\d",line) for line in lines[:product]):
        return ""  # a separate printed own serial may be an actual letter
    for line in lines[grade+1:expiry]:
        citation=re.fullmatch(r"quyet dinh so\s+(\d{1,7}\s*/\s*(?:20\d{2}\s*/\s*)?qd-ubnd)\s+ngay\s+\d{1,2}\s*/\s*\d{1,2}\s*/\s*20\d{2}",line)
        if citation:
            return canonical_number(citation[1])
    return ""

def needs_deep_header_refresh(result):
    if result.get("header_evidence") and provincial_decision_repeat_refresh(result):return True
    if needs_ttr_header_refresh(result):
        return True
    # Only the independently reviewed misidentified file/number, not every
    # NQ-HĐND with this serial or every press article. A replaced file is read
    # again before accepting its identity; the old Sheet receipt is untouched.
    if (canonical_number(result.get("doc_number"))=="10/QĐ-BTC"
            and result.get("agency")=="Bộ Tài chính"
            and any(unquote(str(result.get(k) or ""))=="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/10-QĐ-BTC.pdf"
                    for k in ("link","attachment_url","discovery_candidate_url"))):
        return True
    return audited_ocop_certificate_row(result) or needs_local_dispatch_issuer_refresh(result) or (
        canonical_number(result.get("doc_number"))=="60/2026/NQ-HĐND"
        and PRESS_RELEASE_AUDIT_URL in {result.get("link"),result.get("attachment_url"),result.get("discovery_candidate_url")}
    )

# MOET publishes a complete one-page stamped circular plus two separate
# 59-page curricula (their covers explicitly say "Kèm theo"). Bind to
# inspected bytes, never assume a replacement URL has the same role.
MOET_118_MAIN_URL="https://moet.gov.vn/upload/2007219/20261229/Thong_tu_118_GDPT_2026_Tuyen_0001_21c2_f78eb.pdf"
MOET_118_MAIN_SHA="536f77144880f1cdb05056ce4718e56be966461cedaf7f617c35f0e6cb2a569f"
MOET_118_APPENDIX_AUDITS={
    "https://moet.gov.vn/upload/2007219/20261229/Mon_hoc_Tieng_Muong_cap_Tieu_hoc_0001_8e05_c333b.pdf":"5de4c2fad256304b5071cb5ea87ebc2723ae8f931212b250624fb422a1d6a0ca",
    "https://moet.gov.vn/upload/2007219/20261229/Mon_hoc_tieng_Co_Tu_cap_Tieu_hoc_0001_a54c_ffb69.pdf":"4148e17f59abe06db1bf8f815935ebada3940e3d216c7ab05df474e367c76081",
}
BTC_10_COPY_URL="https://cdn.thuvienphapluat.vn/uploads/nhadat/2026/NTTU/11022026/TT-10.pdf"
BTC_10_COPY_SHA="af38a65ec24a96784cb5f57387ad78f11578f2e56a5ce0505fe08e721601c633"


def needs_exact_review_refresh(url,result,sha256):
    """Invalidate old URL validators only on independently audited files."""
    from .official_subject_original import exact_refresh as official_subject_refresh
    if official_subject_refresh(url,result,sha256):
        return True
    from .lamdong_attachment_audit import exact_refresh
    if exact_refresh(url,result,sha256):
        return True
    if MOET_118_APPENDIX_AUDITS.get(url)==sha256 and sha256:
        return result.get("non_instrument")!="reviewed_appendix"
    if url==MOET_118_MAIN_URL and sha256==MOET_118_MAIN_SHA:
        return (result.get("doc_number"),result.get("verification_method"))!=("118/2026/TT-BGDĐT","reviewed_scan_sha256")
    if url==BTC_10_COPY_URL and sha256==BTC_10_COPY_SHA:
        return (result.get("doc_number"),result.get("verification_method"))!=("10/2026/TT-BTC","reviewed_scan_sha256")
    if (url=="https://www.nso.gov.vn/wp-content/uploads/2026/12/QD-ban-hanh-quy-che-pho-bien-cung-cap-TTTK_F.pdf"
            and sha256=="1d7fae1df11e8a3e250d35c56ec8925cf7cc04b4befff5b5017d20995e6e7e0e"):
        return (result.get("doc_number"),result.get("agency"),result.get("issuer_masthead_evidence"))!=("963/QĐ-CTK","Cục Thống kê",True)
    if (unquote(str(url or ""))=="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/10-QĐ-BTC.pdf"
            and sha256=="2f5f30f55a64a30ae2dfe7f4c379ccc06c8ea26bcf1064c786ff8025a45da710"):
        return (result.get("doc_number"),result.get("organizer_masthead_parser"),result.get("verification_method"))!=("10/QĐ-BTC",1,"reviewed_scan_sha256")
    if url==PRESS_RELEASE_AUDIT_URL and sha256==PRESS_RELEASE_AUDIT_SHA:
        return result.get("non_instrument")!="press_release"
    if OCOP_CERTIFICATE_AUDITS.get(url)==sha256 and sha256:
        return result.get("non_instrument")!="ocop_certificate"
    # Both literal Vietnamese and percent-encoded forms appear in the
    # live review queue. Only canonical exact audited URLs plus bytes match.
    decoded=unquote(str(url or ""))
    if decoded in BDTTG_1013_URLS and sha256==BDTTG_1013_SHA:
        return (result.get("doc_number"),result.get("issue_date"),result.get("verification_method"))!=(BDTTG_1013_NUMBER,"2026-12-11","reviewed_scan_sha256")
    if decoded=="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/815_TTr_UBND_pl.pdf" and sha256=="ee21c75dc3515fabdc27e0c053a97bda0acbc4a6f18ea1e981bcfa7592f3aa39":
        return result.get("non_instrument")!="reviewed_appendix"
    if decoded=="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/4119_QĐ_UBND_hdan.pdf" and sha256=="79c2b80f1e28ae27a6b5990d3cab892e5fc035a340942f6b516d2c7983e0bc99":
        return result.get("non_instrument")!="reviewed_appendix"
    if decoded in BDTTG_1013_APPENDIX_URLS and sha256==BDTTG_1013_APPENDIX_SHA:
        return result.get("non_instrument")!="reviewed_appendix"
    if decoded=="https://qppl.dienbien.gov.vn/qlvb/vbpq.nsf/FFAC9D192222B29547258EDB0028DE82/$file/Thang-12.-Phu-luc-kem-theo-QD-dieu-chinh-tai-lieu-GDDP_doanhd-25-12-2026_14h08p58(26.12.2026_15h14p38)_signed.pdf" and sha256=="e162e72e27c682eecb53945afd5133488a809edd64d2fc6ef914f7f64276433f":
        return result.get("non_instrument")!="reviewed_appendix"
    if decoded=="https://qppl.dienbien.gov.vn/qlvb/vbpq.nsf/FFAC9D192222B29547258EDB0028DE82/$file/Thang-12.-QD-chap-thuan-dieu-chinh-tai-lieu-giao-duc-dia-phuong_doanhd-25-12-2026_14h08p23_signed_doatnv_25-12-2026-18-29-59(26.12.2026_15h12p49)_signed.pdf" and sha256=="2ce9c10e9d2bd7a8732d6e54ce0f979eacb55b10c0575074493941d117d3053c":
        return (result.get("doc_number"),result.get("agency"),result.get("verification_method"))!=("2880/QĐ-CTUBND","Chủ tịch UBND tỉnh Điện Biên","reviewed_scan_sha256")
    expected={
        "https://cdn.thuvienphapluat.vn/uploads/tvpldatanew/phap-luat/dinhthimailinh/2026-12-28/mon-thi-thu-3-tphcm.pdf":("14084/SGDĐT-QLCL","reviewed_scan_sha256","4cac69edea13d91e129e6dd6de5ded5d03bcd684860b3b53e35dc8679e55dd99"),
        "https://cdn.thuvienphapluat.vn/uploads/tvpldatanew/phap-luat/tramydangtran/2026-12-24/CV-5073.pdf":("5073/SGDĐT-QLCL","reviewed_scan_sha256","f6030b1d5b0666d3399f115d44eec99a5ac2d44d6d3f6352916f0d15cd07d374"),
        "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/424_nq-cp_23122026-signed.signed.pdf":("424/NQ-CP","reviewed_scan_sha256","0d508a940a4de35534b028f221f1a92c89e1f9e1e60581e08ddc9f75110a9f2f"),
        "https://kcb.vn/upload/2005611/20261225/QD__Ban_hanh_Huong_dan_CD__va_DT_DTD_tip2_2026.12.22_final.signed_8290c.pdf":("4031/QĐ-BYT","reviewed_scan_sha256","68aa2bf19fd28f5cf0c4ef5c5e47ca15745edb155a5a7d99845690c752788f58"),
        "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/03-vbhn-ubnd-quang-ngai.signed.pdf":("03/2026/VBHN-QĐ-UBND","reviewed_header_catalogue_sha256","ee5a9c5ce61138dd41a7aa9a721e20fdaf910b7bf5872219f29f5545a90704a8"),
    }.get(url)
    return bool(expected and sha256==expected[2] and (result.get("doc_number"),result.get("verification_method"))!=expected[:2])


def header_timestamp_cleanup(text):
    # Observed KCB watermark directly adjacent to a printed Ministry of
    # Health decision code. Only remove a complete valid time on a Số line.
    return re.sub(r"(?im)^(\s*(?:số|so)\s*[:：]?\s*\d+\s*/\s*QĐ-BYT)(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?=\s|$)",r"\1 ",text)


def parse_header(text, allow_undated_law=False):
    text=header_timestamp_cleanup(text or "")
    lines=[" ".join(x.split()) for x in unicodedata.normalize("NFC",text or "").splitlines() if x.strip()]
    head=[]
    for line in lines[:65]:
        if re.match(r"^(can cu|theo de nghi|dieu\s+\d+|kinh gui|noi nhan)\b",fold(line).lstrip(" _–—-")):
            break
        head.append(line)
    if not head: return {}
    # Avoid extracting numbers from the legal bases, footnotes or effective dates.
    header="\n".join(head)
    if not re.search(r"cong hoa xa hoi chu nghia viet nam|doc lap.{0,8}tu do",fold(header)):
        return {}
    # The formal instrument heading separates the masthead from its subject.
    # A subject may quote a different number and date; never use those as
    # the issuing identity. Letter/law layouts without this boundary retain
    # their conservative existing handling.
    kind_heading=r"(?:thong tu|nghi dinh|quyet dinh|nghi quyet(?: lien tich)?|chi thi|thong bao|cong dien|ke hoach|bao cao|huong dan|van ban hop nhat|phap lenh|to trinh)"
    boundary=next((i for i,line in enumerate(head[:24])
                   if re.fullmatch(kind_heading,fold(line).strip(" .:;\"'’‘–—-"))),None)
    # A standalone technical procedure with its own QTKĐ designation and
    # an explicit "Kèm theo Thông tư" citation is not the parent circular.
    # Require the heading before any standalone formal instrument heading.
    procedure=next((i for i,line in enumerate(head[:20])
                    if re.fullmatch(r"quy trinh kiem dinh ky thuat an toan lao dong",fold(line).strip(" .:;–—-"))),None)
    if procedure is not None and (boundary is None or procedure<boundary):
        tail=fold(" ".join(head[procedure+1:procedure+10]))
        if (re.search(r"\bky hieu\s*:\s*qtk[dđ]\s+[a-z0-9.]+\s*:\s*20\d{2}/bnv\b",tail)
                and re.search(r"\(\s*kem theo thong tu so\b",tail)):
            return {"non_instrument":"reviewed_appendix"}
    # A press release may quote an entire instrument number, its date and
    # issuing authority immediately below its own heading. This is positive
    # evidence of a different document, not an unverified legal header to OCR
    # again. Require a standalone heading before any formal instrument
    # heading and its own explicit TCBC serial or no conflicting own serial.
    press=next((i for i,line in enumerate(head[:20])
                if re.fullmatch(r"thong cao bao chi",fold(line).strip(" .:;–—-"))),None)
    if press is not None and (boundary is None or press<boundary):
        masthead="\n".join(head[:press])
        has_motto=re.search(r"cong hoa xa hoi chu nghia viet nam|doc lap.{0,8}tu do",fold(masthead))
        own_serials=[canonical_number(m.group(1)) for m in re.finditer(
            r"(?im)^\s*(?:số|so)\s*[:：]?\s*(\d[^\n]{0,65})",masthead)]
        own_serials=[n for n in own_serials if n]
        press_serial=next((n for n in own_serials if re.fullmatch(r"\d{1,7}(?:/20\d{2})?/TCBC(?:-[A-ZĐ0-9&-]+)?",n)), "")
        if has_motto and (press_serial or not own_serials):
            return {"non_instrument":"press_release","press_release_number":press_serial}
    if boundary is None:
        cited=ocop_certificate_reference(head)
        if cited:
            return {"non_instrument":"ocop_certificate","cited_decision_number":cited}
    vbhn_heading=consolidated_heading(head)
    if vbhn_heading is not None:
        boundary=vbhn_heading
    investment_heading=None
    for i in range(min(20,max(0,len(head)-2))):
        if (fold(head[i]).strip()=="quyet dinh chap thuan chu truong dau tu"
                and fold(head[i+1]).strip()=="dong thoi chap thuan nha dau tu"
                and re.fullmatch(r"\(cap lan dau:\s*ngay\s*\d{1,2}\s*thang\s*\d{1,2}\s*nam\s*20\d{2}\)",fold(head[i+2]))):
            investment_heading=i
            break
    if investment_heading is not None:
        boundary=investment_heading
        identity_head=head[:boundary]+[head[boundary+2]]
    else:
        identity_head=head[:boundary] if boundary is not None else head
    identity_header="\n".join(identity_head)
    if boundary is not None and not re.search(r"cong hoa xa hoi chu nghia viet nam|doc lap.{0,8}tu do",fold(identity_header)):
        return {}
    numbers=[]
    for m in re.finditer(r"(?im)(?:^|(?<=\s))(?:số|so|luật\s+số)\s*[:：]?\s*(\d[^\n]{0,65})", "\n".join(identity_head[:18 if boundary is not None else 12])):
        n=canonical_number(m.group(1))
        if n:
            numbers.append(n)
            # Stop before the subject starts citing other instruments.
            if re.search(r"(?im)^\s*v\s*/\s*v\b",header[:m.start()]):
                numbers.pop()
                break
    numbers=list(dict.fromkeys(numbers))
    if len(numbers)!=1: return {}
    number=numbers[0]
    dates=[]
    # Scanned text layers can insert a stray slash immediately after the
    # explicit printed date label (e.g. "ngày/15tháng 5 năm 2026").
    # Permit one slash only inside the masthead of a formal instrument.
    date_space=r"\s*(?:/[ \t]*)?" if boundary is not None else r"\s*"
    date_pattern=rf"(?i)\bngay{date_space}(\d{{1,2}})\s*thang\s*(\d{{1,2}})\s*nam\s*(\d{{4}})"
    for m in re.finditer(date_pattern,fold(identity_header)):
        try: dates.append(date(int(m[3]),int(m[2]),int(m[1])).isoformat())
        except ValueError:
            if boundary is not None: return {}
    dates=list(dict.fromkeys(dates))
    if len(dates)>1 or (not dates and not allow_undated_law): return {}
    kind=document_type_from_number(number)
    if number.endswith("/NĐ-CP"): kind="Nghị định"
    if re.fullmatch(r"\d+/20\d{2}/QH\d+",number):
        labels=[fold(line).strip() for line in head]
        if any(re.fullmatch(r"nghi quyet(?:\s+(?!so\b).+)?",x) for x in labels): kind="Nghị quyết"
        elif any(re.fullmatch(r"(?:bo luat|luat)(?:\s+(?!so\b).+)?",x) for x in labels): kind="Luật"
    # A local document must retain its real authority, not the name of a website.
    agencies=[]
    # PDF text layers often interleave the two columns of the official
    # letterhead. Keep the issuing body separate from the national motto.
    def authority_line(line):
        # Accent loss is common in scanned PDF layers (e.g. XÃ HOI).
        # Fold only for locating the motto; retain the original agency spelling.
        # The PDF layout may put the national motto's horizontal rule
        # between "Độc" and "lập" in the same text line as the issuer.
        m=re.search(r"(?:^|\s)(?:cong\s+hoa\s+xa\s+hoi\b|doc[\s_]+lap\s*(?:[-–—]\s*)?tu\s+do\b)",fold(line))
        return line[:m.start()].strip(" _") if m else line.strip(" _")
    # In a provincial dispatch the subject may wrap across lines and begin
    # a cited ministry's name at the left edge. Authority must be read from
    # the masthead only, before the V/v subject begins.
    local_body=local_dispatch_body(number)
    authority_head=head[:10]
    if local_body:
        subject_start=next((i for i,line in enumerate(head) if re.search(r"(?:^|\s)v\s*/\s*v\b",line,re.I)),len(head))
        authority_head=head[:min(10,subject_start)]
    for original_line in authority_head:
        line=authority_line(original_line)
        match=re.match(r"^(BỘ\s+[^,]+?|CHÍNH PHỦ|QUỐC HỘI|ỦY BAN NHÂN DÂN(?:\s+.*)?|HỘI ĐỒNG NHÂN DÂN(?:\s+.*)?|SỞ\s+[^,]+|UBND(?:\s+.*)?|HĐND(?:\s+.*)?)(?=\s+CỘNG H[ÒO]A|$)",line,re.I)
        if match: agencies.append(match[1].strip())
    if local_body:
        pattern=r"^(?:UBND|ỦY BAN NHÂN DÂN)(?:\s|$)" if local_body=="UBND" else r"^(?:HĐND|HDND|HỘI ĐỒNG NHÂN DÂN)(?:\s|$)"
        agencies=[a for a in agencies if re.match(pattern,a,re.I)]
        # Contradictory local mastheads require review rather than guessing.
        if len(set(agencies))!=1:
            return {}
    issuer=issuer_from_document_number(number)
    agency=issuer or (agencies[-1] if agencies else "")
    if not agency and agencies: agency=agencies[-1]
    if agencies and not issuer:
        # Header may wrap the province onto the next line.
        local=agencies[-1]
        at=next((i for i,x in enumerate(head) if authority_line(x)==local),-1)
        next_lines=authority_head if local_body else head
        if at>=0 and at+1<len(next_lines) and re.match(r"^(TỈNH|THÀNH PHỐ|HUYỆN|QUẬN|XÃ|PHƯỜNG|THỊ XÃ|THỊ TRẤN)\b",next_lines[at+1],re.I):
            local+=" "+authority_line(next_lines[at+1])
        # An explicit parent UBND masthead can supply the province for a
        # subordinate department, unlike a province merely in the subject.
        if re.match(r"^SỞ\s+",local,re.I) and not re.search(r"\b(?:tỉnh|thành phố)\b",local,re.I):
            parents=[re.match(r"^(?:UBND|ỦY BAN NHÂN DÂN)\s+((?:TỈNH|THÀNH PHỐ)\s+.+)$",a,re.I)
                     for a in agencies[:-1]]
            provinces={m[1].strip() for m in parents if m}
            if len(provinces)==1:
                local+=" "+next(iter(provinces))
        agency=local
    # The exact chair/tax authority is printed before the OWN serial.
    # Do not promote a signatory, addressee, Gazette stamp, or cited body.
    is_chair=bool(re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-CTUBND",number))
    is_tax_dispatch=bool(re.fullmatch(r"\d{1,7}/C[ĐD]-CT",number))
    is_tax_letter=(boundary is None and bool(re.fullmatch(r"\d{1,7}/CT-PC",number))
                   and any(re.search(r"(?:^|\s)v\s*/\s*v\b",line,re.I) for line in head))
    is_education_dispatch=bool(re.fullmatch(r"\d{1,7}/SGDĐT-QLCL",number))
    own_masthead=[]
    if ((is_chair or is_tax_dispatch) and boundary is not None) or is_education_dispatch or is_tax_letter:
        for line in identity_head[:18]:
            if re.search(r"(?i)(?:^|\s)(?:số|so)\s*[:：]?\s*\d",line):
                break
            label=fold(authority_line(line)).strip(" .:;–—-")
            if label:
                own_masthead.append(label)
    tax_masthead=False
    if is_chair:
        from .admin_routing import PROVINCES
        cities={"Hà Nội","TP.HCM","Hải Phòng","Huế","Đà Nẵng","Cần Thơ"}
        chair_prefix=r"chu tich (?:uy ban nhan dan|ubnd)"
        candidates=set()
        for i,label in enumerate(own_masthead):
            next_index=i+1
            if label=="chu tich uy ban nhan" and next_index<len(own_masthead):
                continuation=own_masthead[next_index]
                if re.fullmatch(r"dan(?:\s+.*)?",continuation):
                    label+=" "+continuation
                    next_index+=1
            named=re.fullmatch(chair_prefix+r"(?:\s+(.*))?",label)
            if not named:
                continue
            region=named[1] or (own_masthead[next_index] if next_index<len(own_masthead) else "")
            for province in PROVINCES.values():
                level="thành phố" if province in cities else "tỉnh"
                display="Hồ Chí Minh" if province=="TP.HCM" else province
                aliases={fold(display),fold(province)}
                if province=="TP.HCM": aliases.update({"tp ho chi minh","tp.hcm"})
                if any(region==fold(level)+" "+name for name in aliases):
                    candidates.add(f"Chủ tịch UBND {level} {display}")
        # Conflicting or absent chair masthead cannot establish a province.
        if len(candidates)==1:
            agency=next(iter(candidates))
        else:
            agency=""
    if (is_tax_dispatch and boundary is not None) or is_tax_letter:
        tax_masthead=any(a=="bo tai chinh" and b=="cuc thue" for a,b in zip(own_masthead,own_masthead[1:]))
        if tax_masthead:
            agency="Cục Thuế"
    if is_education_dispatch:
        # A separately printed parent council and department establish the
        # locality. HCM wraps the parent name over two lines; Hưng Yên does
        # not. Only pre-serial adjacent masthead cues can qualify the Sở.
        candidates=set()
        from .admin_routing import PROVINCES
        cities={"Hà Nội","TP.HCM","Hải Phòng","Huế","Đà Nẵng","Cần Thơ"}
        for province in PROVINCES.values():
            level="thành phố" if province in cities else "tỉnh"
            region=level+" "+("Hồ Chí Minh" if province=="TP.HCM" else province)
            parent=fold(region)
            display="Sở Giáo dục và Đào tạo "+region
            for i,label in enumerate(own_masthead):
                if label=="so giao duc va dao tao "+parent:
                    candidates.add(display)
                if label in {"ubnd "+parent,"uy ban nhan dan "+parent} and i+1<len(own_masthead) and own_masthead[i+1]=="so giao duc va dao tao":
                    candidates.add(display)
                if label in {"ubnd","uy ban nhan dan"} and own_masthead[i+1:i+3]==[parent,"so giao duc va dao tao"]:
                    candidates.add(display)
        agency=next(iter(candidates)) if len(candidates)==1 else ""
    organizer_masthead=local_organizer_masthead(number,identity_head,head[boundary+1:],authority_line) if boundary is not None and kind=="Quyết định" else ""
    if organizer_masthead:
        agency=organizer_masthead
    if local_body and not local_dispatch_agency_matches(number,agency):
        return {}
    # Exact multi-line steering committee masthead from a public signed
    # dispatch. The watermark "Cơ quan phát hành: Văn phòng Chính phủ" is
    # not the signing body. Do not assign this issuer from BCĐCP alone.
    if number.endswith("/BCĐCP"):
        masthead=" ".join(authority_line(line) for line in identity_head[:12])
        masthead=" ".join(fold(masthead).split())
        if re.search(r"\bban chi dao ra soat,? hoan thien he thong vi tri viec lam gan voi xay dung doi ngu can bo va quan ly bien che thuoc pham vi quan ly cua chinh phu\b",masthead):
            agency="Ban Chỉ đạo rà soát, hoàn thiện hệ thống vị trí việc làm gắn với xây dựng đội ngũ cán bộ và quản lý biên chế thuộc phạm vi quản lý của Chính phủ"
        elif re.search(r"\bban chi dao\b",masthead):
            # A wrapped committee name may contain a continuation beginning
            # with BỘ; that fragment does not establish a ministry issuer.
            agency=""
    title=""
    for i,line in enumerate(head):
        subject = re.search(r"(?:^|\s)(v\s*/\s*v\b.*)", line,re.I)
        if subject:
            kind="Công văn"
            title=" ".join([subject.group(1), *head[i+1:]]).split("Hà Nội, ngày")[0].strip()
            # A PDF text layer may interleave an overlay timestamp with the subject.
            title=re.sub(r"(?<=\w)\d{2}:\d{2}:\d{2}(?=\w)", " ", title)
            break
        label=fold(line).strip(" \"–—-")
        if kind=="Luật" and re.fullmatch(r"(?:bo luat|luat)\s+(?!so\b).+",label):
            title=" ".join(head[i:]).strip()
            break
        if kind and (label==fold(kind) or (kind=="Luật" and label=="bo luat")):
            title=" ".join(head[i+1:]).strip()
            if kind=="Luật" and title and not fold(title).startswith(("luat ","bo luat ")):
                title=("Bộ luật " if fold(line).strip()=="bo luat" else "Luật ")+title
            break
    if tax_masthead and boundary is not None:
        # A central Công điện has a separate addressing line after the title.
        # Read the exact subject before that line instead of including its
        # addressees and later quoted instruments.
        subject=[]
        for line in head[boundary+1:boundary+12]:
            if re.match(r"^cuc truong cuc thue\s+dien\b",fold(line)):
                if subject:
                    title=" ".join(subject)
                break
            if re.fullmatch(r"[-_\s–—]+",line):
                continue
            subject.append(line)
    # A law often has no date in its first-page heading.  Never treat this
    # identity-only result as date evidence; the explicit vote clause must be
    # read separately from the end of the same document.
    if not dates and (kind!="Luật" or not re.fullmatch(r"\d+/20\d{2}/QH\d+",number) or not title):
        return {}
    result={"doc_number":number,"header_evidence":bool(dates)}
    if dates: result["issue_date"]=dates[0]
    else: result["header_identity"]=True
    if agency: result["agency"]=agency
    if kind=="Quyết định" and re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-BTC",number):
        result["organizer_masthead_parser"]=1
        if organizer_masthead:
            result["local_organizer_masthead"]=True
    # Printed issuer evidence is distinct from a number-code inference.
    # Collect only the pre-serial masthead; never read the subject or signature.
    result["issuer_masthead_parser"]=2
    stats_decision=bool(re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-CTK",number) and kind=="Quyết định")
    if (issuer and agency==issuer) or stats_decision:
        masthead=[]
        for line in identity_head[:12]:
            if re.search(r"(?i)(?:^|\s)(?:số|so)\s*[:：]?\s*\d",line) or re.search(r"(?i)^\s*v\s*/\s*v\b",line):
                break
            visible=" ".join(re.sub(r"[^a-z0-9]+"," ",fold(authority_line(line))).split())
            if visible:
                masthead.append(visible)
        if stats_decision:
            if any(a=="bo tai chinh" and b=="cuc thong ke" for a,b in zip(masthead,masthead[1:])):
                result["agency"]="Cục Thống kê"
                result["issuer_masthead_evidence"]=True
        elif issuer:
            expected=" ".join(re.sub(r"[^a-z0-9]+"," ",fold(issuer)).split())
            if any(line==expected or (i+1<len(masthead) and line+" "+masthead[i+1]==expected)
                   for i,line in enumerate(masthead)):
                result["issuer_masthead_evidence"]=True
    if kind: result["doc_type"]=kind
    if is_chair:
        result["chair_masthead_parser"]=1
        result["chair_wrap_masthead_parser"]=1
    if is_tax_dispatch or re.fullmatch(r"\d{1,7}/CT-PC",number): result["tax_masthead_parser"]=1
    if is_tax_letter and tax_masthead: result["issuer_masthead_evidence"]=True
    if is_education_dispatch: result["education_masthead_parser"]=1
    if kind=="Quyết định" and number.endswith(("/QĐ-UBND","/QĐ-CTUBND")):
        if investment_heading is not None:
            title=" ".join(head[investment_heading:investment_heading+2])
        result["decision_subject_parser"]=1
        if investment_heading is None and number.endswith("/QĐ-UBND"):
            subject,printed_agency,conflict=provincial_decision_subject(text,number,identity_head,authority_line)
            if conflict:return {}
            result["decision_repeat_checked"]=1
            if subject:
                title=subject
                result["agency"]=printed_agency
                result["issuer_masthead_evidence"]=True
    if kind=="Văn bản hợp nhất" and vbhn_heading is not None:
        title=consolidated_subject(head,vbhn_heading)
        result["consolidated_subject_parser"]=1
    if kind=="Kế hoạch":
        if boundary is not None and fold(head[boundary]).strip(" .:;–—-")=="ke hoach":
            title=plan_subject(text)
        result["plan_subject_parser"]=2
    if kind=="Tờ trình":
        title=re.sub(r"\s_{3,}\s*$","",title).strip()
    if title and len(title)<=800: result["title"]=title
    if requires_land_case_header(title,kind,number) and dates:
        # Only an explicit addressee plus an operative land-recovery clause
        # establishes a case. Do not treat cited legislation as a recipient.
        body=fold(text or "")
        recipient=re.search(r"(?m)^\s*kinh gui\s*:\s*(?:cong ty|doanh nghiep|hop tac xa|ong|ba|ho gia dinh)\b",body)
        outcome=re.search(r"(?m)^\s*\d+\.\s*thu hoi dat\s*:\s*cua\s+(?:cong ty|doanh nghiep|hop tac xa|ong|ba|ho gia dinh)\b",body)
        if recipient and outcome:
            result["land_case_specific"]=True
    return result

def law_vote_date(text):
    """Only the law's own adoption clause, never a cited date or an update."""
    pattern=r"\b(?:bo\s+luat|luat)\s+nay\s+duoc\s+quoc\s+hoi\s+(?:nuoc\s+cong\s+hoa\s+xa\s+hoi\s+chu\s+nghia\s+viet\s+nam\s+)?khoa\s+[ivxlc\d]+\s*,?\s*(?:ky\s+hop\s+thu\s+(?:\d+|hai)\s*,?\s*)?thong\s+qua\s+ngay\s+(\d{1,2})\s*(?:thang\s+|/)\s*(\d{1,2})\s*(?:nam\s+|/)\s*(20\d{2})"
    matches=[]
    for m in re.finditer(pattern," ".join(fold(text or "").split()),re.I):
        try: matches.append(date(int(m[3]),int(m[2]),int(m[1])).isoformat())
        except ValueError: pass
    return matches[0] if matches and len(set(matches))==1 else ""


def _ocr(data):
    if not shutil.which("tesseract"): return ""
    try:
        return subprocess.run(["tesseract","stdin","stdout","-l","vie+eng","--psm","6"],
            input=data,capture_output=True,timeout=15,check=True,
            env={**os.environ,"OMP_THREAD_LIMIT":os.environ.get("OMP_THREAD_LIMIT","1")}).stdout.decode("utf-8",errors="replace")
    except (OSError,subprocess.SubprocessError): return ""

def enhance_header(png):
    import cv2
    import numpy as np
    image=cv2.imdecode(np.frombuffer(png,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
    if image is None:
        return png
    binary=cv2.adaptiveThreshold(image,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY,35,12)
    ok,encoded=cv2.imencode(".png",binary)
    return encoded.tobytes() if ok else png


def _normalize_ocr_header(text):
    # Repair common OCR errors only within the explicit issue-date and number labels.
    # A scanned BNV certified copy rendered "Sô:" and a detached marginal
    # glyph before the formal heading. Normalize only explicit number labels
    # and a standalone circular heading, never a cited reference in body text.
    text = re.sub(r"(?im)^[ \t|.¬;:_=–—\-]*th[oô]ng[ \t]*t[ưu][ \t|.¬;:_=–—\-]*$", "THÔNG TƯ", text)
    text = re.sub(r"(?im)^[ \t]*[|¬]+[ \t]*(?=(?:căn cứ|theo đề nghị)\b)", "", text)
    text = re.sub(
        r"(?im)^\s*[$S][6óôốo0]\s*:?[ \t]*(?=\d+_?\s*/\s*20\d{2}\s*/)",
        "Số: ", text,
    )
    text = re.sub(
        r"(?im)^(số\s*[:：]?\s*\d+)_[ \t]*(?=/\s*20\d{2}\s*/)",
        r"\1", text,
    )
    return re.sub(
        r"(?i)\bng[aà]y\s*(\d{1,2})\s*th[aá]ng\s*([0-9I]{1,2})\s*n[aă]m\s*(20\d{2})",
        lambda match: f"ngày {match[1]} tháng {match[2].upper().replace('I', '1')} năm {match[3]}",
        text,
    )


def sparse_text_layer(text):
    # Scanned pages often contain only a small overlay with the serial and day.
    return sum(c.isalpha() for c in text or "") < 40


def extract_header_bytes(data,kind,enable_ocr=True):
    text=""
    try:
        if kind=="pdf":
            import pymupdf
            with pymupdf.open(stream=data,filetype="pdf") as doc:
                if not len(doc): return {}
                page=doc[0]
                # Inspect the first page for identity; only undated laws need the closing pages.
                text=page.get_text("text",sort=True)
                result=parse_header(text)
                from .local_vbhn import recover as recover_local_vbhn, needs_review as needs_local_vbhn, generic_subject as local_vbhn_generic_subject
                if not result or needs_local_vbhn(result):
                    verified=recover_local_vbhn(data,text,doc)
                    # A second parser cannot override a positive contradictory
                    # identity or printed issuer from the ordinary parser.
                    if verified and (not result or
                            (all(verified.get(k)==result.get(k) for k in ("doc_number","issue_date","doc_type"))
                             and (not result.get("agency") or result["agency"]==verified["agency"])
                             and (local_vbhn_generic_subject(result.get("title")) or result["title"]==verified["title"]))):
                        return verified
                if result:
                    from .pdf_layout import missing_printed_agency,recover_layout_header
                    if missing_printed_agency(result):
                        layout=recover_layout_header(data,text)
                        # Never overwrite a positive serial/date disagreement.
                        if layout and all(layout.get(k)==result.get(k) for k in ("doc_number","issue_date","doc_type")):
                            return layout
                    return result
                identity=parse_header(text,allow_undated_law=True)
                if not identity:
                    # Optional bounded layout cross-check before image OCR.
                    # Both extractors must agree on the actual printed header.
                    from .pdf_layout import recover_layout_header
                    layout=recover_layout_header(data,text)
                    if layout:return layout
                if not identity and enable_ocr:
                    # Scan-first PDFs may have handwritten numbers. Give the upper
                    # header a higher-resolution pass before the ordinary full page.
                    # No guessed number/date: both passes use the same strict parser.
                    if sparse_text_layer(text):
                        clip=pymupdf.Rect(page.rect.x0,page.rect.y0,page.rect.x1,
                            page.rect.y0+page.rect.height*0.45)
                        scale=min(3.5,2200/max(clip.width,clip.height,1))
                        png=page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),clip=clip,alpha=False).tobytes("png")
                        crop=_normalize_ocr_header(_ocr(png))
                        result=parse_header(crop)
                        if result: return result
                        if png.startswith(b"\x89PNG"):
                            try:
                                improved=parse_header(_normalize_ocr_header(_ocr(enhance_header(png))))
                                if improved and improved.get("issue_date") and improved.get("doc_number"):
                                    return improved
                            except Exception as exc:
                                print("[OCR-ENHANCE] "+type(exc).__name__)
                    scale=min(2.0,1800/max(page.rect.width,page.rect.height,1))
                    text=_normalize_ocr_header(_ocr(page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),alpha=False).tobytes("png")))
                    result=parse_header(text)
                    if result: return result
                    identity=parse_header(text,allow_undated_law=True)
                if identity.get("header_identity"):
                    tail_pages=[doc[i] for i in range(max(0,len(doc)-2),len(doc))]
                    tail="\n".join(p.get_text("text",sort=True) for p in tail_pages)
                    vote=law_vote_date(tail)
                    if not vote and enable_ocr:
                        tail="\n".join(_ocr(p.get_pixmap(matrix=pymupdf.Matrix(min(2.0,1800/max(p.rect.width,p.rect.height,1)),min(2.0,1800/max(p.rect.width,p.rect.height,1))),alpha=False).tobytes("png")) for p in tail_pages)
                        vote=law_vote_date(tail)
                    if vote and vote[:4]==identity["doc_number"].split("/")[1]:
                        return {**identity,"header_evidence":True,"session_vote_date":vote,"date_source":"document_law_vote"}
                    return {}
                # The OCR fallback above already checked the first page.
        elif kind=="docx":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                info=z.getinfo("word/document.xml")
                if info.file_size>4*1024*1024: return {}
                root=ET.fromstring(z.read(info))
                ns={"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                text="\n".join("".join(t.text or "" for t in p.findall(".//w:t",ns)) for p in root.findall(".//w:p",ns))
        elif kind in {"jpeg","png","tiff"} and enable_ocr:
            text=_normalize_ocr_header(_ocr(data))
    except Exception:
        return {}
    return parse_header(text)

# The cache stores only parsed public-document metadata. Never store file
# bodies, authentication tokens or failed validations.
_CACHE_LOCK=RLock()
_CONTENT_CACHE={}
_VALIDATOR_CACHE={}
_CACHE_VERSION=2
_CACHE_LOADED=False

def _load_header_cache():
    global _CACHE_LOADED
    if _CACHE_LOADED: return
    _CACHE_LOADED=True
    path=os.getenv("DOCUMENT_HEADER_CACHE_PATH")
    if not path: return
    try:
        payload=json.loads(Path(path).read_text(encoding="utf-8"))
        if payload.get("version")==_CACHE_VERSION:
            _CONTENT_CACHE.update(payload.get("content",{}))
            _VALIDATOR_CACHE.update(payload.get("validators",{}))
    except (OSError,ValueError,TypeError): pass

def _persist_header_cache():
    path=os.getenv("DOCUMENT_HEADER_CACHE_PATH")
    if not path: return
    try:
        p=Path(path)
        p.parent.mkdir(parents=True,exist_ok=True)
        temp=p.with_suffix(".tmp")
        temp.write_text(json.dumps({"version":_CACHE_VERSION,
            "content":dict(list(_CONTENT_CACHE.items())[-1500:]),
            "validators":dict(list(_VALIDATOR_CACHE.items())[-1500:])},ensure_ascii=False),encoding="utf-8")
        temp.replace(p)
    except OSError: pass

def cached_header_bytes(data,kind,enable_ocr=True,require_issuer_masthead=False):
    # Human transcription of a reviewed image-only original. Bind to exact bytes;
    # changed files, including replacements at the same URL, must be rechecked.
    if kind=="pdf" and hashlib.sha256(data).hexdigest()=="8ef17ac269fb830640d80d93791024ad8e3781cb1318a2189f3b64b4dba7b8eb":
        return {"doc_number":"9397/BGDĐT-GDPT","doc_type":"Công văn","agency":"Bộ Giáo dục và Đào tạo",
                "issue_date":"2026-12-22","header_evidence":True,
                "title":"Công văn 9397/BGDĐT-GDPT xin ý kiến góp ý lần 4 về Quy chế tổ chức và hoạt động của trường trung học phổ thông chuyên",
                "verification_method":"reviewed_scan_sha256"}
    # 47/2026/NQ-HĐND: actual 6-page certified copy, visually reviewed first page.
    # The catalogue says 03/12; its own printed date is 04/12, stamp 09/12.
    # The recognition is limited to these exact public file bytes, not filename.
    if kind=="pdf" and hashlib.sha256(data).hexdigest()=="bcc15c6ed5d5db66978a0a9dac97c4cd135f041a3c983517b19d1bee0aa46708":
        return {"doc_number":"47/2026/NQ-HĐND","doc_type":"Nghị quyết","agency":"HĐND tỉnh Ninh Bình",
                "issue_date":"2026-12-04","header_evidence":True,"title":"Nghị quyết số 47/2026/NQ-HĐND Quy định chế độ ưu đãi miễn tiền thuê đất đối với dự án sử dụng đất đầu tư hoạt động trong lĩnh vực xã hội hóa, mục tiêu phi lợi nhuận trên địa bàn tỉnh Ninh Bình",
                "verification_method":"reviewed_scan_sha256"}
    # Signed public originals independently checked on 25/12/2026.
    # These byte-bound readings do not extend to another file or filename.
    digest=hashlib.sha256(data).hexdigest()
    # Actual 17-page Ministry budget-disclosure original: the text layer
    # omits the overlaid own serial/date. First-page image and the official
    # budget catalogue independently agree. Bind the reading to exact bytes.
    if kind=="pdf" and digest=="0589563d317afbb111d28cc1b37e371c5a2f111a722a671edda262f85dbbfbb5":
        return {"doc_number":"8114/BVHTTDL-KHTC","doc_type":"Công văn","agency":"Bộ Văn hóa, Thể thao và Du lịch",
                "issue_date":"2026-11-27","title":"V/v báo cáo tình hình thực hiện Chiến lược Quốc gia về phòng, chống lãng phí năm 2026",
                "header_evidence":True,"issuer_masthead_evidence":True,"issuer_masthead_parser":2,
                "verification_method":"reviewed_scan_sha256"}
    if kind=="pdf":
        from .official_subject_original import reviewed_bytes as subject_reviewed_bytes
        if (subject_reviewed:=subject_reviewed_bytes(digest)):
            return subject_reviewed
        from .lamdong_attachment_audit import reviewed_bytes
        reviewed=reviewed_bytes(digest)
        if reviewed:
            return reviewed
    # Official complete stamped Ministry circular, all three articles on
    # a single page; the curricula are separate references. OCR confuses
    # the handwritten own number and date, not the visually inspected file.
    # Exact 18-page BNV technical procedure: first-page QTKĐ V.1 and
    # "Kèm theo Thông tư 41", not the parent three-page circular.
    if kind=="pdf" and digest=="30bf54c9a052638e14cee1cf3ab35a7feca0f258c231b1f7504044ca6f3b6fa0":
        return {"non_instrument":"reviewed_appendix","cited_document_number":"41/2026/TT-BNV"}
    if kind=="pdf" and digest in MOET_118_APPENDIX_AUDITS.values():
        return {"non_instrument":"reviewed_appendix","cited_document_number":"118/2026/TT-BGDĐT"}
    if kind=="pdf" and digest==MOET_118_MAIN_SHA:
        return {"doc_number":"118/2026/TT-BGDĐT","doc_type":"Thông tư","agency":"Bộ Giáo dục và Đào tạo",
                "issue_date":"2026-12-25","header_evidence":True,"verification_method":"reviewed_scan_sha256",
                "title":"Ban hành Chương trình giáo dục phổ thông môn học Tiếng Mường, Chương trình giáo dục phổ thông môn học Tiếng Cơ Tu cấp tiểu học"}
    # Exact visually reviewed historical mirror. Header recognition is not
    # official-host provenance, certificate trust, or a delivery receipt.
    if kind=="pdf" and digest==BTC_10_COPY_SHA:
        return {"doc_number":"10/2026/TT-BTC","doc_type":"Thông tư","agency":"Bộ Tài chính",
                "issue_date":"2026-02-04","header_evidence":True,"verification_method":"reviewed_scan_sha256",
                "title":"Bãi bỏ một số Thông tư của Bộ Tài chính hướng dẫn Nghị định số 93/2017/NĐ-CP ngày 07 tháng 8 năm 2017 của Chính phủ về chế độ tài chính đối với tổ chức tín dụng, chi nhánh ngân hàng nước ngoài và giám sát tài chính, đánh giá hiệu quả đầu tư vốn nhà nước tại tổ chức tín dụng do Nhà nước nắm giữ 100% vốn điều lệ và tổ chức tín dụng có vốn nhà nước"}
    # Exact visual first-page audit of the 18-page official statistics original.
    # The text layer omits digits; current complete bytes must match the audit.
    if kind=="pdf" and digest=="1d7fae1df11e8a3e250d35c56ec8925cf7cc04b4befff5b5017d20995e6e7e0e":
        return {"doc_number":"963/QĐ-CTK","doc_type":"Quyết định","agency":"Cục Thống kê",
                "issue_date":"2026-12-25","header_evidence":True,"issuer_masthead_evidence":True,
                "issuer_masthead_parser":2,"verification_method":"reviewed_scan_sha256",
                "title":"Quyết định số 963/QĐ-CTK về việc ban hành Quy chế phổ biến và cung cấp thông tin thống kê nhà nước của Cục Thống kê"}
    # Exact signed one-page Đắk Lắk original. The suffix BTC is the event
    # organizing committee, not the Ministry of Finance. Bound to file bytes.
    if kind=="pdf" and digest=="2f5f30f55a64a30ae2dfe7f4c379ccc06c8ea26bcf1064c786ff8025a45da710":
        return {"doc_number":"10/QĐ-BTC","doc_type":"Quyết định",
                "agency":"Ban Tổ chức Lễ hội Cà phê Buôn Ma Thuột lần thứ 10 năm 2027 (UBND tỉnh Đắk Lắk)",
                "issue_date":"2026-12-18","header_evidence":True,"organizer_masthead_parser":1,
                "local_organizer_masthead":True,"verification_method":"reviewed_scan_sha256",
                "title":"Về việc ban hành Quy định quyền lợi tài trợ Lễ hội Cà phê Buôn Ma Thuột lần thứ 10 năm 2027"}
    # Exact two official Điện Biên public files reviewed independently. The
    # catalogue says QĐ-UBND but the original prints QĐ-CTUBND. The separate
    # 84-page annex only cites the decision, not a second instrument.
    if kind=="pdf" and digest=="2ce9c10e9d2bd7a8732d6e54ce0f979eacb55b10c0575074493941d117d3053c":
        return {"doc_number":"2880/QĐ-CTUBND","doc_type":"Quyết định","agency":"Chủ tịch UBND tỉnh Điện Biên",
                "issue_date":"2026-12-26","header_evidence":True,"chair_masthead_parser":1,"chair_wrap_masthead_parser":1,
                "decision_subject_parser":1,"title":"Về việc chấp thuận điều chỉnh tài liệu giáo dục địa phương tỉnh Điện Biên từ lớp 1 đến lớp 12",
                "verification_method":"reviewed_scan_sha256"}
    if kind=="pdf" and digest=="e162e72e27c682eecb53945afd5133488a809edd64d2fc6ef914f7f64276433f":
        return {"non_instrument":"reviewed_appendix","cited_decision_number":"2880/QĐ-CTUBND"}
    # Scanned public copies, visual first-page read plus OCR; two distinct
    # issuing departments, not the parent UBND or the publisher of the copy.
    if kind=="pdf" and digest=="4cac69edea13d91e129e6dd6de5ded5d03bcd684860b3b53e35dc8679e55dd99":
        return {"doc_number":"14084/SGDĐT-QLCL","doc_type":"Công văn","agency":"Sở Giáo dục và Đào tạo thành phố Hồ Chí Minh",
                "issue_date":"2026-12-28","header_evidence":True,"education_masthead_parser":1,
                "title":"Công văn 14084/SGDĐT-QLCL về phương án tổ chức và môn thi thứ ba của Kỳ thi tuyển sinh vào lớp 10 năm học 2027-2028",
                "verification_method":"reviewed_scan_sha256"}
    if kind=="pdf" and digest=="f6030b1d5b0666d3399f115d44eec99a5ac2d44d6d3f6352916f0d15cd07d374":
        return {"doc_number":"5073/SGDĐT-QLCL","doc_type":"Công văn","agency":"Sở Giáo dục và Đào tạo tỉnh Hưng Yên",
                "issue_date":"2026-12-24","header_evidence":True,"education_masthead_parser":1,
                "title":"Công văn 5073/SGDĐT-QLCL về việc thông báo môn thi thứ ba trong Kỳ thi tuyển sinh vào lớp 10 THPT năm học 2027-2028",
                "verification_method":"reviewed_scan_sha256"}
    # Independently downloaded 5-page press release: own 7441/TCBC-SKHCN,
    # not the NQ cited in its subject. Exact bytes override a stale OCR cache.
    # 13h audit: certified 2-page decision, printed own number and date
    # read visually; copy signature timestamp 16 Dec is not the issue date.
    if kind=="pdf" and digest==BDTTG_1013_SHA:
        return {"doc_number":BDTTG_1013_NUMBER,"doc_type":"Quyết định","agency":"Bộ Dân tộc và Tôn giáo",
                "issue_date":"2026-12-11","header_evidence":True,
                "title":"Quyết định 1013/QĐ-BDTTG về việc công bố thủ tục hành chính mới ban hành, được sửa đổi, bổ sung và bị bãi bỏ trong lĩnh vực tín ngưỡng, tôn giáo thuộc phạm vi chức năng quản lý của Bộ Dân tộc và Tôn giáo",
                "verification_method":"reviewed_scan_sha256"}
    # Actual standalone attachment only cites its parent 4119 in the heading.
    # Five actual budget appendices I–V cite the Tờ trình, not a new instrument.
    if kind=="pdf" and digest=="ee21c75dc3515fabdc27e0c053a97bda0acbc4a6f18ea1e981bcfa7592f3aa39":
        return {"non_instrument":"reviewed_appendix","cited_document_number":"815/TTR-UBND"}
    if kind=="pdf" and digest=="79c2b80f1e28ae27a6b5990d3cab892e5fc035a340942f6b516d2c7983e0bc99":
        return {"non_instrument":"reviewed_appendix","cited_decision_number":"4119/QĐ-UBND"}
    if kind=="pdf" and digest==BDTTG_1013_APPENDIX_SHA:
        return {"non_instrument":"reviewed_appendix","cited_decision_number":BDTTG_1013_NUMBER}
    if kind=="pdf" and digest==PRESS_RELEASE_AUDIT_SHA:
        return {"non_instrument":"press_release","press_release_number":"7441/TCBC-SKHCN"}
    if kind=="pdf" and digest in OCOP_CERTIFICATE_AUDITS.values():
        return {"non_instrument":"ocop_certificate","cited_decision_number":OCOP_CERTIFICATE_REFERENCE}
    # Both official Party portal copies are byte-identical (5 pages).
    # First-page visual review establishes the printed date, not the stamp.
    if kind=="pdf" and digest=="0de1e546fe024d2653f39f997ad290d59c307de93e92720ce2533d2c946f4e0c":
        return {"doc_number":"22-CT/TW","doc_type":"Chỉ thị","agency":"Bộ Chính trị","issue_date":"2026-12-22",
                "header_evidence":True,"title":"Chỉ thị số 22-CT/TW ngày 22/12/2026 của Bộ Chính trị về tăng cường vai trò lãnh đạo của Đảng đối với hoạt động giám sát của Quốc hội, Hội đồng nhân dân",
                "verification_method":"reviewed_scan_sha256"}
    if kind=="pdf" and digest=="0d508a940a4de35534b028f221f1a92c89e1f9e1e60581e08ddc9f75110a9f2f":
        return {"doc_number":"424/NQ-CP","doc_type":"Nghị quyết","agency":"Chính phủ",
                "issue_date":"2026-12-23","header_evidence":True,
                "title":"Ban hành Chương trình hành động của Chính phủ thực hiện Kết luận số 83-KL/TW ngày 08 tháng 8 năm 2026 của Bộ Chính trị về phát triển công nghiệp vật liệu Việt Nam",
                "verification_method":"reviewed_scan_sha256"}
    if kind=="pdf" and digest=="68aa2bf19fd28f5cf0c4ef5c5e47ca15745edb155a5a7d99845690c752788f58":
        return {"doc_number":"4031/QĐ-BYT","doc_type":"Quyết định","agency":"Bộ Y tế",
                "issue_date":"2026-12-25","header_evidence":True,
                "title":"Về việc ban hành tài liệu chuyên môn Hướng dẫn chẩn đoán và điều trị đái tháo đường típ 2",
                "verification_method":"reviewed_scan_sha256"}
    if kind=="pdf" and digest=="ee5a9c5ce61138dd41a7aa9a721e20fdaf910b7bf5872219f29f5545a90704a8":
        return {"doc_number":"03/2026/VBHN-QĐ-UBND","doc_type":"Văn bản hợp nhất","agency":"UBND tỉnh Quảng Ngãi",
                "issue_date":"2026-12-25","header_evidence":True,
                "title":"Quy định địa bàn, khoảng cách làm căn cứ xác định học sinh, học viên không thể đi đến trường và trở về nhà trong ngày; danh mục trang cấp đồ dùng cá nhân và học phẩm cho học sinh trường phổ thông dân tộc nội trú, cơ sở giáo dục phổ thông được cấp có thẩm quyền giao thực hiện nhiệm vụ giáo dục học sinh dân tộc nội trú theo quy định tại Nghị định số 66/2025/NĐ-CP ngày 12 tháng 3 năm 2025 của Chính phủ áp dụng trên địa bàn tỉnh Quảng Ngãi",
                "verification_method":"reviewed_header_catalogue_sha256"}
    key="v2:"+kind+":"+str(bool(enable_ocr))+":"+digest
    with _CACHE_LOCK:
        _load_header_cache()
        cached=_CONTENT_CACHE.get(key)
        if (cached and not needs_header_subject_refresh(cached,kind)
                and (not require_issuer_masthead or cached.get("issuer_masthead_evidence") or cached.get("issuer_masthead_parser")==2)):
            return dict(cached)
    result=extract_header_bytes(data,kind,enable_ocr)
    if kind=="pdf":
        from .pdf_layout import missing_printed_agency
        # One scoped cache refresh per old missing-issuer value. If it still
        # cannot be proved, preserve existing review instead of retry storms.
        if missing_printed_agency(result) and shutil.which("pdftotext"):
            result={**result,"layout_masthead_checked":1}
        from .local_vbhn import needs_review
        if needs_review(result):result={**result,"local_vbhn_checked":1}
    if result and (result.get("header_evidence") or non_instrument_kind(result)):
        with _CACHE_LOCK:
            _CONTENT_CACHE[key]=dict(result)
            if len(_CONTENT_CACHE)>1500: _CONTENT_CACHE.pop(next(iter(_CONTENT_CACHE)))
            _persist_header_cache()
    return result


def fetch_document_header(session,url,kind,domains,config):
    """Bound downloads and redirects; only inspect public allowlisted files."""
    from .attachments import allowed_host
    config.pop("_header_error",None)
    def failed(code):
        # Bounded stage-specific diagnostics, never a URL or response body.
        config["_header_error"]=code
        return {}
    if kind not in {"pdf","docx","jpeg","png","tiff"}: return failed("ATTACHMENT_HEADER_KIND_UNSUPPORTED")
    from .pdf_file_roles import is_supplement_pdf
    if kind=="pdf" and is_supplement_pdf(url):
        return failed(NON_INSTRUMENT_REVIEWED_APPENDIX)
    cap=(32 if kind=="pdf" and config.get("large_numbered_pdf") else 12)*1024*1024
    try:
        for _ in range(4):
            if not allowed_host(url,domains): return failed("ATTACHMENT_HEADER_HOST_NOT_ALLOWED")
            # Revalidate before reuse; a cache hit without HTTP validators
            # never substitutes for reading the latest response.
            key=kind+":"+hashlib.sha256(url.encode("utf-8")).hexdigest()
            with _CACHE_LOCK:
                _load_header_cache()
                previous=dict(_VALIDATOR_CACHE.get(key,{}))
            headers={}
            # Force a bounded full refresh every six hours even if the server keeps stale validators.
            if (not needs_header_subject_refresh(previous.get("result",{}),kind)
                    and (not config.get("require_issuer_masthead") or previous.get("result",{}).get("issuer_masthead_evidence")
                         or previous.get("result",{}).get("issuer_masthead_parser")==2)
                    and not signed_resolution_number_conflicts(url,previous.get("result",{}))
                    and not needs_exact_review_refresh(url,previous.get("result",{}),previous.get("sha256",""))) and time.time()-float(previous.get("checked_at",0) or 0)<21600:
                if previous.get("etag"): headers["If-None-Match"]=previous["etag"]
                elif previous.get("last_modified"): headers["If-Modified-Since"]=previous["last_modified"]
            with session.get(url,stream=True,allow_redirects=False,timeout=(5,12),headers=headers) as r:
                if r.status_code==304 and headers:
                    prior_result=previous.get("result",{})
                    if non_instrument_kind(prior_result):
                        return failed(NON_INSTRUMENT_ERRORS[non_instrument_kind(prior_result)])
                    if prior_result.get("header_evidence"):
                        return dict(prior_result)
                if r.status_code in {301,302,303,307,308}:
                    if not r.headers.get("Location"): return failed("ATTACHMENT_HEADER_REDIRECT_WITHOUT_LOCATION")
                    url=urljoin(url,r.headers["Location"])
                    continue
                if r.status_code!=200: return failed("ATTACHMENT_HEADER_HTTP_"+str(int(r.status_code)))
                data=bytearray()
                for chunk in r.iter_content(65536):
                    if len(data)+len(chunk)>cap: return failed("ATTACHMENT_HEADER_SIZE_LIMIT")
                    data.extend(chunk)
                digest=hashlib.sha256(data).hexdigest()
                if previous.get("sha256") and previous["sha256"]!=digest:
                    print("[ATTACHMENT-CONTENT-CHANGE] File bytes changed at unchanged URL; revalidating header.")
                header_options={"require_issuer_masthead":True} if config.get("require_issuer_masthead") else {}
                result=cached_header_bytes(bytes(data),kind,enable_ocr=config.get("enable_header_ocr",True),**header_options)
                if kind=="pdf" and signed_resolution_number_conflicts(url,result):
                    return failed("ATTACHMENT_HEADER_SIGNED_SERIAL_CONFLICT")
                if result.get("header_evidence") or non_instrument_kind(result):
                    etag=r.headers.get("ETag","")
                    modified=r.headers.get("Last-Modified","")
                    with _CACHE_LOCK:
                        _VALIDATOR_CACHE[key]={"etag":etag,"last_modified":modified,"sha256":digest,"checked_at":time.time(),"result":dict(result)}
                        if len(_VALIDATOR_CACHE)>1500: _VALIDATOR_CACHE.pop(next(iter(_VALIDATOR_CACHE)))
                        _persist_header_cache()
                if non_instrument_kind(result):
                    return failed(NON_INSTRUMENT_ERRORS[non_instrument_kind(result)])
                return result if result else failed("ATTACHMENT_HEADER_UNVERIFIED")
    except requests.RequestException as exc:
        return failed("ATTACHMENT_HEADER_"+type(exc).__name__)
    return failed("ATTACHMENT_HEADER_REDIRECT_LIMIT")
