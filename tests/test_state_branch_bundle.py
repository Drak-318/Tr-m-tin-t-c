"""Compressed branch tests run against a disposable local repository only."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts.state_branch_bundle import EXPECTED, bundle_inventory, create_bundle, restore_bundle
from scripts.state_inventory import RUNTIME, inventory
from scripts.state_snapshot import git


class StateBranchBundleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        git(self.source, "init", "-q", "-b", "main")
        git(self.source, "config", "user.name", "Fixture")
        git(self.source, "config", "user.email", "fixture@example.invalid")
        (self.source / "data").mkdir()
        for name in RUNTIME:
            value = {"sample": [name, "Dữ liệu giữ nguyên"]}
            if name == "sheets_export_queue":
                value = {"items": [{"id": "pending"}]}
            if name == "pdf_completion_queue":
                value = {"items": {"ready": {"status": "ready", "last_error": "URL_CONFLICT"},
                                   "done": {"status": "delivered"}}}
            (self.source / "data" / (name + ".json")).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        (self.source / "config.json").write_text('{"code_only":true}', encoding="utf-8")
        git(self.source, "add", "-A")
        git(self.source, "commit", "-qm", "Fixture source")
        self.original = git(self.source, "rev-parse", "HEAD").decode().strip()
        self.bundle = self.root / "bundle"
        self.commit, self.manifest = create_bundle(self.source, self.original, self.bundle)

    def test_compressed_only_tree_rehydrates_exact_source(self):
        commit, entries = bundle_inventory(self.bundle, "HEAD")
        self.assertEqual(commit, self.commit)
        self.assertEqual(set(entries), EXPECTED)
        self.assertNotIn("config.json", entries)
        destination = self.root / "restore"
        actual, manifest = restore_bundle(self.source, self.bundle, commit, destination)
        self.assertEqual(actual, commit)
        self.assertEqual(manifest, self.manifest)
        self.assertEqual(inventory(self.source), inventory(destination))
        self.assertFalse((destination / "config.json").exists())
        self.assertEqual(git(self.source, "rev-parse", "HEAD").decode().strip(), self.original)
        self.assertEqual(git(self.source, "status", "--porcelain"), b"")
        self.assertEqual(git(self.bundle, "remote"), b"")

    def test_extra_path_in_branch_refused_before_destination_created(self):
        (self.bundle / "unrelated.json").write_text("{}", encoding="utf-8")
        git(self.bundle, "add", "unrelated.json")
        git(self.bundle, "commit", "-qm", "Unexpected file")
        destination = self.root / "restore"
        with self.assertRaisesRegex(ValueError, "Unexpected file"):
            restore_bundle(self.source, self.bundle, "HEAD", destination)
        self.assertFalse(destination.exists())

    def test_modified_compressed_blob_detected_and_existing_destination_protected(self):
        path = self.bundle / "pdf_completion_queue.json.gz"
        path.write_bytes(path.read_bytes() + b"changed")
        git(self.bundle, "add", path.name)
        git(self.bundle, "commit", "-qm", "Damaged bundle")
        dest = self.root / "restore"
        with self.assertRaisesRegex(ValueError, "Compressed size mismatch"):
            restore_bundle(self.source, self.bundle, "HEAD", dest)
        self.assertFalse(dest.exists())
        dest.mkdir()
        (dest / "sentinel").write_text("keep", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            restore_bundle(self.source, self.bundle, self.commit, dest)
        self.assertEqual((dest / "sentinel").read_text(), "keep")

    def test_pinned_bundle_can_still_restore_after_branch_advances(self):
        # A new corrupt commit must not alter the previously pinned bundle.
        (self.bundle / "manifest.json").write_text("{}", encoding="utf-8")
        git(self.bundle, "add", "manifest.json")
        git(self.bundle, "commit", "-qm", "Bad manifest")
        dest = self.root / "pinned"
        restore_bundle(self.source, self.bundle, self.commit, dest)
        self.assertEqual(inventory(self.source), inventory(dest))
