#!/usr/bin/env python3
"""Prepare the MIT Sohl Multi-Dish dataset for leak-resistant YOLO training."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image


def source_key(path: Path) -> str:
    name = path.stem
    if ".rf." in name:
        name = name.split(".rf.", 1)[0]
    return name


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=Path("data/raw/multidish"))
    parser.add_argument("--output", type=Path, default=Path("data/training/multidish"))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    source = args.input.resolve()
    output = args.output.resolve()
    images = source / "images"
    labels = source / "labels"
    if not images.is_dir() or not labels.is_dir():
        raise SystemExit(f"Missing downloaded image/label directories: {source}")

    groups: dict[str, list[Path]] = defaultdict(list)
    label_paths: dict[Path, Path] = {}
    corrupt: list[str] = []
    class_counts: Counter[int] = Counter()
    annotation_counts: Counter[str] = Counter()

    for image_path in sorted(images.glob("*.jpg")):
        label_path = labels / f"{image_path.stem}.txt"
        if not label_path.is_file():
            continue
        try:
            with Image.open(image_path) as image:
                image.verify()
        except Exception as exc:
            corrupt.append(f"{image_path.name}: {exc}")
            continue
        rows = [line.strip() for line in label_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        valid = 0
        for row in rows:
            fields = row.split()
            if len(fields) != 5:
                corrupt.append(f"{label_path.name}: malformed annotation")
                continue
            class_id = int(fields[0])
            x, y, width, height = map(float, fields[1:])
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and 0.0 < width <= 1.0 and 0.0 < height <= 1.0):
                corrupt.append(f"{label_path.name}: out-of-range box")
                continue
            class_counts[class_id] += 1
            valid += 1
        if valid == 0:
            annotation_counts["no_valid_annotations"] += 1
            continue
        groups[source_key(image_path)].append(image_path)
        label_paths[image_path] = label_path
        annotation_counts["images"] += 1

    keys = sorted(groups)
    random.Random(args.seed).shuffle(keys)
    train_count = int(round(len(keys) * 0.70))
    val_count = int(round(len(keys) * 0.15))
    train_keys = set(keys[:train_count])
    val_keys = set(keys[train_count:train_count + val_count])
    test_keys = set(keys[train_count + val_count:])

    for split in ("train", "val", "test"):
        (output / "images" / split).mkdir(parents=True, exist_ok=True)
        (output / "labels" / split).mkdir(parents=True, exist_ok=True)

    split_counts: dict[str, int] = {}
    for split, selected in (("train", train_keys), ("val", val_keys), ("test", test_keys)):
        for key in selected:
            for image_path in groups[key]:
                label_path = label_paths[image_path]
                shutil.copy2(image_path, output / "images" / split / image_path.name)
                shutil.copy2(label_path, output / "labels" / split / label_path.name)
        split_counts[split] = sum(
            1 for path in (output / "images" / split).glob("*") if path.is_file()
        )

    names = [
        "bread_or_Roti_naan", "curry_dish", "rice_dish", "dry_vegetable",
        "snack_item", "sweet_item", "accompaniment", "Dal_or_sambar",
        "drink", "eggs", "fish_dish", "fruits", "pasta", "salad",
        "soup", "south_indian_breakfast",
    ]
    yaml = (
        f"path: {output.as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        f"names:\n" + "".join(f"  {index}: {name}\n" for index, name in enumerate(names))
    )
    (output / "dataset.yaml").write_text(yaml, encoding="utf-8")

    manifest = {
        "dataset": "SohlHealth/sohl-multidish-yolo-dataset",
        "revision": "ef83f6636e5d9e0593aeaecae49ef05ef418693a",
        "license": "MIT",
        "source_images": sum(map(len, groups.values())),
        "source_groups": len(groups),
        "split_source_groups": {
            "train": len(train_keys),
            "val": len(val_keys),
            "test": len(test_keys),
        },
        "split_images": split_counts,
        "class_annotation_counts": {
            names[index]: count for index, count in sorted(class_counts.items())
        },
        "corrupt_or_invalid": corrupt,
        "seed": args.seed,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
