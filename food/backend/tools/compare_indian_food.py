"""Compare classifier retention on images held out by both training runs."""

import argparse
from collections import Counter, defaultdict
from functools import cache
import json
from pathlib import Path
import sys

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import classify
from evaluation_hash_cache import cached_hash_function


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--baseline-data", type=Path, required=True)
    parser.add_argument("--expanded", type=Path, required=True)
    parser.add_argument("--expanded-data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = parser.parse_args()
    baseline, expanded = [
        torch.load(path, map_location="cpu", weights_only=True)
        for path in (args.baseline, args.expanded)
    ]
    baseline_classes, expanded_classes = baseline["classes"], expanded["classes"]
    if not set(baseline_classes) <= set(expanded_classes):
        raise ValueError("Expanded model does not include every baseline class")
    hash_image = cache(cached_hash_function())
    partitions = []
    for root, payload in ((args.baseline_data, baseline), (args.expanded_data, expanded)):
        rows, classes = classify._discover_dataset(root, allowed_classes=payload["classes"])
        if classes != payload["classes"]:
            raise ValueError(f"Dataset class order differs from checkpoint for {root}")
        seed = payload["training_config"]["seed"]
        split = classify._near_duplicate_split(rows, seed=seed, hash_image=hash_image)
        expected = payload["split"]
        for key, partition in zip(("train_images", "validation_images", "test_images"), split):
            if len(partition) != expected[key]:
                raise ValueError(f"{root} does not reproduce recorded {key}")
        partitions.append(split)

    exposed = defaultdict(set)
    for train, validation, _, _ in partitions:
        for path, _ in train + validation:
            value = hash_image(path)
            for band in range(4):
                exposed[band, (value >> (16 * band)) & 0xFFFF].add(value)
    shared_rows = []
    for path, label in partitions[1][2]:
        name = expanded_classes[label]
        if name not in baseline_classes:
            continue
        value = hash_image(path)
        candidates = set().union(*(
            exposed.get((band, (value >> (16 * band)) & 0xFFFF), ())
            for band in range(4)
        ))
        if all((value ^ other).bit_count() > 3 for other in candidates):
            shared_rows.append((path, name))
    if not shared_rows:
        raise ValueError("No jointly held-out examples for the original classes")

    device = classify._device(args.device)
    report = {
        "selection": "Expanded test items from original classes, excluding dHash matches within "
                     "three bits of either model's training or validation examples",
        "class_support": dict.fromkeys(baseline_classes, 0) | dict(Counter(name for _, name in shared_rows)),
        "models": {},
    }
    correctness = {}
    expected_paths = [str(path) for path, _ in shared_rows]
    for model_name, payload in (("baseline", baseline), ("expanded", expanded)):
        classes = payload["classes"]
        model = classify._build_backbone(
            len(classes), pretrained=False, architecture=payload["architecture"]
        ).to(device)
        model.load_state_dict(payload["state_dict"])
        logits, targets, paths = classify._collect_logits(
            model, [(path, classes.index(name)) for path, name in shared_rows],
            8, device, payload["input_resolution"],
        )
        if paths != expected_paths:
            raise ValueError("Both models must score the same ordered held-out images")
        correctness[model_name] = logits.argmax(axis=1) == targets
        metrics = classify._detailed_metrics(logits, targets, paths, classes)
        report["models"][model_name] = {
            "top1_accuracy": metrics["top1_accuracy"],
            "top3_accuracy": metrics["top3_accuracy"],
            "original_class_macro_f1": float(np.mean([
                metrics["per_class"][name]["f1"] for name in baseline_classes
            ])),
            "per_class": {name: metrics["per_class"][name] for name in baseline_classes},
        }
    old, new = correctness["baseline"], correctness["expanded"]
    report["paired_top1"] = {
        "both_correct": int((old & new).sum()),
        "baseline_only_correct": int((old & ~new).sum()),
        "expanded_only_correct": int((~old & new).sum()),
        "both_incorrect": int((~old & ~new).sum()),
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
