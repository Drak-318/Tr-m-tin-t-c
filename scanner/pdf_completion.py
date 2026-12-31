"""Independent, bounded completion of original public PDFs for central NĐ/TT."""
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit, parse_qs
import re
from pathlib import Path
import json
from .persistent_memory import DATA_DIR, _read_json, _write_json, record_documents
from .normalizer import (normalize_document_number, canonicalize_url,
    document_type_from_number, issuer_from_document_number, is_draft_title,
    is_local_scope, make_fingerprint, document_identity, classify_document,
    has_verified_original_attachment, reconcile_listing_number, is_legal_news_article,
    government_subject_only_citation, government_resolution_detail_key)
from .date_verifier import parse_date, VIETNAM_TZ
from .pdf_file_roles import is_supplement_pdf

# Exact audited full ministry-signed bytes served from observed public publications.
# Integrity was checked with pdfsig; the local certificate trust chain was not
# established. This is a pinned provenance exception, not a government-host allowlist.
SIGNED_MINISTRY_AUDIT_ORIGINS = {
    "09/2026/TT-BTP": ("https://eaktur.daklak.gov.vn/uploads/xa-eaktur/van-ban/thongtuchedobckstthc63917710175342649509.pdf",
        "https://eaktur.daklak.gov.vn/toan-van-thong-tu-so-09-2026-tt-btp-cua-bo-tu-phap-quy-dinh-che-do-bao-cao-ve-cong-tac-kiem-soat-thu-tuc-hanh-chinh-9411.html",
        "b0c578f05ec4e66c649739d9806aab2841ccd1d2d4f40448e955a458ab1f1726", 456333, 8, "Bộ Tư pháp"),
    "12/2026/TT-BVHTTDL": ("https://bvhttdl.gov.vn/uploads/pdf/2026/05/26/tt-12.pdf",
        "https://bvhttdl.gov.vn/van-ban-chi-tiet?vbid=122803",
        "5f2fb1b0235a77a2e90f834eaab490e5ecf64aca34a22091e261343d2a283526", 638540, 9, "Bộ Văn hóa - Thể thao và Du lịch"),
    "29/2026/TT-BNV": ("https://thankhe.hungyen.gov.vn/uploads/files/2026/11/10/Th%C3%B4ng%20t%C6%B0%20s%E1%BB%91%2029%20c%E1%BB%A7a%20B%E1%BB%99%20N%E1%BB%99i%20v%E1%BB%A5.pdf",
        "https://thankhe.hungyen.gov.vn/trien-khai-thuc-hien-thong-tu-so-292026tt-bnv-ngay-30102026-cua-bo-truong-bo-noi-vu-c21311.html",
        "cdf6900bc6f8ec4706bfad03cac3973ccccf2e86d3e4cb30fb9b5aacfc52a85d", 981258, 4, "Bộ Nội vụ"),
    "30/2026/TT-BNV": ("https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/11.2026/30-2026-TT-BNV.pdf",
        "https://vpubnd.daklak.gov.vn/Documents/Detail/12601?alias=v-v-trien-khai-thong-tu-so-30-2026-tt-bnv-ngay-30-10-2026-cua-bo-noi-vu",
        "4569e181415f50723bbf9c39e0ae6f8ae0aff818e42b7794aff9811edb360aa3", 1960423, 21, "Bộ Nội vụ"),
    "24/2026/TT-BVHTTDL": ("https://bvhttdl.gov.vn/uploads/pdf/2026/09/29/tt-24.pdf",
        "https://bvhttdl.gov.vn/Pages/van-ban-quan-ly.aspx?Page=2&nhom=1",
        "392278cce2655e191730aad504e390f391f3f2b0a3867c413ab412eb4545e037", 929758, 10, "Bộ Văn hóa - Thể thao và Du lịch"),
    "35/2026/TT-BTC": ("https://sngv.dongnai.gov.vn/vi/van-ban/detail/Thong-tu-3/?download=1&id=0",
        "https://sngv.dongnai.gov.vn/vi/van-ban/detail/Thong-tu-3/",
        "5bd606819e7caaa50cd2184907fd77d088af0dab13762a39d21ee79305cfc84f", 11132923, 25, "BỘ TÀI CHÍNH"),
    "55/2026/TT-BTC": ("https://dnieza.dongnai.gov.vn/Shared%20Documents/Thong%20tu%2055%20bieu%20mau%20dau%20tu.pdf",
        "https://dnieza.dongnai.gov.vn/Pages/newsdetail.aspx?CatId=104&NewsId=4972",
        "a6e6ded7247c2851ce8f258fb857e4a6d48e1da150601bc2f117fb8389ceb93e", 4773750, 205, "BỘ TÀI CHÍNH"),
}
# Exact historic copies cannot become active delivery proofs even if a registry flag changes.
SIGNED_HISTORICAL_ONLY = {"09/2026/TT-BTP": "2026-06-15", "35/2026/TT-BTC": "2026-03-31", "55/2026/TT-BTC": "2026-05-15", "12/2026/TT-BVHTTDL":"2026-05-22"}

# Exact independently audited metadata error: the provincial page labels
# 476 but its own attached full PDF says 46, and pages 2–145 match the
# official government PDF. Only the old number-only task can be retired.
NUMBER_ALIAS_AUDITS = {
    "27/2026/NĐ-CP": {
        "kind":"catalogue_citation", "correct_doc_number":"458/2026/NĐ-CP",
        "title":"Sửa đổi, bổ sung một số điều của Nghị định số 27/2026/NĐ-CP ngày 19 tháng 01 năm 2026 của Chính phủ quy định về Cơ sở dữ liệu quốc gia về cán bộ, công chức, viên chức",
        "misattributed_title":"Sửa đổi, bổ sung một số điều của Nghị định số 27/2026/NĐ-CP ngày 19 tháng 01 năm 2026 của Chính phủ quy định về Cơ sở dữ liệu quốc gia về cán bộ, công chức, viên chức 28/12/2026",
        "source_url":"https://vanban.chinhphu.vn/?pageid=27160&docid=220917",
        "official_catalogue":"https://chinhphu.vn/?pageid=27160&docid=220917",
        "official_pdf":"https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/458_2026_ndcp_28122026-signed.signed.pdf",
        "official_fingerprint":"36264824f26342fe6900ea8d12ac210c90621ac6705359dfa8c5ba17e3ea94bc",
        "agency":"Chính phủ", "issue_date":"2026-12-28", "audited_on":"2026-12-29",
        "receipt_run":52487816715
    },
    "476/2026/TT-BNNMT": {
        "correct_doc_number": "46/2026/TT-BNNMT",
        "title": "Quy định Kiến trúc dữ liệu, Khung quản trị, quản lý dữ liệu và Từ điển dữ liệu lĩnh vực giảm nghèo",
        "source_url": "https://snn.quangngai.gov.vn/van-ban-quy-pham-phap-luat/quy-dinh-kien-truc-du-lieu-khung-quan-tri-quan-ly-du-lieu-va-tu-dien-du-lieu-linh-vuc-giam-ngheo.html",
        "source_pdf": "https://snn.quangngai.gov.vn/upload/2006768/20261102/2__du_thao_thong_tu_28102026_-_final_261030085753__30102026090205_signed_9bec9.pdf",
        "source_fingerprint": "147d947edd3d57e6e4e5d7bbba3dcbdd74948d8445806f36167c3f965058941d",
        "source_sha256": "6071e03216298a05f72d18a9ac7e0042677c0c755a6c3c30a202c108c8ae0c5d",
        "official_catalogue": "https://vanban.chinhphu.vn/?pageid=27160&docid=220126",
        "official_pdf": "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/46-bnnmt.signed.pdf",
        "official_fingerprint": "e66e295e089c1e9f75015bc67fe86e9db3545735e9f9f0a612b3365b7b8bbba6",
        "official_sha256": "eeabf6bf5c1f0f0202b3a64de24b6a2624ffe0925da04d4b9a67cc1c0550c3f5",
        "agency": "Bộ Nông nghiệp và Môi trường",
        "issue_date": "2026-10-29",
        "pages": 145,
        "identical_body_render_pages": 144,
        "audited_on": "2026-12-26"
    },
}

QUEUE_PATH=DATA_DIR/"pdf_completion_queue.json"
DOMAINS=("media.vietnamplus.vn","phapluat.gov.vn","sav.gov.vn","toaan.gov.vn","quochoi.vn","chinhphu.vn","baochinhphu.vn","cdnchinhphu.vn","vbpl.vn","moet.gov.vn","moh.gov.vn",
         "mof.gov.vn","mofa.gov.vn","moj.gov.vn","moha.gov.vn","moit.gov.vn","moc.gov.vn",
         "sbv.gov.vn","mae.gov.vn","bvhttdl.gov.vn","mst.gov.vn","mps.gov.vn",
         "mod.gov.vn","thanhtra.gov.vn","bdttg.gov.vn","bocongan.gov.vn","media.bcy.gov.vn","thuvienphapluat.vn","luatvietnam.vn","giaoduc.net.vn","daibieunhandan.vn","dbnd.1cdn.vn","dienbien.tnu.edu.vn","tnu.edu.vn","hcm.edu.vn","hanoi.edu.vn")

def pdf_reference(row):
    n=(normalize_document_number(row.get("doc_number")) if row.get("date_source")=="document_first_page" else reconcile_listing_number(row.get("title",""),row.get("doc_number")))
    n=re.sub(r"/TT-BGDDT$","/TT-BGDĐT",n)
    if government_subject_only_citation(row.get("title",""),n,row):
        return ""
    if not re.fullmatch(r"\d+/20\d{2}/(?:NĐ-CP|TT-(?:BTC|BTP|BYT|BXD|BCT|BNV|BNG|BGDĐT|BCA|BQP|TTCP|BKHCN|BNNMT|BNN|BTNMT|BTTTT|NHNN|BDTTG|BVHTTDL|KTNN|TANDTC|VPCP))",n):
        return ""
    kind=document_type_from_number(n)
    if row.get("doc_type") and row["doc_type"]!=kind:
        return ""
    if is_draft_title(row.get("title","")) or is_local_scope("",row.get("agency","")):
        return ""
    return n

def lead_reference(title,link,number="",evidence=None):
    """A public editorial slug is a lead only, never evidence of a signed file."""
    from .normalizer import extract_doc_info
    from urllib.parse import unquote
    kind,own=extract_doc_info(title)
    explicit=pdf_reference({**(evidence or {}),"doc_number":reconcile_listing_number(title,number or own),"title":title,"doc_type":kind or "","link":link})
    if explicit:
        return explicit
    if is_draft_title(title):
        return ""
    p=urlsplit(link or "")
    if (p.hostname or "").lower().removeprefix("www.")!="thuvienphapluat.vn":
        return ""
    slug=unquote(p.path.rsplit("/",1)[-1]).casefold()
    m=re.match(r"^(?:thong-tu|nghi-dinh)-(\d{1,5})(20\d{2})(?:tt-([a-z0-9]+)|nd-cp)(?:-|$)",slug)
    if not m:
        return ""
    suffix=("TT-"+m[3].upper()) if m[3] else "NĐ-CP"
    return pdf_reference({"doc_number":f"{m[1]}/{m[2]}/{suffix}","title":title})


def discovery_pdf_lead(item):
    """Keep an own typed catalogue identity separate from a cited NĐ/TT.

    The numbered/unnumbered PDF queue is only for central decrees/circulars.
    A positively identified other instrument remains available to ordinary
    discovery, but must not create a second search from its subject citation.
    """
    from .normalizer import extract_doc_info
    title=item.get("title","")
    page=public_url(item.get("source_url") or item.get("link"))
    supplied=normalize_document_number(item.get("doc_number"))
    own_kind=document_type_from_number(supplied)
    verified=bool(item.get("structured_number_evidence") or item.get("catalog_number_evidence")
                  or item.get("header_evidence") or item.get("date_source")=="document_first_page")
    if not page or (verified and supplied and own_kind and own_kind not in {"Nghị định","Thông tư"}):
        return None
    number=lead_reference(title,page,item.get("doc_number",""),item)
    # This exact already delivered catalogue record was misread as the old
    # cited decree. Do not create a second numbered or unnumbered search for it.
    audit=NUMBER_ALIAS_AUDITS["27/2026/NĐ-CP"]
    if (not number and title in {audit["title"],audit["misattributed_title"]}
            and government_resolution_detail_key(page)==government_resolution_detail_key(audit["official_catalogue"])):
        return None
    lead={"title":title[:500],"link":page,"doc_number":number,
          "doc_type":item.get("doc_type") or document_type_from_number(number),
          "agency":issuer_from_document_number(number) or item.get("agency",""),
          "source_published_date":item.get("source_published_date") or item.get("published_date")}
    if verified and number and supplied==number:
        lead.update({k:item[k] for k in ("structured_number_evidence","catalog_number_evidence","header_evidence","date_source") if k in item})
    if not number:
        # An explicitly typed non-NĐ/TT record must not be overwritten
        # by a reference quoted in its title, even before a number is known.
        if item.get("doc_type") and item["doc_type"] not in {"Nghị định","Thông tư"}:
            return None
        kind,_=extract_doc_info(title)
        if kind in {"Nghị định","Thông tư"} and not is_legal_news_article(page):
            lead["doc_type"]=kind
            return lead
    if pdf_reference(lead):
        from .normalizer import is_too_old
        if not is_too_old(title,number,60,item.get("published_date"),issue_date=item.get("issue_date")):
            return lead
    return None


def verified_pdf(row):
    return bool(row.get("attachment_kind")=="pdf" and has_verified_original_attachment(row))

def public_url(value):
    from .attachments import allowed_host
    value=str(value or "")
    try:
        p=urlsplit(value)
        if p.scheme!="https" or p.username or p.password or re.search(r"(?:token|secret|password|api[_-]?key|signature|session)=",p.query,re.I):
            return ""
        from .provincial_mirrors import mirror_public_file
        if value in {record[0] for record in SIGNED_MINISTRY_AUDIT_ORIGINS.values()}:
            return value
        # Exact government-published certified copy, verified against a second
        # byte-identical public attachment. No general provincial-host grant.
        if value == "https://bvdk.gialai.gov.vn/wp-content/uploads/2026/12/Thong-tu-34-2026-TT-BNV.pdf":
            return value
        # The Ministry of Science and Technology links its public circulars
        # from mst.gov.vn to this narrowly defined CDN file route.
        if (p.hostname=="mic.mediacdn.vn" and p.port in (None,443)
                and not p.query and not p.fragment
                and re.fullmatch(r"/document/20\d{2}/\d{2}/\d{2}/(?:tt\d{1,5}20\d{2}|\d{1,5}20\d{2}ttbkhcn0001)-\d{13,25}\.pdf",p.path,re.I)):
            return canonicalize_url(value)
        return canonicalize_url(value) if allowed_host(value,DOMAINS) else mirror_public_file(value)
    except ValueError:
        return ""

