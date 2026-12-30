"""Read-only parity check of real MCP tools and watchdog decisions.

Compare an immutable raw snapshot with its independently verified rehydrated
copy, using production reader functions. No receiver calls, dispatch, uploads
or changes to the checkout. Only aggregate counts reach CI logs.
"""
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

from scripts import mcp_server
from scripts.state_inventory import RUNTIME
from scripts.state_snapshot import git

MCP_CALLS = (
    ("scan_health", {}),
    ("delivery_health", {}),
    ("source_health", {}),
    ("trace_document", {"number": "08/2026/TT-BGDĐT"}),
    ("duplicate_candidates", {"number": "08/2026/TT-BGDĐT",
                              "agency": "Bộ Giáo dục và Đào tạo", "title": "Thông tư"}),
    ("coverage_report", {}),
)

NODE_CHECK = r"""
const fs = require("node:fs");
const path = require("node:path");
const [schedulerPath, raw, restored, time] = process.argv.slice(1);
const scheduler = require(schedulerPath);
const now = Number(time);
const read = (root, name) => JSON.parse(fs.readFileSync(path.join(root, name + ".json"), "utf8"));
const evaluate = root => {
  const history = read(root, "scan_history");
  const queue = read(root, "pdf_completion_queue");
  const scenarios = [
    [], [{status: "in_progress"}],
    [{status: "completed", updated_at: new Date(now - 100 * 60000).toISOString()}],
    [{status: "completed", updated_at: new Date(now - 5 * 60000).toISOString()}]
  ];
  return [scheduler.summarizeDataHealth(history, now),
    ...scenarios.map(runs => scheduler.pdfRecoveryDecision(runs, queue, now))];
};
if (JSON.stringify(evaluate(raw)) !== JSON.stringify(evaluate(restored))) {
  throw new Error("Watchdog decision parity mismatch");
}
console.log(JSON.stringify({watchdog_checks: 5}));
"""


def mcp_results(data):
    with patch.object(mcp_server, "DATA", Path(data)):
        result = {name: getattr(mcp_server, name)(**args) for name, args in MCP_CALLS}
    if ("unavailable" in result["delivery_health"].values()
            or result["trace_document"]["unavailable"]):
        raise ValueError("MCP reader did not load all required state")
    return result


def compare_mcp(raw, restored):
    original = mcp_results(raw)
    hydrated = mcp_results(restored)
    for name, _ in MCP_CALLS:
        if original[name] != hydrated[name]:
            raise ValueError("MCP parity mismatch: " + name)
    return len(MCP_CALLS)


def prove_scoped_writers(raw,hydrated):
    """Offline no-op scoped checkpoint parity on real immutable state copies.

    No synthetic receipt is created and neither input is modified. Check both
    authoritative collection contents and every unowned file's exact bytes.
    """
    import shutil
    import tempfile
    from scanner.state_merge import merge_scoped_state_files, STATE_COLLECTIONS
    from scripts.state_generation import SCOPES
    from scripts.state_inventory import inventory

    checked=0
    with tempfile.TemporaryDirectory(prefix="ttt-scoped-writer-proof-") as tmp:
        root=Path(tmp)
        originals=[root/"raw",root/"hydrated"]
        for source,destination in zip((raw,hydrated),originals):
            shutil.copytree(source,destination/"data")
        for writer in ("pdf_publish","delivery","source_audit"):
            scope=SCOPES[writer]
            local=root/writer
            (local/"data").mkdir(parents=True)
            for path in scope:
                shutil.copyfile(originals[0]/path,local/path)
            expected={}
            for path in scope:
                name=Path(path).stem
                state=json.loads((local/path).read_text(encoding="utf-8"))
                expected[name]={key:state[key] for key in STATE_COLLECTIONS[name]}
                if name=="pdf_completion_queue":
                    expected[name]["subjects"]=state.get("subjects",{})
            outcomes=[]
            for dest in originals:
                before=inventory(dest)
                merge_scoped_state_files(local,dest,writer)
                after=inventory(dest)
                for name in RUNTIME:
                    if "data/"+name+".json" not in scope and before[name]!=after[name]:
                        raise ValueError("Unowned runtime state changed: "+name)
                for name,collections in expected.items():
                    state=json.loads((dest/"data"/(name+".json")).read_text(encoding="utf-8"))
                    if any(state.get(key,{} if key=="subjects" else None)!=value for key,value in collections.items()):
                        raise ValueError("Scoped no-op state changed: "+name)
                outcomes.append(after)
            if outcomes[0]!=outcomes[1]:
                raise ValueError("Scoped writer hydration parity mismatch: "+writer)
            checked+=1
    return checked


