"""Scoped aliases for migrated public source LISTINGS, never document URLs."""
import re
from urllib.parse import urlsplit, parse_qs

DANANG_POLICY_SOURCE="https://danang.gov.vn/web/dng/chinh-sach-moi"
_PORTLET="com_liferay_asset_publisher_web_portlet_AssetPublisherPortlet_INSTANCE_upbt"
_CUR="_"+_PORTLET+"_cur"
_DELTA="_"+_PORTLET+"_delta"


def migrated_danang_policy_source(url):
    """Collapse only the observed 10 ignored Liferay pagination variants.

    On 25/12/2026, all variants, the old root and the Nuxt canonical root
    exposed identical sets of 26 detail/article links and the same canonical
    tag. Preserve unknown queries, other pages and hosts.
    """
    try:
        p=urlsplit(str(url or ""))
        if (p.scheme!="https" or p.hostname!="danang.gov.vn" or p.username
                or p.password or p.port not in (None,443) or p.fragment
                or p.path.rstrip("/") not in {"/chinh-sach-moi","/web/dng/chinh-sach-moi"}):
            return ""
        if not p.query:
            return DANANG_POLICY_SOURCE
        values=parse_qs(p.query,keep_blank_values=True)
        fixed={"p_p_id":[_PORTLET],"p_p_lifecycle":["0"],"p_p_state":["normal"],
               "p_p_mode":["view"],_DELTA:["20"],"p_r_p_resetCur":["false"]}
        cur=values.pop(_CUR,[])
        if values!=fixed:
            return ""
        if cur in (["2"],["8"]) or (len(cur)==2 and cur[0]=="1" and cur[1] in set("12345678")):
            return DANANG_POLICY_SOURCE
    except (ValueError,TypeError):
        pass
    return ""


def is_danang_policy_article(url):
    """Monthly policy roundups are articles, never recursively scanned listings."""
    try:
        p=urlsplit(str(url or ""))
        return bool(p.scheme=="https" and p.hostname=="danang.gov.vn" and not p.username
                    and not p.password and p.port in (None,443) and not p.query and not p.fragment
                    and re.fullmatch(r"/web/dng/-/(?:cac-chinh-sach-moi-noi-bat-trong-thang|chinh-sach-moi-co-hieu-luc-tu-thang|nhieu-chinh-sach-moi-co-hieu-luc-tu-thang|nhung-chinh-sach-moi-cua-thanh-pho-co-hieu-luc-(?:trong|tu)-thang|nhung-chinh-sach-moi-noi-bat-co-hieu-luc-tu-thang)-(?:[1-9]|1[0-2])-20\d{2}/?",p.path))
    except (ValueError,TypeError):
        return False


MOIT_ENVIRONMENT_SOURCE="https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong"
# Six exact public document detail routes observed in the durable registry and
# official detail pages/related-document tables. Unknown sibling routes remain.
_MOIT_ENVIRONMENT_DETAILS=frozenset({
    "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/ban-hanh-danh-muc-cu-the-cong-nghe-thiet-bi-san-pham-nganh-cong-nghiep-moi-truong.html",
    "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/dang-ky-nhiem-vu-moi-truong-su-dung-kinh-phi-su-nghiep-bao-ve-moi-truong-nam-2025.html",
    "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/v-v-trien-khai-thuc-hien-nhiem-vu-bao-ve-moi-truong-nam-2025.html",
    "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/ve-tang-cuong-cong-tac-quan-ly-tin-chi-cac-bon-nham-thuc-hien-dong-gop-do-quoc-gia-tu-quyet-dinh.html",
    "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/ve-viec-giao-thuc-hien-nhiem-vu-bao-ve-moi-truong-nam-2024.html",
    "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/vv-chuan-bi-nghiem-thu-cac-nhiem-vu-bao-ve-moi-truong-nam-2023.html",
})


def is_moit_environment_detail(url):
    return str(url or "") in _MOIT_ENVIRONMENT_DETAILS


# Public Medinet pages checked 27/12/2026: four Contact.aspx routes
# returned "Liên hệ"; both BlueZone URLs returned the same article title,
# with a public 2020 PDF link. The legal listing links to the vbct route.
# Preserve distinct article URLs and unknown query variants; do not infer
# equivalence between the CMS's c/vbct document routes.
MEDINET_BLUEZONE_LISTING="https://medinet.hochiminhcity.gov.vn/van-ban-qlnn-ve-y-te-vb4638.aspx"
_MEDINET_HOST="https://medinet.hochiminhcity.gov.vn"
_MEDINET_CONTACTS=frozenset(_MEDINET_HOST+"/"+p+"/Contact.aspx" for p in (
    "van-ban-chi-dao-dieu-hanh-cai-cach-hanh-chinh",
    "van-ban-cua-so-y-te","van-ban-phap-luat","van-ban-qlnn-ve-y-te",
))
_MEDINET_BLUEZONE_DETAILS=frozenset(
    _MEDINET_HOST+"/van-ban-qlnn-ve-y-te/vv-trien-khai-cai-dat-va-su-dung-ung-dung-bluezone-"+suffix+".aspx"
    for suffix in ("c4638-31679","vbct4638-31679")
)


