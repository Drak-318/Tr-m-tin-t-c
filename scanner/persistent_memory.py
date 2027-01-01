# -*- coding: utf-8 -*-
"""GitHub is the source of truth for scan memory, review queue and pending exports."""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

from .normalizer import canonicalize_url
from .deduplication import document_url_key, collective_comparison_key

ROOT=Path(__file__).resolve().parent.parent
DATA_DIR=ROOT/"data"
STATE_PATH=DATA_DIR/"seen_documents.json"
HISTORY_PATH=DATA_DIR/"scan_history.json"
REVIEW_QUEUE_PATH=DATA_DIR/"review_queue.json"
EXPORT_QUEUE_PATH=DATA_DIR/"sheets_export_queue.json"
SOURCE_RETRY_QUEUE_PATH=DATA_DIR/"source_retry_queue.json"
SEQUENCE_AUDIT_PATH=DATA_DIR/"sequence_audit_state.json"


def _read_json(path, default):
    if not path.exists():
        return default
    try:
        value=json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, type(default)) else default
    except Exception as exc:
        raise RuntimeError(f"Không đọc được dữ liệu {path}: {exc}") from exc


def _write_json(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+".tmp")
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    temp.replace(path)


def load_sequence_audit_state():
    """Persistent retry state for missing document-number sequence candidates."""
    state=_read_json(SEQUENCE_AUDIT_PATH,{"version":1,"references":{}})
    state.setdefault("version",1)
    state.setdefault("references",{})
    return state


def record_sequence_audit_result(reference,status,retry_days=7,detail="",*,retry_minutes=None):
    """Remember every lookup, including no-result, so the same gaps are not queried every scan."""
    state=load_sequence_audit_state()
    now=datetime.now(timezone.utc)
    entry=state["references"].get(reference,{})
    entry.update({
        "status":str(status),
        "last_checked_at":now.isoformat(timespec="seconds"),
        "retry_after":(now+(timedelta(minutes=max(60,int(retry_minutes))) if status=="deferred" and retry_minutes is not None else timedelta(days=max(1,int(retry_days))))).isoformat(timespec="seconds"),
        "attempts":int(entry.get("attempts",0))+1,
    })
    if detail:
        entry["detail"]=str(detail)[:300]
    state["references"][reference]=entry
    _write_json(SEQUENCE_AUDIT_PATH,state)
    return entry


def load_state():
    state=_read_json(STATE_PATH,{"version":1,"documents":{},"urls":{}})
    state.setdefault("version",1)
    state.setdefault("documents",{})
    state.setdefault("urls",{})
    return state


def _lamdong_catalogue_alias(row):
    """Read-time alias for actual historical LuatVietnam Lâm Đồng title+slug matches.
    No persistent key changes; a place mentioned elsewhere is not issuing evidence.
    """
    import re
    from urllib.parse import urlsplit
    from .deduplication import document_identity
    from .normalizer import normalize_document_number, clean_title
    link=row.get("link","")
    u=urlsplit(link)
    if u.hostname!="luatvietnam.vn" or not str(row.get("agency","")).startswith("LuatVietnam"):
        return ""
    number=normalize_document_number(row.get("doc_number",""))
    if not re.fullmatch(r"\d+/20\d{2}/(?:NQ-HĐND|QĐ-UBND)",number):
        return ""
    decision=number.endswith("QĐ-UBND")
    kind="Quyết định" if decision else "Nghị quyết"
    body="UBND" if decision else "HĐND"
    prefix=("quyet-dinh-" if decision else "nghi-quyet-")+number.lower().replace("đ","d").replace("/","-")+"-lam-dong-"
    slug=u.path.rsplit("/",1)[-1]
    title=clean_title(row.get("title",""))
    if not (slug.startswith(prefix) and re.search(r"-\d+-d[12]\.html$",slug)
            and re.match(r"^"+kind+r"\s+(?:số\s*)?"+re.escape(number)+r"\s+Lâm Đồng(?![\w])",title,re.I)):
        return ""
    return document_identity(number,title,f"{body} tỉnh Lâm Đồng",link)


def _hcm_catalogue_alias(row):
    """Actual LuatVietnam HCM annual decisions: matching own heading + URL.
    Read-time only; no historic key/row rewrite or cross-province equivalence.
    """
    import re
    from urllib.parse import urlsplit
    from .deduplication import document_identity
    from .normalizer import normalize_document_number, clean_title
    link=row.get("link","")
    u=urlsplit(link)
    if u.scheme!="https" or u.hostname!="luatvietnam.vn" or not str(row.get("agency","")).startswith("LuatVietnam"):
        return ""
    number=normalize_document_number(row.get("doc_number",""))
    if not re.fullmatch(r"\d+/20\d{2}/(?:NQ-HĐND|QĐ-UBND)",number):
        return ""
    decision=number.endswith("QĐ-UBND")
    kind="Quyết định" if decision else "Nghị quyết"
    body="UBND" if decision else "HĐND"
    issuer="Ủy ban nhân dân" if decision else "Hội đồng nhân dân"
    prefix=("quyet-dinh-" if decision else "nghi-quyet-")+number.lower().replace("đ","d").replace("/","-")+"-tp-hcm-"
    slug=u.path.rsplit("/",1)[-1]
    title=clean_title(row.get("title",""))
    if not (slug.startswith(prefix) and re.search(r"-\d+-d[12]\.html$",slug)
            and re.match(r"^"+kind+r"\s+(?:số\s*)?"+re.escape(number)+r"\s+(?:của\s+"+issuer+r"\s+Thành phố Hồ Chí Minh|TP\.?\s*HCM)(?![\w])",title,re.I)):
        return ""
    return document_identity(number,title,f"{body} Thành phố Hồ Chí Minh",link)


