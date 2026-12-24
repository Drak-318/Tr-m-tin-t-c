"""Operator visibility for unresolved PDF records; GitHub remains authoritative."""
from urllib.parse import urlsplit,parse_qsl
from .worker_exchange import safe_url

HEADERS=["Số hiệu","Trạng thái","Trích yếu (theo hồ sơ)","Cơ quan (đã xác minh)","Ngày ban hành (theo PDF)","Lý do tồn / mã lỗi","Lần xác minh","Lần gửi","Cập nhật (UTC)","Thử lại sau (UTC)","Link nguồn","PDF đã xác minh","Số link ứng viên","Tạo hồ sơ (UTC)"]
STATUS={"ready":"Đã xác minh PDF – chờ đồng bộ","manual_review":"Cần đối chiếu thủ công","pending":"Chờ xác minh PDF"}
def report_rows(queue):
    rows=[]
    def link(value):
        return str(value) if safe_url(value) else ""
    for number,row in queue.get("items",{}).items():
        status=row.get("status")
        if status not in STATUS:continue
        proof=row.get("proof") or {}
        links=[link(v) for v in row.get("sources",[]) if isinstance(v,str)]
        links=[v for v in links if v]
        source=next((v for v in links if (urlsplit(v).hostname or "").endswith(".chinhphu.vn")),links[0] if links else "")
        rows.append([number,STATUS[status],proof.get("title") or row.get("title",""),proof.get("agency",""),proof.get("date",""),
            row.get("delivery_error") or row.get("last_error") or row.get("triage_reason") or row.get("lookup_status",""),
            int(row.get("attempts",0)),int(row.get("delivery_attempts",0)),row.get("updated_at",""),row.get("retry_after",""),
            source,link(proof.get("attachment_url","")),len(links),row.get("created_at","")])
    for row in queue.get("subjects",{}).values():
        if row.get("status")=="pending":
            rows.append(["","Chờ xác định số hiệu",row.get("title",""),"","",row.get("last_error",""),int(row.get("attempts",0)),0,row.get("updated_at",""),row.get("retry_after",""),link(row.get("link","")),"",0,row.get("created_at","")])
    order={v:i for i,v in enumerate(STATUS.values())};order["Chờ xác định số hiệu"]=3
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