def document_delivery_link(row):
    """Select a safe provisional page link without treating it as original-file proof."""
    if has_verified_original_attachment(row):
        return public_url(row.get("attachment_url"))
    page=public_url(row.get("source_url") or row.get("link"))
    if not page or is_legal_news_article(page) or urlsplit(page).path.lower().endswith((".pdf",".doc",".docx",".zip",".rar")):
        return ""
    # A public page is not necessarily an original instrument. Only known
    # catalog/detail routes are eligible before first-page attachment proof.
    parts=urlsplit(page)
    host=(parts.hostname or "").lower().removeprefix("www.")
    path=parts.path.lower()
    params={k.lower():v for k,v in parse_qs(parts.query).items()}
    if host in {"chinhphu.vn","vanban.chinhphu.vn"} and path in {"","/"}:
        return page if params.get("pageid")==["27160"] and len(params.get("docid",[]))==1 and params["docid"][0].isdigit() else ""
    if host=="thuvienphapluat.vn" and path.startswith("/van-ban/") and path.endswith(".aspx"):
        return page
    if host=="luatvietnam.vn" and re.search(r"-d[12]\.html$",path):
        return page
    if (host=="vbpl.vn" or host=="vbpl.moj.gov.vn") and "vbpq" in path and len(params.get("itemid",[]))==1 and params["itemid"][0].isdigit():
        return page
    # Official ministry/provincial document-detail identifiers are not news
    # articles. Require structured own-number and issue-date evidence, not a
    # headline mentioning a different instrument.
    if (host.endswith(".gov.vn") and row.get("structured_issue_date_evidence")
            and (row.get("catalog_number_evidence") or row.get("structured_number_evidence"))
            and normalize_document_number(row.get("doc_number")) and parse_date(row.get("issue_date"))):
        from .source_urls import bvhttdl_detail_id
        if bvhttdl_detail_id(page) and row.get("structured_agency_evidence"):
            return page
        keys=("p_steering","docid","documentid","itemid")
        if any(len(params.get(k,[]))==1 and params[k][0].isdigit() for k in keys):
            return page
    return ""


def reverse_subject_key(title,kind,number=""):
    from .subject_dedup import subject_text
    value=subject_text(title,number,kind)
    # Remove only an explicit trailing publication/issue-date label.
    return re.sub(r"\s+ngày\s+\d{1,2}\s+\d{1,2}\s+20\d{2}$","",value).strip()

def schedule_subject(queue,row):
    """Unnumbered long subjects are hypotheses; never enter the seen set."""
    import hashlib
    title=str(row.get("title") or "")
    kind=row.get("doc_type") or ""
    page=public_url(row.get("source_url") or row.get("link"))
    if kind not in {"Nghị định","Thông tư"} or not page or is_draft_title(title) or is_local_scope("",row.get("agency","")):
        return False
    if normalize_document_number(row.get("doc_number")):
        return False
    from .school_law import implementation_subject_reference
    if implementation_subject_reference(page,title,kind):
        return False  # cited instrument is not the own subject
    subject=reverse_subject_key(title,kind)
    if len(subject)<45 or len(subject.split())<9:
        return False
    subjects=queue.setdefault("subjects",{})
    catalog=official_catalog_key(page)
    # Preserve existing entries (including closed ones). Presentation-only
    # URL aliases of the same detail and exact subject need no new search.
    if catalog and any(official_catalog_key(r.get("link",""))==catalog
                       and r.get("doc_type")==kind and reverse_subject_key(r.get("title",""),kind)==reverse_subject_key(title[:500],kind)
                       for r in subjects.values()):
        return True
    key=hashlib.sha256((kind+"|"+subject+"|"+page).encode()).hexdigest()
    subjects.setdefault(key,{"title":title[:500],"doc_type":kind,
        "link":page,"status":"pending","attempts":0,"created_at":now_iso()})
    return True

def reconcile_consolidated_subjects(queue,documents):
    """Close only proven misrouted VBHN subjects, retaining their full history.

    Require a unique exact Government catalogue ID, full normalized subject,
    issued date and exact confirmed Sheets receipt for the actual VBHN. Do
    not infer number from an article citation or mark a PDF delivered.
    """
    from .subject_dedup import subject_text
    pending=[r for r in queue.get("subjects",{}).values() if r.get("status")=="pending"]
    wanted={official_catalog_key(r.get("link","")) for r in pending}
    wanted.discard("")
    if not wanted:
        return 0
    candidates={}
    for d in documents:
        link=public_url(d.get("link"))
        key=official_catalog_key(link)
        if key not in wanted:
            continue
        ref=normalize_document_number(d.get("doc_number"))
        day=parse_date(d.get("document_date"))
        # Any competing confirmed own identity on this exact detail prevents
        # a terminal decision, even if only one row is a VBHN.
        agency=d.get("agency")
        if (not ref or not agency or not day or not str(d.get("date_basis","")).startswith("issue_date")
                or d.get("sheets_receipt")!=[d.get("doc_number"),agency,canonicalize_url(d["link"])]):
            continue
        candidates.setdefault(key,[]).append((ref,subject_text(d.get("title",""),ref,d.get("doc_type","")),d,day))
    closed=0
    for row in pending:
        key=official_catalog_key(row.get("link",""))
        items=candidates.get(key,[])
        if not items or len({(n,s) for n,s,_,_ in items})!=1:
            continue
        ref,subject,d,day=items[0]
        if (d.get("doc_type")!="Văn bản hợp nhất" or document_type_from_number(ref)!="Văn bản hợp nhất"
                or not subject or subject!=subject_text(row.get("title",""),"",row.get("doc_type",""))):
            continue
        row.update({"status":"resolved_non_pdf_lane","resolved_doc_number":ref,
                    "resolution":{"basis":"exact_catalogue_subject_confirmed_sheet",
                                  "catalogue_key":key,"link":d["link"],
                                  "issue_date":day.date().isoformat(),"fingerprint":d.get("fingerprint",""),
                                  "doc_type":"Văn bản hợp nhất"},
                    "updated_at":now_iso()})
        row.pop("retry_after",None)
        closed+=1
    return closed


def audited_subject_catalogues():
    path=Path(__file__).resolve().parents[1]/"subject_catalogue_audits.json"
    return _read_json(path,{}).get("catalogues",{})


def reconcile_audited_subjects(queue,audits=None,now=None):
    """Exact operator audits resolve misrouted subjects without a new lookup.

    The audit binds the observed queue title and official detail ID to an
    independently checked own number/date/type and an observed Sheet row.
    For NĐ/TT require the still-current exact original-PDF receipt in the
    numbered queue, rather than treating the catalogue as PDF proof.
    """
    audits=audited_subject_catalogues() if audits is None else audits
    now=now or datetime.now(timezone.utc)
    count=0
    for row in queue.get("subjects",{}).values():
        if row.get("status")!="pending":
            continue
        source=public_url(row.get("link",""))
        key=official_catalog_key(source) or ("source:"+source if source else "")
        audit=audits.get(key,{})
        # A school detail with independently observed labelled own
        # dispatch number and issue date is not the circular cited in its
        # heading. Classify the old misrouted subject only; no attachment
        # approval, receipt, deletion or mutation of the numbered queue.
        if audit.get("source_basis")=="school_implementation_detail":
            from .school_law import implementation_subject_reference
            cited=implementation_subject_reference(source,row.get("title",""),row.get("doc_type"))
            own=audit.get("labelled_own_number","")
            day=parse_date(audit.get("labelled_issue_date"))
            if (key.startswith("source:") and source==public_url(audit.get("source_url"))
                    and row.get("title")==audit.get("queued_title") and row.get("doc_type")==audit.get("queued_type")
                    and cited and cited==audit.get("cited_doc_number")
                    and re.fullmatch(r"\d{1,7}/SGDĐT-[A-ZĐ0-9-]+",own)
                    and normalize_document_number(own)==own and own!=cited
                    and audit.get("date_basis")=="labelled_issue_date" and day
                    and (vietnam_calendar_day(now)-day.date()).days>60):
                row.update({"status":"excluded_old_subject","resolved_doc_number":own,
                            "resolution":{"basis":"independent_school_implementation_detail_audit",
                                          "link":source,"issue_date":day.date().isoformat(),
                                          "cited_doc_number":cited,"attachment_error":audit.get("attachment_error","")},
                            "updated_at":now_iso()})
                row.pop("retry_after",None)
                count+=1
            continue
        # An independently audited exact consultation page with a labelled
        # old meeting date is not an issued instrument or a PDF receipt.
        if (key.startswith("source:") and audit.get("source_basis")=="official_draft_consultation"
                and source==public_url(audit.get("source_url"))==public_url(audit.get("evidence_url"))
                and (urlsplit(source).hostname or "").endswith(".gov.vn")
                and audit.get("agency") and row.get("title")==audit.get("queued_title")
                and row.get("doc_type")==audit.get("queued_type")):
            meeting=parse_date(audit.get("meeting_date"))
            if meeting and (vietnam_calendar_day(now)-meeting.date()).days>60:
                row.update({"status":"excluded_non_issued_subject",
                            "resolution":{"basis":"independent_exact_draft_consultation_audit",
                                          "link":source,"meeting_date":meeting.date().isoformat()},
                            "updated_at":now_iso()})
                row.pop("retry_after",None)
                count+=1
            continue
        ref=normalize_document_number(audit.get("doc_number"))
        kind=document_type_from_number(ref)
        day=parse_date(audit.get("issue_date"))
        # An exact public archive can have an indexed first-page header
        # independently corroborated by labelled official Party metadata
        # even when the original server is temporarily unavailable. This
        # is history classification only, not a verified file or receipt.
        if audit.get("source_basis")=="indexed_own_header_and_independent_catalogue":
            indexed=urlsplit(audit.get("indexed_header_url",""))
            cat=urlsplit(audit.get("catalog_url",""))
            if (key.startswith("source:") and audit.get("historical_only") is True
                    and source==public_url(audit.get("source_url"))==public_url(audit.get("indexed_header_url"))
                    and indexed.fragment=="page=1" and indexed.hostname=="vimda.moh.gov.vn"
                    and indexed.path.startswith("/documents/")
                    and cat.scheme=="https" and cat.netloc=="tulieuvankien.dangcongsan.vn"
                    and cat.path.startswith("/he-thong-van-ban/van-ban-quy-pham-phap-luat/")
                    and not cat.query and not cat.fragment and ref and day
                    and ref==audit.get("indexed_number")==audit.get("catalogue_number")
                    and day.date().isoformat()==audit.get("indexed_issue_date")==audit.get("catalogue_issue_date")
                    and kind==audit.get("doc_type") and audit.get("agency")
                    and row.get("title")==audit.get("queued_title")
                    and row.get("doc_type")==audit.get("queued_type")
                    and (vietnam_calendar_day(now)-day.date()).days>60):
                row.update({"status":"excluded_old_subject","resolved_doc_number":ref,
                            "resolution":{"basis":"independent_indexed_header_and_labelled_catalogue",
                                          "link":audit["catalog_url"],"source_url":source,
                                          "issue_date":day.date().isoformat(),"doc_type":kind},
                            "updated_at":now_iso()})
                row.pop("retry_after",None)
                count+=1
            continue
        catalog=official_catalog_key(audit.get("catalog_url",""))
        # A separately audited ministry article is an exact URL, not a
        # lexical match or a wildcard for the ministry's other publications.
        source_alias=bool(source and key.startswith("source:") and catalog
                          and public_url(audit.get("source_url"))==source
                          and audit.get("source_basis") in {"explicit_own_reference_date","exact_historical_title_and_reference"})
        if (not catalog or (key!=catalog and not source_alias) or not ref or not day
                or kind!=audit.get("doc_type") or not audit.get("agency")
                or row.get("doc_type")!=audit.get("queued_type")
                or row.get("title")!=audit.get("queued_title")):
            continue
        # Exact labelled official issue date is enough to classify a truly
        # historical catalogue entry, but never to claim a PDF was delivered.
        if audit.get("historical_only") is True:
            # In an exact separately audited archive the queued label itself
            # must give the full own reference and issue date; never infer
            # age from a bare filename or an attachment's upload timestamp.
            historic_source=bool(source_alias and audit.get("source_basis")=="exact_historical_title_and_reference"
                                 and ref in row["title"] and day.strftime("%d/%m/%Y") in row["title"]
                                 and public_url(audit.get("listing_url")))
            if ((key!=catalog and not historic_source) or audit.get("date_basis")!="official_catalogue_issue_date"
                    or (vietnam_calendar_day(now)-day.date()).days<=60):
                continue
            row.update({"status":"excluded_old_subject","resolved_doc_number":ref,
                        "resolution":{"basis":"independent_exact_historical_catalogue_audit",
                                      "catalogue_key":catalog,"link":audit["catalog_url"],
                                      "issue_date":day.date().isoformat(),"doc_type":kind},
                        "updated_at":now_iso()})
            if historic_source:
                row["resolution"]["source_url"]=source
            row.pop("retry_after",None)
            count+=1
            continue
        if source_alias and audit.get("source_basis")!="explicit_own_reference_date":
            continue
        if (not re.fullmatch(r"[a-f0-9]{64}",str(audit.get("sheet_fingerprint","")))
                or not public_url(audit.get("sheet_link",""))):
            continue
        status="resolved_non_pdf_lane"
        resolution={"basis":"independent_exact_catalogue_and_sheet_audit","catalogue_key":catalog,
                    "link":audit["catalog_url"],"issue_date":day.date().isoformat(),
                    "doc_type":kind,"fingerprint":audit["sheet_fingerprint"]}
        if source_alias:
            resolution["source_url"]=source
        if kind in {"Nghị định","Thông tư"}:
            task=queue.get("items",{}).get(ref,{})
            proof=task.get("proof",{})
            # A separately read live Sheet PDF can corroborate an older
            # memory-only receipt when the exact legacy serial/date cell and
            # URL were audited. No arbitrary receipt is promoted.
            legacy=bool(task.get("receipt_status")=="confirmed_memory_receipt"
                        and audit.get("sheet_number")==ref+" "+day.strftime("%d/%m/%Y")
                        and audit.get("legacy_pdf_row_audited") is True
                        and proof.get("audit_sha256")==audit.get("pdf_sha256")
                        and re.fullmatch(r"[a-f0-9]{64}",str(audit.get("pdf_sha256",""))))
            if (task.get("status")!="delivered" or (not legacy and task.get("receipt_status") not in {"pdf_updated","pdf_already_present"})
                    or proof.get("doc_number")!=ref or proof.get("date")!=day.date().isoformat()
                    or (source_alias and (proof.get("agency")!=audit.get("agency")
                                         or proof.get("title")!=audit.get("proof_title")))
                    or proof.get("date_source")!="document_first_page" or proof.get("attachment_kind")!="pdf"
                    or public_url(proof.get("attachment_url"))!=public_url(audit["sheet_link"])):
                continue
            status="resolved_numbered_pdf"
            resolution.update({"receipt_status":task["receipt_status"],"pdf_url":proof["attachment_url"]})
        elif source_alias or kind not in {"Văn bản hợp nhất","Nghị quyết"} or official_catalog_key(audit["sheet_link"])!=key:
            continue
        row.update({"status":status,"resolved_doc_number":ref,"resolution":resolution,"updated_at":now_iso()})
        row.pop("retry_after",None)
        count+=1
    return count


def resolve_subject(row):
    """Search the full subject; accept only a unique original file with matching header."""
    from ddgs import DDGS
    from .normalizer import extract_doc_info
    from .review_evidence import verify_review_evidence
    subject=reverse_subject_key(row["title"],row["doc_type"])
    results=DDGS(timeout=10).text(row["title"][:250],region="vn-vi",max_results=5,backend="auto")
    candidates={}
    for hit in results or []:
        title=str(hit.get("title") or "")
        url=public_url(hit.get("href") or hit.get("url"))
        kind,number=extract_doc_info(title)
        ref=pdf_reference({"doc_number":number,"doc_type":kind,"title":title})
        if url and ref and kind==row["doc_type"] and reverse_subject_key(title,kind,number)==subject:
            candidates.setdefault(ref,url)
    if len(candidates)!=1:
        return None
    ref,url=next(iter(candidates.items()))
    evidence=verify_review_evidence({"link":url,"doc_number":ref,**({"deep_file":True} if urlsplit(url).path.lower().endswith(".pdf") else {})},allowed_domains=DOMAINS)
    if evidence.get("attachment_kind")!="pdf" or evidence.get("date_source")!="document_first_page" or normalize_document_number(evidence.get("doc_number"))!=ref:
        return None
    if not evidence.get("title") or reverse_subject_key(evidence["title"],row["doc_type"],ref)!=subject:
        return None
    return {**row,"doc_number":ref,"attachment_url":evidence["attachment_url"],
            "attachment_kind":"pdf","date_source":"document_first_page","issue_date":evidence.get("date"),"title":evidence["title"]}