def _ninhbinh_53_catalogue_alias(row):
    """One verified legacy article row already represents resolution 53.
    Preserve its key and URL until a separate, audited Sheet enrichment.
    """
    from .deduplication import document_identity
    link=row.get("link","")
    if (link=="https://ninhbinh.gov.vn/thong-tin-chi-dao-dieu-hanh/trien-khai-chinh-sach-moi-khuyen-khich-can-bo-cong-chuc-vien-chuc-tinh-ninh-binh-nang-cao-trinh--609543"
            and row.get("doc_number")=="53/2026/NQ-HĐND"
            and row.get("title")=="Triển khai chính sách mới khuyến khích cán bộ, công chức, viên chức tỉnh Ninh Bình nâng cao trình độ sau đại học"):
        return document_identity(row["doc_number"],row["title"],"HĐND tỉnh Ninh Bình",link)
    return ""


def _quangngai_vbhn_03_alias(row):
    """Exact catalogue/file pair independently checked against the signed PDF.
    No alias for the same number in another province or an unverified link.
    """
    from .deduplication import document_identity
    if (row.get("doc_number")!="03/2026/VBHN-QĐ-UBND"
            or row.get("document_date")!="2026-12-25"
            or document_url_key(row.get("link","")) not in {
                document_url_key("https://chinhphu.vn/?pageid=27160&docid=220867"),
                document_url_key("https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/03-vbhn-ubnd-quang-ngai.signed.pdf")}):
        return ""
    return document_identity(row["doc_number"],row.get("title",""),"UBND tỉnh Quảng Ngãi",row["link"])


def _government_local_dec30_alias(row):
    """Comparison-only identities for three exact received legacy catalogue/file rows.

    Each public own detail and its linked signed PDF was independently read
    on 30 December 2026. The original Sheet row and key remain unchanged.
    Never infer province from another record with the same annual number.
    """
    if row.get("doc_number") not in {"118/2026/QĐ-UBND","181/2026/QĐ-UBND","10/2026/VBHN-QĐ-UBND"} or row.get("document_date")!="2026-12-29":
        return ""
    from .deduplication import document_identity
    proof={
        "https://chinhphu.vn/?pageid=27160&docid=220962":(
            "118/2026/QĐ-UBND","UBND tỉnh Lào Cai","Hệ thống Văn bản Chính phủ - Luật - Pháp lệnh - Tất cả văn bản",
            "Ban hành quy định định mức kinh tế - kỹ thuật thống kê, kiểm kê đất đai và lập bản đồ hiện trạng sử dụng đất trên địa bàn tỉnh Lào Cai"),
        "https://chinhphu.vn/?pageid=27160&docid=220963":(
            "181/2026/QĐ-UBND","UBND tỉnh An Giang","Hệ thống Văn bản Chính phủ - Luật - Pháp lệnh - Tất cả văn bản",
            "Ban hành Quy định về quản lý hoạt động đo đạc và bản đồ trên địa bàn tỉnh An Giang"),
        "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/10-vbhn-ubnd-thanh-hoa.signed.pdf":(
            "10/2026/VBHN-QĐ-UBND","UBND tỉnh Thanh Hóa","Hệ thống văn bản Chính phủ - Bộ, cơ quan ngang Bộ",
            "Văn bản hợp nhất")}
    link=row.get("link","")
    checked=proof.get(link)
    if not checked:return ""
    number,issuer,old_agency,title=checked
    if (row.get("doc_number")==number and row.get("document_date")=="2026-12-29"
            and row.get("agency")==old_agency and row.get("title")==title
            and row.get("sheets_receipt")==[number,old_agency,link]):
        return document_identity(number,title,issuer,link,"2026")
    return ""


def _mst_vbhn_41_alias(row):
    """Exact official catalogue/PDF pair: retain the received legacy key."""
    from .deduplication import document_identity
    link="https://mst.gov.vn/van-ban-phap-luat/35601.htm"
    agency="Bộ Khoa học và Công nghệ"
    if (row.get("link")==link and row.get("document_date")=="2026-12-24"
            and row.get("doc_number")=="41/VBHN-BKHCN" and row.get("agency")==agency
            and row.get("sheets_receipt")==["41/VBHN-BKHCN",agency,link]):
        return document_identity("41/2026/VBHN-TT-BKHCN",row.get("title",""),agency,link)
    return ""


def _chair_tax_catalogue_alias(row):
    """Comparison-only alias for exact previously acknowledged catalogue rows.

    Historical global number keys remain intact. Do not suppress a new
    province or annual tax dispatch using a publisher label alone.
    """
    import re
    from .normalizer import (normalize_document_number, canonicalize_url, catalogue_local_issuer,
                             tax_dispatch_catalogue_issuer, parse_date)
    from .deduplication import document_identity
    number=normalize_document_number(row.get("doc_number",""))
    if not re.fullmatch(r"\d{1,7}/(?:(?:20\d{2}/)?QĐ-CTUBND|C[ĐD]-CT)",number):
        return ""
    agency=str(row.get("agency",""))
    link=row.get("link","")
    if (not agency.startswith("LuatVietnam") or not link
            or row.get("sheets_receipt")!=[row.get("doc_number"),agency,canonicalize_url(link)]):
        return ""
    doc_type=row.get("doc_type","")
    title=row.get("title","")
    day=parse_date(row.get("document_date")) if str(row.get("date_basis","")).startswith("issue_date") else None
    evidence={"doc_number":number,"link":link,"catalog_number_evidence":True,
              "issue_date":day.date().isoformat() if day else ""}
    issuer=catalogue_local_issuer(title,number,doc_type,evidence) or tax_dispatch_catalogue_issuer(title,number,doc_type,evidence)
    if not issuer or (not re.search(r"/20\d{2}/",number) and not day):
        return ""
    return document_identity(number,title,issuer,link,str(day.year) if day else "")


