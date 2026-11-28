#!/usr/bin/env python3
"""Materialize all 43 source classes from the licensed SohlHealth dataset."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from datasets import load_dataset
from PIL import Image


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="SohlHealth/enhanced-indian-food-classification")
    parser.add_argument("--revision", default="f2dd4e889747daaa49d95f74beb9b94b75a77161")
    parser.add_argument("--output", type=Path, default=Path("data/raw/huggingface_43"))
    args = parser.parse_args()

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    dataset = load_dataset(args.dataset, revision=args.revision)
    counts: Counter[str] = Counter()
    corrupt: list[str] = []
    hashes: dict[str, str] = {}
    split_counts: dict[str, dict[str, int]] = {}

    for split_name, split in dataset.items():
        split_counts[split_name] = {}
        for index, row in enumerate(split):
            label_value = row["label"]
            feature_names = getattr(split.features["label"], "names", None)
            label = (
                feature_names[label_value]
                if isinstance(label_value, int) and feature_names
                else str(label_value)
            )
            image = row["image"]
            if not isinstance(image, Image.Image):
                try:
                    image = Image.fromarray(image)
                except Exception as exc:
                    corrupt.append(f"{split_name}/{index}: {exc}")
                    continue
            folder = output / label
            folder.mkdir(parents=True, exist_ok=True)
            destination = folder / f"SohlHealth__{split_name}_{index:06d}.jpg"
            try:
                image.convert("RGB").save(destination, format="JPEG", quality=92)
            except Exception as exc:
                corrupt.append(f"{split_name}/{index}: {exc}")
                continue
            digest = sha256(destination)
            prior = hashes.get(digest)
            if prior is not None:
                destination.unlink(missing_ok=True)
                corrupt.append(f"{split_name}/{index}: duplicate of {prior}")
                continue
            hashes[digest] = str(destination)
            counts[label] += 1
            split_counts[split_name][label] = split_counts[split_name].get(label, 0) + 1

    manifest = {
        "dataset": args.dataset,
        "revision": args.revision,
        "license": "CC-BY-4.0",
        "output": str(output),
        "source_rows": sum(len(split) for split in dataset.values()),
        "usable_images": sum(counts.values()),
        "classes": len(counts),
        "class_distribution": dict(sorted(counts.items())),
        "split_distribution": split_counts,
        "corrupt_or_duplicate": corrupt,
        "training_holdout": "Create grouped train/validation/test after duplicate audit.",
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
