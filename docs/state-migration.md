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

## Offline branch rehearsal

`python -m unittest discover -s tests -p test_state_branch_rehearsal.py -v`
uses a throwaway local Git repository with two worktrees and all 14 runtime
files. It compares byte fingerprints after a serialized scanner and publisher
fixture, retains the unacknowledged item and PDF conflict, verifies the ACK
trace and restores an immutable snapshot to a third directory. A stale
complete-queue writer is rejected before any write by the test-only generation
gate. The rehearsal uses synthetic receipts, not actual Sheets requests.
The existing CI snapshot proof separately checks real committed state.

This is a rehearsal, not a production CAS implementation. Existing merge
logic intentionally treats complete export/PDF queues as authoritative under
the shared scanner lock; lossless cross-branch operation therefore requires
a coordinated generation check, lock and a single authoritative publisher.
Do not enable dual live writes or cut over until every producer and consumer
uses the same generation/authority and current-state parity is proven.

## Immutable generation and writer scope preflight

`python -m scripts.state_generation prove --ref HEAD` records a generation
fingerprint from the exact 14 runtime Git blobs at one immutable commit; CI
runs it against the real checkout and prints only the aggregate fingerprint.
Before a future branch publisher commits to the authoritative ref, construct
a candidate whose sole parent is the freshly read authority commit and run:

`python -m scripts.state_generation check --expected BASE --current AUTHORITY --candidate CANDIDATE --writer delivery`

The preflight rejects stale state even if a different writer changed it,
missing runtime paths, unexpected commit ancestry, any code/config change
or file out of the writer's declared scope, and malformed changed state.
Code-only advances are allowed only if the candidate is rebuilt atop current
authority and the state blobs are unchanged. It reports the expected head
for a subsequent compare-and-swap; checking alone does not provide locking.
The publisher must still hold the shared lock and perform a conditional
ref update against that exact expected head. No live workflow calls this
preflight for publishing yet; no cutover or data deletion has occurred.

## Source-audit publisher isolation

The one-off source access audit no longer launches automatically on changes to its workflow. Default manual batch is 25 (explicit input can be larger), with window checks before setup and live audit. The network probe has read-only repository permissions and cannot push. Its retry-state artifact is consumed only after a successful audited run by a separate publisher using the shared scanner lock and a fresh main checkout, scoped to the source retry queue. The publisher verifies the immutable generation candidate's parent and writer scope before normal fast-forward push. It can finish persisting already observed state after midnight, but does not start a new audit. Audit observations use the actual completion time, not final batch write time. An older/tied audit cannot replace a newer/current authoritative retry state. This closes the remaining unlocked runtime writer; no new data branch routing or cutover yet.

## Expected-head publication

The scoped source-audit publisher is the first caller of `scripts.state_publish`. Under the existing shared lock it validates all runtime blobs, the candidate's scope, and direct-child ancestry. It resolves the one allowed existing destination ref on origin, checks its exact head, and submits only the verified immutable child with an explicit expected-head lease. Git calls this flag force-with-lease, but the direct-child constraint makes the operation a fast-forward on the exact leased parent, never a history rewrite. A missing/moved head or unconfirmed push fails closed; the caller fetches current authority, merges its scoped observation again, and revalidates. Invalid scope fails without retry. A disposable bare Git repository in CI proves successful publication, stale update refusal, refusal of out-of-scope data, and refusal even if an unrelated actor moves the head backward between validation and push. No live source audit is triggered on merge, no branch is created by this helper, and the production authority remains main. Extend to other writer lanes only with compatible receipt and recovery checks.

## Complete scanner queue authority protection