def _lamdong_chair138_alias(row):
    """Exact received Gazette row, independently checked against its own PDF.

    The old detail metadata date is wrong; do not rewrite that record here.
    The exact number, title, URL and existing receipt distinguish it from
    another province with the very same annual number.
    """
    from .deduplication import document_identity
    link="https://congbao.lamdong.gov.vn/?pageid=56212&p_Gazette=5088"
    number="138/2026/QĐ-CTUBND"
    agency="Công báo điện tử tỉnh Lâm Đồng - Danh mục chính thức"
    title="Quyết định số 138/2026/QĐ-CTUBND Phân cấp thẩm quyền quyết định việc khoán kinh phí sử dụng xe ô tô phục vụ công tác chung tại các cơ quan, tổ chức, đơn vị thuộc phạm vi quản lý của tỉnh Lâm Đồng"
    if (row.get("doc_number")==number and row.get("agency")==agency and row.get("title")==title
            and row.get("link")==link and row.get("sheets_receipt")==[number,agency,link]):
        return document_identity(number,title,"Chủ tịch UBND tỉnh Lâm Đồng",link)
    return ""


def _education_dispatch_catalogue_alias(row):
    """Comparison-only alias, exact prior receipt and own issue date required."""
    from .normalizer import normalize_document_number, canonicalize_url, education_dispatch_catalogue_issuer, parse_date
    from .deduplication import document_identity
    number=normalize_document_number(row.get("doc_number",""))
    agency=str(row.get("agency",""))
    link=row.get("link","")
    if number not in {"14084/SGDĐT-QLCL","5073/SGDĐT-QLCL"} or not agency.startswith("LuatVietnam") or not link:
        return ""
    if row.get("sheets_receipt")!=[row.get("doc_number"),agency,canonicalize_url(link)]:
        return ""
    day=parse_date(row.get("document_date")) if str(row.get("date_basis","")).startswith("issue_date") else None
    # Both exact copies independently read from their own scanned first pages.
    expected={"14084/SGDĐT-QLCL":("2026-12-28","Sở Giáo dục và Đào tạo thành phố Hồ Chí Minh",462434),
              "5073/SGDĐT-QLCL":("2026-12-24","Sở Giáo dục và Đào tạo tỉnh Hưng Yên",462235)}[number]
    if not day or day.date().isoformat()!=expected[0] or not link.endswith(f"-{expected[2]}-d2.html"):
        return ""
    title=row.get("title","")
    issuer=education_dispatch_catalogue_issuer(title,number,row.get("doc_type",""),
             {"doc_number":number,"link":link,"catalog_number_evidence":True,"issue_date":expected[0]})
    if issuer!=expected[1]:
        return ""
    return document_identity(number,title,issuer,link,str(day.year))


def _party_806_legacy_alias(identity,row):
    """Exact historical row confirmed in main Sheet and hidden memory.
    The official public SAV catalogue and Party news corroborate own number,
    issuer, subject and date. The old URL key remains untouched.
    """
    from .deduplication import document_identity
    link="https://luatvietnam.vn/hanh-chinh/quyet-dinh-806-qd-btctw-2026-sua-doi-thu-tuc-hanh-chinh-cua-dang-thuoc-quan-ly-cua-ban-to-chuc-trung-uong-456122-d11.html"
    title="Quyết định 806-QĐ/BTCTW của Ban Tổ chức Ban Chấp hành Trung ương về việc sửa đổi thủ tục hành chính của Đảng thuộc phạm vi chức năng quản lý của Ban Tổ chức Trung ương"
    if (identity=="url:"+link and row.get("link")==link
            and row.get("title")==title and row.get("doc_number")=="Đang cập nhật"
            and row.get("agency")=="LuatVietnam - Văn bản mới - Văn bản của Đảng"
            and row.get("category")=="Văn bản Đảng"
            and row.get("first_seen")=="2026-11-28T05:43:23+00:00"):
        return document_identity("806-QĐ/BTCTW",title,"Ban Tổ chức Trung ương",link,"2026")
    return ""


def _received_collective_comparison(identity,row):
    """Historical alias requires exact acknowledged tuple and own issue date."""
    from .deduplication import collective_comparison_key,document_identity
    from .normalizer import parse_date,normalize_document_number
    alias=collective_comparison_key(identity)
    if not alias:
        return ""
    n=normalize_document_number(row.get("doc_number"))
    agency=row.get("agency","")
    link=row.get("link","")
    day=parse_date(row.get("document_date")) if str(row.get("date_basis","")).startswith("issue_date") else None
    if (not day or not n or not agency or not link
            or row.get("sheets_receipt")!=[row.get("doc_number"),agency,canonicalize_url(link)]
            or document_identity(n,row.get("title",""),agency,link,str(day.year))!=identity):
        return ""
    import re
    year=re.search(r"/(20\d{2})/",n)
    if year and int(year[1])!=day.year:
        return ""
    return alias