def prove_complete_writer(raw, hydrated):
    """Rehearse the 13-file scanner merge on immutable raw/hydrated copies.

    The scanner has intentional normalization and bounded history/trace
    retention. Require equal result/bytes on both paths, and preserve the
    authoritative dedup identities, export/PDF queues and scheduler state.
    Report actual byte differences rather than treating formatting changes
    as lost data. There are no new discoveries or synthetic receipts.
    """
    import shutil
    import tempfile
    from scanner.state_merge import merge_state_files
    from scripts.state_inventory import inventory

    with tempfile.TemporaryDirectory(prefix="ttt-complete-writer-proof-") as tmp:
        root=Path(tmp)
        local=root/"local"
        shutil.copytree(raw,local/"data")
        expected={}
        critical={
            "seen_documents": ("documents","urls"),
            "sheets_export_queue": ("items",),
            "pdf_completion_queue": ("items","subjects"),
        }
        for name, keys in critical.items():
            state=json.loads((local/"data"/(name+".json")).read_text(encoding="utf-8"))
            expected[name]={key:state.get(key,{} if key=="subjects" else None) for key in keys}
        outcomes=[]
        for name, source in (("raw",raw),("hydrated",hydrated)):
            dest=root/name
            shutil.copytree(source,dest/"data")
            before=inventory(dest)
            summary=merge_state_files(local,dest)
            after=inventory(dest)
            if before["scheduler_health"]!=after["scheduler_health"]:
                raise ValueError("Unowned scheduler state changed")
            for critical_name, collections in expected.items():
                state=json.loads((dest/"data"/(critical_name+".json")).read_text(encoding="utf-8"))
                if any(state.get(key,{} if key=="subjects" else None)!=value for key,value in collections.items()):
                    raise ValueError("Complete scanner lost authoritative state: "+critical_name)
            outcomes.append((before,after,summary))
        if outcomes[0]!=outcomes[1]:
            raise ValueError("Complete scanner hydration parity mismatch")
        before,after,summary=outcomes[0]
        return {"complete_writer_checks":1,
                "complete_writer_changed_files":sum(before[name]!=after[name] for name in RUNTIME),
                "complete_writer_documents":summary["documents"],
                "complete_writer_history":summary["history"],
                "complete_writer_relationships":summary["relationships"]}


def prove_consumers(source_root, commit, restored, raw_root):
    """Source state is read from immutable objects, never mutable raw files."""
    raw = Path(raw_root)
    raw.mkdir(mode=0o700)
    for name in RUNTIME:
        (raw / (name + ".json")).write_bytes(git(source_root, "show", f"{commit}:data/{name}.json"))
    hydrated = Path(restored) / "data"
    checked = compare_mcp(raw, hydrated)
    # Fix the evaluation clock to the source commit, not wall-clock time, so
    # age/cooldown decisions cannot differ between the two read paths.
    now = int(git(source_root, "show", "-s", "--format=%ct", commit)) * 1000
    scheduler = Path(__file__).resolve().with_name("github_scheduler.js")
    outcome = json.loads(subprocess.check_output(
        ["node", "-e", NODE_CHECK, str(scheduler), str(raw), str(hydrated), str(now)],
        text=True, timeout=60))
    if outcome != {"watchdog_checks": 5}:
        raise ValueError("Unexpected watchdog proof result")
    return {"mcp_checks": checked, **outcome, "scoped_writer_checks":prove_scoped_writers(raw,hydrated),
            **prove_complete_writer(raw,hydrated)}
