"""Rehearse a compressed-only data branch using disposable local Git storage.

No remote fetch/push, no checkout change in the source repository, no Sheets
requests. The branch contains only the 14 compressed runtime files and their
manifest, and is rehydrated into a brand-new directory against its original
immutable source commit. This is a rehearsal, not an authority cutover.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile

from scripts.state_inventory import RUNTIME
from scripts.state_snapshot import MAX_BYTES, create, git, resolve, restore, summary

EXPECTED = {"manifest.json"} | {name + ".json.gz" for name in RUNTIME}


def create_bundle(source_root, ref, destination):
    """Create a new local Git repository; never modify an existing destination."""
    destination = Path(destination)
    with tempfile.TemporaryDirectory(prefix="ttt-bundle-stage-") as tmp:
        stage = Path(tmp) / "snapshot"
        manifest = create(source_root, ref, stage)
        destination.mkdir(mode=0o700)
        git(destination, "init", "-q", "-b", "runtime-state")
        git(destination, "config", "user.name", "Offline state rehearsal")
        git(destination, "config", "user.email", "fixture@example.invalid")
        git(destination, "config", "commit.gpgsign", "false")
        for name in sorted(EXPECTED):
            shutil.copyfile(stage / name, destination / name)
        git(destination, "add", "--", *sorted(EXPECTED))
        git(destination, "commit", "-qm", "Compressed runtime snapshot rehearsal")
        commit = resolve(destination, "HEAD")
    return commit, manifest


def bundle_inventory(bundle_root, ref):
    """Pin one Git commit and accept only bounded, ordinary expected blobs."""
    commit = resolve(bundle_root, ref)
    raw = git(bundle_root, "ls-tree", "-l", "-z", commit)
    entries = {}
    for row in raw.split(b"\0"):
        if not row:
            continue
        meta, path = row.split(b"\t", 1)
        mode, kind, oid, size_text = meta.decode("ascii").split()
        name = path.decode("utf-8")
        if (name not in EXPECTED or name in entries or mode != "100644"
                or kind != "blob" or not re.fullmatch(r"[0-9a-f]{40}", oid)
                or not size_text.isdigit()):
            raise ValueError("Unexpected file in compressed bundle: " + name)
        size = int(size_text)
        ceiling = 65536 if name == "manifest.json" else MAX_BYTES + 65536
        if not 0 < size <= ceiling:
            raise ValueError("Compressed bundle blob exceeds bounds: " + name)
        entries[name] = {"oid": oid, "size": size}
    if set(entries) != EXPECTED:
        raise ValueError("Incomplete compressed bundle")
    return commit, entries


def restore_bundle(source_root, bundle_root, ref, destination):
    """Materialize a pinned bundle into new staging, then verify its source."""
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Restore target must not exist")
    commit, entries = bundle_inventory(bundle_root, ref)
    with tempfile.TemporaryDirectory(prefix="ttt-bundle-read-") as tmp:
        stage = Path(tmp) / "snapshot"
        stage.mkdir(mode=0o700)
        for name, entry in entries.items():
            # Read immutable blob IDs, not refs or checkout paths.
            data = git(bundle_root, "cat-file", "blob", entry["oid"])
            if len(data) != entry["size"]:
                raise ValueError("Bundle changed during extraction: " + name)
            with (stage / name).open("xb") as handle:
                handle.write(data)
        # state_snapshot.restore verifies source commit, every original and
        # compressed checksum, and all restored byte counts before returning.
        manifest = restore(stage, destination, root=source_root)
    return commit, manifest


def prove(source_root, ref, consumer_parity=False):
    with tempfile.TemporaryDirectory(prefix="ttt-compressed-branch-proof-") as tmp:
        root = Path(tmp)
        bundle = root / "runtime-state"
        commit, created = create_bundle(source_root, ref, bundle)
        restored_commit, manifest = restore_bundle(source_root, bundle, commit, root / "rehydrated")
        if restored_commit != commit or manifest != created:
            raise ValueError("Compressed branch rehearsal mismatch")
        if git(bundle, "remote").strip():
            raise ValueError("Offline bundle unexpectedly has a remote")
        result = {**summary(manifest), "bundle_commit": commit, "bundle_blobs": len(EXPECTED),
                  "location": "disposable local Git only"}
        if consumer_parity:
            from scripts.state_consumer_rehearsal import prove_consumers
            result.update(prove_consumers(source_root, manifest["commit"], root / "rehydrated", root / "raw"))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--consumer-parity", action="store_true")
    args = parser.parse_args()
    print("[COMPRESSED STATE BRANCH VERIFIED]", json.dumps(prove(args.root, args.ref, args.consumer_parity), sort_keys=True))


if __name__ == "__main__":
    main()