def _received_audited_government_catalogue_urls(state,now=None):
    """Comparison only: exact receipt of an independently audited Government PDF.

    A recorded audit may outlive its short delivery-proof reuse window. Check
    the audit as of its original inspection day, not as a fresh download;
    require the persisted exact same PDF/number/issuer/day receipt. A bare
    candidate hint, unresolved proof, ambiguous catalogue ID or mirror URL
    must not suppress an unseen document.
    """
    from .normalizer import government_resolution_detail_key,parse_date
    from .deduplication import document_identity
    from .pdf_completion import pdf_candidate_hints,audited_pdf_proof,public_url
    from urllib.parse import urlsplit
    import re
    documents=state.get("documents") or {}
    if not documents:
        return set()
    now=now or datetime.now(timezone.utc)
    hints=pdf_candidate_hints()
    by_catalogue={}
    for ref,hint in hints.items():
        if isinstance(hint,dict):
            key=government_resolution_detail_key(hint.get("catalog_url"))
            if key:
                by_catalogue.setdefault(key,set()).add(ref)
    result=set()
    for docid,refs in by_catalogue.items():
        if len(refs)!=1:
            continue
        ref=next(iter(refs))
        hint=hints[ref]
        link=public_url(hint.get("url"))
        checked=hint.get("checked_at","")
        if (not link or urlsplit(link).hostname!="datafiles.chinhphu.vn"
                or not isinstance(checked,str) or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}",checked)):
            continue
        try:
            when=datetime.fromisoformat(checked).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if when.date()>now.date():
            continue
        proof=audited_pdf_proof(ref,{"doc_number":ref,"status":"pending"},hints,when)
        if not proof:
            continue
        agency=proof["agency"]
        identity=document_identity(ref,proof["title"],agency,link,proof["date"][:4])
        row=documents.get(identity,{})
        if not isinstance(row,dict):
            continue
        actual_day=parse_date(row.get("document_date"))
        if (row.get("doc_number")==ref and row.get("agency")==agency
                and row.get("doc_type")==proof["doc_type"]
                and row.get("date_source")=="document_first_page"
                and actual_day and actual_day.date().isoformat()==proof["date"]
                and canonicalize_url(row.get("link",""))==canonicalize_url(link)
                and canonicalize_url(row.get("attachment_url",""))==canonicalize_url(link)
                and row.get("sheets_receipt")==[ref,agency,canonicalize_url(link)]):
            result.add(document_url_key(hint["catalog_url"]))
    return result


class RunSeenIndex:
    """Track identities and URL aliases both within the scan and across scans."""
    def __init__(self, state=None):
        state = state or {}
        from .normalizer import is_local_central_rollout, is_local_scope
        from .angiang_detail import audited_legacy_alias
        from .official_subject_original import dongnai_received_alias
        from .daklak_detail import received_3957_alias
        self.identities = set()
        self.collective_comparisons=set()
        for identity,row in (state.get("documents") or {}).items():
            if isinstance(row,dict) and is_local_scope("",row.get("agency","")) and is_local_central_rollout(row.get("title",""),row.get("doc_type",""),row.get("doc_number","")):
                # A known rollout notice must not suppress the original central document.
                # Keep its URL in memory; do not erase the historical record.
                continue
            self.identities.add(identity)
            if isinstance(row,dict):
                comparison=_received_collective_comparison(identity,row)
                if comparison: self.collective_comparisons.add(comparison)
                alias=_lamdong_catalogue_alias(row) or _hcm_catalogue_alias(row) or _ninhbinh_53_catalogue_alias(row) or _quangngai_vbhn_03_alias(row) or _mst_vbhn_41_alias(row) or _chair_tax_catalogue_alias(row) or _lamdong_chair138_alias(row) or _education_dispatch_catalogue_alias(row) or _party_806_legacy_alias(identity,row) or received_3957_alias(row)
                if alias: self.identities.add(alias)
                gov_alias=_government_local_dec30_alias(row)
                if gov_alias:
                    self.identities.add(gov_alias)
                    comparison=collective_comparison_key(gov_alias)
                    if comparison:self.collective_comparisons.add(comparison)
                dn_alias=dongnai_received_alias(row,identity)
                if dn_alias:
                    self.identities.add(dn_alias)
                    comparison=collective_comparison_key(dn_alias)
                    if comparison:self.collective_comparisons.add(comparison)
                ag_alias=audited_legacy_alias(row,identity)
                if ag_alias:
                    self.identities.add(ag_alias)
                    ag_comparison=collective_comparison_key(ag_alias)
                    if ag_comparison:self.collective_comparisons.add(ag_comparison)
        self.audited_catalogue_urls=_received_audited_government_catalogue_urls(state)
        self.urls = {document_url_key(url) for url in (state.get("urls") or {}) if url}
        self.urls.update(self.audited_catalogue_urls)

    def matches_received_audited_catalogue(self,url):
        return document_url_key(url) in self.audited_catalogue_urls

    def contains(self, identity, url, *aliases):
        return bool((identity and identity in self.identities)
                    or (collective_comparison_key(identity) in self.collective_comparisons)
                    or any(document_url_key(value) in self.urls for value in (url,*aliases) if value))

    def add(self, identity, url, *aliases):
        if identity:
            self.identities.add(identity)
            comparison=collective_comparison_key(identity)
            if comparison: self.collective_comparisons.add(comparison)
        self.urls.update(document_url_key(value) for value in (url,*aliases) if value)


def is_seen(state,identity,url):
    canonical=canonicalize_url(url)
    return identity in state["documents"] or canonical in state["urls"]


def confirmed_delivery(state,identity,number,agency,link):
    row=state.get("documents",{}).get(identity,{})
    return bool(number and agency and link and row.get("sheets_receipt")==[
        number,agency,canonicalize_url(link)])


