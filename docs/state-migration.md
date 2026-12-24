# Runtime state migration: recovery gate

The scanner currently merges JSON files into main. Do not switch any writer
or reader to a data branch independently: the urgent scan, full scan,
PDF verify/publish, delivery drain, watchdog, recovery and diagnostics must
read compatible state, preserve per-document receipts and serialize or merge
concurrent updates. A branch alone does not reduce Git history.

Phase 1 (non-mutating): `python -m scripts.state_snapshot prove --ref HEAD`.
The proof reads 14 runtime files named in `scripts/state_inventory.py` directly
from one immutable Git commit, compresses them into separate gzip files,
verifies both compressed and original SHA-256 and byte lengths, restores
to a fresh staging tree and compares the restored inventory to the manifest
and the original commit. CI prints aggregate sizes only and deletes the
temporary rehearsal. No state snapshot is uploaded or committed by this test.

For authorized private storage, `python -m scripts.state_snapshot snapshot
/path/to/new-directory --ref <commit>` creates a backup with manifest;
`verify <directory>` verifies it against the retained source commit;
`restore <directory> <new-staging-directory>` creates fresh staged state.
No existing destination can be overwritten. Keep these backups private.
The manifest is not a signature; verification against the original Git
commit is mandatory for migration. Never restore directly over live files.

Phase 2: inventory every producer and consumer; test a data-branch checkout
and dual-write shadow on immutable fixtures, including stale writer merges,
export receipts, PDF conflicts and scheduler health. Measure the branch
shadow versus main by state fingerprints and receipt sets. Preserve
all static configuration and audited PDF evidence on the code branch.
Do not change production routing or remove state from main until parity,
rollback and a coordinated cutover are proven.
