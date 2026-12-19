"""Evaluate production extraction and analysis against annotated local label photos."""
import argparse
import hashlib
import json
import math
import platform
import re
import statistics
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter

from evaluate_label_ocr import normalized

ROOT = Path(__file__).resolve().parents[1]


def matches(expected, actual):
    expected = set(map(normalized, expected))
    actual = set(map(normalized, actual))
    return {"tp": len(expected & actual), "fp": len(actual - expected), "fn": len(expected - actual)}


def photo_set(truth, directory):
    names = [truth["image"], *truth.get("additional_images", [])]
    hashes = {truth["image"]: truth.get("sha256"), **truth.get("additional_sha256", {})}
    images = []
    for name in names:
        image = (directory / name).read_bytes()
        if hashes.get(name) and hashlib.sha256(image).hexdigest() != hashes[name]:
            raise ValueError(f"Photo does not match the documented revision: {name}")
        images.append(image)
    return images


def summarize(rows):
    durations = sorted(row["seconds"] for row in rows)
    summary = {
        "exact": sum(row["exact"] for row in rows),
        "expected": sum(len(row["target"]) for row in rows),
        "incorrect": sum(row["incorrect"] for row in rows),
        "wrong_basis": sum(row["wrong_basis"] for row in rows),
        "missing": sum(len(row["target"]) - row["exact"] - row["incorrect"] for row in rows),
        "median_seconds": statistics.median(durations),
        "p95_seconds": durations[math.ceil(len(durations) * 0.95) - 1],
        "outcomes": dict(Counter(row["outcome"] for row in rows)),
    }
    for field in ("ingredients", "allergens"):
        totals = Counter()
        for row in rows:
            totals.update(row.get(field, {}))
        if totals:
            summary[field] = dict(totals)
    for field in ("category_correct", "name_correct"):
        checks = [row[field] for row in rows if field in row]
        if checks:
            summary[field] = {"correct": sum(checks), "expected": len(checks)}
    for field in ("serving_size_correct", "barcode_decoded", "barcode_matched"):
        checks = [row[field] for row in rows if field in row]
        if checks:
            summary[field] = {"correct": sum(checks), "expected": len(checks)}
    accepted = summary["exact"] + summary["incorrect"]
    summary["exact_recall"] = summary["exact"] / summary["expected"] if summary["expected"] else None
    summary["accepted_precision"] = summary["exact"] / accepted if accepted else None
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", type=Path, default=ROOT / "backend")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeat", type=int, default=1, help="Repeat each case and compare extracted results")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    if args.output.exists():
        parser.error("Choose a new output path for this benchmark run.")
    manifest_bytes = args.manifest.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8-sig"))
    if not manifest:
        parser.error("The manifest must contain at least one case")

    from sqlalchemy.orm import Session

    sys.path.insert(0, str(args.backend.resolve()))
    from app.database import Base, build_engine
    from app.repositories.product_repository import ProductRepository
    from app.schemas.catalog import canonical_gtin
    from app.schemas.product_analysis import ProductAnalysisInput
    from app.services.label_extraction import merge_image_data, validate_extraction
    from app.services.label_ocr import (
        OCR_IMAGE_BUDGET,
        OCR_PASS_TIMEOUT,
        OCR_SCAN_BUDGET,
        OCRPassTimeout,
        extract_image_data,
    )
    from app.services.product_analysis import analyze_product
    from app.services.product_import import seed_reference_products

    engine = build_engine("sqlite+pysqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            seed_reference_products(session)
            products = ProductRepository.list_with_nutrients(session)
    finally:
        engine.dispose()

    def scan(truth, images):
        start = perf_counter()
        error = None
        timed_out = []
        try:
            extracted = []
            for index, image in enumerate(images, 1):
                try:
                    data = extract_image_data(image, scan_deadline=start + OCR_SCAN_BUDGET)
                except OCRPassTimeout:
                    timed_out.append(index)
                    continue
                extracted.append((index, data))
            if not extracted:
                raise OCRPassTimeout("No photo completed within the OCR budget.")
            result = merge_image_data(extracted)
            elapsed = perf_counter() - start
            label = result["parsed_label"]
            outcome, validation = validate_extraction(label, result)
            data = ProductAnalysisInput.model_validate({
                **label, "label_text": result["ocr_text"], "extraction_metadata": {
                    "validation": validation, "processing": result["processing"],
                },
            })
            report = analyze_product(data, stored_products=products)
        except Exception as exc:  # noqa: BLE001 - failed scans remain in the benchmark denominator.
            elapsed = perf_counter() - start
            error = f"{type(exc).__name__}: {exc}"
            result, label, report, outcome = {}, {}, {}, "error"

        observed = {
            key: [item["value"], item["unit"]]
            for key, item in label.get("nutrients", {}).items() if item["value"] is not None
        }
        target = truth.get("nutrients", {})
        basis = label.get("basis")
        score = report.get("nutrition", {}).get("health_score", {})
        product = report.get("product", {})
        row = {
            "image": truth["image"], "photos": len(images), "seconds": round(elapsed, 3),
            "basis": basis, "outcome": outcome, "observed": observed, "target": target,
            "ocr_text": result.get("ocr_text"), "conflicts": label.get("conflicts", []),
            "exact": sum(observed.get(key) == value and basis == truth.get("basis") for key, value in target.items()),
            "incorrect": sum(key in observed and (
                observed[key] != value or basis != truth.get("basis")
            ) for key, value in target.items()),
            "wrong_basis": sum(key in observed and basis != truth.get("basis") for key in target),
            "score": score.get("score"), "score_interval": score.get("score_interval"),
            "analysis_seconds": round(perf_counter() - start, 3),
            "ocr_budget_reached": bool(timed_out or result.get("processing", {}).get("time_budget_reached")),
            "timeout_photos": timed_out,
        }
        if error:
            row["error"] = error
        if "ingredients" in truth:
            row["ingredients"] = matches(truth["ingredients"], label.get("ingredients") or [])
        if "category" in truth:
            row["category"] = product.get("category") or report.get("alternatives", {}).get("category")
            row["category_correct"] = row["category"] == truth["category"]
        if "product" in truth:
            row["name"] = product.get("name") or label.get("product_name", {}).get("value")
            row["name_correct"] = normalized(row["name"] or "") == normalized(truth["product"])
        if "serving_size_text" in truth:
            row["serving_size_correct"] = normalized(label.get("serving_size_text") or "") == normalized(truth["serving_size_text"])
        if "barcode" in truth:
            annotated_gtin = canonical_gtin(truth["barcode"])
            if not annotated_gtin:
                raise ValueError(f"Invalid annotated GTIN for {truth['image']}")
            row["barcode_decoded"] = any(canonical_gtin(code["value"]) == annotated_gtin for code in label.get("barcodes", []))
            row["barcode_matched"] = row["barcode_decoded"] and product.get("barcode_status") == "verified_match"
        if "allergens" in truth:
            findings = report.get("allergen_analysis", {})
            found = [
                item["allergen"] for item in [
                    *findings.get("ingredient_matches", []),
                    *(match for section in ("declared_allergens", "may_contain", "cross_contact")
                      for match in findings.get(section, {}).get("matches", [])),
                ]
            ]
            row["allergens"] = matches(truth["allergens"], found)
            row["allergens_observed"] = sorted(set(found))
        return row

    rows = []
    repeatable = 0
    photo_hashes = {}
    groups = set()
    for truth in manifest:
        images = photo_set(truth, args.photos)
        names = [truth["image"], *truth.get("additional_images", [])]
        photo_hashes.update((name, hashlib.sha256(image).hexdigest()) for name, image in zip(names, images, strict=True))
        source_group = re.search(r"/products/(\d+/\d+/\d+/\d+)/", truth.get("source", ""))
        groups.add(truth.get("product_id") or (source_group[1] if source_group else truth["image"]))
        runs = [scan(truth, images) for _ in range(args.repeat)]
        repeated = all(
            {key: value for key, value in run.items() if key not in {"seconds", "analysis_seconds"}}
            == {key: value for key, value in runs[0].items() if key not in {"seconds", "analysis_seconds"}}
            for run in runs
        )
        repeatable += repeated and runs[0]["outcome"] != "error"
        rows.extend(runs)
        for row in runs:
            print(row["image"], row["exact"], "/", len(row["target"]), row["seconds"], row["outcome"], flush=True)

    with args.output.open("x", encoding="utf-8") as output:
        json.dump({
            **summarize(rows),
            "unique_products": len(groups),
            "unique_photographs": len(set(photo_hashes.values())),
            "scan_cases": len(manifest),
            "first_observations": summarize(rows[::args.repeat]),
            "first_scan_seconds": rows[0]["seconds"],
            "repeat_scans": summarize([row for index, row in enumerate(rows) if index % args.repeat])
            if args.repeat > 1 else None,
            "environment": {"platform": platform.platform(), "python": sys.version,
                            "ocr_photo_budget": OCR_IMAGE_BUDGET, "ocr_pass_timeout": OCR_PASS_TIMEOUT},
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "photo_sha256": photo_hashes,
            **({"repeatable": {"identical": repeatable, "cases": len(manifest), "runs_per_case": args.repeat}}
               if args.repeat > 1 else {}),
            "samples": rows,
        }, output, indent=2)


if __name__ == "__main__":
    main()
