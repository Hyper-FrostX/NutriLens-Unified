"""Evaluate production extraction and analysis against annotated local label photos."""
import argparse
import json
import statistics
import sys
from pathlib import Path
from time import perf_counter

from evaluate_label_ocr import normalized

ROOT = Path(__file__).resolve().parents[1]


def matches(expected, actual):
    expected = set(map(normalized, expected))
    actual = set(map(normalized, actual))
    return {"tp": len(expected & actual), "fp": len(actual - expected), "fn": len(expected - actual)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", type=Path, default=ROOT / "backend")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.backend.resolve()))
    from app.schemas.product_analysis import ProductAnalysisInput
    from app.services.label_extraction import validate_extraction
    from app.services.label_ocr import extract_image_data
    from app.services.product_analysis import analyze_product

    rows = []
    for truth in json.loads(args.manifest.read_text(encoding="utf-8")):
        image = (args.photos / truth["image"]).read_bytes()
        start = perf_counter()
        result = extract_image_data(image)
        elapsed = perf_counter() - start
        label = result["parsed_label"]
        _, validation = validate_extraction(label, result)
        data = ProductAnalysisInput.model_validate({
            **label, "label_text": result["ocr_text"], "extraction_metadata": {
                "validation": validation, "processing": result["processing"],
            },
        })
        report = analyze_product(data)
        observed = {
            key: [item["value"], item["unit"]]
            for key, item in label["nutrients"].items() if item["value"] is not None
        }
        target = truth.get("nutrients", {})
        row = {
            "image": truth["image"], "seconds": round(elapsed, 3), "basis": label["basis"],
            "observed": observed, "target": target, "ocr_text": result["ocr_text"],
            "exact": sum(observed.get(key) == value and label["basis"] == truth.get("basis")
                         for key, value in target.items()),
            "incorrect": sum(key in observed and (
                observed[key] != value or label["basis"] != truth.get("basis")
            ) for key, value in target.items()),
            "score": report["nutrition"]["health_score"]["score"],
            "score_interval": report["nutrition"]["health_score"].get("score_interval"),
        }
        if "ingredients" in truth:
            row["ingredients"] = matches(truth["ingredients"], label["ingredients"] or [])
        if "category" in truth:
            row["category_correct"] = report["alternatives"].get("category") == truth["category"]
        if "allergens" in truth:
            findings = report["allergen_analysis"]
            found = [
                item["allergen"] for item in [
                    *findings["ingredient_matches"],
                    *(match for section in ("declared_allergens", "may_contain", "cross_contact")
                      for match in findings.get(section, {}).get("matches", [])),
                ]
            ]
            row["allergens"] = matches(truth["allergens"], found)
        rows.append(row)
        print(row["image"], row["exact"], "/", len(target), row["seconds"], flush=True)

    args.output.write_text(json.dumps({
        "exact": sum(row["exact"] for row in rows),
        "expected": sum(len(row["target"]) for row in rows),
        "median_seconds": statistics.median(row["seconds"] for row in rows),
        "samples": rows,
    }, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
