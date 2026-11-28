#!/usr/bin/env python3
"""Train, compare, and evaluate local Indian-food classifier candidates.

The script uses only the explicitly mapped ImageFolder classes produced by
``download_hf_dataset.py``. Candidate selection uses validation macro-F1 and
top-1 only; the held-out test partition is touched once, after selection.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import logging
import shutil
import sys
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import classify
from config import MODEL_DIR
from device import release_cuda_memory, runtime_status

log = logging.getLogger("nutriai.train_indian_food")

TARGET_CLASSES = (
    "aloo_gobi",
    "bhindi_masala",
    "butter_chicken",
    "chicken_curry",
    "chole_masala",
    "dal_tadka",
    "dosa",
    "fish_curry",
    "french_fries",
    "grilled_chicken",
    "gulab_jamun",
    "idli",
    "kheer",
    "mixed_veg_curry",
    "naan",
    "palak_paneer",
    "paneer_butter_masala",
    "pasta_red_sauce",
    "pav_bhaji",
    "pizza_slice",
    "poha",
    "poori",
    "roti_chapati",
    "samosa",
)

LICENSES = {
    "cc0-1.0",
    "cc-by-4.0",
    "cc-by-3.0",
    "cc-by-sa-4.0",
}


class NvidiaSmiSampler:
    def __init__(self) -> None:
        self.samples: list[dict[str, int]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _sample(self) -> None:
        while not self._stop.is_set():
            try:
                output = subprocess.run(
                    [
                        "nvidia-smi",
                        "--query-gpu=utilization.gpu,memory.used",
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=4,
                    check=True,
                ).stdout.splitlines()[0]
                utilization, memory = (int(value.strip()) for value in output.split(",", 1))
                self.samples.append(
                    {"utilization_percent": utilization, "memory_used_mib": memory}
                )
            except (OSError, subprocess.SubprocessError, ValueError, IndexError):
                pass
            self._stop.wait(2.0)

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        self._thread.join(timeout=5)
        if not self.samples:
            return {"available": False, "reason": "nvidia-smi telemetry unavailable"}
        return {
            "available": True,
            "samples": len(self.samples),
            "mean_utilization_percent": round(
                sum(sample["utilization_percent"] for sample in self.samples)
                / len(self.samples),
                2,
            ),
            "peak_utilization_percent": max(
                sample["utilization_percent"] for sample in self.samples
            ),
            "peak_memory_used_mib": max(
                sample["memory_used_mib"] for sample in self.samples
            ),
        }


def _read_manifest(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SystemExit(
            f"Dataset manifest is missing: {path}. Run tools/download_hf_dataset.py first."
        )
    manifest = json.loads(path.read_text(encoding="utf-8"))
    sources = manifest.get("sources") or {}
    if not sources and manifest.get("license") and manifest.get("revision"):
        sources = {
            str(manifest.get("dataset") or "expanded-dataset"): {
                "license": manifest["license"].lower(),
                "revision": manifest["revision"],
            }
        }
        manifest["sources"] = sources
    if not sources:
        raise SystemExit(f"No dataset sources are recorded in {path}")
    unverified = []
    for repo, source in sources.items():
        license_name = str(source.get("license") or "unknown").lower()
        if license_name not in LICENSES:
            unverified.append(f"{repo}: {license_name}")
        if not source.get("revision"):
            unverified.append(f"{repo}: missing immutable revision")
    if unverified:
        raise SystemExit(
            "Refusing to train from sources without verified compatible licenses "
            "and immutable revisions:\n  " + "\n  ".join(unverified)
        )
    return manifest


def _eligible_classes(
    data_dir: Path,
    minimum_images: int,
    *,
    classes: tuple[str, ...] | list[str] | None = None,
) -> tuple[list[str], dict[str, int]]:
    counts: dict[str, int] = {}
    selected = tuple(classes) if classes is not None else TARGET_CLASSES
    for label in selected:
        folder = data_dir / label
        if folder.is_dir():
            counts[label] = sum(
                1
                for path in folder.rglob("*")
                if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
            )
    eligible = [label for label, count in counts.items() if count >= minimum_images]
    return eligible, counts


def _verified_pretrained_weights(architecture: str) -> dict[str, str]:
    import torch
    from torchvision.models import (
        EfficientNet_B0_Weights,
        MobileNet_V3_Large_Weights,
    )

    weight_enum = {
        "efficientnet_b0": EfficientNet_B0_Weights.DEFAULT,
        "mobilenet_v3_large": MobileNet_V3_Large_Weights.DEFAULT,
    }[architecture]
    url = weight_enum.url
    # TorchVision checks the URL hash prefix during download. Re-open the cached
    # artifact and record a full digest in the trained checkpoint provenance.
    state = weight_enum.get_state_dict(progress=True, check_hash=True)
    del state
    weight_path = Path(torch.hub.get_dir()) / "checkpoints" / url.rsplit("/", 1)[-1]
    digest = hashlib.sha256()
    with weight_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    sha256 = digest.hexdigest()
    short_hash = weight_path.stem.rsplit("-", 1)[-1]
    if len(short_hash) >= 8 and not sha256.startswith(short_hash):
        raise RuntimeError(f"Cached TorchVision pretrained weight hash mismatch: {weight_path}")
    return {
        "source": "official TorchVision ImageNet-1K weights",
        "architecture": architecture,
        "url": url,
        "sha256": sha256,
        "license_note": (
            "The weights are distributed through TorchVision; ImageNet-1K dataset terms "
            "apply to the pretraining source. Review those terms before redistribution."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=BACKEND_DIR / "data" / "raw" / "huggingface")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=BACKEND_DIR / "data" / "raw" / "huggingface_manifest.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=BACKEND_DIR / "data" / "training" / "indian_food",
    )
    parser.add_argument("--checkpoint", type=Path, default=MODEL_DIR / "efficientnet_v1.pt")
    parser.add_argument("--minimum-images", type=int, default=30)
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--patience", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--resolution", type=int, default=224)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", choices=("cuda", "cpu"), default=None)
    parser.add_argument(
        "--classes-file",
        type=Path,
        default=None,
        help="Optional JSON/text file with one class name per line.",
    )
    parser.add_argument(
        "--architectures",
        default="efficientnet_b0,mobilenet_v3_large",
        help="Comma-separated architectures to compare.",
    )
    parser.add_argument(
        "--resume-from",
        type=Path,
        default=None,
        help="Resumable training state saved by classify.train.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace this tool's candidate/report/checkpoint outputs after confirming the path.",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
    )

    manifest = _read_manifest(args.manifest)
    selected_classes: list[str] | None = None
    if args.classes_file:
        if args.classes_file.suffix.lower() == ".json":
            payload = json.loads(args.classes_file.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                selected_classes = list(payload.get("classes") or payload.get("eligible_at_100") or [])
            else:
                selected_classes = list(payload)
        else:
            selected_classes = [
                line.strip()
                for line in args.classes_file.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]
    eligible, class_counts = _eligible_classes(
        args.data,
        args.minimum_images,
        classes=selected_classes,
    )
    unsupported = {
        label: class_counts.get(label, 0)
        for label in (selected_classes or list(TARGET_CLASSES))
        if label not in eligible
    }
    print(
        json.dumps(
            {
                "dataset": str(args.data),
                "license_and_revision": {
                    repo: {
                        "license": source["license"],
                        "revision": source["revision"],
                    }
                    for repo, source in manifest["sources"].items()
                },
                "class_counts": class_counts,
                "eligible_classes": eligible,
                "unsupported_or_insufficient": unsupported,
                "images": sum(class_counts[label] for label in eligible),
                "minimum_images_per_class": args.minimum_images,
            },
            indent=2,
        )
    )
    if len(eligible) < 2:
        raise SystemExit("At least two target classes need sufficient compatible training images.")
    if args.dry_run:
        return 0

    owned_outputs = [
        args.output / "efficientnet_b0.pt",
        args.output / "mobilenet_v3_large.pt",
        args.output / "training_report.json",
        args.output / f"{args.checkpoint.stem}_evaluation.json",
        args.output / f"{args.checkpoint.stem}_confusion_matrix.csv",
        args.output / f"{args.checkpoint.stem}_misclassified.json",
        args.checkpoint,
    ]
    existing = [path for path in owned_outputs if path.exists()]
    if existing and not args.overwrite:
        raise SystemExit(
            "Refusing to overwrite existing files; use --overwrite only if these are prior "
            "outputs from this training tool:\n  " + "\n  ".join(map(str, existing))
        )

    args.output.mkdir(parents=True, exist_ok=True)
    dataset_info = {
        "manifest": str(args.manifest),
        "sources": {
            repo: {
                "license": source["license"],
                "revision": source["revision"],
                "files": source.get("files", []),
            }
            for repo, source in manifest["sources"].items()
        },
        "mapping_mode": manifest.get("mapping_mode"),
        "images_per_class": {label: class_counts[label] for label in eligible},
        "excluded_classes": unsupported,
    }

    if args.resume_from:
        import torch

        saved = torch.load(args.resume_from, map_location="cpu", weights_only=False)
        saved_data = saved["dataset_info"]
        if saved["classes"] != sorted(eligible) or saved_data["images_per_class"] != dataset_info["images_per_class"]:
            raise SystemExit("Dataset class order or image counts differ from the resume checkpoint.")
        if saved_data["sources"] != dataset_info["sources"]:
            raise SystemExit("Dataset source metadata differs from the resume checkpoint.")
        del saved

    runtime = runtime_status()
    log.info("Runtime: %s", runtime)
    candidates: list[dict[str, Any]] = []
    gpu_sampler = NvidiaSmiSampler()
    gpu_sampler.start()
    try:
        architectures = [
            item.strip()
            for item in args.architectures.split(",")
            if item.strip()
        ]
        for architecture in architectures:
            candidate_path = args.output / f"{architecture}.pt"
            started = time.perf_counter()
            candidate_dataset_info = dict(dataset_info)
            candidate_dataset_info["pretrained_initialization"] = (
                saved_data["pretrained_initialization"] if args.resume_from
                else _verified_pretrained_weights(architecture)
            )
            result = classify.train(
                args.data,
                architecture=architecture,
                classes=eligible,
                input_resolution=args.resolution,
                seed=args.seed,
                checkpoint_path=candidate_path,
                dataset_info=candidate_dataset_info,
                evaluate_test=False,
                epochs=args.epochs,
                batch_size=args.batch_size,
                patience=args.patience,
                device=args.device,
                workers=args.workers,
                ema_decay=0.995,
                resume_from=str(args.resume_from) if args.resume_from else None,
            )
            result["training_seconds"] = round(time.perf_counter() - started, 2)
            candidates.append(result)
            log.info(
                "%s validation: top1=%s macro_f1=%s seconds=%s",
                architecture,
                result["val_top1"],
                result["val_macro_f1"],
                result["training_seconds"],
            )
            gc.collect()
            release_cuda_memory()
    finally:
        gpu_usage = gpu_sampler.stop()

    winner = max(candidates, key=lambda row: (row["val_macro_f1"], row["val_top1"]))
    args.checkpoint.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(winner["checkpoint"], args.checkpoint)
    evaluation = classify.evaluate_checkpoint(
        args.checkpoint,
        args.data,
        args.output,
        batch_size=max(1, args.batch_size),
        device=args.device,
        seed=args.seed,
    )
    result = {
        "selected_architecture": winner["recipe"]["architecture"],
        "checkpoint": str(args.checkpoint),
        "candidate_validation": [
            {
                "architecture": candidate["recipe"]["architecture"],
                "val_top1": candidate["val_top1"],
                "val_macro_f1": candidate["val_macro_f1"],
                "training_seconds": candidate["training_seconds"],
                "epochs_run": candidate["epochs_run"],
            }
            for candidate in candidates
        ],
        "evaluation": evaluation,
        "runtime": runtime_status(),
        "gpu_usage": gpu_usage,
        "configuration": {
            "seed": args.seed,
            "epochs": args.epochs,
            "patience": args.patience,
            "batch_size": args.batch_size,
            "resolution": args.resolution,
            "class_counts": class_counts,
            "classes": eligible,
        },
    }
    report_path = args.output / "training_report.json"
    report_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"\nWrote training report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