def is_medinet_contact(url):
    return str(url or "") in _MEDINET_CONTACTS


def is_medinet_bluezone_detail(url):
    return str(url or "") in _MEDINET_BLUEZONE_DETAILS


# Three category roots and their public GridView document-detail links were
# observed on 27 Dec 2026. Other category/code pairs in those tables are
# article leads, not evidence that an unverified parent is a recurring source.
_MEDINET_CATALOG_CODES={"van-ban-qlnn-ve-y-te":"4638",
                        "van-ban-cua-so-y-te":"4639","van-ban-phap-luat":"1291"}
MEDINET_CATALOGUES=frozenset({_MEDINET_HOST+"/van-ban-vb25.aspx",
    *(_MEDINET_HOST+"/"+name+"-vb"+code+".aspx" for name,code in _MEDINET_CATALOG_CODES.items())})
_MEDINET_DETAIL_PAIRS=frozenset({*(_MEDINET_CATALOG_CODES.items()),
    ("van-ban","1080"),("van-ban","1045"),
    ("van-ban-chi-dao-dieu-hanh","4677"),("van-ban-huong-dan","4678")})


def medinet_document_detail_pair(url):
    try:
        p=urlsplit(str(url or ""))
        if (p.scheme!="https" or p.hostname!="medinet.hochiminhcity.gov.vn"
                or p.username or p.password or p.port not in (None,443) or p.query or p.fragment):
            return None
        m=re.fullmatch(r"/([a-z0-9-]+)/[a-z0-9-]+-vbct([0-9]+)-[0-9]+\.aspx",p.path)
        return (m[1],m[2]) if m and (m[1],m[2]) in _MEDINET_DETAIL_PAIRS else None
    except (ValueError,TypeError):
        return None


def medinet_catalogue_parent(url):
    pair=medinet_document_detail_pair(url)
    if pair and _MEDINET_CATALOG_CODES.get(pair[0])==pair[1]:
        return _MEDINET_HOST+"/"+pair[0]+"-vb"+pair[1]+".aspx"
    return ""


# Public Ministry VHTTDL navigation on 27 Dec 2026. The old .htm template
# serves no document table; only exact unfiltered legacy listing routes
# migrate. Keep group filters and distinct document IDs independent.
BVHTTDL_ROOT="https://bvhttdl.gov.vn/van-ban-quan-ly"


def _bvhttdl_parts(url):
    try:
        p=urlsplit(str(url or ""))
        if (p.scheme=="https" and p.hostname=="bvhttdl.gov.vn" and not p.username
                and not p.password and p.port in (None,443) and not p.fragment):
            return p
    except (ValueError,TypeError):
        pass
    return None


def migrated_bvhttdl_catalogue(url):
    p=_bvhttdl_parts(url)
    if p and not p.query and p.path.rstrip("/") in {
            "/van-ban-quan-ly.htm","/van-ban-quanly.htm","/van-ban-quan-ly"}:
        return BVHTTDL_ROOT
    return ""


def bvhttdl_listing_query(url):
    p=_bvhttdl_parts(url)
    if not p or p.path!="/van-ban-quan-ly":
        return None
    q=parse_qs(p.query,keep_blank_values=True)
    if (set(q)-{"nhom","page"} or ("nhom" in q and q["nhom"] not in (["1"],["2"]))
            or ("page" in q and (len(q["page"])!=1 or not re.fullmatch(r"[1-9]\d{0,3}",q["page"][0])))):
        return None
    return q


def bvhttdl_detail_id(url):
    p=_bvhttdl_parts(url)
    if not p or p.path!="/van-ban-chi-tiet":
        return ""
    q=parse_qs(p.query,keep_blank_values=True)
    return q["vbid"][0] if set(q)=={"vbid"} and len(q["vbid"])==1 and re.fullmatch(r"[1-9]\d{0,8}",q["vbid"][0]) else ""


# Public education catalogue observed 27 Dec 2026: /vbplus is a listing,
# /vbct/41014/<id> is a document detail (its sidebar repeats recent rows).
SCHOOL_LAW_ROOT="https://kiemtra-phapche.hcm.edu.vn/van-ban/vbplus/41014/0/0/0"


def _school_law_parts(url):
    try:
        p=urlsplit(str(url or ""))
        if (p.scheme=="https" and p.hostname=="kiemtra-phapche.hcm.edu.vn"
                and not p.username and not p.password and p.port in (None,443) and not p.fragment):
            return p
    except (ValueError,TypeError):
        pass
    return None


def school_law_listing_page(url):
    p=_school_law_parts(url)
    if not p or p.path!="/van-ban/vbplus/41014/0/0/0":
        return None
    q=parse_qs(p.query,keep_blank_values=True)
    if not q:
        return 1
    if set(q)=={"trang"} and len(q["trang"])==1 and re.fullmatch(r"[1-9]\d{0,3}",q["trang"][0]):
        return int(q["trang"][0])
    return None


def school_law_detail_id(url):
    p=_school_law_parts(url)
    if not p or p.query:
        return ""
    m=re.fullmatch(r"/van-ban/[a-z0-9-]+/vbct/41014/([1-9]\d{0,8})",p.path)
    return m[1] if m else ""
