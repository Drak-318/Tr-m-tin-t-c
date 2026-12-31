"""Bounded public attachment recheck for the existing durable date-review queue."""
from urllib.parse import urlsplit
from datetime import datetime
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from .attachments import allowed_host, attachment_candidates, verify_document_attachment, FILE_SUFFIXES
from .collectors import make_session, fetch_response, extract_detail_date, extract_detail_identity, danang_detail_subject, SourceFetchError
from .document_header import fetch_document_header, canonical_number, law_vote_date, non_instrument_kind, NON_INSTRUMENT_ERRORS
from .normalizer import is_legal_news_article, canonicalize_url, clean_title, extract_doc_info, document_type_from_number
from .date_verifier import parse_date
from .pdf_file_roles import is_supplement_pdf


import re

# Distinguish a denied/rate-limited public file from an absent file. The
# caller must preserve the queue and not try another route in this batch.
RESTRICTED_ATTACHMENT_ERRORS={f"ATTACHMENT_HTTP_{code}" for code in (401,403,407,429,451)}|{"ATTACHMENT_ACCESS_RESTRICTED"}

def canonical_attachment_error(error):
    """Preserve stage-specific transport diagnostics, normalize HTTP status.

    A valid PDF signature from a prefix request does not prove the later
    header download succeeded; a header-stage denial is the same restriction
    as the same status at the signature stage.
    """
    error=str(error or "")
    return re.sub(r"^ATTACHMENT_HEADER_HTTP_(\d{3})$",r"ATTACHMENT_HTTP_\1",error)

def restricted_review_error(error):
    error=canonical_attachment_error(error)
    return error if error in RESTRICTED_ATTACHMENT_ERRORS else ""


def law_detail_vote(soup,row,page):
    """Require a public catalogue heading and the law's own title/number."""
    from .session_watch import law_candidate,session_catalog,law_scope
    catalog=session_catalog()
    number=canonical_number(row.get("doc_number"))
    if not number or law_scope(row.get("title",""),number,"Luật")!="allowed":
        return ""
    for h in soup.select("h1"):
        title=clean_title(h.get_text(" ",strip=True))
        if not law_candidate({"title":title,"link":page,"doc_number":number},catalog["entries"],catalog["year"]):
            continue
        # A full law explicitly states its number in the text. A catalogue
        # teaser, a cited law or a generic publication timestamp is not enough.
        text=soup.get_text(" ",strip=True)
        if not re.search(r"\bLuật\s+số\s*[:：]?\s*"+re.escape(number)+r"(?![\w/])",text,re.I):
            continue
        vote=law_vote_date(text)
        if vote and vote[:4]==number.split("/")[1]:
            return vote
    return ""


def law_attachment_vote(header,row):
    """Require matching tracked law identity, not merely a shared QH number."""
    from .session_watch import law_scope
    number=canonical_number(row.get("doc_number"))
    if (header.get("doc_type")=="Luật" and header.get("date_source")=="document_law_vote"
            and canonical_number(header.get("doc_number"))==number
            and law_scope(row.get("title",""),number,"Luật")=="allowed"
            and law_scope(header.get("title",""),number,"Luật")=="allowed"):
        return parse_date(header.get("session_vote_date"))
    return None


def matching_detail_title(soup,expected,original):
    """Use only a matching own-number heading or explicitly labelled subject."""
    if not expected:
        return ""
    original=clean_title(original)
    for node in soup.select("h1, h2"):
        heading=clean_title(node.get_text(" ",strip=True))
        _,number=extract_doc_info(heading)
        if canonical_number(number)==expected and len(heading)>max(len(original),len(expected)+12):
            return heading[:500]
    pairs={}
    for tr in soup.find_all("tr"):
        cells=tr.find_all(["th","td"],recursive=False)
        if len(cells)==2:
            label=clean_title(cells[0].get_text(" ",strip=True)).casefold().rstrip(":：")
            if label in {"số ký hiệu","số hiệu","số, ký hiệu","trích yếu","trích yếu nội dung"}:
                pairs.setdefault(label,set()).add(clean_title(cells[1].get_text(" ",strip=True)))
    numbers={canonical_number(v) for k,vs in pairs.items() if k.startswith("số") for v in vs}
    subjects={v for k,vs in pairs.items() if k.startswith("trích yếu") for v in vs if v}
    if numbers=={expected} and len(subjects)==1:
        subject=next(iter(subjects))
        kind=document_type_from_number(expected)
        if kind and len(subject)>8:
            candidate=f"{kind} {expected} {subject}"
            if len(candidate)>len(original):
                return candidate[:500]
    return ""


def local_catalogue_review_identity(row,expected,page,final,metadata,result,soup):
    """Rebuild lost catalogue provenance only for the same exact public d2 page.

    A labelled issue date alone does not establish locality; the own number,
    title and province slug must agree under the existing catalogue rule.
    """
    from .normalizer import catalogue_local_issuer,normalize_document_number
    from .admin_routing import fold
    if not expected or not page or canonicalize_url(page)!=canonicalize_url(final):
        return {}
    if metadata.get("conflict") or result.get("date_conflict") or (
            metadata.get("number") and normalize_document_number(metadata["number"])!=expected):
        return {}
    if result.get("basis")!="issue_date_detail" or not parse_date(result.get("date")):
        return {}
    kind=document_type_from_number(expected)
    evidence={"doc_number":expected,"link":page,"catalog_number_evidence":True}
    agency=catalogue_local_issuer(row.get("title",""),expected,kind,evidence)
    if not agency:
        return {}
    def agency_alias(value):
        text=re.sub(r"[^a-z0-9]+"," ",fold(value)).strip()
        text=text.replace("uy ban nhan dan","ubnd").replace("hoi dong nhan dan","hdnd")
        return text.replace("tp hcm","thanh pho ho chi minh").replace("tp ho chi minh","thanh pho ho chi minh")
    from .collectors import _field_values,_AGENCY_LABEL
    labels={agency_alias(v) for v in _field_values(soup,_AGENCY_LABEL) if 3<=len(v)<=150}
    if labels and labels!={agency_alias(agency)}:
        return {"date":"","basis":"unknown","error":"LOCAL_CATALOGUE_ISSUER_CONFLICT"}
    # Catalogue-level evidence, not independent original-file proof.
    return {"doc_number":expected,"doc_type":kind,"agency":agency,"catalog_number_evidence":True}


