"""Bounded discovery of independent public documents embedded in local articles."""
import re
from urllib.parse import urljoin, urlsplit, unquote, parse_qsl

from .attachments import allowed_host, verify_document_attachment
from .document_header import canonical_number, fetch_document_header, non_instrument_kind
from .normalizer import clean_title, canonicalize_url, extract_doc_info, document_type_from_number

# Explicit public storage provider observed in official provincial portals.
PUBLIC_STORAGE = ("storage-vnportal.vnpt.vn","media.vietnamplus.vn")
ARTICLE_ROUTE = re.compile(r"(?:thong-tin-chi-dao-dieu-hanh|tin-tuc|tin-hoat-dong|chi-dao-dieu-hanh|thong-tin-dieu-hanh|tin-chi-tiet|news|article|detail)(?:/|[.?]|$)", re.I)
ATTRS = ("href", "src", "data", "data-download-url", "data-file-url", "data-href", "data-url", "data-src", "data-download", "data-file", "data-attachment-url", "data-pdf", "data-link", "data-path", "data-filepath", "data-file-path", "data-download-link", "data-original")
FILE = re.compile(r"\.(?:pdf|docx?|zip|rar)(?:$|[?&#;])", re.I)
LABEL = re.compile(r"(?:văn bản|tài liệu|tệp|file)\s*(?:đính kèm|số)|tải\s*(?:về|file|văn bản)|download|toàn văn", re.I)

def is_article(url):
    from .source_urls import is_danang_policy_article, is_moit_environment_detail, is_medinet_contact, is_medinet_bluezone_detail, medinet_document_detail_pair, bvhttdl_detail_id, school_law_detail_id
    if is_medinet_contact(url):
        return False
    if is_danang_policy_article(url) or is_moit_environment_detail(url) or is_medinet_bluezone_detail(url) or medinet_document_detail_pair(url) or bvhttdl_detail_id(url) or school_law_detail_id(url):
        return True
    p = urlsplit(url)
    if (p.hostname or "").lower().removeprefix("www.") in {"nhandan.vn","giaoducthoidai.vn","vietnamplus.vn"}:
        return bool(re.search(r"-post\d+\.(?:html|vnp)$",p.path,re.I))
    if (p.hostname or "").lower().removeprefix("www.") in {"baochinhphu.vn","xaydungchinhsach.chinhphu.vn","giaoduc.net.vn","daibieunhandan.vn"}:
        return bool(re.search(r"(?:-post\d+|\d{8,})\.html?$",p.path,re.I) or re.search(r"-\d{8,}\.htm$",p.path,re.I))
    if re.search(r"/(?:newsid|articleid)/\d+(?:/|$)",p.path,re.I):
        return True
    if p.hostname in {"ththanhxuantrung.hanoi.edu.vn","thcsnguyenhuetanphu.hcm.edu.vn"}:
        if re.search(r"/(?:vbct|ct)/\d+/\d+/?$",p.path,re.I):
            return True
    if p.hostname in {"tochuc.hungyen.dcs.vn","tuyengiao.hungyen.dcs.vn"}:
        if re.search(r"-c\d+\.html$",p.path,re.I) and not p.path.startswith("/chuyen-muc-"):
            return True
    # A Quy Hop legal information article may wrap a different signed
    # dispatch. Check its literal attachment independently of the title.
    if p.hostname=="quyhop.nghean.gov.vn" and re.fullmatch(r"/tiep-can-thong-tin-tuyen-truyen-pbpl/[^/]+-\d+",p.path,re.I):
        return True
    # Public detail routes used by provincial document catalogues.
    from .provincial_mirrors import provincial_host
    if provincial_host(url):
        # VNPT provincial portals expose detail IDs on the homepage itself;
        # p_steering is a document identifier, pageid by itself is only a list.
        if re.search(r"(?:^|&)(?:p_steering|p_docid|docid|documentid|itemid)=\d+(?:&|$)",p.query,re.I):
            return True
        if re.search(r"/(?:van-ban(?:-chi-dao(?:-dieu-hanh)?|-quan-ly|-qppl|-tinh-bac-ninh)?|he-thong-van-ban|vanbanchidaodieuhanh|thong-tin-chi-dao-dieu-hanh|tin-tuc)/?$",p.path,re.I):
            return False
        if re.search(r"/(?:-/g/vanban|van-ban(?:-chi-dao)?|vanban|van-ban-chi-tiet)/\d+(?:/|$)",p.path,re.I):
            return True
        if re.search(r"/(?:van-ban|vanban|document|docfile|docchitiet|detail)[^/]*\.aspx$",p.path,re.I) and re.search(r"(?:^|&)(?:id|docid|documentid|itemid)=\d+(?:&|$)",p.query,re.I):
            return True
        if re.search(r"/(?:van-ban|vanban|van-ban-chi-dao)/[^/]+-\d+(?:\.html?)?/?$",p.path,re.I):
            return True
    # A listing path alone is not an article.
    return bool(ARTICLE_ROUTE.search(p.path + "?") and (re.search(r"/[^/]+-\d+(?:\.html?)?/?$", p.path, re.I) or re.search(r"/[^/]+/[^/]+", p.path) or p.query))

