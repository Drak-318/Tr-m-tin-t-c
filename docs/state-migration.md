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

## Writer inventory and preflight

The two auto scan jobs, priority backup and manual recovery all use the same
13-file state list. The manual recovery writer previously omitted
`deep_article_memory.json`, losing its changes after reset-to-main. A CI
contract now checks those full writer lists against the snapshot inventory
(excluding scheduler health). Source access audit is a scoped retry-state
writer, independent PDF verification produces changes from a read-only
snapshot and its serialized publisher persists PDF state and delivery
receipts; the standalone delivery job persists its five delivery files.
Watchdog reads scan history and is currently contents-read only; the
scheduler health file remains in the recovery inventory as historical state.

Before a merge, validate all existing remote and scoped local state
containers. An unreadable or invalid authoritative collection must abort
before writing any state, not be interpreted as an empty acknowledged
queue. Restore from an independently verified current snapshot if needed;
never initialize an existing corrupt queue to empty. No branch routing
has changed.
