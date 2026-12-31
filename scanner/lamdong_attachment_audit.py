"""First-page audits of public Lâm Đồng attachments, 31 Dec 2026.

Exact bytes only. A supplementary assessment is not a second decision.
The historical row fingerprints identify known stale metadata for review,
not authorization to mutate or delete a Sheet row.
"""
from urllib.parse import unquote
from .normalizer import normalize_document_number

ROOT = "https://storage-vnportal.vnpt.vn/gov-ldg/"
ASSESSMENT_URL = ROOT + "6983/vanban/BNX. Lành639342493205791724.pdf"
ASSESSMENT_SHA = "c065e5b1513f079481acb4fe68c977ee34a6df16205be691e7712255b4990da9"
KCB_URL = "https://kcb.vn/upload/2005611/20261225/QD__Ban_hanh_Huong_dan_CD__va_DT_DTD_tip2_2026.12.22_final.signed_8290c.pdf"
AUDITS = {
    ROOT + "6978/vanban/QĐ số 27814 ngày 13-12-2026639335602381328270.pdf": (
        "0c3393189000aea017abbd99acb672af8fe9fcd3b2bd4138e0b07c688c902321",
        "27814/QĐ-SNV", "Quyết định", "Sở Nội vụ tỉnh Lâm Đồng", "2026-12-13",
        "Về việc bổ sung dự toán kinh phí Trung ương bổ sung có mục tiêu thực hiện chính sách, chế độ ưu đãi người có công với cách mạng năm 2026"),
    ROOT + "6983/vanban/3. QĐ. HĐTĐ. GPMT. TTYT Duc Trong.signed.signed639342493156227864.pdf": (
        "b0ce3cc0eb190ed8e71b83f05d326eb9f602199d9fc1113cb7aeb74611b5d6ed",
        "2583/QĐ-SNNMT", "Quyết định", "Sở Nông nghiệp và Môi trường tỉnh Lâm Đồng", "2026-11-23",
        "Về việc thành lập Hội đồng thẩm định cấp giấy phép môi trường của dự án Xây dựng Trung tâm y tế khu vực Đức Trọng tại xã Đức Trọng, tỉnh Lâm Đồng"),
    ROOT + "6983/vanban/9. Sở NNMT báo cáo_UBND TỈNH LÂM ĐỒNG - final.signed.signed639342493228507745.pdf": (
        "dfb445c5306ea6c09f2ddcfe76110004bcc8bf0a524e27191b6e003170974788",
        "1560/BC-SNNMT", "Báo cáo", "Sở Nông nghiệp và Môi trường tỉnh Lâm Đồng", "2026-12-30",
        "Thẩm định hồ sơ đề nghị cấp Giấy phép môi trường của Dự án đầu tư Xây dựng Trung tâm Y tế khu vực Đức Trọng tại xã Đức Trọng, tỉnh Lâm Đồng"),
}
# Only exact previous fingerprints, including 4031's own number polluted
# by the PDF's watermark and the assessment that merely cites QĐ 2583.
LEGACY = {
    "https://storage-vnportal.vnpt.vn/nbh-ubnd/2925/Năm 2026/Quyết định/47_VBHN QD115-2025- QD114-2026- UBND_Ninh_Binh.pdf":
        ("148/2026/VBHN-QĐ-UBND", "e39dc76d63bee952f9a385fff53d73b774ec9286fb165357c64e268ac0bdf6d3"),
    KCB_URL: ("4031/QĐ-BYT11", "bb970a802c31761080f29ebcea2fa5042843ea45630cfebfbb0560a3963e7923"),
    ASSESSMENT_URL: ("2583/QĐ-SNNMT", "3c6c673f51f602889922046b633836737a3d829ecbba10d72f040cf18ebba628"),
    next(u for u,a in AUDITS.items() if a[1]=="27814/QĐ-SNV"): ("27814/QĐ-SNV", "40c1be5c9d07f5472ee88c1a5bfcfa4d58581714f0ed0025c18fb930a5c01d2a"),
    next(u for u,a in AUDITS.items() if a[1]=="1560/BC-SNNMT"): ("1560/BC-SNNMT", "4f7809376488a79edd9fc051f2176cdaf8827d33f8bf68fe3befbba87e26c92b"),
}


def reviewed_bytes(digest):
    if digest == ASSESSMENT_SHA:
        return {"non_instrument":"reviewed_appendix","cited_decision_number":"2583/QĐ-SNNMT"}
    for sha,number,kind,agency,day,title in AUDITS.values():
        if digest == sha:
            return {"doc_number":number,"doc_type":kind,"agency":agency,"issue_date":day,
                    "title":title,"header_evidence":True,"verification_method":"reviewed_scan_sha256"}
    return {}


def exact_refresh(url,result,digest):
    url=unquote(str(url or ""))
    # Validator entries can only be refreshed using the exact examined URL
    # and hash. A new file goes through normal validation.
    if url==ASSESSMENT_URL and digest==ASSESSMENT_SHA:
        return result.get("non_instrument")!="reviewed_appendix"
    audit=AUDITS.get(url)
    if audit and digest==audit[0]:
        expected=reviewed_bytes(digest)
        return any(result.get(k)!=v for k,v in expected.items())
    return False


def stale_legacy_metadata(row):
    expected=LEGACY.get(unquote(str(row.get("link") or "")))
    return bool(expected and (normalize_document_number(row.get("doc_number")),row.get("fingerprint"))==expected)