All four complete scanner jobs (primary priority/full, priority backup, manual recovery) now pin the checked-out scan base before saving, copy the existing 13 state files and base commit into staging, and build a candidate on freshly fetched main. The shared lock remains unchanged; the expected-head publisher additionally compares the original scan generation with the candidate's parent. Code-only advances are accepted, any runtime state advance fails closed rather than replaying a complete stale export/PDF queue. Ordinary exact-head transport races may retry after fetching; a generation/scope failure is not retried. If persistence fails, retain the staged data plus exact baseline in a private repository Actions artifact for seven days, so a recovery operator can inspect it. This is not an automatic restore: verify current receiver receipts and generation before any replay, never overwrite main with the complete checkpoint. Artifact creation is best-effort if the runner itself is killed. Disposable bare-origin tests prove the stale complete queue cannot resurrect acknowledged Sheets/PDF records and a code-only update can still publish. Existing schedules and original 13-file writer contract are preserved; no data branch cutover.

## PDF and delivery receipt publication

Independent PDF verification remains read-only. The serialized publisher pins its checked-out base, applies revision-checked verification evidence, stages just the resulting PDF queue, and publishes an exact direct child (code-only advances permissible). Only a successful checkpoint step proceeds to delivery. Delivery pins the *new* authority commit before receiver calls, then persists the three receipt-state files with that generation; a stale or out-of-scope candidate cannot replace the current queue. Standalone delivery likewise checks the Vietnam window before setup and before receiver calls, pins its delivery baseline, and protects its five-file scope. Already admitted deliveries can finish persisting receipts outside the window. Failed verification/receipt saves retain scoped recovery data plus baseline commit in seven-day Actions artifacts. No automatic restore, no history rewrite; a recovery operator must reconcile exact receiver receipts before replay. No additional schedules or live authority changes.

## Compressed-only branch rehearsal (real committed data)

`python -m scripts.state_branch_bundle --ref HEAD` reads one immutable source commit, creates a disposable local repository on branch runtime-state containing exactly 14 gzip blobs plus the manifest (no application code, no default remote), then restores by immutable Git blob IDs into a fresh directory. It rejects any extra/missing/irregular/oversized file, checks every compressed and original digest against the original commit, and refuses an existing restore target. CI exercises the exact current 14-file production snapshot in a local temporary Git repository and prints only aggregate sizes and commit IDs, then deletes the rehearsal. The test fixture specifically verifies pending export, ready PDF conflict and acknowledged PDF remain byte-identical, and proves a damaged later commit cannot replace an explicitly pinned snapshot. No state is pushed or extracted into production. This closes compressed Git storage/reader rehearsal, not live routing: main is still the sole authority. A coordinated all-consumer route and verified morning runtime are required before a shadow or authority cutover.

## Runtime consumer inventory and blocked cutover gate

`python -m scripts.state_consumer_inventory --ref HEAD` inspects only checked-in source code at one immutable commit (not the state content), enumerates literal runtime paths and names, propagates Python import dependencies and workflow Python/JS entrypoints, and checks critical current reader/writer routes. Use `--full` for complete static evidence. This audit is deliberately conservative and explicitly does not authorize cutover: dynamic paths, function reachability, external browser/Apps Script and manual operator behavior still need review. In particular the watchdog reads raw scan history and PDF queue from the main checkout; the read-only MCP server dynamically opens raw data files, and scanner modules have direct path and write dependencies. A shared hydrated-state route must preserve these consumers and all serialized writers before changing main's role. CI recomputes dependencies on real code, without an external request, Git mutation, or state content export.

## Hydrated read-only consumer parity

The compressed branch CI rehearsal now also compares the actual six MCP reader
functions and five watchdog outputs (health summary and four PDF recovery
scenarios) against raw data extracted from the same immutable source commit.
The evaluation clock is pinned to that commit; no scheduler dispatch or receiver
calls occur. Missing MCP queue data fails the proof rather than comparing two
unavailable results. Regression fixtures verify receipt loss and missing queue
are rejected. Only aggregate counts are logged, and no snapshot is uploaded.
The repository is public; do not publish an additional persistent runtime backup
there. A separately authorized private destination and an all-consumer live
cutover plan remain necessary. This proves local hydrated-reader parity, not
production routing, actual receiver receipt reconciliation, or live watchdog
behavior on a new data branch.

