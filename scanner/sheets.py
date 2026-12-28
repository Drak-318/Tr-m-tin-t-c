import time
import os
import re
import requests

from .config import WEB_APP_URL
from .pipeline_roles import assert_role_can_write

API_TOKEN = os.getenv("SHEETS_API_TOKEN", "").strip()

def _version_parts(value):
    parts = re.findall(r"\d+", str(value or ""))
    return tuple(int(part) for part in parts) if parts else ()

def check_receiver_version(minimum_version="15.3", timeout=20):
    """Verify the deployed Apps Script before sending any queued data."""
    if not WEB_APP_URL:
        raise RuntimeError("Thiếu SHEETS_WEB_APP_URL; dữ liệu sẽ được giữ trong hàng đợi GitHub.")
    try:
        response = requests.get(WEB_APP_URL, timeout=(10, timeout))
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError(f"Không xác minh được phiên bản Apps Script trước khi đồng bộ: {exc}") from exc
    if not isinstance(data, dict) or data.get("status") != "ok":
        raise RuntimeError("Apps Script không trả về phản hồi kiểm tra sức khỏe hợp lệ; dữ liệu được giữ trên GitHub.")
    deployed = str(data.get("version") or "")
    if not deployed or _version_parts(deployed) < _version_parts(minimum_version):
        raise RuntimeError(
            f"Apps Script đang chạy phiên bản {deployed or 'không xác định'}; "
            f"cần triển khai tối thiểu {minimum_version}. Dữ liệu vẫn được giữ trong hàng đợi GitHub."
        )
    print(f"[SHEETS] Receiver health OK; Apps Script version {deployed}.")
    return data

def _post(payload,timeout=90,attempts=3):
    if not WEB_APP_URL:
        raise RuntimeError(
            "Thiếu SHEETS_WEB_APP_URL. Hãy cấu hình URL Apps Script trong GitHub Actions Secrets "
            "hoặc biến môi trường của máy chạy; không đặt URL trong mã nguồn."
        )
    last_error=None
    for attempt in range(1,max(1,int(attempts))+1):
        try:
            request_payload=dict(payload)
            if API_TOKEN: request_payload["token"]=API_TOKEN
            response=requests.post(WEB_APP_URL,json=request_payload,timeout=(15,timeout))
            response.raise_for_status()
            try: data=response.json()
            except ValueError as exc: raise RuntimeError(f"Apps Script trả về dữ liệu không phải JSON: {response.text[:300]}") from exc
            if data.get("status")=="error":
                if data.get("retryable") and attempt<max(1,int(attempts)):
                    try: wait=max(1,min(30,int(data.get("retry_after_seconds") or attempt*5)))
                    except (TypeError,ValueError): wait=attempt*5
                    print(f"[SHEETS] Apps Script đang bận; thử lại sau {wait}s (lần {attempt}/{attempts}).")
                    time.sleep(wait)
                    continue
                raise RuntimeError(data.get("message","Apps Script error"))
            return data
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status not in {408, 425, 429} and not (status and 500 <= status < 600):
                raise RuntimeError(
                    f"Apps Script trả HTTP {status}: "
                    f"{exc.response.text[:300] if exc.response is not None else str(exc)}"
                ) from exc
            last_error=exc
            if attempt<max(1,int(attempts)):
                wait=attempt*5
                print(f"[SHEETS] Apps Script tạm lỗi HTTP {status}, lần {attempt}/{attempts}; thử lại sau {wait}s.")
                time.sleep(wait)
        except (requests.Timeout,requests.ConnectionError) as exc:
            last_error=exc
            if attempt<max(1,int(attempts)):
                wait=attempt*5
                print(f"[SHEETS] Kết nối Google Sheets lỗi lần {attempt}/{attempts}; thử lại sau {wait}s.")
                time.sleep(wait)
    raise RuntimeError(f"Không thể kết nối Apps Script sau {attempts} lần thử: {last_error}")