def safe_public_url(raw, page, domains):
    try:
        url = urljoin(page, raw.strip())
        p = urlsplit(url)
        if p.username or p.password or p.port not in (None, 80, 443):
            return ""
        if any(re.search(r"token|signature|credential|authorization|session|password|^key$|^auth$|^sig$", k, re.I) for k, _ in parse_qsl(p.query)):
            return ""
        return canonicalize_url(url) if allowed_host(url, domains) else ""
    except (ValueError, TypeError):
        return ""

def label_number(label):
    # Only an own-number label, not a number cited inside a subject.
    label=re.sub(r"^\s*(?:xem(?: toàn văn)?|tải về|toàn văn|download)\s*[:：\-–]?\s*","",clean_title(label),flags=re.I)
    from .normalizer import normalize_document_number
    bare=normalize_document_number(label)
    if bare and re.fullmatch(r"\d[\w/Đ&-]+",label,re.I):
        return canonical_number(bare)
    kind, number = extract_doc_info(label)
    if number and kind and re.match(r"^"+re.escape(kind)+r"\s+(?:số\s*)?\d",label,re.I):
        return canonical_number(number)
    m = re.match(r"(?:văn bản\s+)?số\s*[:：]?\s*(\d[\w/Đ&-]+)", label, re.I)
    return canonical_number(m.group(1)) if m else ""

def contextual_identity(node, label, url):
    """Use only a nearby explicit full-text link and conservative filename hints."""
    number=label_number(label)
    context=""
    if re.fullmatch(r"(?:tại đây|xem|xem tại đây|xem thêm tại đây|xem thêm|xem chi tiết|chi tiết|tải về|tải về tại đây|download)[.!:\s]*",label,re.I):
        parent=node.find_parent(["p","li","td"])
        if parent:
            text=clean_title(parent.get_text(" ",strip=True))
            if len(text)<=350 and len(parent.find_all(["a","button"]))==1 and re.search(r"(?:toàn văn|xem|tải|dự thảo|văn bản|nghị định|thông tư|công văn|quyết định|nghị quyết)",text,re.I):
                context=text
    context_number=""
    if context and not re.match(r"^(?:v\s*/\s*v|về việc|triển khai|thực hiện|hướng dẫn)\b",context,re.I):
        matches={canonical_number(m) for m in re.findall(r"\d{1,7}/(?:20\d{2}/)?[A-ZĐƯƠĂÂÊÔ][A-ZĐƯƠĂÂÊÔ0-9&-]+",context,re.I)}
        matches.discard("")
        if len(matches)==1:
            context_number=next(iter(matches))
    filename=unquote(urlsplit(url).path.rsplit("/",1)[-1])
    match=re.match(r"^(\d{1,3})[-_](20\d{2})[-_]tt[-_]bgddt(?:[-_.]|$)",filename,re.I)
    filename_number=canonical_number(match[1]+"/"+match[2]+"/TT-BGDĐT") if match else ""
    # A signed consultation dispatch and the draft it discusses are different files.
    dispatch=re.match(r"^(\d{1,7})[-_]bgddt[-_]([a-z]{2,12})[-_]v[v]?[-_](?:xin|gop|lay|ve)[-_]",filename,re.I)
    if dispatch:
        filename_number=f"{dispatch[1]}/BGDĐT-{dispatch[2].upper()}"
    hints={x for x in (number,context_number,filename_number) if x}
    draft=not dispatch and bool(re.search(r"\bdự\s+thảo\b",label+" "+context,re.I) or re.search(r"(?:^|[-_])(?:du[-_]thao|dt[-_]thong[-_]tu)(?:[-_.]|$)",filename,re.I))
    return {"number":next(iter(hints)) if len(hints)==1 and not draft else "",
            "label":context or label,"conflict":len(hints)>1,
            "draft_candidate":draft,
            "number_basis":"link_label" if number else "nearby_text" if context_number else "filename_hint" if filename_number else ""}

