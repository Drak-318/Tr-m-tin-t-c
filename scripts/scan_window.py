"""Report the current Vietnam operating window to GitHub Actions.

Run at actual execution time, not from the schedule's nominal cron timestamp.
An admitted scan may finish and persist receipts after midnight; never start
a new scan outside the window.
"""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path


ICT = timezone(timedelta(hours=7))


def allowed(now=None):
    now = datetime.now(timezone.utc) if now is None else now
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Scan window requires an aware timestamp")
    return 6 <= now.astimezone(ICT).hour < 24


def main():
    now = datetime.now(timezone.utc)
    decision = str(allowed(now)).lower()
    print(f"[SCAN_WINDOW] Vietnam {now.astimezone(ICT).isoformat()} allowed={decision}")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as handle:
        handle.write(f"allowed={decision}\n")


if __name__ == "__main__":
    main()
