"""Read-only inventory of runtime-state consumers at one immutable code commit.

Static findings are deliberately conservative: an import may not execute, and
dynamic paths may not be discoverable. The report is a migration prerequisite,
not proof that a live authority can be switched. No Git ref or data is changed.
"""
import argparse
import ast
import json
from pathlib import Path
import re

from scripts.state_inventory import RUNTIME
from scripts.state_snapshot import git, resolve

NAMES = frozenset(RUNTIME)
SOURCE_EXTENSIONS = (".py", ".js", ".gs", ".yml", ".yaml")
WORKFLOW = ".github/workflows/"
CRITICAL = {
    "scripts/github_scheduler.js": {"scan_history", "pdf_completion_queue"},
    "scripts/mcp_server.py": {"scan_history", "seen_documents", "review_queue",
                               "pdf_completion_queue", "sheets_export_queue"},
    "scanner/persistent_memory.py": {"seen_documents", "scan_history", "review_queue",
                                    "sheets_export_queue", "source_retry_queue"},
    "scanner/pdf_completion.py": {"pdf_completion_queue"},
    ".github/workflows/auto_scan.yml": NAMES - {"scheduler_health"},
    ".github/workflows/priority_backup.yml": NAMES - {"scheduler_health"},
    ".github/workflows/recovery_scan_once.yml": NAMES - {"scheduler_health"},
    ".github/workflows/pdf_worker.yml": {"pdf_completion_queue", "seen_documents", "document_trace"},
    ".github/workflows/drain_delivery.yml": {"sheets_export_queue", "seen_documents",
                                            "review_queue", "pdf_completion_queue", "document_trace"},
    ".github/workflows/source_audit.yml": {"source_retry_queue"},
    ".github/workflows/watchdog.yml": {"scan_history", "pdf_completion_queue"},
}


def eligible(path):
    return (path == "quet_vb.py" or path.startswith(("scanner/", "scripts/", WORKFLOW,
                                                     "apps_script/", "browser_worker/"))) and (
        path.endswith(SOURCE_EXTENSIONS) and not Path(path).name.startswith("test_"))


def read_sources(root, ref):
    commit = resolve(root, ref)
    paths = git(root, "ls-tree", "-r", "-z", "--name-only", commit).decode("utf-8").split("\0")
    return commit, {path: git(root, "show", commit + ":" + path).decode("utf-8")
                    for path in paths if path and eligible(path)}


def direct_refs(text):
    # Recognize literal file names and dynamic reader arguments such as
    # read("scan_history") in MCP. No data file content or credentials read.
    return {name for name in NAMES if re.search(
        r"(?<![\w])" + re.escape(name) + r"\.json(?![\w])|[\"']" + re.escape(name) + r"[\"']", text)}


def module_name(path):
    stem = path[:-3].replace("/", ".")
    return stem[:-9] if stem.endswith(".__init__") else stem


def python_dependencies(path, text, modules):
    module = module_name(path)
    package = module.split(".") if path.endswith("/__init__.py") else module.split(".")[:-1]
    result = set()
    for node in ast.walk(ast.parse(text, filename=path)):
        if isinstance(node, ast.Import):
            names = [item.name for item in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                prefix = package[:len(package) - node.level + 1]
                if node.module:
                    prefix += node.module.split(".")
                base = ".".join(prefix)
            else:
                base = node.module or ""
            names = [base] + [base + "." + item.name for item in node.names]
        else:
            continue
        result.update(modules[n] for n in names if n in modules)
    return result - {path}


def workflow_dependencies(text, modules, sources):
    # Resolve checked-in Python command and JS entrypoint names, including
    # commands preceded by timeout and github-script require() calls.
    result = {modules[n] for n in re.findall(r"\bpython(?:3(?:\.\d+)?)?\s+-m\s+([\w.]+)", text)
              if n in modules}
    for path in re.findall(r"\bpython(?:3(?:\.\d+)?)?\s+([\w/.-]+\.py)\b", text):
        if path in sources:
            result.add(path)
    for path in re.findall(r"(?:\bnode\s+|require\([\"'](?:\./)?)([\w/.-]+\.js)\b", text):
        if path in sources:
            result.add(path)
    return result


def build_inventory(sources):
    modules = {module_name(p): p for p in sources if p.endswith(".py")}
    direct = {p: direct_refs(s) for p, s in sources.items()}
    graph = {}
    for p, s in sources.items():
        if p.endswith(".py"):
            graph[p] = python_dependencies(p, s, modules)
        elif p.startswith(WORKFLOW):
            graph[p] = workflow_dependencies(s, modules, sources)
        else:
            graph[p] = set()

    def reachable(path):
        seen, queue = set(), [path]
        while queue:
            item = queue.pop()
            if item in seen:
                continue
            seen.add(item)
            queue.extend(graph.get(item, ()))
        refs = set().union(*(direct.get(item, set()) for item in seen))
        return sorted(refs)

    return {
        "direct_accessors": {p: sorted(v) for p, v in direct.items() if v},
        "entrypoint_dependencies": {p: refs for p in graph if (refs := reachable(p))},
    }


def verify_critical(report):
    deps = report["entrypoint_dependencies"]
    missing = {p: sorted(names - set(deps.get(p, ()))) for p, names in CRITICAL.items()
               if names - set(deps.get(p, ()))}
    if missing:
        raise ValueError("Runtime consumer inventory is incomplete: " + json.dumps(missing, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--full", action="store_true", help="Include every source dependency")
    args = parser.parse_args()
    commit, sources = read_sources(args.root, args.ref)
    report = build_inventory(sources)
    verify_critical(report)
    workflows = {p.removeprefix(WORKFLOW): refs for p, refs in report["entrypoint_dependencies"].items()
                 if p.startswith(WORKFLOW)}
    result = {"commit": commit, "sources_inspected": len(sources),
              "literal_accessors": len(report["direct_accessors"]),
              "state_dependent_entrypoints": len(report["entrypoint_dependencies"]),
              "workflow_dependencies": workflows,
              "critical_routes": len(CRITICAL), "authority_cutover_approved": False}
    if args.full:
        result.update(report)
    print("[STATE CONSUMER INVENTORY]", json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
