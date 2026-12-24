"""Lossless runtime-state migration rehearsal from an immutable Git commit.

No Sheets calls, live writes, pushes, or deletion. Keep snapshots in a private
location; they include the exact scanner state, not just public documents.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from scripts.state_inventory import RUNTIME

MAX_BYTES = 100 * 1024 * 1024
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def resolve(root, ref):
    commit = git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    if not SHA.fullmatch(commit):
        raise ValueError("Expected immutable Git commit")
    return commit


def metadata(raw):
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Unexpected runtime state size")
    if not isinstance(json.loads(raw), (dict, list)):
        raise ValueError("Expected JSON object or list")
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def create(root, ref, destination):
    commit = resolve(root, ref)
    destination = Path(destination)
    # Fail even for an existing empty directory; never overwrite a backup.
    destination.mkdir(mode=0o700)
    manifest = {"version": 1, "commit": commit, "files": {}}
    for name in RUNTIME:
        raw = git(root, "show", f"{commit}:data/{name}.json")
        entry = metadata(raw)
        packed = gzip.compress(raw, compresslevel=6, mtime=0)
        entry.update(compressed_bytes=len(packed),
                     compressed_sha256=hashlib.sha256(packed).hexdigest())
        (destination / (name + ".json.gz")).write_bytes(packed)
        manifest["files"][name] = entry
    # A partial directory never has a valid manifest.
    (destination / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    verify(destination, root=root)
    return manifest


def _regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or non-regular snapshot file")
    return path


def verify(snapshot, root=None):
    snapshot = Path(snapshot)
    manifest = json.loads(_regular(snapshot / "manifest.json").read_bytes())
    if (manifest.get("version") != 1
            or not SHA.fullmatch(manifest.get("commit", ""))
            or set(manifest.get("files", {})) != set(RUNTIME)):
        raise ValueError("Invalid or incomplete state manifest")
    expected = {"manifest.json"} | {name + ".json.gz" for name in RUNTIME}
    if {path.name for path in snapshot.iterdir()} != expected:
        raise ValueError("Unexpected files in snapshot")
    for name in RUNTIME:
        entry = manifest["files"][name]
        if (type(entry.get("bytes")) is not int or not 0 < entry["bytes"] <= MAX_BYTES
                or type(entry.get("compressed_bytes")) is not int
                or not 0 < entry["compressed_bytes"] <= MAX_BYTES + 65536
                or not DIGEST.fullmatch(entry.get("sha256", ""))
                or not DIGEST.fullmatch(entry.get("compressed_sha256", ""))):
            raise ValueError("Invalid state manifest entry")
        path = _regular(snapshot / (name + ".json.gz"))
        if path.stat().st_size != entry["compressed_bytes"]:
            raise ValueError("Compressed size mismatch: " + name)
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["compressed_sha256"]:
            raise ValueError("Compressed checksum mismatch: " + name)
        with gzip.open(path, "rb") as handle:
            raw = handle.read(entry["bytes"] + 1)
        original = metadata(raw)
        if any(original[key] != entry[key] for key in original):
            raise ValueError("State checksum mismatch: " + name)
        if root is not None:
            committed = git(root, "show", f"{manifest['commit']}:data/{name}.json")
            if committed != raw:
                raise ValueError("Snapshot differs from source commit: " + name)
    return manifest


def restore(snapshot, destination, root=None):
    snapshot, destination = Path(snapshot), Path(destination)
    manifest = verify(snapshot, root=root)
    # Restore only to a brand-new staging tree, not live scanner state.
    destination.mkdir(mode=0o700)
    data = destination / "data"
    data.mkdir(mode=0o700)
    for name in RUNTIME:
        entry = manifest["files"][name]
        with gzip.open(_regular(snapshot / (name + ".json.gz")), "rb") as handle:
            raw = handle.read(entry["bytes"] + 1)
        if metadata(raw) != {"bytes": entry["bytes"], "sha256": entry["sha256"]}:
            raise ValueError("Snapshot changed during restore: " + name)
        with (data / (name + ".json")).open("xb") as handle:
            handle.write(raw)
    from scripts.state_inventory import inventory
    actual = inventory(destination)
    if actual != {name: {key: manifest["files"][name][key] for key in ("bytes", "sha256")}
                  for name in RUNTIME}:
        raise ValueError("Restored state inventory mismatch")
    return manifest


def summary(manifest):
    raw = sum(entry["bytes"] for entry in manifest["files"].values())
    compressed = sum(entry["compressed_bytes"] for entry in manifest["files"].values())
    return {"commit": manifest["commit"], "files": len(manifest["files"]),
            "original_bytes": raw, "compressed_bytes": compressed,
            "reduction_percent": round(100 * (1 - compressed / raw), 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("snapshot", "prove"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--ref", default="HEAD")
        if name == "snapshot":
            cmd.add_argument("destination", type=Path)
    cmd = sub.add_parser("verify")
    cmd.add_argument("snapshot", type=Path)
    cmd = sub.add_parser("restore")
    cmd.add_argument("snapshot", type=Path)
    cmd.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.command == "prove":
        with tempfile.TemporaryDirectory(prefix="ttt-state-proof-") as tmp:
            snapshot = Path(tmp) / "snapshot"
            create(args.root, args.ref, snapshot)
            manifest = restore(snapshot, Path(tmp) / "restored", root=args.root)
        print("[STATE ROUNDTRIP VERIFIED] " + json.dumps(summary(manifest)))
    elif args.command == "snapshot":
        print(json.dumps(summary(create(args.root, args.ref, args.destination))))
    elif args.command == "verify":
        print(json.dumps(summary(verify(args.snapshot, root=args.root))))
    else:
        print(json.dumps(summary(restore(args.snapshot, args.destination, root=args.root))))


if __name__ == "__main__":
    main()