def record_documents(state,docs,*,confirmed=False):
    now=datetime.now(timezone.utc).isoformat(timespec="seconds")
    for doc in docs:
        identity=doc["identity"]
        url=canonicalize_url(doc["link"])
        state["documents"].setdefault(identity,{
            "title":doc["title"],"doc_number":doc["doc_number"],
            "agency":doc["agency"],"category":doc["category"],
            "first_seen":now,"link":url,
        })
        state["documents"][identity]["last_seen"]=now
        if confirmed:
            state["documents"][identity]["sheets_receipt"]=[doc["doc_number"],doc["agency"],url]
        # Preserve full delivered-document metadata for later recovery and archival.
        for field in ("document_date","date_basis","source_url","doc_type","fingerprint","priority","published_date","source_published_date","attachment_status","date_evidence","attachment_url","attachment_kind","date_source","discovery_article_url"):
            if doc.get(field): state["documents"][identity][field]=doc[field]
        state["urls"][url]=identity
        if doc.get("source_url"):
            state["urls"].setdefault(canonicalize_url(doc["source_url"]),identity)
    _write_json(STATE_PATH,state)


def enqueue_review_documents(docs):
    queue=_read_json(REVIEW_QUEUE_PATH,{"version":1,"items":{}})
    items=queue.setdefault("items",{})
    now=datetime.now(timezone.utc).isoformat(timespec="seconds")
    for doc in docs:
        url=canonicalize_url(doc.get("link",""))
        if not url:
            continue
        current=items.get(url,{})
        previous=dict(current)
        current.update({k:v for k,v in doc.items() if v not in (None,"")})
        # Browser listing hints cannot replace richer existing verified evidence.
        if doc.get("worker_origin") in {"Browser B","Apps Script A"}:
            inbox_ids=previous.get("worker_inbox_ids",[])+[previous.get("worker_inbox_id"),doc.get("worker_inbox_id")]
            current["worker_inbox_ids"]=list(dict.fromkeys(v for v in inbox_ids if v))
        if doc.get("worker_origin") in {"Browser B","Apps Script A"} and previous:
            if len(str(previous.get("title","")))>len(str(doc.get("title",""))):
                current["title"]=previous["title"]
            if previous.get("date_source")=="document_first_page" or previous.get("verified_date"):
                for field in ("title","doc_number","doc_type","agency","identity","date_source","attachment_url","attachment_kind","verified_date","date_basis","date_evidence"):
                    if previous.get(field) not in (None,""):
                        current[field]=previous[field]
        # A fresh scan can rediscover the same URL without a date. Do not let
        # that weaker listing data erase stronger evidence already verified
        # from the detail page in an earlier pass.
        verified_states={"date_found","excluded_old","already_seen","verified_included","needs_manual_review","manual_review","excluded_by_filter"}
        if previous.get("verification_status") in verified_states:
            for field in ("verified_date","date_basis","date_evidence","last_checked","last_error","verification_status","status"):
                if previous.get(field) not in (None,""):
                    current[field]=previous[field]
        current["link"]=url
        current.setdefault("first_seen",now)
        current["last_seen"]=now
        current["attempts"]=int(current.get("attempts",0))
        if current.get("verification_status") in {"date_found","excluded_old","already_seen","verified_included","needs_manual_review","manual_review","excluded_by_filter"}:
            current["status"]=current.get("status") or current.get("verification_status")
        else:
            current["status"]="pending"
        items[url]=current
    queue["updated_at"]=now
    _write_json(REVIEW_QUEUE_PATH,queue)
    return len(items)


def load_review_queue():
    queue=_read_json(REVIEW_QUEUE_PATH,{"version":1,"items":{}})
    return queue.get("items",{})

def update_review_document(link,updates):
    url=canonicalize_url(link)
    if not url:
        return False
    queue=_read_json(REVIEW_QUEUE_PATH,{"version":1,"items":{}})
    current=queue.setdefault("items",{}).get(url)
    if current is None:
        return False
    current.update(updates)
    current["last_checked"]=datetime.now(timezone.utc).isoformat(timespec="seconds")
    queue["updated_at"]=current["last_checked"]
    _write_json(REVIEW_QUEUE_PATH,queue)
    return True