def verify_review_evidence(row,check_attachments=True,allowed_domains=None):
    page=str(row.get("link") or "")
    host=(urlsplit(page).hostname or "").lower().removeprefix("www.")
    if not host or host in {"news.google.com","news.googleusercontent.com"} or urlsplit(page).scheme not in {"http","https"}:
        return {"date":"","basis":"fetch_error","error":"Chưa có trang nguồn công khai hợp lệ."}
    domains=list(allowed_domains or [host])
    # The Government catalogue and its official file CDN are one publication
    # family. Exact number and first-page proof remain mandatory.
    if allowed_domains is None and (host=="chinhphu.vn" or host.endswith(".chinhphu.vn") or host=="baochinhphu.vn"):
        domains=list(dict.fromkeys([*domains,"chinhphu.vn","cdnchinhphu.vn"]))
    if not allowed_host(page,domains):
        return {"date":"","basis":"fetch_error","error":"Nguồn ngoài phạm vi được duyệt."}
    expected=canonical_number(row.get("doc_number",""))
    settings={"timeout_connect":5,"timeout_read":8,"enable_header_ocr":True}
    from .mst_consolidated import (unverified_reference as mst_short_reference,
                                   fetch_verified as mst_fetch_verified,
                                   numbered_circular_reference, fetch_numbered_circular)
    mst_reference=numbered_circular_reference(row)
    if mst_reference or mst_short_reference(row):
        if not check_attachments:
            return {"date":"","basis":"unknown","error":"MST_ORIGINAL_PENDING"}
        with make_session() as session:
            try:
                response=fetch_response(session,page,settings)
            except SourceFetchError as exc:
                denied=restricted_review_error(f"ATTACHMENT_HTTP_{exc.http_status}")
                return {"date":"","basis":"fetch_error","error":denied or exc.kind,
                        **({"attachment_error":denied,"access_restricted":True,"attachment_pending":True} if denied else {})}
            verify_mst=fetch_numbered_circular if mst_reference else mst_fetch_verified
            exact,error=verify_mst(session,BeautifulSoup(response.text,"html.parser"),
                                  canonicalize_url(response.url),row,settings)
            if not exact:
                denied=restricted_review_error(error.replace("ATTACHMENT_HEADER_HTTP_","ATTACHMENT_HTTP_"))
                return {"date":"","basis":"unknown","error":error,"attachment_pending":True,
                        **({"attachment_error":denied,"access_restricted":True} if denied else {})}
            return {**exact,"date":exact["issue_date"],"basis":"issue_date_attachment",
                    "evidence":"Trang đầu bản gốc Bộ KH&CN khớp số thứ tự, cơ quan, ngày và trích yếu."}
    from .official_subject_original import pending as subject_pending, fetch_verified as subject_fetch
    if subject_pending(row):
        if not check_attachments:
            return {"date":"","basis":"unknown","error":"OFFICIAL_SUBJECT_PENDING"}
        with make_session() as session:
            try:
                response=fetch_response(session,page,settings)
            except SourceFetchError as exc:
                return {"date":"","basis":"fetch_error","error":exc.kind}
            exact,error=subject_fetch(session,BeautifulSoup(response.text,"html.parser"),
                                      canonicalize_url(response.url),row,settings)
            if not exact:
                denied=restricted_review_error(error.replace("ATTACHMENT_HEADER_HTTP_","ATTACHMENT_HTTP_"))
                return {"date":"","basis":"unknown","error":error,"attachment_pending":True,
                        **({"attachment_error":denied,"access_restricted":True} if denied else {})}
            return {**exact,"date":exact["issue_date"],"basis":"issue_date_attachment",
                    "evidence":"Số hiệu, ngày, cơ quan và trích yếu khớp bản gốc của nguồn chính thức."}
    if is_supplement_pdf(page):
        return {"date":"","basis":"not_original","non_instrument":"reviewed_appendix",
                "error":NON_INSTRUMENT_ERRORS["reviewed_appendix"]}
    if row.get("deep_file"):
        # Discovery hints are not issuance evidence. A direct file must pass the
        # same first-page checks even when the browser could not read its number.
        if row.get("deep_number_conflict"):
            return {"date":"","basis":"unknown","error":"Số hiệu gợi ý xung đột; cần đối chiếu thủ công."}
        if urlsplit(page).path.lower().endswith((".zip",".rar")) or str(row.get("doc_type"))=="Dự thảo":
            return {"date":"","basis":"unknown","error":"Tệp nén hoặc dự thảo cần hậu kiểm riêng."}
        if not check_attachments:
            return {"date":"","basis":"unknown","error":"Chờ lượt xác minh tệp gốc."}
        if row.get("gazette_catalogue")=="hcm_public":
            from .hcm_gazette import fetch_original, verified_header, document_route
            header,error=fetch_original(page)
            if not verified_header(row,header,page):
                return {"date":"","basis":"unknown","error":error or "HCM_GAZETTE_HEADER_UNVERIFIED: số hiệu/ngày/cơ quan chưa khớp"}
            route=document_route(page)
            day=parse_date(header["issue_date"])
            if not day or day.date()>datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date():
                return {"date":"","basis":"unknown","error":"HCM_GAZETTE_HEADER_UNVERIFIED"}
            kind=route["doc_type"]; actual=route["doc_number"]
            subject=clean_title(header["title"])
            title=subject if re.match(r"^"+re.escape(kind)+r"\s+(?:số\s*)?"+re.escape(actual)+r"(?![\w/])",subject,re.I) else f"{kind} số {actual} {subject}"
            return {"date":day.date().isoformat(),"basis":"issue_date_attachment","evidence":"Trang đầu tệp Công báo TP.HCM khớp danh mục",
                    "attachment_url":page,"attachment_kind":"pdf","date_source":"document_first_page","header_evidence":True,
                    "doc_number":actual,"doc_type":kind,"title":title,"agency":route["body"]+" Thành phố Hồ Chí Minh"}
        if row.get("ninhbinh_catalogue"):
            from .ninhbinh_hdnd import fetch_ninhbinh_original, verified_ninhbinh_header, AGENCY
            header,error=fetch_ninhbinh_original(page)
            if not verified_ninhbinh_header({"doc_number":expected,"issue_date":row.get("catalogue_issue_date")},header,page):
                return {"date":"","basis":"unknown","error":error or "NINHBINH_HEADER_UNVERIFIED: ngày/cơ quan chưa khớp"}
            actual=canonical_number(header.get("doc_number"))
            date=parse_date(header.get("issue_date"))
            if not date or date.date()>datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date():
                return {"date":"","basis":"unknown","error":"NINHBINH_HEADER_UNVERIFIED"}
            subject=clean_title(header.get("title"))
            title=subject if subject and re.match(r"^Nghị quyết\s+(?:số\s*)?"+re.escape(actual)+r"(?![\w/])",subject,re.I) else f"Nghị quyết số {actual} {subject}".strip()
            return {"date":date.strftime("%Y-%m-%d"),"basis":"issue_date_attachment","evidence":"Trang đầu tệp công khai đã xác minh",
                    "attachment_url":page,"attachment_kind":"pdf","date_source":"document_first_page","header_evidence":True,
                    "doc_number":actual,"doc_type":"Nghị quyết","title":title,"agency":AGENCY}
        with make_session() as session:
            verified,kind,error=verify_document_attachment(session,page,domains,settings)
            # Preserve case-sensitive file paths. Try only one explicitly supplied
            # public alternative on 404, never bypass access-denied responses.
            if not verified and error=="ATTACHMENT_HTTP_404" and row.get("provincial_mirror"):
                from .provincial_mirrors import mirror_public_file
                for alt in row.get("alternate_file_urls",[])[:1]:
                    if mirror_public_file(alt) and allowed_host(alt,domains):
                        verified,kind,error=verify_document_attachment(session,alt,domains,settings)
            if not verified:
                denied=restricted_review_error(error)
                return {"date":"","basis":"unknown","error":error,
                        **({"attachment_error":denied,"access_restricted":True,"attachment_pending":True} if denied else {})}
            if row.get("provincial_mirror"):
                from .provincial_mirrors import mirror_public_file
                if not mirror_public_file(verified):
                    return {"date":"","basis":"unknown","error":"Tệp chuyển hướng ra ngoài kho công khai đã duyệt."}
            header_config={**settings,"large_numbered_pdf":bool(expected)}
            if row.get("nso_catalogue"):
                header_config["require_issuer_masthead"]=True
            header=fetch_document_header(session,verified,kind,domains,header_config)
            reference_kind=non_instrument_kind(header,header_config.get("_header_error",""))
            if reference_kind:
                return {"date":"","basis":"not_original","non_instrument":reference_kind,"error":NON_INSTRUMENT_ERRORS[reference_kind]}
            actual=canonical_number(header.get("doc_number"))
            date=parse_date(header.get("issue_date"))
            if not header.get("header_evidence") or not actual or (expected and actual!=expected) or not date or date.date()>datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date():
                error=canonical_attachment_error(header_config.get("_header_error")) or ("ATTACHMENT_HEADER_NUMBER_MISMATCH" if expected and actual and actual!=expected else "ATTACHMENT_HEADER_UNVERIFIED")
                denied=restricted_review_error(error)
                return {"date":"","basis":"unknown","error":error,
                        **({"attachment_error":denied,"access_restricted":True,"attachment_pending":True} if denied else {})}
            if row.get("nso_catalogue"):
                from .nso_catalogue import verified_header
                if not verified_header(row,header,verified,kind):
                    return {"date":"","basis":"unknown","error":"NSO_OWN_HEADER_MISMATCH: số hiệu/ngày/cơ quan chưa khớp danh mục"}
            if row.get("angiang_catalogue"):
                from .angiang_detail import verified_file
                if not verified_file(row,header,verified,kind):
                    return {"date":"","basis":"unknown","error":"ANGIANG_OWN_HEADER_MISMATCH"}
            if row.get("daklak_catalogue"):
                from .daklak_detail import verified_primary
                if not verified_primary(row,header,verified,kind):
                    return {"date":"","basis":"unknown","error":"DAKLAK_OWN_HEADER_MISMATCH"}
            if row.get("gazette_catalogue")=="lamdong":
                # The operator located the exact public issue row, not a
                # guessed filename. Require its own provincial identity and
                # issuance date, independently of the portal posting date.
                target=urlsplit(verified)
                listed=parse_date(row.get("catalogue_issue_date"))
                chair=bool(re.fullmatch(r"\d+/20\d{2}/QĐ-CTUBND",expected or ""))
                body=r"Chủ tịch\s+(?:UBND|Ủy ban nhân dân)" if chair else r"(?:HĐND|Hội đồng nhân dân)"
                if (target.hostname!="storage-vnportal.vnpt.vn" or not target.path.startswith("/gov-ldg/7074/")
                        or not expected or not re.fullmatch(r"\d+/20\d{2}/(?:NQ-HĐND|QĐ-CTUBND)",expected)
                        or not listed or listed.date()!=date.date()
                        or not re.fullmatch(body+r"\s+tỉnh\s+Lâm Đồng",clean_title(header.get("agency")),re.I)):
                    return {"date":"","basis":"unknown","error":"GAZETTE_HEADER_UNVERIFIED: ngày/cơ quan chưa khớp danh mục"}
                header["agency"]="Chủ tịch UBND tỉnh Lâm Đồng" if chair else "HĐND tỉnh Lâm Đồng"
                # Retain the own numbered heading so the public-policy
                # filter sees the exact type; preserve the actual file subject.
                subject=clean_title(header.get("title"))
                label="Quyết định" if chair else "Nghị quyết"
                if subject and not re.match(r"^"+re.escape(label)+r"\s+(?:số\s*)?"+re.escape(actual)+r"(?![\w/])",subject,re.I):
                    header["title"]=f"{label} số {actual} {subject}"
                elif not subject:
                    header["title"]=f"{label} số {actual}"
            if row.get("gazette_catalogue")=="hochiminhcity":
                # Exact public Sở Tài chính copy of the independently located
                # Công báo entry. Same serial exists in other provinces.
                # Do not use the school posting date or infer issuer by host.
                listed=parse_date(row.get("catalogue_issue_date"))
                if (verified!="https://sotaichinh.hochiminhcity.gov.vn/upload/105917/20261119/NQ_91_2026_NQ-HDND_Bai_bo_NQ_25_quy_dinh_tham_quyen_phe_duyet_va_nhiem_vu_CTX_signed_signed_2bfbc.pdf"
                        or row.get("discovery_article_url")!="https://congbao.hochiminhcity.gov.vn/cong-bao/van-ban/nghi-quyet/so/91-2026-nq-hdnd/ngay/30-10-2026/50436"
                        or expected!="91/2026/NQ-HĐND" or not listed
                        or listed.date().isoformat()!="2026-10-30" or listed.date()!=date.date()
                        or not re.fullmatch(r"(?:HĐND|Hội đồng nhân dân)\s+thành phố\s+Hồ Chí Minh",clean_title(header.get("agency")),re.I)):
                    return {"date":"","basis":"unknown","error":"HCM_GAZETTE_HEADER_UNVERIFIED: ngày/cơ quan chưa khớp danh mục"}
                header["agency"]="HĐND Thành phố Hồ Chí Minh"
                subject=clean_title(header.get("title"))
                if subject and not re.match(r"^Nghị quyết\s+(?:số\s*)?"+re.escape(actual)+r"(?![\w/])",subject,re.I):
                    header["title"]=f"Nghị quyết số {actual} {subject}"
            doc_type=header.get("doc_type") or document_type_from_number(actual)
            if not doc_type:
                return {"date":"","basis":"unknown","error":"Chưa xác minh loại văn bản."}
            return {"date":date.strftime("%Y-%m-%d"),"basis":"issue_date_attachment","evidence":"Trang đầu tệp công khai đã xác minh","attachment_url":verified,"attachment_kind":kind,"date_source":"document_first_page","header_evidence":True,"doc_number":actual,"doc_type":doc_type,"title":header.get("title") or doc_type+" số "+actual,**({"agency":header["agency"]} if header.get("agency") else {}),**({"land_case_specific":True} if header.get("land_case_specific") is True else {})}
    candidates=[]
    result={"date":"","basis":"unknown","evidence":""}
    exact_catalog=False
    catalog_issue_date=None
    catalogue_leads=[]
    catalogue_checked=[]
    attachment_error=""
    bvhttdl_item=None
    session=make_session()
    try:
        for value in (row.get("attachment_url"),row.get("pdf_url")):
            if value and allowed_host(value,domains):
                candidates.append({"url":value,"scan":False})
        if urlsplit(page).path.lower().endswith(FILE_SUFFIXES):
            candidates.append({"url":page,"scan":False})
        else:
            try:
                response=fetch_response(session,page,settings)
                final=canonicalize_url(response.url)
                if not allowed_host(final,domains):
                    return {"date":"","basis":"fetch_error","error":"Trang chuyển hướng ngoài phạm vi nguồn."}
                result=extract_detail_date(response.text)
                result["final_url"]=final
                soup=BeautifulSoup(response.text,"html.parser")
                metadata=extract_detail_identity(soup)
                from .central_public_detail import detail_key as central_key, supported as central_supported, record as central_record, contradicts as central_contradicts, matching_header
                central=central_key(page)
                if central and central_supported(central,expected,row.get("doc_type","") or document_type_from_number(expected),row.get("title","")):
                    exact=central_record(soup,final) if central_key(final)==central else None
                    if not exact or central_contradicts(row,exact):
                        return {"date":"","basis":"unknown","error":"CENTRAL_PUBLIC_OWN_DETAIL_UNVERIFIED","final_url":final,**({"date_conflict":True} if exact else {})}
                    own={k:v for k,v in exact.items() if k!="attachment_candidates"}
                    if check_attachments:
                        candidate=exact["attachment_candidates"][0]
                        file_domains=list(dict.fromkeys([*domains,"media.bcy.gov.vn"] if central[0]=="bcy" else domains))
                        verified,kind,error=verify_document_attachment(session,candidate["url"],file_domains,settings)
                        restricted=restricted_review_error(error)
                        if verified and kind=="pdf" and canonicalize_url(verified)==canonicalize_url(candidate["url"]):
                            header=fetch_document_header(session,verified,kind,file_domains,settings)
                            restricted=restricted_review_error(settings.get("_header_error"))
                            if matching_header(exact,header) and not restricted:
                                return {**own,"date":exact["issue_date"],"basis":"issue_date_attachment","date_source":"document_first_page",
                                        "header_evidence":True,"attachment_url":verified,"attachment_kind":kind,"final_url":final,
                                        "evidence":"Số hiệu, ngày, cơ quan trên tệp gốc khớp chi tiết công khai."}
                        if restricted:
                            pending={"date":"","basis":"unknown"} if row.get("require_original_header") else {**own,"date":exact["issue_date"],"basis":"issue_date_detail"}
                            return {**pending,"attachment_pending":True,"attachment_error":restricted,"access_restricted":True,"final_url":final}
                    if row.get("require_original_header"):
                        return {"date":"","basis":"unknown","error":"CENTRAL_PUBLIC_OWN_FILE_UNVERIFIED","final_url":final}
                    return {**own,"date":exact["issue_date"],"basis":"issue_date_detail","final_url":final,
                            "evidence":"Số hiệu, ngày và trích yếu trên chi tiết danh mục công khai."}
                from .provincial_detail_issuer import detail_key as provincial_key, own_decision, dongthap_record, phutho_lead, phutho_record, contradicts as provincial_contradicts
                if provincial_key(page) and own_decision(expected):
                    key=provincial_key(page)
                    exact=None
                    if key==provincial_key(final):
                        if key[0]=="dongthap":
                            exact=dongthap_record(soup,final)
                        elif check_attachments:
                            lead=phutho_lead(soup,final)
                            if lead and canonical_number(lead["number"])==expected:
                                header=fetch_document_header(session,lead["url"],"pdf",["phutho.dcs.vn"],
                                                             {**settings,"require_issuer_masthead":True})
                                exact=phutho_record(lead,header)
                    if exact and not provincial_contradicts(row,exact):
                        return {**exact,"date":exact["issue_date"],"basis":"issue_date_attachment" if exact.get("header_evidence") else "issue_date_detail",
                                "final_url":final,"evidence":"Chi tiết công khai khớp số hiệu, ngày và cơ quan ban hành."}
                    return {"date":"","basis":"unknown","error":"PROVINCIAL_OWN_ISSUER_UNVERIFIED",
                            "final_url":final,**({"date_conflict":True} if exact else {})}
                from .source_urls import bvhttdl_detail_id
                if bvhttdl_detail_id(page):
                    from .bvhttdl import detail_record
                    bvhttdl_item=detail_record(soup,final) if bvhttdl_detail_id(final)==bvhttdl_detail_id(page) else None
                    if not bvhttdl_item or (expected and expected!=bvhttdl_item["doc_number"]):
                        return {"date":"","basis":"unknown","date_conflict":True,
                                "evidence":"Bộ VHTTDL: số hiệu/trang chi tiết chưa khớp.","final_url":final}
                    metadata={"number":bvhttdl_item["doc_number"],"agency":bvhttdl_item.get("agency","")}
                    result={"date":bvhttdl_item["issue_date"],"basis":"issue_date_detail",
                            "final_url":final,"evidence":"Số hiệu và ngày ban hành trên chi tiết công khai Bộ VHTTDL.",
                            **{k:bvhttdl_item[k] for k in ("doc_number","doc_type","title","agency","structured_number_evidence","structured_issue_date_evidence","structured_agency_evidence") if k in bvhttdl_item}}
                from .angiang_detail import source_key as angiang_node_key,record as angiang_record,contradicts,verified_file as angiang_verified_file
                if angiang_node_key(page):
                    local=angiang_record(soup,final) if angiang_node_key(final)==angiang_node_key(page) else None
                    if local:
                        if contradicts(row,local):
                            return {"date":"","basis":"unknown","date_conflict":True,
                                    "evidence":"An Giang: số hiệu đã có bằng chứng không khớp chi tiết.","final_url":final}
                        expected=canonical_number(local["doc_number"])
                        own={k:local[k] for k in ("doc_number","doc_type","title","agency","structured_number_evidence",
                            "structured_issue_date_evidence","structured_agency_evidence","angiang_catalogue")}
                        if check_attachments:
                            primary=[x for x in local["attachment_candidates"] if x.get("angiang_catalogue")]
                            if len(primary)==1:
                                candidate=primary[0]
                                verified,kind,error=verify_document_attachment(session,candidate["url"],domains,settings)
                                if verified:
                                    header=fetch_document_header(session,verified,kind,domains,settings)
                                    if angiang_verified_file(candidate,header,verified,kind):
                                        return {**own,"date":parse_date(header["issue_date"]).date().isoformat(),"basis":"issue_date_attachment",
                                                "final_url":final,"evidence":"An Giang: số hiệu/ngày/cơ quan đã xác minh trên trang đầu bản gốc.",
                                                "attachment_url":verified,"attachment_kind":kind,"date_source":"document_first_page",
                                                "header_evidence":True,"structured_issue_date_evidence":True}
                        if row.get("require_original_header") or local.get("angiang_catalogue_date_conflict"):
                            return {"date":"","basis":"unknown","attachment_pending":True,
                                    "error":"ANGIANG_OWN_PDF_UNVERIFIED","final_url":final}
                        return {**own,"date":local["issue_date"],"basis":"issue_date_detail","final_url":final,
                                "evidence":"An Giang: số ký hiệu/ngày/cơ quan trên chi tiết chính thức."}
                    if row.get("doc_type") in {"Nghị quyết","Quyết định"} or re.search(r"\d/20\d{2}/(?:NQ-HĐND|QĐ-UBND)",expected or ""):
                        return {"date":"","basis":"unknown","error":"ANGIANG_OWN_DETAIL_UNVERIFIED","final_url":final}
                actual=canonical_number(metadata.get("number"))
                if metadata.get("conflict") or (expected and actual and actual!=expected):
                    result={"date":"","basis":"unknown","evidence":"Số hiệu trên trang chi tiết không khớp hồ sơ; cần đối chiếu bản gốc.","date_conflict":True,"final_url":final}
                elif actual and not expected:
                    # A dedicated number field establishes the missing identity.
                    # It is still not a verified original file.
                    expected=actual
                    result["doc_number"]=actual
                    result["structured_number_evidence"]=True
                    kind=document_type_from_number(actual)
                    if kind:result["doc_type"]=kind
                    if metadata.get("agency"):
                        result["agency"]=metadata["agency"]
                        result["structured_agency_evidence"]=True
                result.update(local_catalogue_review_identity(row,expected,page,final,metadata,result,soup))
                # Both public Government detail aliases carry labelled own
                # number/date/issuer. The same expected number used to get a
                # date alone, losing authoritative agency on a provincial link.
                from .normalizer import government_resolution_detail_key
                gov_key=government_resolution_detail_key(page)
                subject_catalog_day=None
                from .normalizer import government_number_only_title,government_local_consolidated_number,government_local_collective_number
                if gov_key and (government_number_only_title(row.get("title",""),expected,page)
                                or government_local_consolidated_number(expected)
                                or government_local_collective_number(expected)
                                or re.fullmatch(r"\d{1,7}/CT-TTG",expected)):
                    from .collectors import government_number_only_subject
                    exact=government_number_only_subject(soup,page,final,expected,
                        row.get("issue_date") if row.get("structured_issue_date_evidence") else None)
                    if not exact:
                        if (actual==expected and not metadata.get("conflict") and not result.get("date_conflict")
                                and result.get("basis")=="issue_date_detail"):
                            subject_catalog_day=parse_date(result.get("date"))
                        # Do not turn the date alone into a verified subject.
                        # Existing independent PDF verification can still
                        # prove the exact original even if HTML is incomplete.
                        result.update(date="",basis="unknown",error="GOV_SUBJECT_UNVERIFIED")
                    else:
                        result.update(exact,date=exact["issue_date"],basis="issue_date_detail")
                        # Proven own local catalogue metadata can enter the ordinary
                        # review lane without re-fetching the separately queued PDF.
                        if (government_local_collective_number(expected) or government_local_consolidated_number(expected) or re.fullmatch(r"\d{1,7}/CT-TTG",expected)) and not row.get("require_original_header"):
                            return {**result,"evidence":"Số hiệu, ngày, trích yếu và cơ quan khớp chi tiết Chính phủ."}
                if gov_key and re.fullmatch(r"\d{1,7}/20\d{2}/NQ-CP",expected):
                    day=parse_date(result.get("date"))
                    if (government_resolution_detail_key(final)==gov_key and actual==expected
                            and not metadata.get("conflict") and not result.get("date_conflict")
                            and result.get("basis")=="issue_date_detail" and day
                            and day.year==int(expected.split("/")[1])
                            and clean_title(metadata.get("agency")).casefold()=="chính phủ"):
                        result.update(doc_number=expected,doc_type="Nghị quyết",agency="Chính phủ",
                                      structured_number_evidence=True,structured_issue_date_evidence=True,
                                      structured_agency_evidence=True,government_catalogue_detail_evidence=True)
                        title=matching_detail_title(soup,expected,"")
                        if title:
                            result["title"]=title
                    else:
                        # Preserve the candidate for further verification;
                        # no HTML publication-date fallback can approve it.
                        result.update(date="",basis="unknown",
                                      error="GOV_RESOLUTION_METADATA_UNVERIFIED",
                                      evidence="Chưa khớp số hiệu, ngày ban hành và cơ quan trên chi tiết Chính phủ.")
                from .normalizer import danang_number_only_title
                from .deduplication import danang_detail_key
                if danang_number_only_title(row.get("title",""),expected,page):
                    exact=danang_detail_subject(soup,final,expected) if danang_detail_key(final)==danang_detail_key(page) else {}
                    if not exact or result.get("basis")!="issue_date_detail" or result.get("date_conflict"):
                        return {"date":"","basis":"unknown","error":"Đà Nẵng: chưa xác minh đồng thời số hiệu, trích yếu và ngày ban hành."}
                    result.update(exact)
                    result["structured_issue_date_evidence"]=True
                if row.get("worker_origin") in {"Browser B","Apps Script A"} or expected.endswith("/QH16"):
                    title=matching_detail_title(soup,expected,row.get("title",""))
                    if title:
                        result["title"]=title
                if expected.endswith("/QH16") and result.get("basis")!="issue_date_detail" and not result.get("date_conflict"):
                    vote=law_detail_vote(soup,row,final)
                    if vote:
                        result.update({"date":vote,"basis":"session_vote_date_detail","evidence":"Ngày Quốc hội thông qua ghi trong toàn văn luật, không phải ngày đăng."})
                if expected and check_attachments:
                    # Only the recognized exact Government detail page may
                    # authorize the larger bounded PDF read. The final URL and
                    # labelled number must both match the expected reference.
                    if row.get("official_catalog_pdf"):
                        from .pdf_completion import official_catalog_key
                        key=official_catalog_key(page)
                        exact_catalog=bool(key and official_catalog_key(final)==key and actual==expected and not metadata.get("conflict"))
                        if exact_catalog:
                            catalog_issue_date=(parse_date(result.get("date")) if result.get("basis")=="issue_date_detail"
                                                else subject_catalog_day)
                    discovered=(bvhttdl_item["attachment_candidates"] if bvhttdl_item is not None
                                else attachment_candidates(soup,final,domains,expected))
                    candidates.extend(discovered)
                    if exact_catalog and catalog_issue_date and catalog_issue_date.date()<=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date():
                        from .pdf_completion import validated_catalogue_lead
                        for candidate in discovered:
                            lead=validated_catalogue_lead(expected,{"doc_number":expected,
                                "url":candidate.get("url"),"catalog_url":final,
                                "date":catalog_issue_date.date().isoformat()})
                            if lead and lead not in catalogue_leads:
                                catalogue_leads.append(lead)
                            if len(catalogue_leads)>=4:
                                break
            except SourceFetchError as exc:
                denied=restricted_review_error(f"ATTACHMENT_HTTP_{exc.http_status}")
                if denied or exc.kind in {"ACCESS_RESTRICTED","RATE_LIMIT"}:
                    return {"date":"","basis":"fetch_error","error":denied or "ATTACHMENT_ACCESS_RESTRICTED",
                            "attachment_pending":True,"access_restricted":True}
                result={"date":"","basis":"fetch_error","error":f"{exc.kind}: {exc}"[:240]}
        # Prefer a matching original file over any HTML date. Never trust an
        # unrelated file, a citation, or the mere presence of a download link.
        if expected and check_attachments:
            checked=set()
            for candidate in candidates:
                url=candidate.get("url")
                if not url or url in checked or not allowed_host(url,domains):
                    continue
                if is_supplement_pdf(url):
                    continue  # Forms/annexes remain discoverable, never main PDF proof.
                if len(checked)>=2:
                    break
                checked.add(url)
                # Mark actual attempts, not merely discovered candidates. A
                # failed catalogue attachment must not be fetched twice in
                # the same outer PDF verification batch.
                if catalogue_leads:
                    from .pdf_completion import public_url
                    checked_url=public_url(url)
                    if any(lead["url"]==checked_url for lead in catalogue_leads):
                        catalogue_checked.append(checked_url)
                verified,kind,error=verify_document_attachment(session,url,domains,settings,allow_scan=bool(candidate.get("scan")))
                if not verified:
                    denied=restricted_review_error(error)
                    if denied:
                        attachment_error=denied
                        break  # No second candidate after access restriction.
                    if exact_catalog and re.fullmatch(r"ATTACHMENT_[A-Za-z0-9_]{1,80}",str(error or "")):
                        attachment_error=error
                    continue
                official_pdf=exact_catalog and kind=="pdf" and urlsplit(verified).hostname=="datafiles.chinhphu.vn"
                header_config={**settings,"large_numbered_pdf":True} if official_pdf else settings
                header=fetch_document_header(session,verified,kind,domains,header_config)
                denied=restricted_review_error(header_config.get("_header_error"))
                if denied:
                    attachment_error=denied
                    break
                reference_kind=non_instrument_kind(header,header_config.get("_header_error",""))
                if reference_kind:
                    # A child certificate/press release is not the parent.
                    # Terminal only when the review itself is the exact file.
                    if url==page and urlsplit(page).path.lower().endswith(FILE_SUFFIXES):
                        return {"date":"","basis":"not_original","non_instrument":reference_kind,"error":NON_INSTRUMENT_ERRORS[reference_kind]}
                    continue
                date=parse_date(header.get("issue_date"))
                vote=None
                if not date:
                    vote=law_attachment_vote(header,row)
                    date=vote
                if not header.get("header_evidence") or canonical_number(header.get("doc_number"))!=expected or not date or date.date()>datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date():
                    if exact_catalog:
                        detail_error=canonical_attachment_error(header_config.get("_header_error"))
                        if re.fullmatch(r"ATTACHMENT_[A-Za-z0-9_]{1,80}",detail_error):
                            attachment_error=detail_error
                        elif not attachment_error:
                            attachment_error=("ATTACHMENT_HEADER_NUMBER_MISMATCH" if canonical_number(header.get("doc_number")) and canonical_number(header.get("doc_number"))!=expected
                                              else "ATTACHMENT_HEADER_UNVERIFIED")
                    continue
                if row.get("kcb_announcement") is True:
                    announced_day=parse_date(row.get("issue_date"))
                    if (not announced_day or announced_day.date()!=date.date()
                            or clean_title(header.get("agency","")).casefold()!="bộ y tế"):
                        continue  # Annual serials may be repeated in older files.
                # A signing date or misread OCR date must not outweigh the
                # independently labelled issue date on the same exact catalogue.
                if official_pdf and catalog_issue_date and date.date()!=catalog_issue_date.date():
                    attachment_error="ATTACHMENT_CATALOG_DATE_MISMATCH"
                    continue
                if bvhttdl_item is not None:
                    from .bvhttdl import header_agrees
                    if not header_agrees(bvhttdl_item,header):
                        attachment_error="ATTACHMENT_CATALOG_DATE_MISMATCH"
                        continue
                # A Government resolution from this exact catalogue needs
                # its own issuing masthead, not merely the PDF stamp or number.
                from .normalizer import government_resolution_detail_key
                if government_resolution_detail_key(page) and re.fullmatch(r"\d{1,7}/20\d{2}/NQ-CP",expected):
                    labelled=parse_date(result.get("date")) if result.get("structured_issue_date_evidence") else None
                    if (clean_title(header.get("agency")).casefold()!="chính phủ"
                            or (labelled and labelled.date()!=date.date())):
                        continue
                # QH numbers can belong to both a law and a resolution.
                if row.get("doc_type") in {"Luật","Bộ luật"}:
                    from .session_watch import law_scope
                    if header.get("doc_type")!="Luật" or law_scope(header.get("title",""),expected,"Luật")!="allowed":
                        continue
                return {"date":date.strftime("%Y-%m-%d"),"basis":"session_vote_date_attachment" if vote else "issue_date_attachment",
                        "evidence":"Trang đầu khớp số hiệu; ngày thông qua ở cuối tệp luật công khai" if vote else "Trang đầu tệp công khai: số hiệu trùng khớp",
                        "attachment_url":verified,"attachment_kind":kind,
                        "date_source":"document_law_vote" if vote else "document_first_page","doc_number":expected,
                        **{k:header[k] for k in ("doc_type","agency","title","land_case_specific") if header.get(k)},
                        **({"header_evidence":True} if bvhttdl_item is not None else {}),
                        **({"catalogue_pdf_leads":catalogue_leads,"catalogue_checked_pdf_urls":catalogue_checked} if catalogue_leads else {})}
        # Do not lose a real restriction in a news/unknown-date fallback.
        # A clearly labelled own detail may still retain its metadata; it
        # never obtains original-file evidence from an inaccessible file.
        if restricted_review_error(attachment_error):
            known_detail=result.get("basis")=="issue_date_detail" and result.get("date") and not result.get("date_conflict")
            if row.get("require_original_header") or is_legal_news_article(page) or not known_detail:
                result={"date":"","basis":"unknown","evidence":"Tệp gốc chưa truy cập được."}
            return {**result,"attachment_error":attachment_error,"access_restricted":True,"attachment_pending":True,
                    **({"catalogue_pdf_leads":catalogue_leads,"catalogue_checked_pdf_urls":catalogue_checked} if catalogue_leads else {})}
        if bvhttdl_item is not None and bvhttdl_item.get("bvhttdl_agency_review"):
            return {"date":"","basis":"unknown","evidence":"Bộ VHTTDL: cơ quan trên danh mục xung đột; cần bản gốc.",
                    "attachment_pending":True,"error":"ATTACHMENT_CATALOG_AGENCY_MISMATCH"}
        if row.get("require_original_header"):
            if result.get("basis")=="fetch_error":
                return {**result,"attachment_pending":True}
            return {"date":"","basis":"unknown","evidence":"Chờ trang đầu bản gốc khớp số hiệu.","attachment_pending":True,
                    **({"attachment_error":attachment_error} if attachment_error else {}),
                    **({"catalogue_pdf_leads":catalogue_leads,"catalogue_checked_pdf_urls":catalogue_checked} if catalogue_leads else {})}
        if attachment_error:
            result["attachment_error"]=attachment_error
        if is_legal_news_article(page):
            return {"date":"","basis":"unknown","evidence":"Bài tin chưa có bản gốc khớp số hiệu.","attachment_pending":True}
        # Only allow a labelled publication date on the matched official detail.
        if (not result.get("date") and not result.get("date_conflict") and not result.get("error")
                and result.get("final_url") and expected and actual==expected
                and (urlsplit(final).hostname or "").endswith(".gov.vn")
                and not expected.endswith("/QH16") and not row.get("issue_date")
                and not row.get("date_conflict") and not row.get("discovery_article_url")):
            from scanner.date_verifier import official_posted_date
            posted=official_posted_date(soup.get_text(" ",strip=True), expected)
            if posted:
                result.update(date=posted,basis="source_posted_date",evidence="Ngày đăng trên trang chi tiết chính thức khớp số hiệu")
        date=parse_date(result.get("date"))
        if not date or date.date()>datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date():
            result["date"]=""
        return result
    finally:
        session.close()


def verify_review_safely(row,check_attachments=True,allowed_domains=None):
    """Isolate one malformed/unexpected source from the entire date-review batch.

    Failure remains visible and retryable. Do not manufacture a date, approve
    an attachment, or mutate acknowledged memory after an exception.
    """
    try:
        result=verify_review_evidence(row,check_attachments=check_attachments,allowed_domains=allowed_domains)
        if not isinstance(result,dict):
            raise TypeError("invalid review response")
        return result
    except Exception as exc:
        # Never include raw redirect targets, response bodies or credentials.
        return {"date":"","basis":"fetch_error","evidence":"",
                "error":"Lỗi riêng lẻ khi xác minh hồ sơ: "+type(exc).__name__,
                "isolated_error":True}
