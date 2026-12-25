"""Publish a validated, direct-child runtime commit to one existing authority ref.

The caller must already hold the shared scanner lock. Validation uses immutable
Git objects; the exact expected-head lease closes the race between validation
and push. Although Git names the option force-with-lease, a history rewrite
is impossible here: the immutable candidate must be a direct child of the
exact remote head, and no other destination ref is allowed.
"""
import argparse
import json
from pathlib import Path
import subprocess

from scripts.state_generation import SCOPES, validate_candidate
from scripts.state_snapshot import git

AUTHORITY_BRANCHES = ("main", "runtime-state")


def remote_head(root, branch):
    if branch not in AUTHORITY_BRANCHES:
        raise ValueError("Unknown authority branch")
    ref = "refs/heads/" + branch
    lines = git(root, "ls-remote", "--exit-code", "origin", ref).decode("ascii").splitlines()
    if len(lines) != 1:
        raise ValueError("Expected one existing authority ref")
    oid, found = lines[0].split("\t", 1)
    if found != ref or len(oid) != 40 or any(c not in "0123456789abcdef" for c in oid):
        raise ValueError("Invalid authority object")
    return oid


def publish_candidate(root, expected, current, candidate, writer, branch):
    """Validate scope/ancestry then CAS-publish only the exact immutable child."""
    if branch not in AUTHORITY_BRANCHES:
        raise ValueError("Unknown authority branch")
    checked = validate_candidate(root, expected, current, candidate, writer)
    if not checked["changed_files"]:
        raise ValueError("Empty runtime candidate")
    ref = "refs/heads/" + branch
    parent, child = checked["expected_head"], checked["candidate"]
    if remote_head(root, branch) != parent:
        raise RuntimeError("Authority head moved; fetch and rebuild the candidate")
    # The explicit lease is necessary if the remote is moved backwards between
    # ls-remote and push. A plain fast-forward push could then still succeed.
    # Candidate/direct-child validation above rules out any non-fast-forward
    # rewrite against the exact leased parent. No tags or other refs are pushed.
    git(root, "push", "--porcelain", "--no-follow-tags",
        "--force-with-lease=" + ref + ":" + parent, "origin", child + ":" + ref)
    if remote_head(root, branch) != child:
        raise RuntimeError("Authority changed after publication; re-read current head")
    return {**checked, "branch": branch, "published": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--expected", required=True)
    parser.add_argument("--current", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--writer", required=True, choices=sorted(SCOPES))
    parser.add_argument("--branch", required=True, choices=AUTHORITY_BRANCHES)
    args = parser.parse_args()
    try:
        checked = publish_candidate(args.root, args.expected, args.current,
                                   args.candidate, args.writer, args.branch)
    except ValueError as exc:
        print("[STATE PUBLISH INVALID]", str(exc))
        return 2
    except (RuntimeError, subprocess.CalledProcessError):
        # No automatic rewrite: caller fetches the authoritative head and
        # builds/revalidates a new direct child while still holding the lock.
        print("[STATE PUBLISH RETRY] Authority update not confirmed; fetch and rebuild.")
        return 1
    print("[STATE PUBLISH VERIFIED]", json.dumps(checked, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
