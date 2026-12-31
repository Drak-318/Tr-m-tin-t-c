"""Operator visibility for unresolved PDF records; GitHub remains authoritative."""
from urllib.parse import urlsplit,parse_qsl
from .worker_exchange import safe_url
from .pdf_manual_download import load_manual_download_audits, reviewed_download

HEADERS=["Số hiệu","Trạng thái","Trích yếu (theo hồ sơ)","Cơ quan (đã xác minh)","Ngày ban hành (theo PDF)","Lý do tồn / mã lỗi","Lần xác minh","Lần gửi","Cập nhật (UTC)","Thử lại sau (UTC)","Link nguồn","PDF đã xác minh","Số link ứng viên","Tạo hồ sơ (UTC)"]
STATUS={"ready":"Đã xác minh PDF – chờ đồng bộ","manual_review":"Cần đối chiếu thủ công","pending":"Chờ xác minh PDF"}
MANUAL_STATUS="Có bản PDF tải thủ công – chờ link trực tiếp"

def report_rows(queue,now=None):
    rows=[]
    audits=load_manual_download_audits()
    def link(value):
        return str(value) if safe_url(value) else ""
    for number,row in queue.get("items",{}).items():
        status=row.get("status")
        if status not in STATUS:continue
        proof=row.get("proof") or {}
        links=[link(v) for v in row.get("sources",[]) if isinstance(v,str)]
        links=[v for v in links if v]
        source=next((v for v in links if (urlsplit(v).hostname or "").endswith(".chinhphu.vn")),links[0] if links else "")
        manual=reviewed_download(number,row,audits,now)
        reason=row.get("delivery_error") or row.get("last_error") or row.get("triage_reason") or row.get("lookup_status","")
        if manual:
            # This is a public clickable download page, not a directly
            # fetchable PDF URL. Preserve live retry/error data and leave the
            # verified PDF delivery cell blank.
            source=manual["download_page"]
            reason="PDF tải từ CSDL quốc gia; chưa có URL file trực tiếp (HTTP 403 trong kiểm tra HTTP trực tiếp). "+str(reason)
        label = MANUAL_STATUS if manual else STATUS[status]
        if status == "ready":
            from .pdf_completion import MANUAL_CONFLICT_CODES, repair_receipts, repair_retry_token
            if reason in MANUAL_CONFLICT_CODES:
                label = ("Đã sửa định danh – chờ xác nhận lại" if repair_retry_token(number,row,repair_receipts())
                         else "Xung đột PDF – cần đối chiếu")
        rows.append([number,label,
            proof.get("title") or (manual.get("subject") if manual else row.get("title","")),
            proof.get("agency") or manual.get("agency",""),proof.get("date") or manual.get("issue_date",""),
            reason,
            int(row.get("attempts",0)),int(row.get("delivery_attempts",0)),row.get("updated_at",""),row.get("retry_after",""),
            source,link(proof.get("attachment_url","")),len(links),row.get("created_at","")])
    for row in queue.get("subjects",{}).values():
        if row.get("status")=="pending":
            rows.append(["","Chờ xác định số hiệu",row.get("title",""),"","",row.get("last_error",""),int(row.get("attempts",0)),0,row.get("updated_at",""),row.get("retry_after",""),link(row.get("link","")),"",0,row.get("created_at","")])
    order={v:i for i,v in enumerate(STATUS.values())};order[MANUAL_STATUS]=2;order["Xung đột PDF – cần đối chiếu"]=1;order["Đã sửa định danh – chờ xác nhận lại"]=0;order["Chờ xác định số hiệu"]=3
    rows.sort(key=lambda r:(order[r[1]],-r[6],r[0]))
    return rows

def publish_snapshot(queue,receiver,*,timeout=25):
    if not isinstance(receiver,dict) or receiver.get("pdf_backlog_snapshot")!=1:
        return False
    from .sheets import _post
    rows=report_rows(queue)
    response=_post({"action":"pdf_backlog_snapshot","rows":rows},timeout=timeout,attempts=1)
    if response.get("status")!="pdf_backlog_saved" or response.get("rows")!=len(rows):
        raise RuntimeError("PDF backlog snapshot receipt mismatch")
    return True
