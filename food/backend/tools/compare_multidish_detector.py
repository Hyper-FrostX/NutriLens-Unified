"""Compare existing food-region proposals to a dedicated detector on YOLO test labels."""

import argparse
import json
from pathlib import Path
import sys

import torch
from ultralytics import YOLO

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from detection import Detection, FoodDetector, _iou, estimate_plate
from imaging import prepare, read_image


def score(predictions, truth):
    matched = set()
    duplicates = 0
    overlap = 0.0
    for prediction in sorted(predictions, key=lambda item: item.confidence, reverse=True):
        candidates = sorted(
            ((_iou(prediction, box), index) for index, box in enumerate(truth)), reverse=True
        )
        available = [(iou, index) for iou, index in candidates if iou >= 0.5 and index not in matched]
        if available:
            iou, index = available[0]
            matched.add(index)
            overlap += iou
        elif candidates and candidates[0][0] >= 0.5:
            duplicates += 1
    return len(matched), duplicates, overlap


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(2)
    baseline = FoodDetector(food_region=False)
    baseline._model = YOLO(str(args.baseline))
    candidate = FoodDetector(food_region=True)
    candidate._model = YOLO(str(args.candidate))
    counts = {
        name: dict(predictions=0, matched=0, duplicates=0, iou_sum=0.0, mixed_recovered=0)
        for name in ("existing_pipeline", "dedicated_plus_segmenter")
    }
    num_truth = mixed = 0
    image_paths = sorted((args.data / "images/test").glob("*.jpg"))
    if not image_paths:
        raise ValueError("No test images")
    for path in image_paths:
        prepared = prepare(read_image(path.read_bytes()))
        plate = estimate_plate(prepared)
        width, height = prepared.image.size
        truth = []
        for row in (args.data / "labels/test" / path.with_suffix(".txt").name).read_text().splitlines():
            _, x, y, w, h = map(float, row.split())
            truth.append(Detection(
                (round((x - w / 2) * width), round((y - h / 2) * height),
                 round(w * width), round(h * height)), "food", 1.0
            ))
        num_truth += len(truth)
        mixed += len(truth) >= 2
        proposals = {
            "existing_pipeline": baseline.detect(prepared, plate),
            "dedicated_plus_segmenter": candidate.detect(prepared, plate),
        }
        for name, predictions in proposals.items():
            matched, duplicates, iou_sum = score(predictions, truth)
            counters = counts[name]
            counters["predictions"] += len(predictions)
            counters["matched"] += matched
            counters["duplicates"] += duplicates
            counters["iou_sum"] += iou_sum
            counters["mixed_recovered"] += len(truth) >= 2 and matched >= 2
    for metrics in counts.values():
        metrics["missed_regions"] = num_truth - metrics["matched"]
        metrics["recall_at_iou_50"] = metrics["matched"] / num_truth
        metrics["precision_at_iou_50"] = metrics["matched"] / max(1, metrics["predictions"])
        metrics["mean_matched_iou"] = metrics.pop("iou_sum") / max(1, metrics["matched"])
    report = dict(images=len(image_paths), annotated_regions=num_truth, mixed_images=mixed, models=counts)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