def empty_delivery_receipts():
    # Counts describe delivery attempts, not unique new Sheet rows. In
    # particular an exact visible row may predate the current request.
    return {key: 0 for key in ("acknowledged_docs", "visible_docs", "alias_visible_docs",
        "archived_docs", "unaudited_docs", "visible_without_added_min")}


def accumulate_delivery_receipts(target, result):
    for key in empty_delivery_receipts():
        target[key] = int(target.get(key, 0)) + int(result.get(key, 0))


def save_results_in_batches(new_docs,source_status,batch_size=10,review_docs=None,review_updates=None,*,receiver=None,request_timeout=90,request_attempts=3,refresh_radar=None):
    # Only the delivery specialist may write to the spreadsheet.
    assert_role_can_write("delivery", "GoogleSheets")
    review_docs=review_docs or []
    review_updates=review_updates or []
    receiver=(check_receiver_version() or {}) if receiver is None else receiver
    batches=[new_docs[i:i+batch_size] for i in range(0,len(new_docs),batch_size)]
    if not batches:
        result=_post({"action":"save_results","new_docs":[],"source_status":source_status,"refresh_radar":refresh_radar is True,
                      "review_docs":review_docs,"review_updates":review_updates},timeout=request_timeout,attempts=request_attempts)
        if result.get("status")!="saved": raise RuntimeError(f"Apps Script chưa xác nhận lưu dữ liệu: {result}")
        if refresh_radar is True:
            print("[RADAR-REFRESH] confirmed by receiver")
        return {"added":int(result.get("added",0)),
                "review_added":int(result.get("sent_to_date_review",0)),
                "review_updated":int(result.get("review_updated",0)), **empty_delivery_receipts()}
    counts=empty_delivery_receipts()
    added=0
    review_added=0
    review_updated=0
    for index,batch in enumerate(batches):
        is_last=index==len(batches)-1
        statuses=source_status if is_last else []
        phase_started=time.monotonic()
        try:
            result=_post({"action":"save_results","new_docs":batch,"source_status":statuses,"refresh_radar":is_last and refresh_radar is not False,
                          "review_docs":review_docs if is_last else [],
                          "review_updates":review_updates if is_last else []},timeout=request_timeout,attempts=request_attempts)
        except Exception as exc:
            # Never log response bodies, authentication material or URLs here.
            # A failed reply is ambiguous: the receiver may already have written.
            print(f"[DELIVERY-RECEIPT-FAILURE] phase=save_reply type={type(exc).__name__} docs={len(batch)} seconds={time.monotonic()-phase_started:.2f}")
            raise
        if result.get("status")!="saved":
            print("[DELIVERY-RECEIPT-FAILURE] phase=invalid_save_status")
            raise RuntimeError(f"Apps Script chưa xác nhận lưu lô {index+1}: {result}")
        # The deployed v15.3 receiver explicitly reports added and skipped_duplicates.
        # Never infer successful delivery from the number of records sent.
        if type(result.get("added")) is not int or type(result.get("skipped_duplicates")) is not int:
            print("[DELIVERY-RECEIPT-FAILURE] phase=missing_save_counts")
            raise RuntimeError("Apps Script thiếu số liệu xác nhận lô; giữ hàng đợi để đối chiếu.")
        if result["added"] < 0 or result["skipped_duplicates"] < 0 or result["added"] + result["skipped_duplicates"] != len(batch):
            print("[DELIVERY-RECEIPT-FAILURE] phase=inconsistent_save_counts")
            raise RuntimeError("Apps Script trả số lượng xác nhận không khớp lô; giữ hàng đợi để đối chiếu.")
        if receiver.get("delivery_audit")==1:
            from .delivery_reconciliation import audit
            phase_started=time.monotonic()
            try:
                receipts=audit(batch)
            except Exception as exc:
                print(f"[DELIVERY-RECEIPT-FAILURE] phase=readback type={type(exc).__name__} docs={len(batch)} seconds={time.monotonic()-phase_started:.2f}")
                raise
            if any(status=="missing" for status in receipts.values()):
                print("[DELIVERY-RECEIPT-FAILURE] phase=readback_missing")
                raise RuntimeError("Có văn bản chưa xuất hiện tại bảng chính; giữ nguyên hàng đợi để thử lại.")
            visible=sum(status=="visible" for status in receipts.values())
            counts["visible_docs"]+=visible
            counts["alias_visible_docs"]+=sum(status=="alias_visible" for status in receipts.values())
            counts["archived_docs"]+=sum(status=="archived" for status in receipts.values())
            # The reply gives only aggregate added/skipped counts, not
            # per-document insert attribution. This is a lower bound, NOT
            # an estimate of new inserts after a lost response.
            counts["visible_without_added_min"]+=max(0,visible-result["added"])
        else:
            counts["unaudited_docs"]+=len(batch)
        counts["acknowledged_docs"]+=len(batch)
        added+=result["added"]
        review_added+=int(result.get("sent_to_date_review",0))
        review_updated+=int(result.get("review_updated",0))
        print(f"[SHEETS] Đã đồng bộ lô {index+1}/{len(batches)}: {result['added']} văn bản mới, {result['skipped_duplicates']} mục không thêm; "
              f"{int(result.get('sent_to_date_review',0))} hồ sơ xác minh ngày mới; "
              f"{int(result.get('review_updated',0))} hồ sơ cũ được cập nhật trạng thái.")
    return {"added":added,"review_added":review_added,"review_updated":review_updated,**counts}



