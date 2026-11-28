#!/usr/bin/env python3
"""Verify shipped local model metadata and SHA-256 values."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
MANIFEST = BACKEND.parent / "deployment/models.json"
MODEL_DIR = BACKEND / "models/release"

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path=MANIFEST):
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for item in manifest["models"].values():
        if not item["path"].endswith(".pt") or Path(item["path"]).name != item["path"]:
            raise ValueError("Invalid model filename in the release manifest")
    return manifest


def verify(directory=MODEL_DIR, manifest_path=MANIFEST):
    models = {}
    for role, item in load_manifest(manifest_path)["models"].items():
        path = directory / item["path"]
        if not path.is_file():
            raise ValueError(f"Missing {role} at {path}. Install the inference archive first.")
        if path.stat().st_size != item["bytes"] or sha256(path) != item["sha256"]:
            raise ValueError(f"Model integrity check failed for {path}")
        models[role] = path
    return models


def install(archive, directory=MODEL_DIR, manifest_path=MANIFEST):
    if directory.exists():
        return verify(directory, manifest_path)
    directory.parent.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(manifest_path)
    with tempfile.TemporaryDirectory(dir=directory.parent) as temporary:
        staging = Path(temporary) / "models"
        staging.mkdir()
        with zipfile.ZipFile(archive) as package:
            if json.loads(package.read("models.json")) != manifest:
                raise ValueError("The archive's manifest differs from this source release")
            for item in manifest["models"].values():
                name = item["path"]
                entry = package.getinfo(name)
                if entry.file_size != item["bytes"]:
                    raise ValueError(f"Unexpected size for {name}")
                (staging / name).write_bytes(package.read(entry))
        verify(staging, manifest_path)
        staging.rename(directory)
    return verify(directory, manifest_path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, help="Install the matching inference-only ZIP")
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    args = parser.parse_args()
    try:
        models = (
            install(args.install, args.model_dir, args.manifest)
            if args.install else verify(args.model_dir, args.manifest)
        )
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"{exc}\n")
    for role, path in models.items():
        print(f"Verified {role}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
