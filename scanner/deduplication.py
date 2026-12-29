"""Issuer-aware document identity and safe URL canonicalization."""
import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode


def _clean_title(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def is_sbv_return_link(parsed, key, value):
    return (parsed.hostname in {"sbv.gov.vn","www.sbv.gov.vn"}
            and parsed.path.startswith("/vi/w/") and len(parsed.path)>6
            and key.lower()=="redirect" and value.startswith("/vi/"))


def _canonicalize_url(url):
    try:
        parsed = urlsplit(str(url).strip())
        query = [
            (key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if not is_sbv_return_link(parsed,key,value) and not key.lower().startswith("utm_") and key.lower() not in {"_gl","_ga","fbclid", "gclid", "ref", "source"}
        ]
        return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/", urlencode(query, doseq=True), ""))
    except Exception:
        return str(url).strip()


def danang_detail_key(url):
    """The official portal declares the same canonical document ID on both routes."""
    try:
        p=urlsplit(str(url or ""))
        match=re.fullmatch(r"/web/dng(?:/(?:trang-chu|van-ban-chi-dao-dieu-hanh))?/-/van-ban/(\d+)",p.path)
        if (match and p.scheme=="https" and p.hostname=="danang.gov.vn"
                and not p.username and not p.password and p.port in (None,443)
                and not p.query and not p.fragment):
            return "https://danang.gov.vn/web/dng/-/van-ban/"+match[1]
    except ValueError:
        pass
    return ""


def audited_party_document_key(url):
    """Only independently verified December 2026 Party-document representations.

    Both detail pages gave the same own number/date/issuer and their signed
    PDF files were byte-identical. The news page directly links that detail.
    Do not collapse different-year directives, other articles or new files.
    """
    try:
        p=urlsplit(str(url or ""))
        if p.scheme!="https" or p.username or p.password or p.port not in (None,443):
            return ""
        slug="chi-thi-so-22-ct-tw-ngay-22-12-2026-cua-bo-chinh-tri-ve-tang-cuong-vai-tro-lanh-dao-cua-dang-doi-voi-hoat-dong-giam-sat-.html"
        canonical="https://tulieuvankien.dangcongsan.vn/he-thong-van-ban/van-ban-cua-dang/"+slug
        pairs=parse_qsl(p.query,keep_blank_values=True)
        # 10-TB/CQTTBCĐ: the full-text news directly links the numbered
        # detail; both exact category variants show the same fields.
        # Keep the linked PDF separately eligible for attachment enrichment.
        notification="/he-thong-van-ban/van-ban-cua-dang/thong-bao-ket-luan-so-10-tb-cqttbcd-ngay-26-12-2026-cua-ban-chi-dao-chuyen-doi-so-trong-cac-co-quan-dang-tai-hoi-nghi-to.html"
        if p.hostname=="tulieuvankien.dangcongsan.vn":
            if (p.path==notification and pairs in ([],[("categoryId","102000091")],[("categoryId","102000092")])) or (p.path=="/chu-chuong-chinh-sach-moi/thong-bao-ket-luan-cua-ban-chi-dao-chuyen-doi-so-trong-cac-co-quan-dang-tai-hoi-nghi-tong-ket-cong-tac-nam-2026-va-trien.html" and not pairs):
                return "https://tulieuvankien.dangcongsan.vn"+notification
        if p.hostname=="tulieuvankien.dangcongsan.vn" and p.path=="/he-thong-van-ban/van-ban-cua-dang/"+slug and pairs in ([],[("categoryId","102000092")]):
            return canonical
        if p.hostname=="dangcongsan.vn" and p.path=="/van-ban-cua-dang/"+slug and not pairs:
            return canonical
        if not pairs and (p.hostname,p.path) in {
            ("tulieuvankien.dangcongsan.vn","/chu-chuong-chinh-sach-moi/chi-thi-cua-bo-chinh-tri-ve-tang-cuong-vai-tro-lanh-dao-cua-dang-doi-voi-hoat-dong-giam-sat-cua-quoc-hoi-hoi-dong-nhan-d.html"),
            ("tulieuvankien.dangcongsan.vn","/upload/3000006/20261225/cttw22_signed_45c6d.pdf"),
            ("dangcongsan.vn","/upload/2006988/20261225/cttw22_signed_45c6d_c8b39.pdf")}:
            return canonical
    except ValueError:
        pass
    return ""



def party_menu_detail_key(url):
    """Observed menu navigation alias on exact public Party detail routes.

    Independent responses for 27-HD/BTGTW, 668-QĐ/TW, 14-HD/BTCTW and
    762-QĐ/VPTW have identical own labelled fields and attachment links.
    Retain categoryId, all other query variants, and original stored URLs.
    """
    try:
        p=urlsplit(str(url or ""))
        if (p.scheme!="https" or p.netloc!="dangcongsan.vn"
                or not re.fullmatch(r"/van-ban-cua-dang/[a-z0-9-]+\.html",p.path)):
            return ""
        pairs=parse_qsl(p.query,keep_blank_values=True)
        menu=("menuId","6825579653d58aefae04bfb5")
        if pairs==[menu]:
            return urlunsplit((p.scheme,p.netloc,p.path,"",""))
        category=("categoryId","1902447")
        if len(pairs)==2 and set(pairs)=={menu,category}:
            return urlunsplit((p.scheme,p.netloc,p.path,urlencode([category]),""))
    except ValueError:
        pass
    return ""

def audited_angiang_hdnd_detail_key(url):
    """Only independently observed 471 and 484 navigation aliases."""
    try:
        p=urlsplit(str(url or ""))
        pairs=parse_qsl(p.query,keep_blank_values=True);q=dict(pairs)
        if (p.scheme=="https" and p.netloc=="vpddbqh-hdnd.angiang.gov.vn"
                and p.path=="/trang/VanBan/chitietvb.aspx" and not p.fragment
                and len(pairs)==len(q) and q.get("itemID") in {"471","484"}
                and q.get("loaivb")=="Văn bản Quy phạm pháp luật"
                and (set(q)=={"itemID","loaivb"} or (set(q)=={"itemID","loaivb","lname"} and q["lname"]=="QuanLyVanBan"))):
            return "https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?itemID="+q["itemID"]+"&loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt"
    except ValueError:
        pass
    return ""


def document_url_key(url):
    """Compare confirmed Government document IDs across portal aliases, not listing URLs."""
    if key:=audited_angiang_hdnd_detail_key(url):
        return key
    canonical=_canonicalize_url(url)
    canonical=party_menu_detail_key(canonical) or canonical
    if key:=audited_party_document_key(canonical):
        return key
    if key:=danang_detail_key(canonical):
        return key
    try:
        parsed=urlsplit(canonical)
        # Thanh Hóa HĐND exposes the same detail ID through Home/home.
        # Match only this exact public ASP.NET route, never other path casing.
        if (parsed.scheme in {"http","https"} and parsed.hostname=="dbndthanhhoa.gov.vn"
                and not parsed.username and not parsed.password and parsed.port in (None,80,443)
                and parsed.path in {"/portal/Home/van-ban/details.aspx","/portal/home/van-ban/details.aspx"}):
            values=parse_qsl(parsed.query,keep_blank_values=True)
            if len(values)==1 and values[0][0]=="v" and re.fullmatch(r"\d+",values[0][1]):
                return "https://dbndthanhhoa.gov.vn/portal/Home/van-ban/details.aspx?v="+values[0][1]
        # MOIT appends a feedback-view suffix directly to the draft path.
        # It is not a new draft, unlike an unrelated document revision URL.
        if parsed.hostname in {"moit.gov.vn","www.moit.gov.vn"} and parsed.path.startswith("/du-thao-van-ban/"):
            path=re.sub(r"(?<=\.html)&gopy=1$","",parsed.path,flags=re.I)
            pairs=[(k,v) for k,v in parse_qsl(parsed.query,keep_blank_values=True) if not (k.casefold()=="gopy" and v=="1")]
            canonical=urlunsplit((parsed.scheme,parsed.netloc,path,urlencode(pairs,doseq=True),""))
            parsed=urlsplit(canonical)
        if (parsed.scheme in {"http","https"} and parsed.hostname in {"chinhphu.vn","vanban.chinhphu.vn","www.chinhphu.vn"}
                and not parsed.username and not parsed.password and parsed.port in (None,80,443) and parsed.path in {"","/"}):
            values=[(k.lower(),v) for k,v in parse_qsl(parsed.query,keep_blank_values=True) if k.lower() in {"pageid","docid"}]
            params=dict(values)
            if len(values)==2 and params.get("pageid")=="27160" and re.fullmatch(r"\d+",params.get("docid","")):
                return "https://vanban.chinhphu.vn/?pageid=27160&docid="+params["docid"]
    except ValueError:
        pass
    # Query order is immaterial for distinct parameter names. Preserve order
    # for repeated keys where the server may interpret the first/last value.
    try:
        p=urlsplit(canonical)
        pairs=parse_qsl(p.query,keep_blank_values=True)
        if len({k for k,_ in pairs})==len(pairs):
            return urlunsplit((p.scheme,p.netloc,p.path,urlencode(sorted(pairs),doseq=True),""))
    except ValueError:
        pass
    return canonical


def delivery_match_urls(source_url, document_url, verified_original=False):
    """A discovery article may link several distinct signed documents.
    Use its exact verified attachment for dedup, not the shared article URL.
    Unverified candidates retain conservative URL matching.
    """
    source = str(source_url or "")
    document = str(document_url or "")
    if verified_original and document and document_url_key(document) != document_url_key(source):
        return (document,)
    return tuple(dict.fromkeys(url for url in (source, document) if url))


def document_identity(doc_number,title,agency="",link="",issue_year=""):
    if re.match(r"^\s*(?:dự thảo|hồ sơ dự thảo|bản tổng hợp ý kiến|lấy ý kiến)\b",_clean_title(title),re.I):
        return f"draft-url:{document_url_key(link)}"
    n=str(doc_number or "").strip().upper()
    # A date-like fragment such as "11/2026" is not a legal-document number.
    # Without an issuing-code suffix, fall back to the canonical URL rather
    # than risking a false duplicate across unrelated documents.
    if n and n!="ĐANG CẬP NHẬT" and re.search(r"/[A-ZĐƯƠĂÂÊÔ]{1,}", n):
        parts=n.split("/")
        issuer=parts[-1] if len(parts)>1 else ""
        issuer=re.sub(r"\d{4}","",issuer).strip("-")
        agency_clean=_clean_title(agency).casefold()
        # BTC is shared by the Ministry and local organizing committees.
        # The latter have no nationally unique number; keep URL identity.
        if (re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-BTC",n)
                and re.fullmatch(r"ban tổ chức .+ \(ubnd (?:tỉnh|thành phố) [^()]+\)",agency_clean)):
            return f"url:{document_url_key(link)}"
        # Chairperson decisions are a separate LOCAL authority, never a
        # nationally unique serial. A source label or province in the subject
        # cannot establish the locality. Keep ambiguous cases URL-scoped.
        if re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?(?:QĐ|QD)-CTUBND",n):
            from .admin_routing import PROVINCES
            match=re.fullmatch(r"chủ tịch (?:ubnd|ủy ban nhân dân)\s+(tỉnh|thành phố)\s+(.+)",agency_clean)
            if not match:
                return f"url:{document_url_key(link)}"
            aliases={name.casefold():name for name in PROVINCES.values()}
            aliases.update({"hồ chí minh":"TP.HCM","tp. hồ chí minh":"TP.HCM"})
            province=aliases.get(match[2])
            cities={"Hà Nội","TP.HCM","Hải Phòng","Huế","Đà Nẵng","Cần Thơ"}
            if not province or match[1]!=("thành phố" if province in cities else "tỉnh"):
                return f"url:{document_url_key(link)}"
            locality=("Hồ Chí Minh" if province=="TP.HCM" else province).casefold()
            key=f"number:{n}|issuer:{issuer}|locality:{locality}|authority:chủ tịch ubnd"
            if re.search(r"/20\d{2}/",n):
                return key
            return key+"|year:"+str(issue_year) if re.fullmatch(r"20\d{2}",str(issue_year)) else f"url:{document_url_key(link)}"
        # CĐ-CT is not globally unique across issuing authorities or years.
        if re.fullmatch(r"\d{1,7}/C[ĐD]-CT",n):
            if agency_clean!="cục thuế" or not re.fullmatch(r"20\d{2}",str(issue_year)):
                return f"url:{document_url_key(link)}"
            return f"number:{n.split('/')[0]}/CĐ-CT|issuer:CĐ-CT|locality:|authority:cục thuế|year:{issue_year}"
        issuer_tokens = {token for token in re.split(r"[-/]", issuer) if token}
        local_authority=(
            bool(issuer_tokens.intersection({
                "UBND","HĐND","HDND","SNV","STC","SXD","SGD","SGDĐT",
                "SYT","CAT","CA","SNNMT","STP","VPUBND"
            }))
            or bool(re.search(r"^(?:ubnd|ủy ban nhân dân|hđnd|hội đồng nhân dân|sở\s|công an )",agency_clean))
        )
        locality=""
        authority=""
        if local_authority:
            context=agency or title
            match=re.search(r"(?:tỉnh|thành phố|TP[.]?|quận|huyện|thị xã)[ ]+([^,;()]+)",context,re.I)
            if match:
                locality=re.sub("[ ]+"," ",match.group(1)).strip().casefold()
            # Preserve the actual issuing body as a separate identity dimension.
            # A province may contain several agencies using the same number series.
            authority_match=re.match(
                r"^(?:ubnd|ủy ban nhân dân|hđnd|hội đồng nhân dân|sở\s+[^,;()]+|công an\s+[^,;()]+)",
                agency_clean,re.I
            )
            if authority_match:
                authority=re.sub(r"\s+"," ",authority_match.group(0)).strip()
            # An aggregator or an unspecified local agency is not an issuer.
            # A shared host and number are insufficient to collapse two records.
            if not locality or not authority:
                return f"url:{document_url_key(link)}"
            # Annual number sequences without an explicit issue year are ambiguous.
            if not re.search(r"/20\d{2}/",n) and not re.fullmatch(r"20\d{2}",str(issue_year)):
                return f"url:{document_url_key(link)}"
        if not issuer:
            issuer=agency_clean[:90] or _clean_title(title).casefold()[:90]
        base=f"number:{n}|issuer:{issuer}|locality:{locality}|authority:{authority}"
        if re.fullmatch(r"QH\d+",issuer):
            own=re.match(r"^\s*(Luật|Nghị quyết)\b",_clean_title(title),re.I)
            if not own:
                return f"url:{document_url_key(link)}"
            base += "|type:"+own.group(1).casefold()
        if local_authority and not re.search(r"/20\d{2}/",n) and re.fullmatch(r"20\d{2}",str(issue_year)):
            return base+"|year:"+str(issue_year)
        return base
    return f"url:{document_url_key(link)}"


def collective_comparison_key(identity):
    """Compare exact provincial collective keys across full/short body labels.

    A comparison alias only, never a persistent key migration. A confirmed
    annual identity, own matching body and known locality are required; no
    chairperson, department, uncertain year or source-label equivalence.
    """
    parsed=re.fullmatch(r"number:(\d{1,7}(?:/20\d{2})?/(?:QĐ-UBND|NQ-HĐND))\|issuer:(QĐ-UBND|NQ-HĐND)\|locality:([^|]+)\|authority:(ubnd|ủy ban nhân dân|hđnd|hội đồng nhân dân)(?:\|year:(20\d{2}))?",str(identity or ""))
    if not parsed:
        return ""
    number,issuer,locality,authority,year=parsed.groups()
    if not number.endswith("/"+issuer):
        return ""
    body="ubnd" if issuer=="QĐ-UBND" else "hđnd"
    if authority not in ({"ubnd","ủy ban nhân dân"} if body=="ubnd" else {"hđnd","hội đồng nhân dân"}):
        return ""
    from .admin_routing import PROVINCES
    allowed={v.casefold() for v in PROVINCES.values()}|{"hồ chí minh"}
    if locality not in allowed or (re.search(r"/20\d{2}/",number) and year) or (not re.search(r"/20\d{2}/",number) and not year):
        return ""
    if locality=="tp.hcm":
        locality="hồ chí minh"
    return f"number:{number}|issuer:{issuer}|locality:{locality}|authority:{body}"+("|year:"+year if year else "")


CENTRAL_REFERENCE_REGEX = re.compile(
    r"(?<![A-Z0-9])([0-9]{1,7}(?:/20[0-9]{2})?/"
    r"(?:NĐ-CP|NQ-(?:CP|QH[0-9]+|UBTVQH[0-9]+)|"
    r"TT-(?:BTC|BTP|BYT|BXD|BCT|BNV|BNG|BGDĐT|BCA|BQP|BHXH|TTCP|"
    r"BKHCN|BNNMT|BNN|BTNMT|BTTTT|TCT|TCHQ|VPCP|NHNN|BDTTG|BVHTTDL|KTNN|TANDTC)|"
    r"QĐ-(?:TTg|BTC|BTP|BYT|BXD|BCT|BNV|BNG|BGDĐT|BCA|BQP|BHXH|TTCP|"
    r"BKHCN|BNNMT|BNN|BTNMT|BTTTT|TCT|TCHQ)|"
    r"QD-(?:TTg|BTC|BTP|BYT|BXD|BCT|BNV|BNG|BCA|BQP|BHXH|TTCP)|"
    r"CT-(?:TTg|BTC|BTP|BYT|BXD|BCT|BNV|BNG|BCA|BQP|TTCP)|KH-(?:TTg|CP|VPCP|BTC|BTP|BYT|BXD|BCT|BNV|BNG|BGDĐT|BCA|BQP|BHXH|TTCP|BKHCN|BNNMT|BNN|BTNMT|BTTTT|TCT|TCHQ)|"
    r"VBHN-[A-Z0-9-]+|QH[0-9]+|"
    r"(?:VPCP|BTC|BTP|BYT|BXD|BCT|BNV|BNG|BGDĐT|BCA|BQP|BHXH|TTCP|"
    r"BKHCN|BNNMT|BNN|BTNMT|BTTTT|TCT|TCHQ)-[A-ZĐ0-9-]+(?:&[A-ZĐ0-9-]+)*))(?![\w/&-])",
    re.I
)

def register_review_leads(leads, existing_urls, seen_identities):
    """Register legacy/incomplete producer leads before the scanner dedup pass.

    A discovery lead is not delivery evidence. Derive its issuer-aware or URL
    identity using the same rule as persisted review rows when it lacks one.
    Keep a producer's existing identity and never promote or drop its evidence.
    """
    for lead in leads:
        link = lead.get("link")
        if not link:
            continue
        identity = lead.get("identity") or document_identity(
            lead.get("doc_number", ""), lead.get("title", ""),
            lead.get("agency", ""), link,
        )
        lead["identity"] = identity
        existing_urls.add(link)
        existing_urls.add(_canonicalize_url(link))
        seen_identities.add(identity)