def pending_review_documents(limit=40,max_attempts=3,retry_manual_after_days=7,session_law_retry_hours=None,worker_retry_hours=None):
    """Select undated records, including failed records after a retry cooldown."""
    items=load_review_queue()
    eligible=[]
    retry_cutoff=datetime.now(timezone.utc)-timedelta(days=max(1,int(retry_manual_after_days)))

    def is_stale(row,cutoff=retry_cutoff):
        raw=row.get("last_checked") or row.get("last_seen") or row.get("first_seen")
        if not raw:
            return True
        try:
            checked=datetime.fromisoformat(str(raw).replace("Z","+00:00"))
            if checked.tzinfo is None:
                checked=checked.replace(tzinfo=timezone.utc)
            return checked < cutoff
        except (TypeError,ValueError):
            return True

    def retry_session_law(row):
        if not session_law_retry_hours or row.get("status")!="manual_review" or row.get("verification_status")!="manual_review" or row.get("last_error"):
            return False
        if not is_stale(row,datetime.now(timezone.utc)-timedelta(hours=max(6,int(session_law_retry_hours)))):
            return False
        from .session_watch import law_scope
        return law_scope(row.get("title",""),row.get("doc_number",""),row.get("doc_type",""))=="allowed"

    for url,row in items.items():
        status=row.get("status","pending")
        attempts=int(row.get("attempts",0))
        if status in {"pending","fetch_error","not_found"} and attempts<max_attempts:
            eligible.append({**row,"link":url})
        elif (row.get("ninhbinh_catalogue") and status in {"fetch_error","manual_review"}
              and row.get("verification_status") in {"fetch_error","manual_review"}
              and row.get("last_error") in {"ATTACHMENT_HEADER_ConnectionError","ATTACHMENT_HEADER_ReadTimeout","ATTACHMENT_ConnectionError","ATTACHMENT_ReadTimeout"}):
            # The old two-request verifier failed; permit one attempt with the
            # new single-request method. New failures have NINHBINH_FILE_*
            # codes and go back to normal cooldown, never resetting attempts.
            eligible.append({**row,"link":url,"retry_after_method_change":True})
        elif (worker_retry_hours and row.get("worker_origin") in {"Browser B","Apps Script A","Manual"}
              and status in {"fetch_error","not_found","manual_review"}
              and (status!="manual_review" or row.get("verification_status")=="manual_review")
              and is_stale(row,datetime.now(timezone.utc)-timedelta(hours=max(6,int(worker_retry_hours))))):
            eligible.append({**row,"link":url,"retry_after_cooldown":True})
        elif retry_session_law(row):
            # Earlier no-date results only; explicit access errors and
            # ambiguous types retain the ordinary cooldown/manual workflow.
            eligible.append({**row,"link":url,"retry_after_cooldown":True})
        elif status in {"fetch_error","not_found","manual_review"} and is_stale(row):
            # A manual_review caused by a failed fetch is retried after cooldown.
            # needs_manual_review means the page was fetched but its document type
            # remains ambiguous; that record should stay for human review.
            if status!="manual_review" or row.get("verification_status")=="manual_review":
                eligible.append({**row,"link":url,"retry_after_cooldown":True})
    eligible.sort(key=lambda row:(-int(row.get("verification_priority",0)),int(row.get("attempts",0)),str(row.get("first_seen",""))))
    return eligible[:max(0,int(limit))]




def _radar_only(payload):
    return (payload.get("radar_only") is True and payload.get("refresh_radar") is True
            and not any(payload.get(key) for key in ("new_docs","source_status","review_docs","review_updates")))


def _metadata_only(payload):
    return not payload.get("new_docs") and any(payload.get(key) for key in
        ("source_status","review_docs","review_updates"))


def _defer_radar_in_queue(items, stamp):
    # Only derived radar work is movable. Do not reorder source/review updates.
    if any(p.get("refresh_radar") is True and (_radar_only(p) or _metadata_only(p)) for p in items):
        return
    for payload in reversed(items):
        if _metadata_only(payload):
            payload["refresh_radar"]=True
            return
    items.append({"package_id":"radar-refresh","radar_only":True,"refresh_radar":True,
                  "queued_at":stamp,"new_docs":[],"source_status":[],"review_docs":[],"review_updates":[]})


def enqueue_sheets_exports(payloads):
    queue=_read_json(EXPORT_QUEUE_PATH,{"version":1,"items":[]})
    items=queue.setdefault("items",[])
    # Persist the whole scan's split packages atomically.
    stamp=datetime.now(timezone.utc).isoformat(timespec="seconds")
    additions=[{"queued_at":stamp,**payload} for payload in payloads]
    if any(_radar_only(p) for p in items):
        # Fold into an existing ordinary metadata request, not an extra POST.
        for payload in reversed(additions):
            if _metadata_only(payload):
                payload["refresh_radar"]=True
                items[:]=[p for p in items if not _radar_only(p)]
                break
    items.extend(additions)
    _write_json(EXPORT_QUEUE_PATH,queue)
    return len(items)


def enqueue_sheets_export(payload):
    return enqueue_sheets_exports([payload])


def load_sheets_export_queue():
    queue=_read_json(EXPORT_QUEUE_PATH,{"version":1,"items":[]})
    return queue.get("items",[])


def clear_sheets_export_queue():
    _write_json(EXPORT_QUEUE_PATH,{"version":1,"items":[],"updated_at":datetime.now(timezone.utc).isoformat(timespec="seconds")})


def acknowledge_sheets_exports(state, payloads, *, prefix_count=None, package_id=None, defer_radar=False):
    """Commit delivery receipts before removing queued packages.

    Call only after every package has an explicit receiver acknowledgement.
    Use the review's original page URL, not a downloaded attachment URL.
    """
    if defer_radar and (package_id is None or len(payloads)!=1 or not payloads[0].get("new_docs")
            or any(payloads[0].get(key) for key in ("source_status","review_docs","review_updates"))):
        raise RuntimeError("Deferred radar requires an identified document-only acknowledgement")
    if package_id is not None:
        if prefix_count is not None or len(payloads)!=1 or payloads[0].get("package_id")!=package_id:
            raise RuntimeError("Invalid identified export acknowledgement")
        queue=_read_json(EXPORT_QUEUE_PATH,{"version":1,"items":[]})
        stored=[p for p in queue.get("items",[]) if p.get("package_id")==package_id]
        if len(stored)!=1 or any(stored[0].get(k,[])!=payloads[0].get(k,[]) for k in ("new_docs","source_status","review_docs","review_updates")):
            raise RuntimeError("Missing or mismatched identified export package")
    docs=[doc for payload in payloads for doc in payload.get("new_docs",[])
          if doc.get("identity") and doc.get("link")]
    if docs:
        record_documents(state,docs,confirmed=True)
    for doc in docs:
        update_review_document(doc.get("source_url") or doc["link"],{
            "exported_to_sheets":True,
            "exported_at":datetime.now(timezone.utc).isoformat(timespec="seconds")
        })
    if package_id is not None:
        queue["items"]=[p for p in queue.get("items",[]) if p.get("package_id")!=package_id]
        queue["updated_at"]=datetime.now(timezone.utc).isoformat(timespec="seconds")
        if defer_radar:
            # Same atomic replacement as removal of confirmed docs.
            _defer_radar_in_queue(queue["items"],queue["updated_at"])
        _write_json(EXPORT_QUEUE_PATH,queue)
    elif prefix_count is None:
        clear_sheets_export_queue()
    else:
        queue=_read_json(EXPORT_QUEUE_PATH,{"version":1,"items":[]})
        # Serialized writer: only remove the confirmed prefix, not later jobs.
        items=queue.get("items",[])
        if not 1<=prefix_count<=len(items) or len(payloads)!=prefix_count:
            raise RuntimeError("Invalid export acknowledgement prefix")
        queue["items"]=items[prefix_count:]
        queue["updated_at"]=datetime.now(timezone.utc).isoformat(timespec="seconds")
        _write_json(EXPORT_QUEUE_PATH,queue)


