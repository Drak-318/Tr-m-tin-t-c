"""Manual archive workflow. Dry run by default; authenticated Sheets API only."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess

from scanner.sheets import _post, check_receiver_version


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep-days", type=int, default=30)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not 30 <= args.keep_days <= 3650:
        raise ValueError("Keep at least 30 days")
    # Exact sheet snapshots can contain operator-entered or private data.
    # Fail closed unless the workflow's repository is explicitly private.
    if args.apply and os.environ.get("ARCHIVE_REPOSITORY_PRIVATE") != "true":
        raise RuntimeError("Archive apply requires a private GitHub repository; use preview only.")
    check_receiver_version("15.4")
    preview = _post({"action":"archive_preview","keep_days":args.keep_days},timeout=90)
    if preview.get("status") != "archive_preview" or not isinstance(preview.get("groups"),list):
        raise RuntimeError("Archive preview was not acknowledged")
    groups=preview["groups"]
    count=sum(int(g["count"]) for g in groups)
    positions=[int(g["start"])+i for g in groups for i in range(int(g["count"]))]
    if len(set(positions))!=len(positions) or any(n<2 for n in positions):
        raise RuntimeError("Overlapping or invalid archive row groups")
    if count>500 or any(g["count"]!=len(g["rows"]) or any(len(row)!=8 for row in g["rows"]) for g in groups):
        raise RuntimeError("Unexpected archive preview shape")
    print(f"[ARCHIVE] {count} eligible rows in this batch; apply={args.apply}")
    if not args.apply or not groups:
        return
    run_id=os.environ.get("GITHUB_RUN_ID","")
    attempt=os.environ.get("GITHUB_RUN_ATTEMPT","")
    if not re.fullmatch(r"\d+",run_id) or not re.fullmatch(r"\d+",attempt):
        raise RuntimeError("Archive apply requires a GitHub Actions run")
    path=Path("data/archive/results")/f"{run_id}-{attempt}.json"
    if path.exists():
        raise RuntimeError("Archive snapshot already exists; start a fresh run")
    path.parent.mkdir(parents=True,exist_ok=True)
    snapshot={"version":1,"sheet":"Văn Bản Mới","archived_at":datetime.now(timezone.utc).isoformat(),
              "keep_days":args.keep_days,"groups":groups}
    serialized=json.dumps(snapshot,ensure_ascii=False,sort_keys=True,indent=2)+"\n"
    path.write_text(serialized,encoding="utf-8")
    git("config","user.name","github-actions[bot]")
    git("config","user.email","41898282+github-actions[bot]@users.noreply.github.com")
    git("add","--",str(path))
    git("commit","-m",f"Archive verified public legal result rows ({count}) [skip ci]")
    commit=git("rev-parse","HEAD")
    # Never force-push, never delete on a failed push or verification.
    git("push","origin","HEAD:main")
    git("fetch","origin","main")
    git("merge-base","--is-ancestor",commit,"origin/main")
    if git("show",f"{commit}:{path.as_posix()}") != serialized.strip():
        raise RuntimeError("Remote archive does not match preview snapshot")
    print(f"[ARCHIVE] Snapshot committed and verified: {commit}")
    result=_post({"action":"archive_apply","keep_days":args.keep_days,"groups":groups,
                  "commit_sha":commit,"confirm":"ARCHIVE_COMMITTED"},timeout=90,attempts=1)
    if result.get("status")!="archive_applied" or result.get("deleted")!=count:
        raise RuntimeError("Archive saved; cleanup acknowledgement incomplete. Reconcile before retry.")
    print(f"[ARCHIVE] Confirmed deleted {count} archived rows from visible results")


if __name__ == "__main__":
    main()