def process_subjects(queue,limit=1,deadline=None):
    import time
    now=datetime.now(timezone.utc)
    for key,row in sorted(queue.get("subjects",{}).items(),key=lambda pair:(pair[1].get("attempts",0),pair[1].get("created_at",""))):
        if limit<=0 or (deadline is not None and time.monotonic()>=deadline):
            break
        if row.get("status")!="pending":
            continue
        try:
            if datetime.fromisoformat(row.get("retry_after",""))>now:
                continue
        except (ValueError,TypeError):
            pass
        limit-=1
        row["attempts"]=int(row.get("attempts",0))+1
        try:
            resolved=resolve_subject(row)
            if resolved and schedule(queue,resolved):
                row["status"]="number_verified"
                row["doc_number"]=resolved["doc_number"]
        except Exception as exc:
            row["last_error"]=type(exc).__name__
        row["retry_after"]=(now+timedelta(hours=2)).isoformat(timespec="seconds")
        save_queue(queue)

def load_queue():
    return _read_json(QUEUE_PATH,{"version":1,"items":{}})

def save_queue(queue):
    _write_json(QUEUE_PATH,queue)

def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def official_catalog_key(url):
    """Government catalogue filters are presentation-only for exact docid pages."""
    p=urlsplit(url)
    if p.hostname not in {"chinhphu.vn","vanban.chinhphu.vn"} or p.path!="/":
        return ""
    params={k.lower():v for k,v in parse_qs(p.query).items()}
    if params.get("pageid")==["27160"] and len(params.get("docid",[]))==1 and params["docid"][0].isdigit():
        return "gov:"+params["docid"][0]
    return ""


def school_attachment_retry_family(url):
    """Group retry aliases only, for the observed HCM public attachment route.

    The rotating opaque path components are never removed for retrieval. A
    repeated signed filename is not evidence of byte equality, identity, or
    a verified header; this key only prevents one likely file consuming all
    retry slots and resetting backoff. Limit to the two observed filename
    formats and this exact host/path; other attachments remain independent.
    """
    try:
        p=urlsplit(url)
        if (p.scheme!="https" or p.hostname!="kiemtra-phapche.hcm.edu.vn"
                or p.username or p.password or p.port is not None or p.query or p.fragment):
            return ""
    except ValueError:
        return ""
    m=re.fullmatch(
        r"/tai/[A-Za-z0-9_-]{80,512}/[A-Za-z0-9_-]{20,128}/"
        r"(\d{1,5}20\d{2}(?:ttbgddtsigned[0-9a-f]{9}|nd-cp\d{8}-signed)\.pdf)",
        p.path)
    return "hcm-attachment-retry:"+m[1] if m else ""


def candidate_key(url):
    return official_catalog_key(url) or school_attachment_retry_family(url) or url


def candidate_count(checks,url):
    key=candidate_key(url)
    if key==url:
        return int(checks.get(url,0))
    return sum(int(v) for u,v in checks.items() if candidate_key(u)==key)


def merge_pdf_candidates(entry, incoming):
    """Preserve official catalogue evidence and rotate other public candidates."""
    old = [url for url in dict.fromkeys(public_url(v) for v in entry.get("sources", [])) if url]
    new = [url for url in dict.fromkeys(public_url(v) for v in incoming) if url and url not in old]
    checks = entry.setdefault("candidate_checks", {})
    candidates = {}
    for url in old+new:
        key=candidate_key(url)
        if key not in candidates or (not checks.get(url) and not official_catalog_key(url)):
            # Select the unchanged, actually discovered URL; the retry family
            # is not fetchable and must never replace a proof or stored receipt.
            candidates[key]=url
    urls=list(candidates.values())
    # Reserve two catalogue entries, including a possible conflicting docid;
    # the first page must still prove the requested number and issue date.
    official=sorted((u for u in urls if official_catalog_key(u)),key=lambda u:candidate_count(checks,u))[:2]
    remaining=sorted((u for u in urls if u not in official),key=lambda u:(candidate_count(checks,u),u in old))
    entry["sources"]=(official+remaining)[:16]
    active={candidate_key(u) for u in entry["sources"]}
    inactive = [url for url in checks if candidate_key(url) not in active]
    for url in inactive[:-240]:
        checks.pop(url, None)
    return entry["sources"]


def vietnam_calendar_day(now=None):
    """Business day for Vietnamese issue dates; keep UTC retry timestamps."""
    now=now or datetime.now(VIETNAM_TZ)
    return now.astimezone(VIETNAM_TZ).date() if now.tzinfo is not None else now.date()


def reference_year_expired(ref, now=None):
    """Even the last possible issue day of this numbered year is too old."""
    m=re.fullmatch(r"\d+/(20\d{2})/(?:NĐ-CP|TT-[A-ZĐ0-9-]+)",ref or "")
    return bool(m and (vietnam_calendar_day(now)-datetime(int(m.group(1)),12,31).date()).days>60)


def schedule(queue,row,existing=False,now=None):
    ref=pdf_reference(row)
    if not ref and not row.get("doc_number") and not is_local_scope("",row.get("agency","")):
        ref=lead_reference(row.get("title",""),row.get("link",""))
    if not ref or reference_year_expired(ref,now):
        return False
    entries=queue.setdefault("items",{})
    entry=entries.setdefault(ref,{"status":"pending","attempts":0,"created_at":now_iso(),"sources":[]})
    if entry.get("status")=="delivered":
        return False
    if entry.get("status")=="excluded_old":
        # A metadata-only historical classification is not a first-page proof.
        # Reopen only if new independently verified own header evidence and
        # the exact central issuer establish a conflicting current issue day.
        resolution=entry.get("resolution") or {}
        day=parse_date(row.get("issue_date") or row.get("document_date") or row.get("verified_date"))
        today=vietnam_calendar_day(now)
        if (resolution.get("basis")!="corroborated_official_historical_date_only"
                or not day or not 0<=(today-day.date()).days<=60
                or day.date().isoformat()==resolution.get("issue_date")
                or row.get("date_source")!="document_first_page" or row.get("header_evidence") is not True
                or not verified_pdf(row) or row.get("agency")!=issuer_from_document_number(ref)
                or not public_url(row.get("attachment_url"))):
            return False
        entry["prior_historical_date_resolution"]={**entry.pop("resolution"),"prior_title":entry.get("title","")}
        entry.update(status="pending",lookup_status="pending",title=str(row.get("title") or ref)[:500])
        entry.pop("triage_reason",None)
    if entry.get("status")=="resolved_number_alias":
        alias=NUMBER_ALIAS_AUDITS.get(ref,{})
        # Reopen only on genuinely independent public evidence; the exact
        # mislabelled catalogue or its known 46 PDF cannot resurrect 476.
        incoming=[public_url(row.get(k)) for k in ("attachment_url","pdf_url","source_url","link")]
        # Non-catalogue URLs have an empty key and remain independent.
        key=government_resolution_detail_key if alias.get("kind")=="catalogue_citation" else official_catalog_key
        independent=[v for v in incoming if v and v not in {alias.get("source_url"),alias.get("source_pdf"),alias.get("official_pdf")}
                     and not (key(v) and key(v)==key(alias.get("official_catalogue","")))]
        if not independent:
            return False
        entry["prior_number_alias_resolution"]=entry.pop("resolution",{})
        entry.update(status="pending",title=str(row.get("title") or ref)[:500])
        entry.pop("triage_reason",None)
    # Regression examples are not a production priority signal.
    entry.pop("operator_reported",None)
    if existing:
        entry.setdefault("origin","historical_backlog")
    else:
        entry["origin"]="discovery"
        entry.setdefault("first_discovered_at",now_iso())
        entry["last_discovered_at"]=now_iso()
        if row.get("source_published_date"):
            day=parse_date(row["source_published_date"])
            if day:
                entry["source_posted_day"]=day.date().isoformat()
    previous_keys={candidate_key(u) for u in entry.get("sources",[]) if u}
    merge_pdf_candidates(entry, (row.get("attachment_url"), row.get("pdf_url"),
                                 row.get("source_url"), row.get("link")))
    # A genuinely new candidate can reopen a cooled-down lookup immediately.
    # Repeated discovery of the same catalogue alias must not defeat backoff.
    if entry.get("status")=="pending" and any(
            candidate_key(u) not in previous_keys and not candidate_count(entry.get("candidate_checks",{}),u)
            for u in entry["sources"]):
        entry.pop("retry_after",None)
    if existing:
        old=public_url(row.get("link"))
        if old and not entry.get("previous_link"):
            entry["previous_link"]=old
    entry.update({"doc_number":ref,"updated_at":now_iso()})
    if row.get("title") and not entry.get("title"):
        entry["title"]=str(row["title"])[:500]
    # Only first-page proof establishes readiness; a file suffix alone does not.
    if entry.get("status")!="ready" and verified_pdf(row) and public_url(row.get("attachment_url")):
        day=parse_date(row.get("issue_date") or row.get("document_date") or row.get("verified_date"))
        if day:
            entry["proof"]={"date":day.date().isoformat(),"attachment_url":public_url(row["attachment_url"]),
                "attachment_kind":"pdf","date_source":"document_first_page","doc_number":ref,
                "title":str(row.get("title") or ref)[:500]}
            entry["status"]="ready"
    return True

BNV41_REF="41/2026/TT-BNV"
BNV41_MAIN="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/41-bnv.signed.pdf"
BNV41_SUPPLEMENT="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/ii.1.qtkdv.1_2026sanbieudiendidong.pdf"


def hold_audited_bnv41_supplement(queue,row,now):
    """A real receiver receipt delivered a separate procedure as the main PDF.

    Reclassify only this audited, unchanged receipt. Keep all original receipt,
    proof and source history. The existing conflict guard prevents a write until
    a guarded repair revision is actually provided.
    """
    ref=BNV41_REF
    if (row.get("doc_number")!=ref or row.get("agency")!="Bộ Nội vụ"
            or row.get("link")!=BNV41_SUPPLEMENT or row.get("attachment_url")!=BNV41_SUPPLEMENT
            or row.get("fingerprint")!="7c340f131b9670cc1086578b9e315e447df26eb296057690b47c0ff8f77188d0"
            or row.get("sheets_receipt")!=[ref,"Bộ Nội vụ",BNV41_SUPPLEMENT]):
        return False
    task=queue.get("items",{}).get(ref,{})
    if (task.get("status")!="delivered" or task.get("receipt_status")!="pdf_updated"
            or task.get("doc_number")!=ref
            or task.get("proof",{}).get("attachment_url")!=BNV41_SUPPLEMENT
            or task.get("proof",{}).get("date")!="2026-12-30"
            or official_catalog_key(task.get("previous_link",""))!="gov:221005"
            or task.get("prior_supplement_receipt")):
        return False
    proof=audited_pdf_proof(ref,{**task,"status":"pending"},pdf_candidate_hints(),now)
    if not proof or proof.get("attachment_url")!=BNV41_MAIN:return False
    task["prior_supplement_receipt"]={"receipt_status":task.pop("receipt_status"),
        "proof":task.get("proof"),"previous_link":task.get("previous_link"),
        "sheets_receipt":list(row["sheets_receipt"]),"fingerprint":row["fingerprint"]}
    task.update(status="ready",proof=proof,previous_link=BNV41_SUPPLEMENT,
                delivery_error="PDF_CONFLICT",last_error="AUDITED_SUPPLEMENT_RECEIPT",
                lookup_status="verified",updated_at=now.isoformat(timespec="seconds"))
    merge_pdf_candidates(task,(BNV41_MAIN,BNV41_SUPPLEMENT))
    return True


def seed_existing(queue,documents,now=None):
    now=now or datetime.now(timezone.utc)
    count=0
    documents=list(documents)
    # Historical records may contain both a catalog link and the actual PDF.
    # Recognize old apparent PDFs as audit candidates, never blindly overwrite
    # them through completion of a second record for the same number.
    verified_refs={pdf_reference(row) for row in documents if verified_pdf(row)}
    for row in documents:
        if hold_audited_bnv41_supplement(queue,row,now):
            count+=1
            continue
        ref=pdf_reference(row)
        if ref and verified_pdf(row):
            task=queue.get("items",{}).get(ref)
            # A verified file in memory is not necessarily a confirmed Sheet write.
            # Require the exact per-document receipt, not a matching number alone.
            expected_link=canonicalize_url(row.get("link",""))
            if (task is not None and not task.get("previous_link") and expected_link
                    and expected_link==canonicalize_url(row.get("attachment_url",""))
                    and row.get("sheets_receipt")==[row.get("doc_number"),row.get("agency"),expected_link]
                    and row.get("agency")
                    and (not task.get("proof") or canonicalize_url(task["proof"].get("attachment_url",""))==expected_link)):
                task["status"]="delivered"
                task["receipt_status"]="confirmed_memory_receipt"
            elif task is None or task.get("status")=="pending":
                # Reuse first-page proof rather than repeat remote PDF lookup.
                # Do not reopen delivered/old or overwrite an existing ready proof.
                count+=int(schedule(queue,row,existing=True,now=now))
            continue
        if not ref or ref in verified_refs:
            continue
        link=str(row.get("link") or "")
        if urlsplit(link).path.lower().endswith(".pdf"):
            continue  # historical PDFs need a separate audit, not automatic replacement
        stamp=parse_date(row.get("document_date") or str(row.get("first_seen",""))[:10])
        if not stamp or not 0<=(vietnam_calendar_day(now)-stamp.date()).days<=60:
            continue
        count+=int(schedule(queue,row,existing=True,now=now))
    return count

def queue_time(value):
    try:
        stamp=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)
    except (ValueError,TypeError):
        return datetime.min.replace(tzinfo=timezone.utc)

def fresh_discovery(row,now):
    if row.get("origin")!="discovery":
        return False
    stamp=queue_time(row.get("first_discovered_at"))
    return timedelta(0)<=now-stamp<=timedelta(hours=24)

def pdf_candidate_hints():
    """Operator-curated public links from actual Sheet rows or official catalogues.
    Ordinary hints are discovery input only. Explicit independent first-page audits
    can establish proof; neither is a delivery receipt.
    """
    path=Path(__file__).resolve().parents[1]/"pdf_candidate_hints.json"
    try:
        data=json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):
        return {}


def untried_pdf_hint(ref,row,hints):
    hint=hints.get(ref)
    if not isinstance(hint,dict) or hint.get("triage_only") or row.get("status")!="pending":
        return ""
    url=public_url(hint.get("url"))
    if not url or not urlsplit(url).path.lower().endswith(".pdf"):
        return ""
    count=candidate_count(row.get("candidate_checks",{}),url)
    # One narrowly scoped retry of independently replayed exact bytes only
    # after a proven parser repair. Never accelerate HTTP denial, rate
    # limits, repeated attempts or unrelated candidates.
    parser_repaired={
        "54/2026/TT-BTC":"https://datafiles.nghean.gov.vn/nan-ubnd/2920/quantritintuc20265/1475597623thong-tu-so-54_2026_tt-btc.pdf",
        "06/2026/TT-BNV":"https://dinhcuong.quangngai.gov.vn/upload/2007030/20260519/Thong%20tu%2006_2026_TT-BNV%20ngay%2029.4.2026.pdf",
    }
    if (parser_repaired.get(ref)==url and count==1
            and row.get("last_attachment_error")=="ATTACHMENT_HEADER_UNVERIFIED"
            and row.get("last_direct_attachment_error")=="ATTACHMENT_HEADER_UNVERIFIED"):
        return url
    return url if not count else ""


