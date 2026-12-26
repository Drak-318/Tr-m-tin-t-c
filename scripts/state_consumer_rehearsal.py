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
    return {"mcp_checks": checked, **outcome}
