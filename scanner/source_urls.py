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