def recent_scan_history(limit=10):
    history=_read_json(HISTORY_PATH,[])
    return history[-max(1,int(limit)):]


SCAN_HISTORY_LIMIT = 100
SCAN_HISTORY_MAX_BYTES = 50 * 1024 * 1024


def trim_scan_history(rows, limit=SCAN_HISTORY_LIMIT, max_bytes=SCAN_HISTORY_MAX_BYTES):
    """Keep the newest reports within the UTF-8 size of the on-disk JSON."""
    kept = []
    size = 3  # Empty JSON array and its trailing newline.
    for row in reversed(rows[-max(1, limit):]):
        encoded = json.dumps(row, ensure_ascii=False, indent=2, sort_keys=True)
        entry_size = len(encoded.encode("utf-8")) + 2 * (encoded.count("\n") + 1)
        entry_size += 2  # Leading newline and delimiter (conservative for the first row).
        if size + entry_size > max_bytes:
            break
        kept.append(row)
        size += entry_size
    return list(reversed(kept))


def append_history(summary):
    history=_read_json(HISTORY_PATH,[])
    history.append(summary)
    _write_json(HISTORY_PATH,trim_scan_history(history))


def load_source_retry_queue():
    """Return failed source records keyed by canonical source URL."""
    queue=_read_json(SOURCE_RETRY_QUEUE_PATH,{"version":1,"items":{}})
    return queue.get("items",{})