def official_audit_origin(ref,link,catalog):
    """Accept only the known official file/catalogue route for this issuer.

    External catalogues are provenance, not first-page evidence. Do not extend
    this exception to arbitrary .gov.vn mirrors or first-page-only files.
    """
    from .official_subject_original import MOIT_PAGE, MOIT_PDF
    if ref=="92/2026/TT-BCT" and link==MOIT_PDF and catalog==MOIT_PAGE:
        return True  # exact independently inspected official Ministry original
    file=urlsplit(link)
    if file.hostname in {"datafiles.chinhphu.vn","moet.gov.vn"}:
        return True
    try:
        page=urlsplit(str(catalog or ""))
        if page.scheme!="https" or page.username or page.password or page.port not in (None,443):
            return False
        number,year,suffix=ref.split("/")
        if not number.isdigit() or not year.isdigit():
            return False
        path=file.path.lower()
        if file.hostname=="bocongan.gov.vn" and suffix=="TT-BCA":
            return (bool(re.fullmatch(r"/media/bca-media/library-[a-z0-9-]+-thong-tu-"+str(int(number))+"-"+year+r"\.pdf",path))
                    and page.hostname=="vanban.bocongan.gov.vn"
                    and page.path.startswith("/co-so-du-lieu-van-ban/")
                    and bool(re.search(r"-\d+$",page.path)))
        if file.hostname=="media.bcy.gov.vn" and suffix=="TT-BQP":
            params=parse_qs(page.query)
            return (path==f"/tw-bancoyeu/1/filevanbanchidao/tt{int(number)}.{year}bqp.pdf"
                    and page.hostname=="bcy.gov.vn" and page.path in ("","/")
                    and params.get("pageid")==["27218"]
                    and len(params.get("p_steering",[]))==1 and params["p_steering"][0].isdigit())
        if file.hostname=="mic.mediacdn.vn" and suffix=="TT-BKHCN":
            return (file.scheme=="https" and file.port in (None,443)
                    and not file.username and not file.password and not file.query and not file.fragment
                    and bool(re.fullmatch(r"/document/"+year+r"/\d{2}/\d{2}/(?:tt"+str(int(number))+year+r"|"+str(int(number))+year+r"ttbkhcn0001)-\d{13,25}\.pdf",path))
                    and page.hostname=="mst.gov.vn" and not page.query and not page.fragment
                    and bool(re.fullmatch(r"/van-ban-phap-luat/\d+\.htm",page.path)))
        if file.hostname=="bvhttdl.gov.vn" and suffix=="TT-BVHTTDL":
            return (bool(re.fullmatch(r"/uploads/pdf/"+year+r"/\d{2}/\d{2}/tt-"+str(int(number))+r"\.pdf",path))
                    and page.hostname=="bvhttdl.gov.vn"
                    and page.path.lower()=="/pages/van-ban-quan-ly.aspx")
    except (ValueError,TypeError):
        return False
    return False


def official_gazette_historical_origin(ref, link, hint):
    """A compact, full official Gazette PDF can establish historical issue date.

    This is a narrowly scoped alternative to a very large signed scan, never
    authority to deliver a current PDF. Both exact catalogue routes, issue
    number, download filename and first-page audit must agree.
    """
    try:
        number,year,suffix=ref.split("/")
        if not re.fullmatch(r"\d+",number) or not re.fullmatch(r"20\d{2}",year) or suffix!="NĐ-CP":
            return False
        if not public_url(hint.get("catalog_url")) or not official_catalog_key(hint["catalog_url"]):
            return False
        gazette=urlsplit(str(hint.get("gazette_catalog_url") or ""))
        if (gazette.scheme!="https" or gazette.hostname!="congbao.chinhphu.vn"
                or gazette.username or gazette.password or gazette.port not in (None,443)
                or gazette.query or gazette.fragment
                or not re.fullmatch(r"/van-ban/nghi-dinh-so-"+str(int(number))+"-"+year+r"-nd-cp-\d+\.htm",gazette.path)):
            return False
        file=urlsplit(link)
        if (file.scheme!="https" or file.hostname!="g7.cdnchinhphu.vn"
                or file.username or file.password or file.port not in (None,443)
                or file.path!="/api/download/stream" or file.fragment):
            return False
        params=parse_qs(file.query,keep_blank_values=True,strict_parsing=True)
        issue=hint.get("gazette_issue")
        if type(issue) is not int or issue<=0 or set(params)!={"Url","file_name"}:
            return False
        return (len(params["Url"])==1 and bool(params["Url"][0])
                and params["file_name"]==[f"{year}_{issue}_{ref}.pdf"])
    except (TypeError, ValueError):
        return False


def official_certified_mirror_origin(ref, link, hint):
    """One independently verified ministry-certified copy, not blanket mirror trust.

    Both public local-government publications served byte-identical complete
    signed pages. Pin the exact two publication routes and audited file hash.
    An unrelated government mirror or a partial copy is not trusted.
    """
    audit = hint.get("first_page_audit", {})
    return (
        ref == "34/2026/TT-BNV"
        and link == "https://bvdk.gialai.gov.vn/wp-content/uploads/2026/12/Thong-tu-34-2026-TT-BNV.pdf"
        and hint.get("catalog_url") == "https://bvdk.gialai.gov.vn/thong-tu-so-34-2026-tt-bnv-ngay-02-12-2026-cua-bo-noi-vu-co-hieu-luc-tu-01-02-2027-sua-doi-bo-sung-mot-so-dieu-cuathong-tu-so-11-2011-ttbnv-ngay-26-9-2011-huong-dan-thi-hanh-mot-so-dieu-cua-nghi-di/"
        and hint.get("second_catalog_url") == "https://nghiata.thainguyen.gov.vn/hoat-dong-ubnd/trien-khai-thuc-hien-thong-tu-so-34-2026-tt-bnv-ngay-02-12-2026-cua-bo-truong-bo-noi-vu-314789"
        and hint.get("second_pdf_url") == "https://storage-vnportal.vnpt.vn/gov-tnn/10110/FileQuanTriTinTuc/TT%2034.2026%20s%E1%BB%ADa%20TT%2011.2011%20v%E1%BB%81%20t%E1%BB%95%20ch%E1%BB%A9c%20v%C3%A0%20ch%C3%ADnh%20s%C3%A1ch%20%C4%91%E1%BB%91i%20v%E1%BB%9Bi%20TNXP%20tt001.pdf"
        and hint.get("sha256") == "e918e05a105c40d847f82f5bfc43e5c82bd15082c8895df5d3afbfef0bc0cefa"
        and isinstance(audit, dict)
        and audit.get("size_bytes") == 1711994
        and audit.get("pages") == 6
    )


def official_signed_ministry_origin(ref, link, hint):
    """Only exact previously inspected public full-file signed-byte evidence."""
    expected = SIGNED_MINISTRY_AUDIT_ORIGINS.get(ref)
    audit = hint.get("first_page_audit")
    if not expected or not isinstance(audit, dict):
        return False
    actual = (link, hint.get("catalog_url"), hint.get("sha256"),
              audit.get("size_bytes"), audit.get("pages"), hint.get("signature_cn"))
    return (actual == expected
            and hint.get("signature_integrity") == "whole_document_valid_chain_unverified")


def independently_audited_large_government_file(ref, link, hint):
    """Exact complete oversized publication, not a higher network/file cap.

    The operator checked the printed first page of the complete official
    bytes and a final PDF signature covering the whole file. Reuse only
    those pinned proofs; never accept arbitrary oversized uploads,
    changed hashes, partial copies, or filename matches.
    """
    expected={
        "444/2026/NĐ-CP": (
            "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/444_2026_ndcp_17122026-signed.signed.pdf",
            "https://vanban.chinhphu.vn/?pageid=27160&docid=220768",
            "295e1a429f863d9c586d1400a4d9b26b2020cda1f873891a776679dd0ae3864e",60105262,123,"2026-12-17"),
        "456/2026/NĐ-CP": (
            "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/456_2026_ndcp_25122026-signed.signed.pdf",
            "https://chinhphu.vn/?pageid=27160&docid=220919",
            "144a791098b00a91c0587c7a5c1664bd50ff4e9541b90d07ddd83b7bbd77ac03",80432323,209,"2026-12-25"),
        "466/2026/NĐ-CP": (
            "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/466_2026_ndcp_30122026-signed.signed.pdf",
            "https://vanban.chinhphu.vn/?pageid=27160&docid=221012&classid=1&orggroupid=2",
            "b587d6de7658929afd32dffba3cf79dca61bce890cd89eb30ae40e44f95f3eb8",41106423,89,"2026-12-30"),
    }.get(ref)
    audit=hint.get("first_page_audit",{})
    return bool(
        expected and isinstance(audit,dict)
        and (link,hint.get("catalog_url"),hint.get("sha256"),audit.get("size_bytes"),
             audit.get("pages"),audit.get("date"))==expected
        and hint.get("signature_cn")=="CỤC THÔNG TIN VÀ TRUYỀN THÔNG CHÍNH PHỦ"
        and hint.get("signature_integrity")=="whole_document_valid_chain_unverified"
    )


def audited_pdf_proof(ref,row,hints,now=None,*,triage_only=False):
    """Reuse a separately inspected first-page original, never a filename hint.

    The audit registry records actual downloaded bytes (SHA-256, size, pages)
    and independently inspected document header. Only exact central references
    with an approved official file host and issuing identity are eligible.
    Delivery still requires a receiver acknowledgement of the actual Sheet.
    """
    if row.get("status") not in ({"pending","manual_review"} if triage_only else {"pending"}) or row.get("doc_number",ref)!=ref:
        return {}
    hint=hints.get(ref,{})
    if not isinstance(hint,dict) or bool(hint.get("triage_only"))!=triage_only:
        return {}
    audit=hint.get("first_page_audit") if isinstance(hint,dict) else None
    if not isinstance(audit,dict) or audit.get("method") not in {"pdf_text_header","pdf_ocr_header"}:
        return {}
    link=public_url(hint.get("url"))
    gazette=bool(triage_only and link and official_gazette_historical_origin(ref,link,hint))
    signed_ministry=bool(link and official_signed_ministry_origin(ref,link,hint))
    if ref in SIGNED_HISTORICAL_ONLY and (not triage_only or audit.get("date")!=SIGNED_HISTORICAL_ONLY[ref] or not signed_ministry):
        return {}
    # One pinned historical signed download is served by an exact query URL,
    # not a .pdf path. No such route is allowed for active delivery.
    historical_download=bool(triage_only and signed_ministry and ref in SIGNED_HISTORICAL_ONLY)
    ordinary=bool(link and (signed_ministry or official_audit_origin(ref,link,hint.get("catalog_url"))
                            or (not triage_only and official_certified_mirror_origin(ref,link,hint)))
                  and (urlsplit(link).path.lower().endswith(".pdf") or historical_download))
    if (not (ordinary or gazette)
            or audit.get("doc_number")!=ref or audit.get("date")!=hint.get("date")
            or audit.get("agency")!=issuer_from_document_number(ref)
            or not audit.get("title") or not re.fullmatch(r"[a-f0-9]{64}",str(hint.get("sha256","")))
            or type(audit.get("size_bytes")) is not int
            or not (0<audit["size_bytes"]<=32*1024*1024
                    or (not triage_only and independently_audited_large_government_file(ref,link,hint)))
            or not isinstance(audit.get("pages"),int) or audit["pages"]<1
            or (gazette and audit["pages"]<2)):
        return {}
    day=parse_date(audit.get("date"))
    checked=parse_date(hint.get("checked_at"))
    now=now or datetime.now(timezone.utc)
    if not day or not checked or not 0<=(now.date()-checked.date()).days<=7:
        return {}
    age=(vietnam_calendar_day(now)-day.date()).days
    if triage_only:
        if age<=60 or not (signed_ministry or (official_catalog_key(hint.get("catalog_url",""))
                and (urlsplit(link).hostname=="datafiles.chinhphu.vn" or gazette))):
            return {}
    elif not 0<=age<=60:
        return {}
    return {"doc_number":ref,"date":day.date().isoformat(),"agency":audit["agency"],
            "doc_type":document_type_from_number(ref),"title":audit["title"],
            "attachment_url":link,"attachment_kind":"pdf","date_source":"document_first_page",
            "basis":"issue_date_attachment","header_evidence":True,
            "evidence":"Trang đầu PDF gốc đối chiếu độc lập; SHA-256 đã ghi trong nhật ký kiểm toán.",
            "audit_sha256":hint["sha256"],"audit_date":hint["checked_at"]}


def prioritized_pdf_candidate(ref,row,hints,now=None):
    from .review_evidence import restricted_review_error
    # An independently downloaded audit is offline proof, not a new request.
    # An ordinary untried hint cannot override an existing restriction cooldown.
    return bool(audited_pdf_proof(ref,row,hints,now) or (
        not restricted_review_error(row.get("last_attachment_error")) and untried_pdf_hint(ref,row,hints)))


