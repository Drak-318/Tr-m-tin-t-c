"""Compare an authorized local clasp clone to receiver source; never writes or deploys."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect(remote, local=Path("apps_script")):
    manifest = json.loads((remote / "appsscript.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not manifest.get("timeZone"):
        raise ValueError("Missing valid remote Apps Script manifest")
    files = sorted(p for p in remote.iterdir() if p.suffix in (".gs", ".js"))
    roles = {}
    for handler in ("doGet", "doPost", "monitorTramHealth"):
        found = [p for p in files if re.search(r"\bfunction\s+" + handler + r"\s*\(", p.read_text(encoding="utf-8"))]
        if len(found) != 1:
            raise ValueError(f"Expected one remote {handler}, found {len(found)}")
        roles[handler] = found[0]
    if roles["doGet"] != roles["doPost"] or roles["doGet"] == roles["monitorTramHealth"]:
        raise ValueError("Unexpected receiver/monitor file layout; review manually")
    pairs = {"Code.gs": roles["doGet"], "HealthMonitor.gs": roles["monitorTramHealth"]}
    return {"manifest": digest(remote / "appsscript.json"),
            "preserve": [p.name for p in files if p not in pairs.values()],
            "compare": {name: {"remote": p.name, "matches": digest(local / name) == digest(p)}
                        for name, p in pairs.items()},
            "deployment": "not performed"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clone", type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect(args.clone), indent=2, ensure_ascii=False))