## Scoped receipt writer parity

The PDF receipt and standalone delivery writers stage exactly their declared
three/five runtime files, then merge in a disposable projection. Existing
state schemas and complete local ownership are checked before writing.
Only changed owned paths are copied back, keeping unrelated history, retry,
discovery and deep-memory JSON byte-identical; the expected-head CAS remains
mandatory. The compressed state proof also runs both scoped no-op checkpoint
merges on local copies of the real raw and rehydrated immutable state. It checks
authoritative receipt/queue collections, all unowned byte fingerprints, and
raw-versus-hydrated parity without creating a receipt or contacting Sheets.
This is staged writer parity, not a live data-branch cutover.

## Bounded checkout for receipt publishers

The independent PDF publisher and standalone delivery writer need only the
current authority tree and the original immutable receipt generation, not
the entire Git history. These two workflows now check out main at depth one
and pin the original baseline in an ephemeral local ref before each bounded
authority fetch/reset. Explicit fetch depth and remote-tracking refspec
avoid downloading history; the exact expected-head CAS, direct-child
ancestry, generation and scope checks are unchanged. Local disposable
file:// shallow-clone tests cover code-only main advances, consecutive PDF
and FIFO acknowledgements, stale complete queues and a remote rewind race.
The local baseline ref is not published; the only remote update remains
the exact verified direct child. Scanner jobs and archival workflows keep
their existing checkout policy until normal receipt publication is verified.


## Dependency-free source audit publisher

The scoped source access audit publisher previously ran the full state merge without installing its HTML dependencies. Reproduced on the exact committed code with `python -S -m scanner.state_merge --help` and `python -S -m scripts.state_publish --help`: both failed importing requests from the unrelated relationship tracer. The publisher now uses the same monotone retry observation merge as the full scanner, but only for the exact one-file source audit artifact. A stale or tied observation cannot overwrite a newer recovery; missing, irregular, malformed or extra input aborts before any write. Runtime container validation and the generation/scope/expected-head CAS remain in place. Both entrypoints run explicitly with `-S` to prove the publisher needs no site packages, while the read-only audit network job retains its dependencies.

The compressed-branch proof now compares all three scoped writers, including source audit, against raw and hydrated copies of the actual state. Neither proof contacts Sheets, dispatches a scan, nor changes production state. Manual-only audit is unchanged; no new schedule or branch cutover.

On the 31 December 04:00 ICT snapshot (main d7dcddce3fe607fa93370e8b904e00b7bd1cde28), a dependency-free scoped no-op completed in 3.403 seconds locally, preserved all 450 source retry records and byte-identical digests for all 14 runtime files. All three scoped writer parity checks passed against disposable copies. A timing for a no-op is not a production scanner throughput measurement.

## Complete scanner writer parity and summary overhead

The complete scanner merge previously recomputed the full dedup index and re-read and re-merged the entire persisted history merely to log two counts. It now reports counts from the same successfully written objects; merge order, retention rules, queue authority, and output format are unchanged. On the same immutable 31 December snapshot (main 4ba524314eee982a84b49cc5fa53c28f49c1831a) two local no-op runs produced identical byte digests on all 14 runtime files, including 6,261 document identities, 7,488 URL keys, 100 history reports and 168 relationships. Measured local merge elapsed 12.449 seconds before and 9.608 seconds after (22.82% less for this one offline run, not a production throughput estimate).

The compressed-state CI proof now rehearses the complete scanner writer against raw and hydrated copies. It checks identical starting and resulting file digests and merge counts, exact dedup and export/PDF collections, and untouched scheduler state. It reports any byte changes from normalization/retention rather than claiming production delivery or silently hiding divergence. No scanner, Sheets or remote writer is invoked. This increases migration confidence but still does not authorize live branch cutover.
