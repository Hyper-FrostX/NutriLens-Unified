"""Assemble the private review archives without copying training state."""

import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
WEIGHTS = {
    "original-classifier": "backend/models/efficientnet_v1.pt",
    "expanded-classifier": "backend/models/efficientnet_v1_expanded.pt",
    "generic-detector": "backend/yolov8n.pt",
    "food-region-detector": "backend/data/training/multidish/food-region-yolov8n/weights/best.pt",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def source_files():
    raw = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
    )
    for name in sorted(set(raw.decode().split("\0")) - {""}):
        path = ROOT / name
        if name.startswith(".claude/") or path.suffix.lower() == ".pptx":
            continue
        if path.is_file() and not path.is_symlink():
            yield name, path


def archive(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as output:
        for name, source in files:
            output.write(source, name)
    with zipfile.ZipFile(path) as result:
        if result.testzip():
            raise ValueError(f"CRC error in {path}")
    return {"name": path.name, "bytes": path.stat().st_size, "sha256": digest(path)}


def main():
    DIST.mkdir(exist_ok=True)
    model_manifest = ROOT / "deployment/models.json"
    models = json.loads(model_manifest.read_text(encoding="utf-8"))["models"]
    assets = [("models.json", model_manifest), ("LICENSE-NOTICES.md", ROOT / "deployment/LICENSE-NOTICES.md")]
    for role, path in WEIGHTS.items():
        entry = models[role]
        source = ROOT / path
        if source.stat().st_size != entry["bytes"] or digest(source) != entry["sha256"]:
            raise ValueError(f"Source weights do not match the manifest: {path}")
        assets.append((entry["path"], source))
    reports = [
        archive(DIST / "nutriai-inference-private.zip", assets),
        archive(DIST / "nutriai-source.zip", source_files()),
    ]
    (DIST / "release-archives.json").write_text(json.dumps(reports, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(reports, indent=2))


if __name__ == "__main__":
    main()
