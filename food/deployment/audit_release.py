"""Record a size, tracked-file, and common secret-pattern review without changing Git."""

from collections import defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess

from build_release import ROOT, DIST, source_files


def group(name):
    if name.startswith(".git/"):
        return "git metadata"
    if name.startswith(("backend/venv/", ".venv-release/", "mobile/node_modules/")):
        return "development dependencies"
    if name.startswith(("backend/data/", "runs/")):
        return "datasets, training and evaluation"
    if name.startswith("backend/models/") or name.endswith(".pt"):
        return "model storage"
    if name.startswith("release-local/"):
        return "verification work and dependency cache"
    if name.startswith("dist/"):
        return "distribution output"
    if name.startswith(("backend/uploads/", "release-state/")) or name.endswith(".db"):
        return "local application data"
    return "other source and assets"


def main():
    DIST.mkdir(exist_ok=True)
    counts = defaultdict(lambda: [0, 0])
    errors = []
    large = []
    with (DIST / "workspace-files.jsonl").open("w", encoding="utf-8") as inventory:
        for folder, _, files in os.walk(ROOT, onerror=lambda error: errors.append(str(error))):
            for filename in files:
                path = Path(folder) / filename
                name = path.relative_to(ROOT).as_posix()
                if name == "dist/workspace-files.jsonl":
                    continue
                try:
                    size = path.lstat().st_size
                except OSError as exc:
                    errors.append(f"{name}: {exc}")
                    continue
                category = group(name)
                counts[category][0] += 1
                counts[category][1] += size
                inventory.write(json.dumps({"path": name, "bytes": size, "group": category}) + "\n")
                if size >= 50 * 1024**2:
                    large.append({"path": name, "bytes": size})
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    tracked = [name for name in tracked if name and (ROOT / name).is_file()]
    size_of = [(name, (ROOT / name).stat().st_size) for name in tracked]
    sources = list(source_files())
    markers = re.compile(rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|hf_[A-Za-z0-9]{30,}")
    suspect = [name for name, path in sources if path.stat().st_size <= 2 * 1024**2
               and markers.search(path.read_bytes())]
    report = {
        "timestamp": datetime.now().astimezone().isoformat(),
        "workspace_groups": {key: {"files": value[0], "bytes": value[1]} for key, value in counts.items()},
        "workspace_bytes": sum(value[1] for value in counts.values()),
        "workspace_files": sum(value[0] for value in counts.values()),
        "stat_errors": errors,
        "working_files_at_least_50_mib": sorted(large, key=lambda row: row["bytes"], reverse=True),
        "tracked_count": len(tracked),
        "tracked_max_file": max(size_of, key=lambda value: value[1]),
        "tracked_at_least_50_mib": [row for row in size_of if row[1] >= 50 * 1024**2],
        "tracked_but_ignored": subprocess.check_output(
            ["git", "ls-files", "-ci", "--exclude-standard"], cwd=ROOT, text=True).splitlines(),
        "source_files": len(sources),
        "credential_pattern_candidates": suspect,
    }
    (DIST / "workspace-audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "working_files_at_least_50_mib"}, indent=2))


if __name__ == "__main__":
    main()
