"""Read-only Git generation/ownership preflight for a future state branch.

This is not a production writer. It never updates a ref, changes the checkout,
pushes, or calls Sheets. A future publisher must hold the shared lock and use
an expected-head CAS/fast-forward push after passing this preflight.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

from scanner.state_merge import validate_state_tree
from scripts.state_inventory import RUNTIME
from scripts.state_snapshot import git, resolve


PATHS = frozenset("data/" + name + ".json" for name in RUNTIME)
SCOPES = {
    "scanner": PATHS - {"data/scheduler_health.json"},
    "source_audit": frozenset({"data/source_retry_queue.json"}),
    "pdf_publish": frozenset({"data/pdf_completion_queue.json", "data/seen_documents.json",
                               "data/document_trace.json"}),
    "delivery": frozenset({"data/seen_documents.json", "data/review_queue.json",
                            "data/sheets_export_queue.json", "data/pdf_completion_queue.json",
                            "data/document_trace.json"}),
}
OID = re.compile(r"[0-9a-f]{40}")


def generation(root, ref):
    """Bind all runtime paths to one immutable commit's exact Git blobs."""
    commit = resolve(root, ref)
    output = git(root, "ls-tree", "-z", commit, "--", *sorted(PATHS))
    blobs = {}
    for entry in output.split(b"\0"):
        if not entry:
            continue
        raw_meta, raw_path = entry.split(b"\t", 1)
        mode, kind, oid = raw_meta.decode("ascii").split()
        path = raw_path.decode("utf-8")
        if (path not in PATHS or path in blobs or mode != "100644"
                or kind != "blob" or not OID.fullmatch(oid)):
            raise ValueError("Invalid runtime blob: " + path)
        blobs[path] = oid
    if set(blobs) != PATHS:
        raise ValueError("Incomplete runtime inventory")
    return {"commit": commit, "blobs": blobs}


def require_current_generation(root, expected_ref, current_ref):
    """Reject a stale complete-state writer; code-only changes may be rebased."""
    expected = generation(root, expected_ref)
    current = generation(root, current_ref)
    if expected["blobs"] != current["blobs"]:
        raise ValueError("Stale runtime generation; rebuild writer from current state")
    return current


def validate_candidate(root, expected_ref, current_ref, candidate_ref, writer):
    """Check a staged commit before its eventual expected-head publication."""
    if writer not in SCOPES:
        raise ValueError("Unknown state writer")
    current = require_current_generation(root, expected_ref, current_ref)
    candidate = generation(root, candidate_ref)
    ancestry = git(root, "rev-list", "--parents", "-n", "1", candidate["commit"]).decode().split()
    if ancestry != [candidate["commit"], current["commit"]]:
        raise ValueError("Candidate is not a direct child of current authority")
    raw = git(root, "diff", "--name-status", "--no-renames", "-z",
              current["commit"], candidate["commit"])
    fields = raw.rstrip(b"\0").split(b"\0") if raw else []
    if len(fields) % 2:
        raise ValueError("Unexpected candidate diff")
    changed = set()
    for status, raw_path in zip(fields[::2], fields[1::2]):
        path = raw_path.decode("utf-8")
        # Existing runtime JSON may be modified, never renamed, deleted,
        # added, or accompanied by code/config changes in a state commit.
        if status != b"M" or path not in SCOPES[writer] or path in changed:
            raise ValueError("Out-of-scope state change: " + path)
        changed.add(path)
    actual = {path for path in PATHS if current["blobs"][path] != candidate["blobs"][path]}
    if actual != changed:
        raise ValueError("Candidate inventory mismatch")
    # Validate changed authoritative containers without touching the checkout.
    with tempfile.TemporaryDirectory(prefix="ttt-state-preflight-") as tmp:
        for path in sorted(changed):
            staged = Path(tmp) / path
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(git(root, "show", candidate["commit"] + ":" + path))
        validate_state_tree(tmp)
    return {"expected_head": current["commit"], "candidate": candidate["commit"],
            "writer": writer, "changed_files": len(changed)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path("."))
    cmd=parser.add_subparsers(dest="command",required=True)
    prove=cmd.add_parser("prove")
    prove.add_argument("--ref",default="HEAD")
    check=cmd.add_parser("check")
    check.add_argument("--expected",required=True)
    check.add_argument("--current",required=True)
    check.add_argument("--candidate",required=True)
    check.add_argument("--writer",choices=sorted(SCOPES),required=True)
    args=parser.parse_args()
    if args.command=="prove":
        actual=require_current_generation(args.root,args.ref,args.ref)
        digest=hashlib.sha256(json.dumps(actual["blobs"],sort_keys=True).encode()).hexdigest()
        result={"commit":actual["commit"],"runtime_files":len(actual["blobs"]),"generation":digest}
    else:
        result=validate_candidate(args.root,args.expected,args.current,args.candidate,args.writer)
    print("[STATE GENERATION VERIFIED] "+json.dumps(result,sort_keys=True))


if __name__=="__main__":
    main()
