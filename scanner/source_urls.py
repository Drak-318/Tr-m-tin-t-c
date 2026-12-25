"""Scoped aliases for migrated public source LISTINGS, never document URLs."""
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