def discover_candidates(soup, page, domains, limit=12, entire_page=False, literal_files=False):
    """Collect each distinct file URL, including multiple attributes on one node."""
    root = soup if entire_page else (soup.select_one("article, .article-content, .article__body, .content-detail, .news-content") or soup)
    found = {}
    # Include sibling attachment boxes even when the body is in a separate article.
    boxes=[] if entire_page else soup.select(".attachments, .attachment, .file-attachments, .file-dinh-kem, .file-attach, .files, .article-files, [data-attachments]")
    roots=[root,*boxes]
    # Some portals render a download icon as a span/div with a public data-URL.
    # Read the declared URL only; never evaluate JavaScript handlers.
    nodes=[]
    visited=set()
    for area in roots:
        for node in area.find_all(["a","iframe","embed","object","button","span","div","img","input","link"]):
            if id(node) in visited: continue
            if node.name not in ("a","iframe","embed","object","button") and not any(k.startswith("data-") or k=="onclick" for k in node.attrs): continue
            visited.add(id(node))
            nodes.append(node)
    for node in nodes:
        if node.find_parent(["nav", "footer", "header", "aside"]):
            continue
        label = clean_title(node.get_text(" ", strip=True) or node.get("title") or node.get("aria-label") or "")
        number = label_number(label)
        mime = str(node.get("type") or "").lower()
        targets=[node.get(attr) for attr in ATTRS]
        # Read literal public paths only. Never run handlers or concatenate code.
        for handler in ((node.get("onclick"),node.get("href")) if literal_files else ()):
            if not isinstance(handler,str): continue
            literal=re.fullmatch(r"""\s*(?:javascript:\s*)?(?:return\s+)?(?:window\.open|openFile|downloadFile|viewFile|openPdf|showPdf)\s*\(\s*(['"])([^'"\\\s]+)\1(?:\s*,\s*['"]_blank['"])?\s*\)\s*;?\s*(?:return false;?)?\s*""",handler,re.I)
            if literal and FILE.search(literal[2]): targets.append(literal[2])
        for raw in targets:
            if not isinstance(raw, str) or not raw.strip() or raw.strip().startswith("#"):
                continue
            # A viewer may be hosted elsewhere. Never request the viewer itself.
            # Apply the original allowlist to the inner file before any fetch.
            try:
                viewer=urlsplit(raw)
                if viewer.scheme=="https" and viewer.hostname in ("docs.google.com","drive.google.com","view.officeapps.live.com") and viewer.path in ("/viewer","/gview","/viewerng/viewer","/op/view.aspx","/op/embed.aspx"):
                    for k,v in parse_qsl(viewer.query):
                        if k.lower() in ("url","src") and v.startswith("https://") and FILE.search(v):
                            raw=v
                            break
            except ValueError:
                continue
            url = safe_public_url(raw, page, domains)
            if not url:
                continue
            p = urlsplit(url)
            # Unwrap only an explicitly published file URL in a PDF viewer.
            for name,value in parse_qsl(p.query):
                if name.lower() not in {"file","url","pdf","src","document"} or not FILE.search(value):
                    continue
                target=safe_public_url(value,page,domains)
                if target:
                    url=target
                    p=urlsplit(url)
                    break
            mime = str(node.get("type") or "").lower()
            has_file = bool(FILE.search(unquote(p.path + "?" + p.query)) or FILE.search(str(node.get("download") or "")))
            if re.fullmatch(r"(?:xem(?: chi tiết)? )?tại đây[.! ]*",label,re.I) and re.search(r"/(?:download|attachment|files?)(?:[./_-]|$)",p.path,re.I):
                mime="application/pdf"  # candidate only, require real signature below
            hinted = bool("application/pdf" in mime or "msword" in mime or "wordprocessingml" in mime or LABEL.search(label))
            candidate = {"url":url, **contextual_identity(node,label,url)}
            # Extensionless public download routes may be linked via a number
            # or a single nearby explicit reference. Require actual file proof later.
            explicit_link=bool(candidate["number"] and (number or re.search(r"tại đây|tải|xem|toàn văn",label,re.I)))
            # A single explicit download/full-text context can be a lead even
            # without a number; the file header must supply its own identity.
            explicit_link=explicit_link or bool(candidate["label"]!=label and re.search(r"toàn văn|tải về|văn bản đính kèm|tệp đính kèm",candidate["label"],re.I))
            if not has_file and not explicit_link and not (hinted and (node.has_attr("download") or re.search(r"download|attachment|file", p.path, re.I) or "application/pdf" in mime)):
                continue
            if url==canonicalize_url(page):
                continue
            # Dedicated row cells provide hints without borrowing cited numbers.
            if entire_page and not candidate["number"]:
                tr=node.find_parent("tr")
                if tr:
                    from .normalizer import normalize_document_number, issuer_from_document_number
                    numbers={normalize_document_number(cell.get_text(" ",strip=True)) for cell in tr.find_all("td",recursive=False)}
                    central={n for n in numbers if n and issuer_from_document_number(n)}
                    if len(central)==1:
                        candidate["number"]=next(iter(central))
                        candidate["number_basis"]="listing_number_cell"
            number=candidate["number"]
            old = found.get(url)
            if old and old["number"] and number and old["number"] != number:
                old["conflict"] = True
            elif not old or (not old.get("conflict") and (candidate.get("conflict") or candidate.get("draft_candidate") or (not old["number"] and number))):
                found[url] = candidate
    # An own labelled document table overrides a missing generic download
    # label. Keep all distinct sibling files, including annexes, discoverable.
    from .daklak_detail import primary_candidate,primary_url_matches
    primary=primary_candidate(soup,page)
    if primary and allowed_host(primary["url"],domains):
        for url in list(found):
            if primary_url_matches(url,primary["number"],primary["catalogue_issue_date"]):
                old=found.pop(url)
                if old.get("conflict") or old.get("draft_candidate") or (old.get("number") and old["number"]!=primary["number"]):
                    primary["conflict"]=True
        found={primary["url"]:primary,**found}
    return sorted(found.values(), key=lambda x: not bool(x["number"]))[:limit]

