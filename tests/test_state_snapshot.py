import gzip
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.state_inventory import RUNTIME, inventory
from scripts.state_snapshot import create, restore, verify, summary


class StateSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir()
        (self.root / "data").mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Test")
        for name in RUNTIME:
            (self.root / "data" / (name + ".json")).write_bytes(
                ('{"key": "' + name + '", "v": ["Thông tư", "Nghị định"]}\n').encode("utf-8"))
        self.git("add", "data")
        self.git("commit", "-qm", "state")
        self.snapshot = Path(self.tmp.name) / "snapshot"
        self.restored = Path(self.tmp.name) / "restored"

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def test_roundtrip_exact_bytes_and_immutable_commit(self):
        before = inventory(self.root)
        (self.root / "data/seen_documents.json").write_text('{"changed": true}')
        manifest = create(self.root, "HEAD", self.snapshot)
        restore(self.snapshot, self.restored, root=self.root)
        self.assertEqual(inventory(self.restored), before)
        self.assertEqual(summary(manifest)["files"], len(RUNTIME))
        self.assertNotEqual(inventory(self.root), before)

    def test_no_overwrite(self):
        create(self.root, "HEAD", self.snapshot)
        with self.assertRaises(FileExistsError):
            create(self.root, "HEAD", self.snapshot)
        self.restored.mkdir()
        sentinel = self.restored / "keep"
        sentinel.write_text("untouched")
        with self.assertRaises(FileExistsError):
            restore(self.snapshot, self.restored, root=self.root)
        self.assertEqual(sentinel.read_text(), "untouched")

    def test_corrupt_archive_fails_before_restore(self):
        create(self.root, "HEAD", self.snapshot)
        path = self.snapshot / "seen_documents.json.gz"
        path.write_bytes(gzip.compress(b'{"different":true}'))
        with self.assertRaises(ValueError):
            restore(self.snapshot, self.restored, root=self.root)
        self.assertFalse(self.restored.exists())

    def test_wrong_or_missing_manifest_entry_rejected(self):
        create(self.root, "HEAD", self.snapshot)
        path = self.snapshot / "manifest.json"
        manifest = json.loads(path.read_text())
        del manifest["files"]["seen_documents"]
        path.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            verify(self.snapshot, root=self.root)

    def test_extra_file_and_symlink_rejected(self):
        create(self.root, "HEAD", self.snapshot)
        extra = self.snapshot / "extra"
        extra.write_text("unexpected")
        with self.assertRaises(ValueError):
            verify(self.snapshot, root=self.root)
        extra.unlink()
        path = self.snapshot / "seen_documents.json.gz"
        target = Path(self.tmp.name) / "outside.gz"
        path.rename(target)
        path.symlink_to(target)
        with self.assertRaises(ValueError):
            verify(self.snapshot, root=self.root)
