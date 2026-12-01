"""Read-only retention planning; no Sheets deletion or external writes.

Only complete, dated, public legal result rows with exact durable archive
evidence qualify. Never delete unresolved review items or source registries.
Rows use the existing eight-column result schema, with timestamps expanded
from actual merged cells by the caller (never guessed from blank cells).
"""
from datetime import datetime, timedelta
from hashlib import sha256
import json

RESULT_SHEET = "Văn Bản Mới"
KEEP_DAYS = 30


def row_digest(row):
    return sha256(json.dumps(list(row), ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def plan_result_retention(rows, committed_archive, now, keep_days=KEEP_DAYS):
    """Return eligible row numbers, never deleting or altering any input.

    committed_archive maps digest to the exact archived eight displayed cells.
    A caller must independently verify the archive is committed and re-read the
    current row under a lock before any eventual cleanup.
    """
    if not isinstance(now, datetime) or not 1 <= int(keep_days) <= 3650:
        raise ValueError("Invalid retention policy")
    cutoff=now.date()-timedelta(days=int(keep_days))
    eligible=[]
    retained={"recent":0,"unknown_or_incomplete":0,"not_archived":0}
    for row_number,row in rows:
        if row_number<2 or len(row)!=8 or not row[3] or not row[5] or not row[6]:
            retained["unknown_or_incomplete"]+=1
            continue
        try:
            detected=datetime.strptime(str(row[0]),"%d/%m/%Y %H:%M:%S").date()
        except (ValueError,TypeError):
            retained["unknown_or_incomplete"]+=1
            continue
        if detected>=cutoff:
            retained["recent"]+=1
            continue
        digest=row_digest(row)
        if committed_archive.get(digest)!=list(row):
            retained["not_archived"]+=1
            continue
        eligible.append({"row":row_number,"digest":digest})
    return {"sheet":RESULT_SHEET,"keep_days":int(keep_days),"eligible":eligible,
            "retained":retained,"dry_run":True}