DEFERRED_FILE_REASONS = {"DEEP_BATCH_DEFERRED","DEEP_BUDGET_DEFERRED","DEEP_HEADER_DEFERRED"}


def inspect_article(session, soup, page, config, budget_check, previous=None):
    host = (urlsplit(page).hostname or "").lower().removeprefix("www.")
    domains = list(dict.fromkeys([host, *PUBLIC_STORAGE, *(config.get("deep_attachment_domains") or []), *(config.get("attachment_allowed_domains") or [])]))
    # Discovery and validation have separate bounds. A file beyond the
    # validation batch is still a real discovery lead, never silently absent.
    discovery_limit=max(20,min(200,int(config.get("deep_discovery_limit",100))))
    batch_limit=max(1,min(20,int(config.get("deep_max_files_per_article",6))))
    candidates=discover_candidates(soup,page,domains,discovery_limit+1,entire_page=bool(config.get("scan_body_files")),literal_files=True)
    if len(candidates)>discovery_limit:
        print(f"[DEEP-DISCOVERY-LIMIT] {page}: vượt {discovery_limit} liên kết; cần chia trang hoặc tăng hạn mức riêng.")
        candidates=candidates[:discovery_limit]
    cached=[]
    previous=previous or {}
    prior_review={canonicalize_url(x.get("url") or x.get("attachment_url")):x
                  for x in previous.get("review",[]) if x.get("url") or x.get("attachment_url")}
    # Only carry verified evidence while draining a finite deferred batch.
    # Once the batch is drained, subsequent periodic revisits re-read headers.
    resuming=previous.get("status")=="pending" and any(
        x.get("error") in DEFERRED_FILE_REASONS for x in prior_review.values())
    from .document_header import needs_deep_header_refresh
    from .daklak_detail import verified_primary
    prior_rows={canonicalize_url(x.get("discovery_candidate_url") or x.get("attachment_url") or x.get("link")):x
                for x in previous.get("rows",[]) if (x.get("attachment_url") or x.get("link"))
                and not needs_deep_header_refresh(x)} if resuming else {}
    unchecked=[]
    cached_review=[]
    for candidate in candidates:
        url=candidate["url"]
        row=prior_rows.get(url)
        prior=prior_review.get(url,{})
        # Only within the bounded deferred batch: already verified
        # reference files do not consume slots needed for unchecked siblings.
        # Periodic completed-article revisits still validate current bytes.
        if (resuming and prior.get("status")=="not_original" and non_instrument_kind(prior)
                and not candidate.get("conflict") and not candidate.get("draft_candidate")
                and not candidate.get("daklak_catalogue")):
            cached_review.append(prior)
        elif (row and not candidate.get("conflict") and not candidate.get("draft_candidate")
                and (not candidate.get("number") or candidate["number"]==canonical_number(row.get("doc_number","")))
                and (not candidate.get("daklak_catalogue") or
                     verified_primary(
                         candidate,row,row.get("attachment_url",""),row.get("attachment_kind","")))):
            cached.append(row)
        else:
            unchecked.append(candidate)
    # Previously deferred and newly observed URLs receive the first network
    # slots ahead of repeated download/header failures.
    if resuming:
        unchecked.sort(key=lambda x: (0 if x["url"] not in prior_review else
                         1 if prior_review[x["url"]].get("error") in DEFERRED_FILE_REASONS else 2))
    rows,review,_=inspect_candidates(session,unchecked,page,domains,config,budget_check,max_checks=batch_limit)
    return cached+rows,cached_review+review,len(candidates)


