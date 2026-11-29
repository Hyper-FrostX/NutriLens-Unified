#!/usr/bin/env python3
"""Verify shipped local model metadata and SHA-256 values."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
MANIFEST = BACKEND.parent / "deployment/models.json"
MODEL_DIR = BACKEND / "models/release"
BUNDLED_ARCHIVE = BACKEND.parents[1] / "release/nutriai-inference-private.zip"
BUNDLED_SHA256 = "600eb20d4ee0b7cbef41196f7f9710a886476a5be2a436ddbab28551ce1217bc"
MODEL_KINDS = {
    "original-classifier": "classifier",
    "expanded-classifier": "classifier",
    "generic-detector": "detector",
    "food-region-detector": "detector",
}

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path=MANIFEST):
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("schema") != 1:
        raise ValueError(f"Unsupported model manifest schema in {path}")
    models = manifest.get("models")
    if not isinstance(models, dict) or models.keys() != MODEL_KINDS.keys():
        raise ValueError(f"The model manifest must declare all four inference roles in {path}")
    filenames = set()
    for role, item in models.items():
        if not isinstance(item, dict) or item.get("kind") != MODEL_KINDS[role]:
            raise ValueError(f"Invalid {role} entry in {path}")
        name = item.get("path")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+\.pt", name):
            raise ValueError(f"Invalid model filename for {role} in {path}")
        if name.casefold() in filenames:
            raise ValueError(f"Duplicate model filename for {role} in {path}")
        filenames.add(name.casefold())
        size, digest = item.get("bytes"), item.get("sha256")
        if type(size) is not int or size < 1 or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"Invalid size or SHA-256 for {role} in {path}")
        classes = item.get("classes")
        if (not item.get("architecture")
                or not isinstance(classes, list) or not classes
                or not all(isinstance(label, str) and label for label in classes)
                or len(set(classes)) != len(classes)):
            raise ValueError(f"Invalid model metadata for {role} in {path}")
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


def install(archive, directory=MODEL_DIR, manifest_path=MANIFEST, *, archive_sha256=None):
    manifest = load_manifest(manifest_path)
    try:
        return verify(directory, manifest_path)
    except ValueError as installed_error:
        if not archive.is_file():
            raise ValueError(f"Missing model archive at {archive}. {installed_error}") from installed_error
    if archive_sha256 and sha256(archive) != archive_sha256:
        raise ValueError(f"Model archive SHA-256 mismatch for {archive}. Restore it from a clean checkout.")

    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as temporary:
        staging = Path(temporary)
        with zipfile.ZipFile(archive) as package:
            members = package.namelist()
            if len(members) != len(set(members)):
                raise ValueError("The archive contains duplicate member names")
            if json.loads(package.read("models.json")) != manifest:
                raise ValueError("The archive's manifest differs from this source release")
            for item in manifest["models"].values():
                name = item["path"]
                entry = package.getinfo(name)
                if entry.file_size != item["bytes"] or stat.S_ISLNK(entry.external_attr >> 16):
                    raise ValueError(f"Unexpected size or file type for {name}")
                with package.open(entry) as source, (staging / name).open("wb") as target:
                    shutil.copyfileobj(source, target)
        verify(staging, manifest_path)
        directory.mkdir(exist_ok=True)
        for item in manifest["models"].values():
            name = item["path"]
            (staging / name).replace(directory / name)
    return verify(directory, manifest_path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--install", type=Path, help="Install the matching inference-only ZIP")
    source.add_argument("--install-bundled", action="store_true", help="Install the inference ZIP from this checkout")
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    args = parser.parse_args()
    try:
        if args.install_bundled:
            models = install(BUNDLED_ARCHIVE, args.model_dir, args.manifest, archive_sha256=BUNDLED_SHA256)
        elif args.install:
            models = install(args.install, args.model_dir, args.manifest)
        else:
            models = verify(args.model_dir, args.manifest)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"{exc}\n")
    for role, path in models.items():
        print(f"Verified {role}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