def _apply_source_scan_result(queue,source,result,*,observed_at=None):
    """Apply one valid observation, preserving the legacy per-observation trim."""
    url=canonicalize_url(source.get("url",""))
    if not url:
        return None
    items=queue.setdefault("items",{})
    now=(observed_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
    # A fallback feed can provide useful documents while the registered
    # primary URL remains inaccessible. Do not mark that primary source as
    # recovered merely because fallback items were found.
    if "primary_access_ok" in result:
        failed=not bool(result.get("primary_access_ok"))
    else:
        # Backward compatibility for older callers/tests without the new field.
        failed=bool(result.get("error")) and not result.get("fallback_used")
    if failed:
        previous=items.get(url,{})
        same_failure_streak=previous.get("status")=="retry_pending"
        attempts=int(previous.get("attempts",0))+1 if same_failure_streak else 1
        first_failed_at=previous.get("first_failed_at",now) if same_failure_streak else now
        browser_deferred=str(result.get("browser_status","")) in {"deferred_after_repeated_timeout","deferred_after_repeated_transport"}
        prior_deferred=previous.get("browser_status") in {"deferred_after_repeated_timeout","deferred_after_repeated_transport"}
        streak=(int(previous.get("browser_deferred_streak",int(prior_deferred)) or 0)+1) if browser_deferred and same_failure_streak and prior_deferred else int(browser_deferred)
        transport=result.get("primary_transport") or {}
        items[url]={
            "name":source.get("name",""),"url":url,"group":source.get("group",""),
            "status":"retry_pending","attempts":attempts,
            "first_failed_at":first_failed_at,"last_failed_at":now,
            "last_error":str(result.get("error",""))[:500],
            "last_status":str(result.get("status",""))[:100],
            "http_status":result.get("http_status"),
            "last_items_collected":len(result.get("items",[])),
            "retrieval_method":str(result.get("retrieval_method","unknown"))[:40],
            "browser_attempted":bool(result.get("browser_attempted",False)),
            "browser_status":str(result.get("browser_status","unknown"))[:80],
            "browser_deferred_streak":streak,
            "primary_transport":transport if isinstance(transport,dict) and transport.get("exact_request_url")==source.get("url") else {},
            "primary_access_ok":bool(result.get("primary_access_ok",False)),
            "fallback_used":bool(result.get("fallback_used",False)),
            "worker_a":previous.get("worker_a",{}),
        }
    elif url in items:
        previous=items[url]
        items[url]={**previous,"status":"recovered","recovered_at":now,
                    "last_status":str(result.get("status",""))[:100],"last_error":"",
                    "retrieval_method":str(result.get("retrieval_method","unknown"))[:40],
                    "browser_attempted":bool(result.get("browser_attempted",False)),
                    "browser_status":str(result.get("browser_status","unknown"))[:80],
                    "primary_access_ok":bool(result.get("primary_access_ok",True))}
    recovered=sorted(((k,v) for k,v in items.items() if v.get("status")=="recovered"),
                     key=lambda pair:str(pair[1].get("recovered_at","")),reverse=True)
    pending={k:v for k,v in items.items() if v.get("status")!="recovered"}
    queue["items"]={**pending,**dict(recovered[:200])}
    queue["updated_at"]=max(str(queue.get("updated_at","")),now)
    return len(pending)


def record_source_scan_results(observations,*,observed_at=None):
    """Persist completed source observations with one atomic local queue write.

    The serialized scanner has already finished collecting these outcomes.
    Apply the same ordered transitions and recovered-record limit as the
    single-observation path. No deferred or alternate RSS rows are supplied.
    """
    queue=_read_json(SOURCE_RETRY_QUEUE_PATH,{"version":1,"items":{}})
    changed=False
    result_count=len(queue.get("items",{}))
    for source,result in observations:
        count=_apply_source_scan_result(queue,source,result,observed_at=observed_at)
        if count is None:
            result_count=len(queue.get("items",{}))
            continue
        changed=True
        result_count=count
    if changed:
        _write_json(SOURCE_RETRY_QUEUE_PATH,queue)
    return result_count


def record_source_scan_result(source,result,*,observed_at=None):
    """Persist one observation using the same atomic transition as batch scans."""
    return record_source_scan_results([(source,result)],observed_at=observed_at)


def pending_source_retries(limit=20):
    items=load_source_retry_queue()
    rows=[row for row in items.values() if row.get("status")=="retry_pending"]
    rows.sort(key=lambda row:(str(row.get("last_failed_at","")),int(row.get("attempts",0))))
    return rows[:max(0,int(limit))]

def persistent_not_found(record):
    """Require a long, unrecovered, empty HTTP 404 streak before slow probing.

    A single 404, unknown history, partial result or alternate-source success
    never qualifies. The source remains in the registry and is retried.
    """
    if (record.get("http_status")!=404 or record.get("primary_access_ok") is not False
            or record.get("fallback_used") is not False or type(record.get("last_items_collected")) is not int
            or record["last_items_collected"]!=0):
        return False
    try:
        if int(record.get("attempts",0))<6:
            return False
        first=datetime.fromisoformat(str(record.get("first_failed_at","")).replace("Z","+00:00"))
        last=datetime.fromisoformat(str(record.get("last_failed_at","")).replace("Z","+00:00"))
        if first.tzinfo is None:
            first=first.replace(tzinfo=timezone.utc)
        if last.tzinfo is None:
            last=last.replace(tzinfo=timezone.utc)
        return last-first>=timedelta(hours=24)
    except (TypeError,ValueError,OverflowError):
        return False



def filter_sources_due_for_retry(sources, now=None, priority_retry_urls=()):
    """Throttle repeated failures with exponential backoff without deleting sources.

    Healthy/new sources are always scanned. Failed sources are retried after
    5m, 15m, 30m, 1h, 2h, then at most every 6h for ordinary errors.
    Explicit transient timeouts on configured core sources retry sooner;
    hard access denials, rate limits and SSL failures retain their cooldowns.
    """
    current=now or datetime.now(timezone.utc)
    retry_items=load_source_retry_queue()
    delays=[5,15,30,60,120,360]
    core_timeout_delays=[15,30,60,120,180]
    core_urls={canonicalize_url(url) for url in (priority_retry_urls or ()) if isinstance(url,str) and url}
    due=[]
    deferred=[]
    for source in sources:
        url=canonicalize_url(source.get("url",""))
        record=retry_items.get(url,{})
        if record.get("status")!="retry_pending":
            due.append(source)
            continue
        try:
            attempts=max(1,int(record.get("attempts",1)))
            error_text=str(record.get("last_error","")).upper()
            http_status=record.get("http_status")
            # Long-lived hard blocks should not be retried every six hours.
            # Chromium is intentionally not used to bypass these responses.
            if http_status in {401,403,407} or "HTTP 403" in error_text or "HTTP 401" in error_text:
                delay=1440  # 24 hours for explicit access denial
            elif url not in core_urls and persistent_not_found(record):
                delay=1440  # repeated stale public URL: daily probe, never delete or mark recovered
            elif http_status == 429 or "HTTP 429" in error_text:
                delay=360   # 6 hours for rate limiting
            elif "SSL:" in error_text:
                delay=720   # 12 hours; retry after certificate/network maintenance
            elif url in core_urls and error_text.startswith("TIMEOUT:"):
                delay=core_timeout_delays[min(attempts-1,len(core_timeout_delays)-1)]
            elif "TIMEOUT" in error_text or "TIMED OUT" in error_text:
                delay=180   # 3 hours, including legacy wrapped ReadTimeoutError records
            elif "CONNECTION:" in error_text:
                delay=360   # 6 hours for unreachable/reset hosts
            else:
                delay=delays[min(attempts-1,len(delays)-1)]
            failed_at=datetime.fromisoformat(str(record.get("last_failed_at","")).replace("Z","+00:00"))
            if failed_at.tzinfo is None:
                failed_at=failed_at.replace(tzinfo=timezone.utc)
            ready_at=failed_at+timedelta(minutes=delay)
            if current >= ready_at:
                due.append(source)
            else:
                deferred.append({
                    **source,
                    "retry_after":ready_at.isoformat(timespec="seconds"),
                    "retry_delay_minutes":delay,
                    "retry_attempts":attempts,
                    "last_error":str(record.get("last_error",""))[:300],
                    "last_status":str(record.get("last_status",""))[:100],
                    "http_status":record.get("http_status"),
                    "last_items_collected":int(record.get("last_items_collected",0) or 0),
                    "retrieval_method":str(record.get("retrieval_method","unknown"))[:40],
                    "browser_attempted":bool(record.get("browser_attempted",False)),
                    "browser_status":str(record.get("browser_status","unknown"))[:80],
                    "primary_access_ok":record.get("primary_access_ok",False),
                    "fallback_used":bool(record.get("fallback_used",False)),
                })
        except (TypeError,ValueError,OverflowError):
            # Corrupt or legacy retry metadata must never block a source forever.
            due.append(source)
    return due,deferred