def complete_pdf(doc, *, receiver_checked=False, timeout=90, attempts=2):
    """Separate explicit receipt; old receivers cannot silently skip a PDF upgrade."""
    assert_role_can_write("delivery","GoogleSheets")
    if not receiver_checked:
        check_receiver_version("15.5")
    result=_post({"action":"complete_pdf","document":doc},timeout=timeout,attempts=attempts)
    if result.get("status") not in {"pdf_updated","pdf_added","pdf_already_present"} or result.get("link")!=doc["link"] or result.get("doc_number")!=doc["doc_number"]:
        raise RuntimeError("Chưa xác nhận cập nhật PDF; giữ hồ sơ chờ.")
    return result

PDF_RECEIPT_STATUSES={"pdf_updated","pdf_added","pdf_already_present"}
PDF_ERROR_CODES={"PDF_CONFLICT","DUPLICATE_ROWS","ARCHIVED_RECORD","URL_CONFLICT","PROOF_REJECTED",
                 "READBACK_FAILED","RECEIPT_MISMATCH","RECEIVER_BUSY","RECEIVER_UNREACHABLE",
                 "RECEIVER_RATE_LIMIT","DELIVERY_UNCLASSIFIED"}


def complete_pdf_batch(docs, *, receiver_checked=False, timeout=90, attempts=1):
    """Per-item receipts are mandatory; an invalid response leaves all items retryable."""
    assert_role_can_write("delivery","GoogleSheets")
    if not 1<=len(docs)<=4 or len({d["doc_number"] for d in docs})!=len(docs):
        raise ValueError("Lô PDF thiếu hoặc trùng số hiệu.")
    if not receiver_checked:
        check_receiver_version("15.8")
    result=_post({"action":"complete_pdf_batch","documents":docs},timeout=timeout,attempts=attempts)
    receipts=result.get("results")
    if result.get("status")!="pdf_batch" or not isinstance(receipts,list) or len(receipts)!=len(docs):
        raise RuntimeError("Chưa xác nhận cập nhật PDF; giữ hồ sơ chờ.")
    for doc,receipt in zip(docs,receipts):
        if (not isinstance(receipt,dict) or receipt.get("doc_number")!=doc["doc_number"]
                or receipt.get("link")!=doc["link"]
                or (receipt.get("status") not in PDF_RECEIPT_STATUSES
                    and not (receipt.get("status")=="error" and receipt.get("error_code") in PDF_ERROR_CODES))):
            raise RuntimeError("Chưa xác nhận cập nhật PDF; giữ hồ sơ chờ.")
    return receipts