def inspect_candidates(session,candidates,page,domains,config,budget_check,max_checks=None):
    rows, review = [], []
    checks=0
    for candidate in candidates:
        article=candidate.get("article_url") or page
        url, number = candidate["url"], candidate["number"]
        def pending(reason):
            lead={"title": candidate["label"][:180], "url": url, "article_url": article, "doc_number": number, "number_basis":candidate.get("number_basis",""), "status": "attachment_unverified", "error": reason}
            if candidate.get("draft_candidate"):
                lead["doc_type"]="Dự thảo"
            if candidate.get("daklak_catalogue"):
                lead.update(daklak_catalogue=True,catalogue_issue_date=candidate["catalogue_issue_date"])
            if candidate.get("angiang_catalogue"):
                lead.update(angiang_catalogue=True,catalogue_issue_date=candidate["catalogue_issue_date"],
                            catalogue_agency=candidate["catalogue_agency"])
            review.append(lead)
        if candidate.get("conflict"):
            pending("DEEP_CONFLICTING_LABELS")
            continue
        if re.search(r"\.(?:zip|rar)$",unquote(urlsplit(url).path),re.I):
            pending("DEEP_ARCHIVE_REVIEW_REQUIRED")
            continue
        if budget_check():
            pending("DEEP_BUDGET_DEFERRED")
            continue
        if max_checks is not None and checks>=max_checks:
            pending("DEEP_BATCH_DEFERRED")
            continue
        checks+=1
        try:
            verified, kind, error = verify_document_attachment(session, url, domains, config)
        except Exception as exc:
            pending("DEEP_FILE_ERROR_"+type(exc).__name__)
            continue
        if not verified:
            pending(error)
            continue
        if candidate.get("draft_candidate"):
            pending("DEEP_DRAFT_REVIEW_REQUIRED")
            review[-1]["doc_type"]="Dự thảo"
            review[-1]["attachment_kind"]=kind
            review[-1]["attachment_url"]=verified
            continue
        if budget_check():
            pending("DEEP_HEADER_DEFERRED")
            continue
        try:
            header = fetch_document_header(session, verified, kind, domains, config)
        except Exception as exc:
            pending("DEEP_FILE_ERROR_"+type(exc).__name__)
            continue
        non_original=non_instrument_kind(header,config.get("_header_error",""))
        if non_original:
            # Retain the observed file as context, never as the cited
            # instrument or as an unresolved original-file verification.
            pending("DEEP_NON_INSTRUMENT_"+non_original.upper())
            review[-1].update({"non_instrument":non_original,"status":"not_original","doc_number":""})
            continue
        actual = canonical_number(header.get("doc_number", ""))
        if not actual or not header.get("issue_date"):
            pending("DEEP_HEADER_UNVERIFIED")
            continue
        if number and actual != number:
            pending("DEEP_NUMBER_MISMATCH")
            continue
        if candidate.get("angiang_catalogue"):
            from .angiang_detail import verified_file
            if not verified_file(candidate,header,verified,kind):
                pending("ANGIANG_OWN_HEADER_MISMATCH")
                continue
        if candidate.get("daklak_catalogue"):
            from .daklak_detail import verified_primary
            if not verified_primary(candidate,header,verified,kind):
                pending("DAKLAK_OWN_HEADER_MISMATCH")
                continue
        doc_type = header.get("doc_type") or document_type_from_number(actual)
        if not doc_type:
            pending("DEEP_TYPE_UNVERIFIED")
            continue
        title = clean_title(header.get("title") or candidate["label"])
        if not title or len(title) < 18:
            title = doc_type + " số " + actual
        # Never use the article publication date or shared article URL as the
        # document identity. Two siblings have independent file URLs.
        row = {**header, "title": title, "doc_number": actual, "doc_type": doc_type,
               "link": verified, "source_url": verified, "discovery_article_url": article,
               "discovery_candidate_url": url,
               "attachment_url": verified, "attachment_kind": kind,
               "date_source": "document_first_page", "published_date": None,
               "metadata_extracted_from": "deep_document_discovery"}
        if kind == "pdf":
            row["pdf_url"] = verified
        rows.append(row)
    return rows, review, len(candidates)