def select_due(queue,limit=2,now=None,include_ready=True):
    """Prefer ready files and fresh discoveries; reserve slots for backlog.
    Round-robin by issuing series prevents one ministry monopolizing a batch.
    """
    now=now or datetime.now(timezone.utc)
    hints=pdf_candidate_hints()
    due=[(ref,row) for ref,row in queue.get("items",{}).items()
         if row.get("status") in ({"pending","ready"} if include_ready else {"pending"}) and (queue_time(row.get("retry_after"))<=now or prioritized_pdf_candidate(ref,row,hints,now))]
    # A validated, locally recorded first-page audit is cheaper and stronger
    # than another network search. Consume these proofs before the issuer
    # round-robin, which otherwise allows unrelated searches to crowd out a
    # second audited document from the same ministry.
    limit=max(0,int(limit))
    audited=[]
    if not include_ready:
        audited=sorted((p for p in due if audited_pdf_proof(p[0],p[1],hints,now)),
                       key=lambda p:(p[1].get("created_at",""),p[0]))[:limit]
        chosen_audits={ref for ref,_ in audited}
        due=[p for p in due if p[0] not in chosen_audits]
        limit-=len(audited)
        if not limit:
            return audited
    ready=sorted([p for p in due if p[1]["status"]=="ready"],key=lambda p:(p[1].get("attempts",0),p[1].get("created_at","")))
    fresh=sorted([p for p in due if p[1]["status"]=="pending" and fresh_discovery(p[1],now)],
                 key=lambda p:(not prioritized_pdf_candidate(p[0],p[1],hints,now),p[1].get("attempts",0),-queue_time(p[1].get("first_discovered_at")).timestamp()))
    backlog=sorted([p for p in due if p[1]["status"]=="pending" and not fresh_discovery(p[1],now)],
                   key=lambda p:(not prioritized_pdf_candidate(p[0],p[1],hints,now),p[1].get("attempts",0),p[1].get("created_at","")))
    def spread(rows):
        groups={}
        for pair in rows:
            groups.setdefault(pair[0].split("/")[-1],[]).append(pair)
        result=[]
        while groups:
            for key in list(groups):
                result.append(groups[key].pop(0))
                if not groups[key]: del groups[key]
        return result
    limit=max(0,int(limit))
    reserve=min(len(backlog),max(1,limit//3)) if limit>=3 and backlog else 0
    fresh_order=spread(fresh)
    # A large delivery backlog must not block every fresh verification slot.
    fresh_reserve=1 if fresh_order and ready and limit-reserve>=2 else 0
    selected=ready[:limit-reserve-fresh_reserve]
    selected+=fresh_order[:limit-reserve-len(selected)]
    if reserve:
        selected+=spread(backlog)[:reserve]
    chosen={ref for ref,_ in selected}
    return audited+(selected+[p for p in spread(backlog)+ready+spread(fresh) if p[0] not in chosen])[:limit]

def retry_minutes(row,now):
    # Access failures remain subject to conservative cooldown, not rapid retries.
    if row.get("status")=="ready":
        return 30
    attempts=int(row.get("attempts",0))
    # A newly discovered exact direct lead is useful at the next normal
    # cadence, but do not accelerate denied/rate-limited requests.
    from .review_evidence import restricted_review_error
    if restricted_review_error(row.get("last_attachment_error")):
        return 1440 if attempts>=30 else 360 if attempts>=10 else 120
    if any(not candidate_count(row.get("candidate_checks",{}),v["url"]) for v in runtime_catalogue_leads(row)):
        return 30
    if attempts>=10 and (row.get("last_error") or row.get("lookup_status") in {"not_found","header_unverified"}):
        return 1440 if attempts>=30 else 360
    if row.get("last_error"):
        return 120
    return 15 if fresh_discovery(row,now) and attempts<=3 else 120

def pending_original_reviews(queue,existing_reviews,new_reviews=(),limit=15,now=None):
    """Expose newly discovered originals once, without claiming an issuance date.
    Number-only RSS leads remain durable until a genuine public URL is found.
    Existing Sheets rows are not re-created for historical PDF upgrades.
    """
    now=now or datetime.now(timezone.utc)
    existing_refs={pdf_reference(row) for row in list(existing_reviews.values())+list(new_reviews) if row.get("exported_to_sheets") or row in new_reviews}
    known_urls={canonicalize_url(row.get("link","")) for row in list(existing_reviews.values())+list(new_reviews) if row.get("exported_to_sheets") or row in new_reviews}
    result=[]
    for ref,row in sorted(queue.get("items",{}).items(), key=lambda p: (-queue_time(p[1].get("first_discovered_at")).timestamp(), p[0])):
        if row.get("status") not in {"pending","ready","manual_review"} or row.get("origin")!="discovery":
            continue
        if len(result)>=limit:
            break
        if ref in existing_refs or row.get("previous_link"):
            continue
        url=next((u for u in (public_url(v) for v in row.get("sources",[])) if u and u not in known_urls),"")
        if not url:
            continue
        result.append({"title":row.get("title") or ref,"doc_number":ref,
            "doc_type":document_type_from_number(ref),"agency":issuer_from_document_number(ref),
            "link":url,"reason":"Đã phát hiện số hiệu; đang xác minh bản PDF gốc, chưa đưa vào Văn Bản Mới.",
            "verification_priority":40})
        existing_refs.add(ref)
        known_urls.add(url)
    return result

def official_candidate_host(url):
    host=urlsplit(url).hostname or ""
    return host=="chinhphu.vn" or host.endswith((".gov.vn",".chinhphu.vn"))


def validated_catalogue_lead(ref,lead):
    """Known exact catalogue metadata is a lead, never document proof."""
    if not isinstance(lead,dict) or lead.get("doc_number")!=ref:
        return {}
    url=public_url(lead.get("url"))
    catalogue=public_url(lead.get("catalog_url"))
    day=parse_date(lead.get("date"))
    if (not url or not catalogue or not day or not official_catalog_key(catalogue)
            or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}",str(lead.get("date","")))):
        return {}
    parts=urlsplit(url)
    try:
        port=parts.port
    except ValueError:
        return {}
    if (parts.hostname!="datafiles.chinhphu.vn" or port not in (None,443)
            or parts.query or not parts.path.lower().endswith(".pdf")):
        return {}
    return {"doc_number":ref,"url":url,"catalog_url":catalogue,"date":day.date().isoformat()}


def runtime_catalogue_leads(entry):
    ref=entry.get("doc_number")
    records=entry.get("catalogue_pdf_leads")
    if not isinstance(records,list):
        return []
    return [lead for raw in records[:4]
            if (lead:=validated_catalogue_lead(ref,raw))]


def remember_catalogue_leads(entry,evidence,catalogue_url):
    """Only accept exact labelled leads returned from the matching page."""
    key=official_catalog_key(catalogue_url)
    if not key:
        return []
    fresh=[lead for raw in (evidence.get("catalogue_pdf_leads") or [])[:4]
           if (lead:=validated_catalogue_lead(entry.get("doc_number"),raw))
           and official_catalog_key(lead["catalog_url"])==key]
    if not fresh:
        return []
    leads=runtime_catalogue_leads(entry)
    for lead in fresh:
        if lead not in leads and len(leads)<4:
            leads.append(lead)
    entry["catalogue_pdf_leads"]=leads
    merge_pdf_candidates(entry,(lead["url"] for lead in leads))
    # Report only attempts on the exact recorded file. Preserve cooldown on
    # restricted responses, and never count a filename as successful proof.
    checked=set(evidence.get("catalogue_checked_pdf_urls") or [])
    return list(dict.fromkeys(lead["url"] for lead in fresh if lead["url"] in checked))


def known_candidate_rank(url,checks):
    """Rotate exhausted catalogue aliases behind unused public alternatives."""
    file=urlsplit(url).path.lower().endswith(".pdf")
    official=official_candidate_host(url)
    count=candidate_count(checks,url)
    catalog=official_catalog_key(url)
    kind=0 if (file and official) or catalog else 1 if official else 2 if file else 3
    # Preserve the strong exact-detail route for a modest initial retry budget.
    # Count presentation aliases together; exhausted detail routes then rotate.
    return (-1 if catalog and count<=5 else count),kind


def find_pdf(entry):
    """Rotate through public candidates rather than retry the same first two forever."""
    from .collectors import search_central_reference_web
    from .review_evidence import verify_review_evidence, RESTRICTED_ATTACHMENT_ERRORS, canonical_attachment_error
    ref=entry["doc_number"]
    hints=pdf_candidate_hints()
    audited=audited_pdf_proof(ref,entry,hints)
    if audited:
        merge_pdf_candidates(entry,(audited["attachment_url"],))
        entry["lookup_status"]="verified"
        return audited
    checked=entry.setdefault("candidate_checks",{})
    failures=[]
    attempted=set()
    observed_attachment_error=""
    def check(url):
        nonlocal observed_attachment_error
        if is_supplement_pdf(url):
            return None  # Keep the public lead in history; it is not an original-file candidate.
        attempted.add(url)
        checked[url]=int(checked.get(url,0))+1
        try:
            from .provincial_mirrors import mirror_public_file
            if mirror_public_file(url):
                evidence=verify_review_evidence({"link":url,"doc_number":ref,"deep_file":True,"provincial_mirror":True},
                                                allowed_domains=[urlsplit(url).hostname])
            else:
                evidence=verify_review_evidence({"link":url,"doc_number":ref,**({"deep_file":True} if urlsplit(url).path.lower().endswith(".pdf") else {}),**({"official_catalog_pdf":True,"require_original_header":True} if official_catalog_key(url) else {})},allowed_domains=DOMAINS)
        except Exception:
            failures.append(url)
            return None
        for tried in remember_catalogue_leads(entry,evidence,url):
            if tried not in attempted:
                attempted.add(tried)
                checked[tried]=int(checked.get(tried,0))+1
        if evidence.get("attachment_kind")=="pdf" and evidence.get("date_source")=="document_first_page" and normalize_document_number(evidence.get("doc_number"))==ref and public_url(evidence.get("attachment_url")) and not is_supplement_pdf(evidence["attachment_url"]):
            # A previously labelled official catalogue attachment is a lead,
            # not proof. Require both the independently extracted header date
            # and the exact file link to agree with the catalogue lead.
            # Runtime leads preserve the independently labelled issue date;
            # all matching provenance must agree with the extracted header.
            runtime=[v for v in runtime_catalogue_leads(entry)
                     if v["url"] in {url,public_url(evidence.get("attachment_url"))}]
            if runtime:
                day=parse_date(evidence.get("date"))
                if (not day or any(v["date"]!=day.date().isoformat() or v["url"]!=public_url(evidence.get("attachment_url")) for v in runtime)
                        or evidence.get("agency")!=issuer_from_document_number(ref)):
                    entry["last_attachment_error"]="ATTACHMENT_CATALOG_DATE_MISMATCH"
                    observed_attachment_error="ATTACHMENT_CATALOG_DATE_MISMATCH"
                    return None
                evidence={**evidence,"catalog_url":runtime[0]["catalog_url"],"catalog_issue_date":runtime[0]["date"]}
            lead=hints.get(ref,{})
            if lead.get("mirror_header_lead") and public_url(lead.get("url")) in {url,public_url(evidence.get("attachment_url"))}:
                # An independently observed unsigned public mirror is only a
                # lead. Date, issuer, and exact attachment must agree with the
                # ordinary live first-page verifier before historical triage.
                day=parse_date(evidence.get("date"))
                expected_day=parse_date(lead.get("date"))
                if (not day or not expected_day or day.date()!=expected_day.date()
                        or not evidence.get("header_evidence")
                        or evidence.get("agency")!=issuer_from_document_number(ref)
                        or public_url(evidence.get("attachment_url"))!=public_url(lead.get("url"))):
                    entry["last_attachment_error"]="ATTACHMENT_CATALOG_DATE_MISMATCH"
                    observed_attachment_error="ATTACHMENT_CATALOG_DATE_MISMATCH"
                    return None
            if lead.get("catalog_lead") and public_url(lead.get("url")) in {url,public_url(evidence.get("attachment_url"))}:
                day=parse_date(evidence.get("date"))
                catalogue_day=parse_date(lead.get("date"))
                if (not official_catalog_key(lead.get("catalog_url","")) or not day or not catalogue_day
                        or day.date()!=catalogue_day.date()
                        or public_url(evidence.get("attachment_url"))!=public_url(lead["url"])
                        or (evidence.get("agency") and evidence["agency"]!=issuer_from_document_number(ref))):
                    entry["last_attachment_error"]="ATTACHMENT_CATALOG_DATE_MISMATCH"
                    observed_attachment_error="ATTACHMENT_CATALOG_DATE_MISMATCH"
                    return None
                evidence={**evidence,"catalog_url":lead["catalog_url"],"catalog_issue_date":lead["date"]}
            entry["lookup_status"]="verified"
            return evidence
        error=canonical_attachment_error(evidence.get("attachment_error") or evidence.get("error"))
        if evidence.get("access_restricted") and error not in RESTRICTED_ATTACHMENT_ERRORS:
            error="ATTACHMENT_ACCESS_RESTRICTED"
        if re.fullmatch(r"ATTACHMENT_[A-Za-z0-9_]{1,80}",error):
            entry["last_attachment_error"]=error
            if urlsplit(url).path.lower().endswith(".pdf"):
                entry["last_direct_attachment_error"]=error
            observed_attachment_error=error
            if error.startswith("ATTACHMENT_HTTP_") or error not in {"ATTACHMENT_SIGNATURE_MISSING","ATTACHMENT_HOST_NOT_ALLOWED","ATTACHMENT_HEADER_UNVERIFIED","ATTACHMENT_HEADER_NUMBER_MISMATCH","ATTACHMENT_CATALOG_DATE_MISMATCH"}:
                failures.append(url)
        elif evidence.get("basis")=="fetch_error" or evidence.get("access_restricted"):
            failures.append(url)
        return None
    # Collapse redundant catalogue filters even for historical queue entries.
    hint=untried_pdf_hint(ref,entry,hints)
    if hint and is_supplement_pdf(hint): hint=""
    runtime=runtime_catalogue_leads(entry)
    merge_pdf_candidates(entry, (v["url"] for v in runtime))
    if not hint:
        # Once the exact catalogue has provided its direct file, retry that
        # file before fetching the same catalogue filter again. Limited to
        # two direct retry slots; other independent routes then rotate.
        available=sorted((v for v in runtime if not is_supplement_pdf(v["url"])),key=lambda v:candidate_count(checked,v["url"]))
        hint=next((v["url"] for v in available if candidate_count(checked,v["url"])<=2),"")
    merge_pdf_candidates(entry, (hint,))
    if hint:
        evidence=check(hint)
        if evidence:return evidence
    # Try a known candidate before external search; a broken search provider
    # must not block a usable original link already held in the queue.
    def candidates_left():
        keys={candidate_key(v) for v in attempted}
        # Legacy queue rows can still contain many live aliases before their
        # next merge. Deduplicate the *attempt plan*, including the final
        # post-search slice, without rewriting the actual transport URL.
        representatives={}
        # If the direct file from an exact labelled catalogue was just tested,
        # do not immediately reopen the same catalogue and fetch it a second
        # time. Keep its evidence and retry on a later normal cadence.
        exhausted_catalogues={official_catalog_key(v["catalog_url"]) for v in runtime_catalogue_leads(entry)
                              if candidate_key(v["url"]) in keys}
        for u in entry["sources"]:
            key=candidate_key(u)
            if key in keys or is_supplement_pdf(u) or (official_catalog_key(u) and official_catalog_key(u) in exhausted_catalogues):
                continue
            if key not in representatives or (school_attachment_retry_family(u)
                    and not checked.get(u) and checked.get(representatives[key])):
                representatives[key]=u
        return sorted(representatives.values(),key=lambda u:known_candidate_rank(u,checked))
    # A new candidate should not wait behind a repeatedly failed Government
    # URL. Use at most two known links; seek an independent untried official
    # alternative before spending a call on a flaky metasearch provider.
    known=candidates_left()
    if known and not attempted and known_candidate_rank(known[0],checked)[0]<=0:
        evidence=check(known[0])
        if evidence:return evidence
    known=candidates_left()
    restricted=RESTRICTED_ATTACHMENT_ERRORS
    if len(attempted)==1 and observed_attachment_error not in restricted:
        first_host=urlsplit(next(iter(attempted))).hostname
        alternative=next((u for u in known if not candidate_count(checked,u)
                          and official_candidate_host(u)
                          and urlsplit(u).hostname!=first_host),None)
        if alternative:
            evidence=check(alternative)
            if evidence:return evidence
    # If both bounded checks were spent on real known links, defer discovery
    # until a later retry; never mistake a prior search failure for absence.
    if len(attempted)>=2 or observed_attachment_error in restricted:
        if failures or entry.get("lookup_status")=="source_error":
            entry["lookup_status"]="source_error"
            entry["last_error"]="SourceLookupError"
        elif observed_attachment_error in {"ATTACHMENT_HEADER_UNVERIFIED","ATTACHMENT_HEADER_NUMBER_MISMATCH","ATTACHMENT_CATALOG_DATE_MISMATCH"}:
            entry["lookup_status"]="header_unverified"
        else:
            entry["lookup_status"]="known_candidates_pending"
        return {}
    hits=[]
    try:
        context=entry.get("title","") if int(entry.get("attempts",0))%2 else ""
        hits,error=search_central_reference_web(ref,DOMAINS,max_results=5,context_title=context)
        merge_pdf_candidates(entry, (hit.get("link") for hit in hits))
    except Exception:
        error="lookup_failed"
    # Repeated metasearch failures use a separate public RSS index, not the same provider again.
    if (error or not hits) and int(entry.get("attempts",0))>=3 and int(entry.get("attempts",0))%3==0:
        from urllib.parse import urlencode
        from .collectors import scan_source
        try:
            query=urlencode({"q":f'"{ref}" ("văn bản" OR "thông tư" OR "nghị định")', "hl":"vi","gl":"VN","ceid":"VN:vi"})
            result=scan_source({"name":"PDF exact RSS","url":"https://news.google.com/rss/search?"+query,"group":"Văn Bản TW"},
                               {"mode":"rss","max_pages":1,"max_items":8,"timeout_connect":4,"timeout_read":6,"allowed_final_domains":list(DOMAINS),"apps_script_fallback":False,"optional_work_budget_seconds":8})
            merge_pdf_candidates(entry,(row.get("link") for row in result.get("items",[]) if normalize_document_number(row.get("doc_number"))==ref or ref in str(row.get("title",""))))
        except Exception:
            pass
    candidates=candidates_left()
    for url in candidates[:max(0,2-len(attempted))]:
        if observed_attachment_error in restricted:break
        evidence=check(url)
        if evidence:return evidence
    # Search-provider errors and access restrictions are not evidence of absence.
    entry["lookup_status"]="source_error" if failures or error else ("header_unverified" if observed_attachment_error in {"ATTACHMENT_HEADER_UNVERIFIED","ATTACHMENT_HEADER_NUMBER_MISMATCH","ATTACHMENT_CATALOG_DATE_MISMATCH"} else "not_found")
    if failures or error:
        entry["last_error"]="SourceLookupError"
    return {}

def audited_existing_pdf(entry, receipts):
    """Use an explicitly audited equivalent PDF already on Sheets.

    The original first-page proof stays unchanged in the queue. An operator's
    equivalence audit is not a delivery receipt: the receiver must still confirm
    the exact existing URL on the visible sheet. Mismatched or incomplete audit
    records cannot change the requested file.
    """
    proof=entry.get("proof",{})
    repair=receipts.get(entry.get("doc_number"),{})
    audit=repair.get("equivalent_pdf")
    if not isinstance(audit,dict) or not repair.get("revision"):
        return ""
    if (repair.get("url")!=proof.get("attachment_url")
            or audit.get("date")!=proof.get("date")
            or audit.get("doc_number")!=entry.get("doc_number")
            or audit.get("agency")!=issuer_from_document_number(entry.get("doc_number",""))
            or not isinstance(audit.get("pages"),int) or audit["pages"]<1):
        return ""
    if not all(re.fullmatch(r"[a-f0-9]{64}",str(audit.get(k,""))) for k in ("source_sha256","existing_sha256")):
        return ""
    link=public_url(audit.get("url"))
    if not link or not urlsplit(link).path.lower().endswith(".pdf"):
        return ""
    if audit.get("method")=="all_page_image_match":
        return link
    # A Gazette typeset edition and the signed original can differ in layout.
    # Require independently confirmed first-page identity and subject, and an
    # official catalogue ID tying the signed attachment to the same instrument.
    # Never use a filename or a number-only match as proof.
    key=official_catalog_key(entry.get("previous_link",""))
    if (audit.get("method")=="official_catalog_original"
            and key and official_catalog_key(audit.get("catalog_url",""))==key
            and proof.get("title") and audit.get("title")==proof["title"]
            and urlsplit(link).hostname=="datafiles.chinhphu.vn"
            and urlsplit(proof.get("attachment_url","")).hostname=="g7.cdnchinhphu.vn"):
        return link
    return ""


def completion_document(entry,now=None,receipts=None):
    now=now or datetime.now(timezone.utc)
    proof=entry.get("proof",{})
    ref=entry["doc_number"]
    day=parse_date(proof.get("date"))
    url=public_url(proof.get("attachment_url"))
    if not day or not url or is_supplement_pdf(url) or proof.get("attachment_kind")!="pdf" or proof.get("date_source")!="document_first_page" or proof.get("doc_number")!=ref:
        return None
    if not 0<=(vietnam_calendar_day(now)-day.date()).days<=60:
        return None
    kind=document_type_from_number(ref)
    agency=issuer_from_document_number(ref) or {"TT-BVHTTDL":"Bộ Văn hóa, Thể thao và Du lịch","TT-TANDTC":"Tòa án nhân dân tối cao"}.get(ref.split("/")[-1],"")
    if not agency:
        return None
    url=audited_existing_pdf(entry,repair_receipts() if receipts is None else receipts) or url
    title=proof.get("title") or entry.get("title") or ref
    return {"doc_number":ref,"doc_type":kind,"agency":agency,"title":title,
        "link":url,"source_url":url,"attachment_url":url,"attachment_kind":"pdf",
        "date_source":"document_first_page","date_basis":"issue_date_attachment",
        "document_date":day.date().isoformat(),"published_date":day.date().isoformat(),
        "identity":document_identity(ref,title,agency,url,issue_year=str(day.year)),
        "fingerprint":make_fingerprint(ref,title),"category":classify_document(title,agency,kind,ref,url),
        "previous_link":entry.get("previous_link",""),"priority":1}

def pdf_delivery_error_code(exc):
    """Only durable allowlisted reason codes; never persist URLs/response bodies."""
    message=str(exc).casefold()
    for phrase,code in (
        ("đã có pdf khác", "PDF_CONFLICT"),
        ("nhiều dòng cùng số hiệu", "DUPLICATE_ROWS"),
        ("bản ghi đã lưu trữ", "ARCHIVED_RECORD"),
        ("link pdf đang gắn", "URL_CONFLICT"),
        ("thiếu bằng chứng pdf", "PROOF_REJECTED"),
        ("không xác nhận được pdf", "READBACK_FAILED"),
        ("chưa xác nhận cập nhật pdf", "RECEIPT_MISMATCH"),
        ("đang bận", "RECEIVER_BUSY"),
        ("receiver busy", "RECEIVER_BUSY"),
        ("không thể kết nối", "RECEIVER_UNREACHABLE"),
        ("http 429", "RECEIVER_RATE_LIMIT"),
    ):
        if phrase in message:
            return code
    return "DELIVERY_UNCLASSIFIED"


MANUAL_CONFLICT_CODES={"PDF_CONFLICT","DUPLICATE_ROWS","ARCHIVED_RECORD","URL_CONFLICT","PROOF_REJECTED"}

def repair_receipts():
    """Operator fixes authorize one fresh receiver retry, never a delivery acknowledgement."""
    path=Path(__file__).resolve().parents[1]/"pdf_repair_receipts.json"
    try:
        data=json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):
        return {}

def repair_retry_token(ref,row,receipts):
    repair=receipts.get(ref,{})
    token=repair.get("revision","")
    if (token and row.get("operator_repair_revision")!=token
            and row.get("delivery_error") in MANUAL_CONFLICT_CODES
            and repair.get("url")==row.get("proof",{}).get("attachment_url")):
        return token
    return ""

def select_ready_delivery(queue,now=None,receipts=None):
    now=now or datetime.now(timezone.utc)
    receipts=repair_receipts() if receipts is None else receipts
    return sorted(((ref,row) for ref,row in queue.get("items",{}).items()
                   if row.get("status")=="ready" and (queue_time(row.get("retry_after"))<=now or repair_retry_token(ref,row,receipts))),
                  key=lambda p:(bool(p[1].get("delivery_error") in MANUAL_CONFLICT_CODES
                                     and not repair_retry_token(p[0],p[1],receipts)),
                                not fresh_discovery(p[1],now),p[1].get("delivery_attempts",0),p[1].get("created_at",""),p[0]))


def eligible_ready_delivery(queue,now=None,receipts=None):
    """Manual conflicts require a new, matching repair revision before retry."""
    receipts=repair_receipts() if receipts is None else receipts
    return [(ref,row) for ref,row in select_ready_delivery(queue,now,receipts)
            if row.get("delivery_error") not in MANUAL_CONFLICT_CODES
            or repair_retry_token(ref,row,receipts)]


def reconcile_known_catalogue_citation(row,ref,queue,audit):
    """Close only this wrong cited-number task with an actual original receipt.

    Retain the attempted source and counters, do not mark the old NĐ delivered.
    A separate source, old-number proof, historical link, or conflict blocks
    resolution. Independent evidence can reopen the real old-number task.
    """
    key=government_resolution_detail_key(audit["official_catalogue"])
    sources=row.get("sources") or []
    checks=row.get("candidate_checks") or {}
    if (row.get("status")!="pending" or row.get("doc_number")!=ref
            or row.get("title")!=audit["misattributed_title"] or row.get("source_posted_day")!=audit["issue_date"]
            or row.get("proof") or row.get("previous_link") or row.get("prior_number_alias_resolution")
            or row.get("receipt_status") or row.get("delivery_attempts")
            or not key or not sources or not checks
            or any(government_resolution_detail_key(u)!=key for u in [*sources,*checks])):
        return False
    target=queue.get("items",{}).get(audit["correct_doc_number"],{})
    proof=target.get("proof",{})
    if (target.get("status")!="delivered" or target.get("doc_number")!=audit["correct_doc_number"]
            or target.get("receipt_status") not in {"pdf_added","pdf_updated","pdf_already_present","confirmed_memory_receipt"}
            or target.get("title")!=audit["title"] or proof.get("doc_number")!=audit["correct_doc_number"]
            or proof.get("date")!=audit["issue_date"] or proof.get("agency")!=audit["agency"]
            or proof.get("date_source")!="document_first_page" or proof.get("attachment_kind")!="pdf"
            or proof.get("attachment_url")!=audit["official_pdf"]
            or government_resolution_detail_key(proof.get("catalog_url"))!=key):
        return False
    row.update(status="resolved_number_alias",resolved_doc_number=audit["correct_doc_number"],
               resolution={"basis":"exact_catalogue_citation_and_existing_original_pdf_receipt",**audit},
               triage_reason="Số hiệu dẫn chiếu trong trích yếu; danh mục và PDF gốc đã xác nhận văn bản khác",updated_at=now_iso())
    row.pop("retry_after",None)
    return True


def reconcile_known_number_alias(row,ref,queue):
    """Retire the one proven mislabel without treating it as a PDF receipt."""
    audit=NUMBER_ALIAS_AUDITS.get(ref)
    if audit and audit.get("kind")=="catalogue_citation":
        return reconcile_known_catalogue_citation(row,ref,queue,audit)
    if (not audit or row.get("status")!="pending" or row.get("doc_number")!=ref
            or row.get("title")!=audit["title"] or row.get("proof") or row.get("sources")
            or row.get("candidate_checks") or row.get("previous_link") or row.get("prior_number_alias_resolution")):
        return False
    target=queue.get("items",{}).get(audit["correct_doc_number"],{})
    proof=target.get("proof",{})
    if (target.get("status")!="delivered" or target.get("doc_number")!=audit["correct_doc_number"]
            or target.get("receipt_status") not in {"pdf_added","pdf_updated","pdf_already_present"}
            or proof.get("doc_number")!=audit["correct_doc_number"]
            or proof.get("date")!=audit["issue_date"] or proof.get("agency")!=audit["agency"]
            or proof.get("title")!=audit["title"] or proof.get("date_source")!="document_first_page"
            or proof.get("attachment_kind")!="pdf" or proof.get("attachment_url")!=audit["official_pdf"]):
        return False
    row.update(status="resolved_number_alias",resolved_doc_number=audit["correct_doc_number"],
               resolution={"basis":"exact_public_attachment_header_and_existing_pdf_receipt",**audit},
               triage_reason="Số hiệu trên danh mục sai; tệp đính kèm và bản gốc chính thức đã đối chiếu",updated_at=now_iso())
    row.pop("retry_after",None)
    return True


HISTORICAL_PDF_TRIAGE_REASON="Ngày ban hành trên trang đầu PDF vượt 60 ngày"


def verified_old_pdf(ref,row,now):
    """Shared exact first-page age gate for isolated and serialized work."""
    proof=row.get("proof") or {}
    day=parse_date(proof.get("date"))
    return bool(day and proof.get("date_source")=="document_first_page" and proof.get("attachment_kind")=="pdf"
                and normalize_document_number(proof.get("doc_number"))==ref and public_url(proof.get("attachment_url"))
                and (vietnam_calendar_day(now)-day.date()).days>60)


def triage_verified_old(queue,ref,row,now):
    """Classify a proven historical PDF immediately, keeping its evidence.

    Use the same strict proof gate as backlog triage; do not infer age
    from listing dates, mismatched numbers or unsupported files.
    Returns (excluded, conflicting_new_reference).
    """
    if not verified_old_pdf(ref,row,now):
        return False,False
    # A conflicting title/number may name a distinct newer instrument.
    # Preserve the proof, and schedule the explicit reference independently.
    from .normalizer import extract_doc_info
    kind,number=extract_doc_info(row.get("title",""))
    hinted=pdf_reference({"title":row.get("title",""),"doc_number":number,"doc_type":kind or ""})
    conflict=bool(hinted and hinted!=ref)
    if conflict:
        schedule(queue,{"title":row.get("title",""),"doc_number":hinted,"doc_type":document_type_from_number(hinted)},now=now)
        row["conflicting_new_reference"]=hinted
    row.update({"status":"excluded_old","triage_reason":HISTORICAL_PDF_TRIAGE_REASON,"updated_at":now.isoformat(timespec="seconds")})
    row.pop("retry_after",None)
    return True,conflict


# Exact legacy catalogue omitted a leading zero; retain the queue key and
# independently verified printed number. Do not normalize other numbers.
HISTORICAL_PADDED_ALIAS = {
    "queued_ref": "2/2026/TT-NHNN",
    "printed_ref": "02/2026/TT-NHNN",
    "source": "https://vbpl.vn/van-ban/chi-tiet/thong-tu-so-2-2026-tt-nhnn-sua-doi-bo-sung-mot-so-dieu-cua-thong-tu-so-35-2025-tt-nhnn-quy-dinh-ve-cho-vay-dac-biet-doi-voi-to-chuc-tin-dung--187667",
    "title": "THÔNG TƯ SỐ 2/2026/TT-NHNN SỬA ĐỔI, BỔ SUNG MỘT SỐ ĐIỀU CỦA THÔNG TƯ SỐ 35/2025/TT-NHNN QUY ĐỊNH VỀ CHO VAY ĐẶC BIỆT ĐỐI VỚI TỔ CHỨC TÍN DỤNG - Cổng Pháp luật quốc gia",
    "sha256": "a9d9b4ac4aab481df632db476dee8ef592dfa2c05956c55d4555901fae0e9dd5",
    "catalog": "https://vanban.chinhphu.vn/?pageid=27160&docid=217565",
    "pdf": "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/4/02-nhnn.pdf",
}


def triage_exact_padded_history_alias(ref, row, hints, now):
    """Retire only the audited original legacy task, with no delivery claim."""
    a=HISTORICAL_PADDED_ALIAS
    if (ref!=a["queued_ref"] or row.get("doc_number")!=ref
            or row.get("status")!="pending" or row.get("title")!=a["title"]
            or row.get("sources")!=[a["source"]] or row.get("proof")
            or row.get("previous_link") or row.get("delivery_error")):
        return False
    printed=a["printed_ref"]
    hint=hints.get(printed,{})
    if (not isinstance(hint,dict) or hint.get("sha256")!=a["sha256"]
            or hint.get("catalog_url")!=a["catalog"] or hint.get("url")!=a["pdf"]):
        return False
    proof=audited_pdf_proof(printed,{**row,"doc_number":printed},hints,now,triage_only=True)
    if not proof or proof.get("date")!="2026-03-31":
        return False
    row.update(status="excluded_old",resolved_doc_number=printed,proof=proof,lookup_status="verified",
               resolution={"basis":"exact_historical_catalogue_padded_alias","source_url":a["source"],
                           "catalog_url":a["catalog"],"printed_doc_number":printed},
               triage_reason="Số 2 trên danh mục là 02 trên PDF gốc; ngày ban hành vượt 60 ngày",
               updated_at=now.isoformat(timespec="seconds"))
    row.pop("retry_after",None)
    merge_pdf_candidates(row,(proof["attachment_url"],a["catalog"]))
    return True


# Exact public historical issue-date corroboration, not an original-PDF audit.
# Two distinct official publications identify each own number/date/subject.
# The original PDF remains unverified; these records leave only the active
# 60-day search lane. Retain their original queue metadata for archival review.
HISTORICAL_DATE_ONLY_AUDITS = {
    "06/2026/TT-TANDTC": {
        "date": "2026-03-09",
        "title": "Thông tư số 06/2026/TT-TANDTC Ban hành Quy chế bổ nhiệm, bổ nhiệm lại, cho thôi giữ chức vụ, từ chức, miễn nhiệm, cách chức, tạm đình chỉ công tác, luân chuyển, điều động, biệt phái các chức vụ lãnh đạo, quản lý của Tòa án nhân dân - Cổng Pháp luật quốc gia",
        "created_at": "2026-12-03T21:58:03+00:00",
        "source": "https://thuvienphapluat.vn/van-ban/Bo-may-hanh-chinh/Thong-tu-06-2026-TT-TANDTC-Quy-che-bo-nhiem-chuc-vu-lanh-dao-quan-ly-cua-Toa-an-nhan-dan-698895.aspx",
        "official_references": [
            "https://vbpq.toaan.gov.vn/webcenter/ShowProperty?nodeId=%2FUCMServer%2FTAND384323#page=30",
            "https://www.toaan.gov.vn/webcenter/ShowProperty?nodeId=%2FUCMServer%2FTAND388131#page=10"
        ]
    },
    "13/2026/TT-TANDTC": {
        "date": "2026-05-30",
        "title": "Thông tư 13/2026/TT-TANDTC phòng xử án phòng hòa giải đối ...",
        "created_at": "2026-12-28T01:31:16+00:00",
        "source": "https://anle.toaan.gov.vn/webcenter/portal/htvb/chi-tiet?dDocName=TAND381136",
        "official_references": [
            "https://vbpq.toaan.gov.vn/webcenter/ShowProperty?nodeId=%2FUCMServer%2FTAND384323",
            "https://www.toaan.gov.vn/webcenter/ShowProperty?nodeId=%2FUCMServer%2FTAND388131#page=10"
        ]
    },
    "16/2026/TT-TANDTC": {
        "date": "2026-09-10",
        "title": "16/2026/TT-TANDTC : Thông tư 16/2026/TT-TANDTC quy định về công khai hoạt động của Tòa án nhân dân",
        "created_at": "2026-12-05T08:57:07+00:00",
        "source": "https://tttp.toaan.gov.vn/webcenter/portal/htvb/chi-tiet?dDocName=TAND382119&Tab=vblq",
        "official_references": [
            "https://vbpq.toaan.gov.vn/webcenter/ShowProperty?nodeId=%2FUCMServer%2FTAND384323#page=32",
            "https://www.toaan.gov.vn/webcenter/ShowProperty?nodeId=%2FUCMServer%2FTAND388131#page=10"
        ]
    },
    "07/2026/TT-BVHTTDL": {
        "date": "2026-04-06",
        "title": "Thông tư 07/2026/TT-BVHTTDL Hướng dẫn thực hiện một số nội dung thuộc Chương trình mục tiêu quốc gia về phát triển văn hóa giai đoạn 2025 - 2035, giai đoạn I: từ năm 2025 đến năm 2030 thuộc phạm vi quản lý nhà nước của Bộ Văn hóa, Thể thao và - Cổng Pháp luật quốc gia",
        "created_at": "2026-12-02T18:18:20+00:00",
        "source": "https://phapluat.gov.vn/legal-documents/629375d0-63a9-11f1-8031-b99a648ca809",
        "official_references": [
            "https://bvhttdl.gov.vn/nang-cao-hieu-qua-trien-khai-chuong-trinh-muc-tieu-quoc-gia-ve-phat-trien-van-hoa.htm",
            "https://bvhttdl.gov.vn/Pages/chi-tiet.aspx?url=%2Fcan-tho-phan-dau-phat-trien-cac-nganh-cong-nghiep-van-hoa-dong-gop-khoang-7-vao-grdp-thanh-pho.htm"
        ]
    },
    "04/2026/TT-NHNN": {
        "date": "2026-03-31",
        "title": "Cách tính phí bảo hiểm tiền gửi theo Thông tư 04/2026/TT-NHNN như thế nào? - LuatVietnam",
        "created_at": "2026-12-28T03:45:17+00:00",
        "source": "https://thuvienphapluat.vn/van-ban/EN/Tien-te-Ngan-hang/Circular-04-2026-TT-NHNN-guidance-for-certain-aspects-of-deposit-insurance-activities/704488/tieng-anh.aspx",
        "official_references": [
            "https://congbao.chinhphu.vn/van-ban/thong-tu-so-04-2026-tt-nhnn-469397.htm",
            "https://www.div.gov.vn/to-chuc-tham-gia-bao-hiem-tien-gui-can-luu-y-gi-khi-tinh-va-nop-phi-bao-hiem-tien-gui"
        ]
    },
    "05/2026/TT-BCA": {
        "date": "2026-01-10",
        "title": "Thông tư 05/2026/TT-BCA quy định chế độ, chính sách đối với công an đã xuất ngũ, thôi việc như thế nào? - LuatVietnam",
        "created_at": "2026-12-28T04:15:25+00:00",
        "source": "https://luatvietnam.vn/lao-dong/thong-tu-05-2026-tt-bca-che-do-chinh-sach-cho-can-bo-chien-si-cong-an-nhan-dan-431616-d1.html",
        "official_references": [
            "https://bocongan.gov.vn/media/bca-media/library-20260612143039-e75fc73d-190d-4ac8-be77-e7f0dfc9a8a6-quyet-inh-2052-2026.pdf#page=1",
            "https://pbgdpl.cantho.gov.vn/quy-dinh-ho-so-xet-huong-che-do-va-trinh-tu-trach-nhiem-thoi-han-giai-quyet-che-do-huu-tri-che-do-tro-cap-mot-lan-doi-voi-doi-tuong-tham-gia-chien-tranh-bao-ve-to-quoc-lam-nhiem-vu-quoc-te-o-campuchia-giup-ban-lao"
        ]
    },
    "09/2026/TT-BCA": {
        "date": "2026-01-21",
        "title": "Thông tư số 09/2026/TT-BCA Quy định về tổ chức lễ tang trong Công an nhân dân - Cổng Pháp luật quốc gia",
        "created_at": "2026-12-12T04:27:53+00:00",
        "source": "https://thuvienphapluat.vn/van-ban/Bo-may-hanh-chinh/Thong-tu-09-2026-TT-BCA-to-chuc-le-tang-trong-Cong-an-nhan-dan-702006.aspx",
        "official_references": [
            "https://mps.gov.vn/hoi-dap/chi-tiet-cau-hoi/82941db7-331d-4b3c-9baf-f27a1b9619c8?page=%2Fbo-voi-cu-tri",
            "https://pbgdpl.cantho.gov.vn/quy-dinh-ve-nghi-thuc-le-tang-va-trach-nhiem-to-chuc-le-tang"
        ]
    },
    "44/2026/TT-BTC": {
        "date": "2026-04-22",
        "title": "Trọn bộ Mẫu báo cáo giám sát đánh giá đầu tư dự án đầu tư theo Thông tư 44/2026/TT-BTC bao gồm gì? - Thư Viện Pháp Luật",
        "created_at": "2026-12-10T04:17:09+00:00",
        "source": "https://thuvienphapluat.vn/van-ban/Dau-tu/Thong-tu-44-2026-TT-BTC-mau-bao-cao-giam-sat-danh-gia-dau-tu-che-do-bao-cao-truc-tuyen-703171.aspx",
        "official_references": [
            "https://portal.mof.gov.vn/hoidapcstc/home/cthoidap/161407",
            "https://stc.quangngai.gov.vn/thong-tin-hoat-dong-nganh/thuc-hien-bao-cao-giam-sat-danh-gia-dau-tu-theo-thong-tu-so-44-2026-tt-btc-ngay-22-4-2026-cua-bo-tai-chinh..html"
        ]
    },
    "150/2026/TT-BCA": {
        "date": "2026-08-28",
        "title": "[150/2026/TT-BCA] Thông tư quy định Danh mục phương tiện, thiết bị kỹ thuật nghiệp vụ để phát hiện vi phạm hành chính phải kiểm định, hiệu chuẩn, thử nghiệm, so sánh trước khi đưa vào sử dụng trong Công an nhân dân",
        "created_at": "2026-12-16T08:53:22+00:00",
        "source": "https://luatvietnam.vn/vi-pham-hanh-chinh/thong-tu-150-2026-tt-bca-danh-muc-thiet-bi-ky-thuat-can-kiem-dinh-trong-cong-an-446718-d1.html",
        "official_references": [
            "https://congan.thainguyen.gov.vn/index.php/van-ban-phap-luat/detail/Thong-tu-quy-dinh-Danh-muc-phuong-tien-thiet-bi-ky-thuat-nghiep-vu-de-phat-hien-vi-pham-hanh-chinh-phai-kiem-dinh-hieu-chuan-thu-nghiem-so-sanh-truoc-khi-dua-vao-su-dung-trong-cong-an-nhan-dan-203/?download=1&id=0#page=1",
            "https://congan.khanhhoa.gov.vn/vi/quy-dinh-danh-muc-phuong-tien-thiet-bi-ky-thuat-nghiep-vu-de-phat-hien-vi-pham-hanh-chinh-phai-kiem"
        ],
        "checked_at": "2026-12-30"
    },
    "154/2026/TT-BCA": {
        "date": "2026-09-04",
        "title": "Phòng Cảnh sát QLHC về TTXH: Những điểm mới của Thông tư số 154/2026/TT-BCA về quản lý hóa chất trên Nền tảng định danh điện tử - Công an Thành phố Hải Phòng",
        "created_at": "2026-12-02T09:48:35+00:00",
        "source": "https://thuvienphapluat.vn/van-ban/Thuong-mai/Thong-tu-154-2026-TT-BCA-quan-ly-hoa-chat-can-kiem-soat-dac-biet-tren-nen-tang-dinh-danh-dien-tu-717340.aspx",
        "official_references": [
            "https://moj.gov.vn/portal/tin-tuc/infographic/4-truong-hop-cham-dut-hieu-luc-ma-inh-danh-hoa-chat-can-kiem-soat-ac-biet-tmo4u54370.html",
            "https://congan.khanhhoa.gov.vn/vi/quy-dinh-ve-quan-ly-dinh-danh-va-truy-xuat-nguon-goc-doi-voi-hoa-chat-can-kiem-soat-dac-biet-tren"
        ],
        "checked_at": "2026-12-30"
    },
    "156/2026/TT-BCA": {
        "date": "2026-09-08",
        "title": "[156/2026/TT-BCA] Thông tư sửa đổi, bổ sung một số điều của Thông tư số 28/2026/TT-BCА ngày 28 tháng 3 năm 2026 của Bộ trưởng Bộ Công an quy định về phát ngôn và cung cấp thông tin cho báo chí của Công an nhân dân",
        "created_at": "2026-12-13T09:13:14+00:00",
        "source": "https://m.thuvienphapluat.vn/van-ban/Bo-may-hanh-chinh/Thong-tu-156-2026-TT-BCA-sua-doi-Thong-tu-28-2026-TT-BC%2525D0%252590-phat-ngon-va-cung-cap-thong-tin-cho-bao-chi-726568.aspx",
        "official_references": [
            "https://congan.angiang.gov.vn/sites/default/files/2026/10/van-ban/thong-tu-so-156-sua-oi-thong-tu-so-28-2026.pdf#page=1",
            "https://congan.khanhhoa.gov.vn/vi/thong-tu-sua-doi-bo-sung-mot-so-dieu-cua-thong-tu-so-282026ttbc-ngay-28-thang-3-nam-2026-cua-bo"
        ],
        "checked_at": "2026-12-30"
    },
    "176/2026/TT-BCA": {
        "date": "2026-10-30",
        "title": "Thông tư 176/2026/TT-BCA tiếp nhận phân loại xử lý đơn trong ...",
        "created_at": "2026-12-11T10:03:56+00:00",
        "source": "https://vanban.bocongan.gov.vn/co-so-du-lieu-van-ban/thong-tu-quy-dinh-ve-tiep-nhan-phan-loai-xu-ly-don-va-quan-ly-cong-tac-giai-quyet-don-trong-cong-an-nhan-dan-1795139131",
        "official_references": [
            "https://congan.khanhhoa.gov.vn/vi/quy-dinh-ve-tiep-nhan-phan-loai-xu-ly-don-va-quan-ly-cong-tac-giai-quyet-don-trong-cong-an-nhan-dan",
            "https://congan.hue.gov.vn/bai-viet/mot-so-noi-dung-cot-loi-cua-thong-tu-so-1762026tt-bca-ngay-30102026-cua-bo-truong-bo-cong-an-quy-din-9177"
        ],
        "checked_at": "2026-12-30"
    },
    "46/2026/TT-BCA": {
        "date": "2026-05-08",
        "title": "Thông tư số 46/2026/TT-BCA Quy định quy trình giải quyết hưởng chế độ bảo hiểm xã hội trong Công an nhân dân - Cổng Pháp luật quốc gia",
        "created_at": "2026-12-11T04:17:56+00:00",
        "source": "https://vbpl.vn/en/van-ban/chi-tiet/thong-tu-so-46-2026-tt-bca-quy-dinh-quy-trinh-giai-quyet-huong-che-do-bao-hiem-xa-hoi-trong-cong-an-nhan-dan--96115300-857d-11f1-8dda-2d1ac6017174",
        "official_references": [
            "https://congan.khanhhoa.gov.vn/vi/quy-dinh-quy-trinh-giai-quyet-huong-che-do-bao-hiem-xa-hoi-trong-cong-an-nhan-dan",
            "https://congan.vinhlong.gov.vn/thong-tin-can-biet/thong-tu-moi-ve-quy-trinh-giai-quyet-huong-che-do-bao-hiem-xa-hoi-trong-cand-va-tich-hop-the-bhyt-cua-can-bo-chien-si-tren-vneid-4050.html"
        ],
        "checked_at": "2026-12-30"
    },
    "73/2026/TT-BCA": {
        "date": "2026-05-28",
        "title": "[73/2026/TT-BCA] Thông tư quy định về tổ chức bộ máy của Cơ quan quản lý thi hành án hình sự, Cơ quan thi hành án hình sự, Cơ quan quản lý tạm giữ, tạm giam và cấm đi khỏi nơi cư trú, Cơ quan thi hành tạm giữ, tạm giam trong Công an nhân dân",
        "created_at": "2026-12-16T11:01:39+00:00",
        "source": "https://luatvietnam.vn/hinh-su/thong-tu-73-2026-tt-bca-quy-dinh-to-chuc-bo-may-thi-hanh-an-hinh-su-tam-giu-tam-giam-446719-d1.html",
        "official_references": [
            "https://congan.khanhhoa.gov.vn/vi/quy-dinh-ve-to-chuc-bo-may-cua-co-quan-quan-ly-thi-hanh-an-hinh-su-co-quan-thi-hanh-an-hinh-su-co",
            "https://congan.thainguyen.gov.vn/index.php/van-ban-phap-luat/detail/Thong-tu-quy-dinh-ve-to-chuc-bo-may-cua-Co-quan-quan-ly-thi-hanh-an-hinh-su-Co-quan-thi-hanh-an-hinh-su-Co-quan-quan-ly-tam-giu-tam-giam-va-cam-di-khoi-noi-cu-tru-Co-quan-thi-hanh-tam-giu-tam-giam-trong-Cong-an-nhan-dan-205/?download=1&id=0#page=1"
        ],
        "checked_at": "2026-12-30"
    },
    "95/2026/TT-BTC": {
        "date": "2026-07-01",
        "title": "APA song phương là gì? Thẩm quyền giải quyết hồ sơ APA song phương và đa phương theo Thông tư 95/2026/TT-BTC được quy định thế nào? - Thư Viện Pháp Luật",
        "created_at": "2026-12-12T10:25:20+00:00",
        "source": "https://vbpl.vn/van-ban/chi-tiet/61973760-8038-11f1-928b-d7c51d7d74f2",
        "official_references": [
            "https://mof.gov.vn/chuyen-doi-so/bo-tai-chinh-chuyen-doi-so/bo-tai-chinh-cat-giam-don-gian-hoa-826-thu-tuc-hanh-chinh-tiet-kiem-hon-40000-ty-dong",
            "https://english.gdt.gov.vn/wps/wcm/connect/24d0a9c6-7461-4208-b602-5ad37f9f1c9d/Q%C4%90%2B1911.pdf?CACHEID=ROOTWORKSPACE24d0a9c6-7461-4208-b602-5ad37f9f1c9d&MOD=AJPERES#page=3"
        ],
        "checked_at": "2026-12-30"
    },
}


def triage_exact_historical_date_only(ref,row,now):
    audit=HISTORICAL_DATE_ONLY_AUDITS.get(ref)
    if (not audit or row.get("doc_number")!=ref or row.get("status")!="pending"
            or row.get("title")!=audit["title"] or row.get("created_at")!=audit["created_at"]
            or audit["source"] not in row.get("sources",[])
            or any(row.get(k) for k in ("proof","receipt_status","previous_link","delivery_error",
                                        "delivery_attempts","issue_date","verified_date","document_date","resolution"))):
        return False
    day=parse_date(audit["date"])
    if not day or (vietnam_calendar_day(now)-day.date()).days<=60:
        return False
    row.update(status="excluded_old",lookup_status="historical_date_only",
               resolution={"basis":"corroborated_official_historical_date_only",
                           "doc_number":ref,"issue_date":audit["date"],
                           "issuer":issuer_from_document_number(ref),
                           "official_references":list(audit["official_references"]),
                           "checked_at":audit.get("checked_at","2026-12-29"),"original_pdf_verified":False},
               triage_reason="Hai tài liệu công khai chính thức đối chứng ngày quá 60 ngày; chưa xác minh PDF gốc",
               updated_at=now.isoformat(timespec="seconds"))
    row.pop("retry_after",None)
    return True


def triage_pdf_backlog(queue,now=None):
    """Close proven historical records and exact audited number aliases; preserve other mismatches."""
    now=now or datetime.now(timezone.utc)
    stats={"excluded_old":0,"number_conflict":0}
    hints=pdf_candidate_hints()
    for ref,row in list(queue.get("items",{}).items()):
        if reconcile_known_number_alias(row,ref,queue):
            stats["number_conflict"]+=1
            continue
        if triage_exact_padded_history_alias(ref,row,hints,now):
            stats["excluded_old"]+=1
            continue
        if triage_exact_historical_date_only(ref,row,now):
            stats["excluded_old"]+=1
            continue
        if row.get("status") not in {"pending","manual_review","ready"}:
            continue
        if reference_year_expired(ref,now):
            from .normalizer import extract_doc_info
            kind,number=extract_doc_info(row.get("title",""))
            hinted=pdf_reference({"title":row.get("title",""),"doc_number":number,"doc_type":kind or ""})
            if hinted and hinted!=ref and not reference_year_expired(hinted,now):
                stats["number_conflict"]+=1
                schedule(queue,{"title":row.get("title",""),"doc_number":hinted,"doc_type":document_type_from_number(hinted)},now=now)
            row.update({"status":"excluded_old","triage_reason":"Năm số hiệu đã vượt cửa sổ 60 ngày","updated_at":now.isoformat(timespec="seconds")})
            row.pop("retry_after",None)
            stats["excluded_old"]+=1
            continue
        proof=row.get("proof") or {}
        if not proof:
            proof=audited_pdf_proof(ref,row,hints,now,triage_only=True)
            if proof:
                row["proof"]=proof
                row["lookup_status"]="verified"
                merge_pdf_candidates(row,(proof["attachment_url"],hints[ref]["catalog_url"],
                                          hints[ref].get("gazette_catalog_url","")))
        excluded,conflict=triage_verified_old(queue,ref,row,now)
        stats["excluded_old"]+=int(excluded)
        stats["number_conflict"]+=int(conflict)
    return stats

def pdf_lane_view(queue,lane,now=None,*,include_fresh_audits=False):
    """Filter selection only; all mutations still target the original queue.

    The isolated backlog verifier may also stage a fresh, independently
    audited original already in the registry. Such proof needs no network
    search, and the shared publisher still applies stale/receipt guards.
    Ordinary fresh discoveries and unverified candidate hints remain in
    the fresh scanner lane so the worker never duplicates its network work.
    """
    if lane=="all":
        return queue
    if lane not in {"fresh","backlog"}:
        raise ValueError("Unknown PDF lane")
    now=now or datetime.now(timezone.utc)
    hints=pdf_candidate_hints() if lane=="backlog" and include_fresh_audits else {}
    return {**queue,"items":{ref:row for ref,row in queue.get("items",{}).items()
                            if fresh_discovery(row,now)==(lane=="fresh")
                            or (hints and audited_pdf_proof(ref,row,hints,now))}}


def process_queue(queue,state,limit=2,deadline=None,delivery_limit=None,receiver_health=None,lane="all",verify_only=False,lookup=None):
    """Separate search and delivery quotas; delivery cannot spend search slots.

    Deadlines are soft at network-call boundaries. Verified proofs and
    receipts remain durable; a failed request never marks a document seen.
    """
    import time
    from .sheets import complete_pdf, complete_pdf_batch, check_receiver_version, _version_parts
    from .persistent_memory import STATE_PATH
    limit=max(0,int(limit))
    delivery_limit=max(0,int(delivery_limit if delivery_limit is not None else limit))
    lane_start=time.monotonic()
    triage=triage_pdf_backlog(queue)
    subjects_closed=reconcile_consolidated_subjects(queue,state.get("documents",{}).values())
    subjects_audited=reconcile_audited_subjects(queue)
    if subjects_audited: print("[PDF-SUBJECT-AUDIT] resolved",subjects_audited,"exact catalogue subjects")
    if triage["excluded_old"] or triage["number_conflict"] or subjects_closed or subjects_audited: save_queue(queue)
    stats={"triage_excluded_old":triage["excluded_old"],"triage_number_conflict":triage["number_conflict"],"subjects_resolved_non_pdf_lane":subjects_closed,"subjects_resolved_exact_audit":subjects_audited,"checked":0,"verified_checked":0,"delivery_attempted":0,
           "delivered":0,"pending":0,"ready":0,"receiver_compatible":False,
           "delivery_errors":{},"batch_delivery":False,"delivery_requests":0}
    lane_now=datetime.now(timezone.utc)
    try:
        if verify_only: raise RuntimeError("Offline verification")
        receiver=receiver_health if isinstance(receiver_health,dict) and _version_parts(receiver_health.get("version"))>=(15,5) else check_receiver_version("15.5",timeout=20)
        stats["receiver_compatible"]=True
        stats["pdf_backlog_snapshot"]=int(isinstance(receiver,dict) and receiver.get("pdf_backlog_snapshot")==1)
        stats["batch_delivery"]=isinstance(receiver,dict) and _version_parts(receiver.get("version"))>=(15,8)
    except Exception:
        pass
    def remaining(until):
        return float("inf") if until is None else until-time.monotonic()

    def fail_delivery(row,code,exception_name="ReceiverRejected"):
        row["last_error"]=exception_name
        row["delivery_error"]=code
        stats["delivery_errors"][code]=stats["delivery_errors"].get(code,0)+1
        delay=(1440 if int(row.get("delivery_attempts",0))>=3 else 360) if code in MANUAL_CONFLICT_CODES else 120 if code=="DELIVERY_UNCLASSIFIED" else 30
        row["retry_after"]=(datetime.now(timezone.utc)+timedelta(minutes=delay)).isoformat(timespec="seconds")
        save_queue(queue)

    def deliver_ready(until):
        if not stats["receiver_compatible"]:
            return
        receipts_for_retry=repair_receipts()
        due=eligible_ready_delivery(pdf_lane_view(queue,lane,lane_now),receipts=receipts_for_retry)
        batch_size=4 if stats["batch_delivery"] else 1
        if stats["batch_delivery"] and isinstance(receiver,dict) and _version_parts(receiver.get("version"))>=(15,12):
            batch_size=2  # limit lock contention on the faster receiver
        while due and stats["delivery_attempted"]<delivery_limit and remaining(until)>=1:
            group=due[:min(batch_size,delivery_limit-stats["delivery_attempted"])]
            due=due[len(group):]
            valid=[]
            revisions=[]
            for ref,row in group:
                stats["checked"]+=1
                stats["delivery_attempted"]+=1
                # A preflight timeout is not an attempted receiver request.
                row["delivery_attempts"]=int(row.get("delivery_attempts",0))+1
                row["updated_at"]=now_iso()
                try:
                    doc=completion_document(row,receipts=receipts_for_retry)
                    if not doc:
                        row["status"]="manual_review"
                        row["last_error"]="Bằng chứng ngày/tệp không đạt bộ lọc hoặc cơ quan chưa rõ."
                        save_queue(queue)
                    else:
                        valid.append((row,doc))
                        token=repair_retry_token(ref,row,receipts_for_retry)
                        if token:
                            revisions.append((row,token))
                except Exception as exc:
                    fail_delivery(row,pdf_delivery_error_code(exc),type(exc).__name__)
            if not valid:
                continue
            try:
                timeout=min(40,max(1,int(remaining(until)))) if until is not None else 40
                if remaining(until)<1:
                    break
                for entry,revision in revisions:
                    entry["operator_repair_revision"]=revision
                stats["delivery_requests"]+=1
                if stats["batch_delivery"]:
                    receipts=complete_pdf_batch([d for _,d in valid],receiver_checked=True,timeout=timeout,attempts=1)
                else:
                    receipts=[complete_pdf(valid[0][1],receiver_checked=True,timeout=timeout,attempts=1)]
            except Exception as exc:
                for row,_ in valid:
                    fail_delivery(row,pdf_delivery_error_code(exc),type(exc).__name__)
                continue
            for (row,doc),receipt in zip(valid,receipts):
                if receipt.get("status")=="error":
                    fail_delivery(row,receipt["error_code"])
                    continue
                try:
                    record_documents(state,[doc],confirmed=True)
                    state["documents"][doc["identity"]]["link"]=doc["link"]
                    _write_json(STATE_PATH,state)
                    row["status"]="delivered"
                    row["receipt_status"]=receipt["status"]
                    row.pop("last_error",None)
                    row.pop("delivery_error",None)
                    row.pop("retry_after",None)
                    stats["delivered"]+=1
                    save_queue(queue)
                except Exception as exc:
                    fail_delivery(row,pdf_delivery_error_code(exc),type(exc).__name__)

    # Reserve a bounded initial slice for already verified documents; keep most
    # of the available time for newly found evidence, even with a large backlog.
    first_delivery_deadline=None if deadline is None else time.monotonic()+max(0,min(45,remaining(deadline)/3))
    deliver_ready(first_delivery_deadline)
    # Read-only PDF checks run in small parallel batches; only the coordinator
    # merges results and writes persistent queue state. No concurrent Sheets writes.
    from concurrent.futures import ThreadPoolExecutor
    def verify_one(pair):
        ref,original=pair
        import copy
        row=copy.deepcopy(original)
        row["attempts"]=int(row.get("attempts",0))+1
        row["updated_at"]=now_iso()
        try:
            row.pop("last_error",None)
            proof=(lookup or find_pdf)(row)
            if proof:
                row["proof"]=proof
                row["status"]="ready"
                row.pop("retry_after",None)
            else:
                row["retry_after"]=(datetime.now(timezone.utc)+timedelta(minutes=retry_minutes(row,datetime.now(timezone.utc)))).isoformat(timespec="seconds")
        except Exception as exc:
            row["last_error"]=type(exc).__name__
            row["retry_after"]=(datetime.now(timezone.utc)+timedelta(minutes=120)).isoformat(timespec="seconds")
        return ref,row
    due=select_due(pdf_lane_view(queue,lane,lane_now,include_fresh_audits=verify_only),limit,include_ready=False)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for offset in range(0,len(due),3):
            if remaining(deadline)<1:
                break
            batch=due[offset:offset+3]
            for ref,row in pool.map(verify_one,batch):
                queue["items"][ref]=row
                stats["checked"]+=1
                stats["verified_checked"]+=1
                # The proof was obtained after the opening triage. Retire
                # an exact historical original before it enters ready
                # delivery, rather than manufacturing a manual conflict.
                if row.get("status")=="ready":
                    excluded,conflict=triage_verified_old(queue,ref,row,datetime.now(timezone.utc))
                    stats["triage_excluded_old"]+=int(excluded)
                    stats["triage_number_conflict"]+=int(conflict)
                save_queue(queue)
    # Newly verified items can be sent in the same run, without spending search quota.
    deliver_ready(deadline)
    if lane in {'all','backlog'} and not verify_only and (limit or lane=='backlog'):
        process_subjects(queue,limit=1,deadline=deadline)
    stats["pending"]=sum(r.get("status") in {"pending","ready","manual_review"} for r in queue.get("items",{}).values())
    stats["ready"]=sum(r.get("status")=="ready" for r in queue.get("items",{}).values())
    stats["delivery_conflicts"]=sum(r.get("status")=="ready" and r.get("delivery_error") in MANUAL_CONFLICT_CODES for r in queue.get("items",{}).values())
    stats["subjects_pending"]=sum(r.get("status")=="pending" for r in queue.get("subjects",{}).values())
    # Host diversity is discovery provenance, not proof of independent or
    # authentic originals. The original PDF still needs header verification.
    host_counts=[len({(urlsplit(u).hostname or "").removeprefix("www.") for u in row.get("sources",[]) if public_url(u)})
                 for row in queue.get("items",{}).values() if isinstance(row,dict)]
    stats["elapsed_seconds"]=round(time.monotonic()-lane_start,3)
    stats["multi_host_candidate_records"]=sum(n>=2 for n in host_counts)
    return stats


def process_pdf_lanes(queue,state,profile,started,receiver_health=None):
    """Old and new documents have distinct queues of work and separate quotas."""
    import time
    priority=profile=="priority"
    now=time.monotonic()
    end=min(started+(760 if priority else 2250),now+(95 if priority else 190))
    reports={}
    for lane,limit,delivery,deadline in (
        ("fresh",6 if priority else 12,8 if priority else 12,min(end,now+(55 if priority else 90))),
        ("backlog",0,0 if priority else 16,end)):
        count=sum(row.get("status") in {"pending","ready","manual_review"} for row in pdf_lane_view(queue,lane)["items"].values())
        subject_count=sum(row.get("status")=="pending" for row in queue.get("subjects",{}).values()) if lane=="backlog" else 0
        if (lane=="backlog" and priority) or time.monotonic()>=deadline or not (count or subject_count):
            reports[lane]={"checked":0,"delivered":0,"deferred":bool(count or subject_count),"lane_pending":count}
            continue
        stats=process_queue(queue,state,limit=limit,delivery_limit=delivery,deadline=deadline,receiver_health=receiver_health,lane=lane)
        stats["lane_pending"]=sum(row.get("status") in {"pending","ready","manual_review"} for row in pdf_lane_view(queue,lane)["items"].values())
        reports[lane]=stats
    combined={key:sum(row.get(key,0) for row in reports.values()) for key in
        ("triage_excluded_old","triage_number_conflict","checked","verified_checked","delivery_attempted","delivered","delivery_requests")}
    for key in ("receiver_compatible","batch_delivery","pdf_backlog_snapshot"):
        combined[key]=max(row.get(key,0) for row in reports.values())
    combined["delivery_errors"]={}
    for report in reports.values():
        for key,value in report.get("delivery_errors",{}).items():
            combined["delivery_errors"][key]=combined["delivery_errors"].get(key,0)+value
    combined.update(pending=sum(r.get("status") in {"pending","ready","manual_review"} for r in queue.get("items",{}).values()),
        ready=sum(r.get("status")=="ready" for r in queue.get("items",{}).values()),
        delivery_conflicts=sum(r.get("status")=="ready" and r.get("delivery_error") in MANUAL_CONFLICT_CODES for r in queue.get("items",{}).values()),
        subjects_pending=sum(r.get("status")=="pending" for r in queue.get("subjects",{}).values()),
        multi_host_candidate_records=max(row.get("multi_host_candidate_records",0) for row in reports.values()),lanes=reports)
    return combined

