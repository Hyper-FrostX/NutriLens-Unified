#!/usr/bin/env python3
"""Merge verified SohlHealth labels into strict NutriAI canonical folders."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from collections import Counter
from pathlib import Path


SOURCE_TO_TARGET = {
    "aloo_gobi": "aloo_gobi",
    "bhindi_masala": "bhindi_masala",
    "biryani": "biryani",
    "butter_naan": "naan",
    "chapati": "roti_chapati",
    "chicken_curry": "chicken_curry",
    "chole": "chole_masala",
    "coconut_chutney": "coconut_chutney",
    "dhokla": "dhokla",
    "dum_aloo": "dum_aloo",
    "fish_curry": "fish_curry",
    "ghevar": "ghevar",
    "green_chutney": "green_chutney",
    "gulab_jamun": "gulab_jamun",
    "idli": "idli",
    "jalebi": "jalebi",
    "kaathi_rolls": "kaathi_rolls",
    "kebab": "kebab",
    "kheer": "kheer",
    "kulfi": "kulfi",
    "lassi": "lassi",
    "masala_dosa": "dosa",
    "modak": "modak",
    "momos": "momos",
    "mutton_curry": "mutton_curry",
    "paani_puri": "paani_puri",
    "pakode": "pakode",
    "palak_paneer": "palak_paneer",
    "pav_bhaji": "pav_bhaji",
    "pizza": "pizza_slice",
    "poha": "poha",
    "rajma_curry": "rajma_masala",
    "ras_malai": "ras_malai",
    "samosa": "samosa",
    "white_rice": "plain_rice",
}


def link_or_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        return
    try:
        os.link(source, destination)
    except (OSError, AttributeError):
        shutil.copy2(source, destination)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source",
        type=Path,
        default=Path("data/raw/huggingface_43"),
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=Path("data/raw/huggingface"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/raw/huggingface_expanded"),
    )
    args = parser.parse_args()

    source = args.source.resolve()
    baseline = args.baseline.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()

    for source_name, target in SOURCE_TO_TARGET.items():
        folder = source / source_name
        if not folder.is_dir():
            continue
        for index, image in enumerate(sorted(folder.glob("*"))):
            if image.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
                continue
            destination = output / target / f"SohlHealth__{source_name}_{index:06d}{image.suffix.lower()}"
            link_or_copy(image, destination)
            counts[target] += 1
            source_counts[source_name] += 1

    for target in {
        "aloo_gobi", "bhindi_masala", "chicken_curry", "chole_masala",
        "dosa", "fish_curry", "gulab_jamun", "idli", "kheer", "naan",
        "palak_paneer", "paneer_butter_masala", "pav_bhaji", "pizza_slice", "poha",
        "roti_chapati", "samosa",
    }:
        folder = baseline / target
        if not folder.is_dir():
            continue
        for index, image in enumerate(sorted(folder.glob("*"))):
            if image.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
                continue
            destination = output / target / f"Baseline__{target}_{index:06d}{image.suffix.lower()}"
            link_or_copy(image, destination)
            counts[target] += 1

    eligible = {label: count for label, count in counts.items() if count >= 100}
    manifest = {
        "dataset": "SohlHealth/enhanced-indian-food-classification + existing pinned baseline",
        "revision": "f2dd4e889747daaa49d95f74beb9b94b75a77161",
        "license": "CC-BY-4.0",
        "mapping_mode": "strict",
        "source_to_target": SOURCE_TO_TARGET,
        "excluded_source_labels": [
            "burger", "chai", "chole_bhature", "dal_makhani", "fried_rice",
            "lassi", "shahi_paneer",
        ],
        "class_distribution": dict(sorted(counts.items())),
        "eligible_at_100": dict(sorted(eligible.items())),
        "source_counts": dict(sorted(source_counts.items())),
        "baseline_retention_classes": sorted(
            label for label in eligible
            if (baseline / label).is_dir()
        ),
    }
    (output / "expanded_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
