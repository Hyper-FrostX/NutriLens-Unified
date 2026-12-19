"""Compare OCR revisions on the same local images and transcribed labels."""

import argparse
import json
import math
import re
import statistics
import sys
from collections import Counter
from io import BytesIO
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
CONTROL_TEXT = """CRUNCHY WHEAT BISCUITS
INGREDIENTS: Wheat flour, sugar, palm oil, milk solids, salt, emulsifier (INS 322).
ALLERGENS: CONTAINS WHEAT AND MILK.
NUTRITION INFORMATION (PER 100 g)
Energy 480 kcal
Protein 6 g
Carbohydrate 68 g
Total Sugars 28 g
Added Sugars 25 g
Total Fat 20 g
Saturated Fat 11 g
Trans Fat 0 g
Sodium 820 mg
Net weight 100 g | Batch LL001 | Synthetic test label"""
CONTROL_NUTRIENTS = {
    "energy_kcal": (480, "kcal"), "protein_g": (6, "g"), "carbohydrates_g": (68, "g"),
    "sugar_g": (28, "g"), "added_sugar_g": (25, "g"), "total_fat_g": (20, "g"),
    "saturated_fat_g": (11, "g"), "trans_fat_g": (0, "g"), "sodium_mg": (820, "mg"),
}
CONTROL_INGREDIENTS = ("wheat flour", "sugar", "palm oil", "milk solids", "salt", "emulsifier (ins 322)")
# The first printed amount column on the left-hand panel is headed "Cereal".
# The adjoining percentages and the "with 1/2 cup skim milk" column are excluded.
CEREAL_NUTRIENTS = {
    "energy_kcal": (190, "kcal"), "total_fat_g": (1, "g"), "saturated_fat_g": (0, "g"),
    "trans_fat_g": (0, "g"), "cholesterol_mg": (0, "mg"), "sodium_mg": (210, "mg"),
    "carbohydrates_g": (46, "g"), "fiber_g": (7, "g"), "sugar_g": (18, "g"), "protein_g": (5, "g"),
}


def pixels(image, **options):
    buffer = BytesIO()
    image.save(buffer, format=options.pop("format", "PNG"), **options)
    return buffer.getvalue()


def holdout_samples(directory):
    annotations = ROOT / "tests/fixtures/label-ocr-holdout.json"
    for entry in json.loads(annotations.read_text(encoding="utf-8")):
        image = directory / entry["image"]
        yield image.stem, image.read_bytes(), (
            entry.get("basis"), entry.get("nutrients", {}), entry.get("ingredients"), entry.get("product"), None,
        )


def samples(cereal):
    control = ROOT / "tests/fixtures/packaged-label.png"
    baseline = ("per_100g", CONTROL_NUTRIENTS, CONTROL_INGREDIENTS, "Crunchy Wheat Biscuits", CONTROL_TEXT)
    yield "control", control.read_bytes(), baseline
    with Image.open(control) as source:
        for angle in (90, 180, 270):
            yield f"control_rotation_{angle}", pixels(source.rotate(angle, expand=True)), baseline
        exif = Image.Exif()
        exif[274] = 6
        yield "control_exif", pixels(source.rotate(90, expand=True), format="JPEG", exif=exif), baseline
        reduced = source.copy()
        reduced.thumbnail((640, 640))
        yield "control_jpeg_reduced", pixels(reduced, format="JPEG", quality=55), baseline
        yield "control_blur_dim", pixels(ImageEnhance.Brightness(source.filter(ImageFilter.GaussianBlur(2))).enhance(.38)), baseline
        yield "control_ingredients", pixels(source.crop((45, 132, 1240, 247))), (None, {}, CONTROL_INGREDIENTS, None, None)
        yield "control_panel", pixels(source.crop((40, 255, 930, 735))), ("per_100g", CONTROL_NUTRIENTS, None, None, None)
    if cereal:
        with Image.open(cereal) as source:
            # Four manually located corners of the same left panel, clockwise in
            # the photo. Rectification keeps the nutrient values in the source.
            isolated = source.transform(
                (255, 388), Image.Transform.QUAD, (150, 28, 77, 384, 289, 407, 335, 58),
                resample=Image.Resampling.BICUBIC,
            )
            yield "cereal_panel", pixels(isolated), ("per_serving", CEREAL_NUTRIENTS, None, None, None)
            yield "cereal_both_panels", cereal.read_bytes(), None
    yield "non_label_thali", (ROOT / "food/frontend/samples/thali.jpg").read_bytes(), (None, {}, None, None, None)


def normalized(text):
    return " ".join(re.findall(r"\w+(?:\.\d+)?", text.casefold()))


def error_rate(expected, observed):
    row = list(range(len(observed) + 1))
    for index, token in enumerate(expected, 1):
        previous, row = row, [index]
        for offset, other in enumerate(observed, 1):
            row.append(min(row[-1] + 1, previous[offset] + 1, previous[offset - 1] + (token != other)))
    return round(row[-1] / len(expected), 4)


def evaluate(name, result, expected, latency, validator):
    parsed = result["parsed_label"]
    entries = parsed["nutrients"]
    count = sum(item["value"] is not None for item in entries.values())
    if validator:
        outcome, _ = validator(parsed, result)
    else:
        outcome = (
            "successful" if count >= 7 and parsed["basis"] and parsed["ingredients"]
            else "partial" if count or parsed["ingredients"] or parsed["allergens"]["value"] or parsed["may_contain"]["value"]
            else "insufficient"
        )
    row = {"sample": name, "seconds": round(latency, 3), "outcome": outcome, "detected": count,
           "basis": parsed["basis"], "name": parsed["product_name"]["value"], "ocr": result["ocr_text"],
           "nutrients": {key: [item["value"], item["unit"]] for key, item in entries.items() if item["value"] is not None}}
    if expected is None:
        return row
    basis, nutrients, ingredients, product, text = expected
    row["fields_expected"] = len(nutrients)
    row["fields_detected"] = sum(entries.get(key, {}).get("value") is not None for key in nutrients)
    row["correct_amount"] = sum(entries.get(key, {}).get("value") == amount for key, (amount, _) in nutrients.items())
    row["correct_unit"] = sum(entries.get(key, {}).get("value") is not None and entries[key]["unit"] == unit for key, (_, unit) in nutrients.items())
    row["correct_fields"] = sum(row["nutrients"].get(key) == [amount, unit] and row["basis"] == basis for key, (amount, unit) in nutrients.items())
    if basis:
        row["correct_basis"] = row["basis"] == basis
    if product:
        row["correct_name"] = normalized(row["name"] or "") == normalized(product)
    if ingredients:
        target = set(map(normalized, ingredients))
        found = set(map(normalized, parsed.get("ingredients") or []))
        row["ingredients"] = {"tp": len(found & target), "fp": len(found - target), "fn": len(target - found)}
    if text:
        target, found = normalized(text), normalized(row["ocr"])
        row["cer"] = error_rate(target, found)
        row["wer"] = error_rate(target.split(), found.split())
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", type=Path, default=ROOT / "backend")
    parser.add_argument("--cereal", type=Path, help="Original 612×408 two-panel cereal photo")
    parser.add_argument("--holdout", type=Path, help="Evaluate only the annotated Open Food Facts holdout in this directory")
    parser.add_argument("--only", action="append", help="Evaluate this sample name. Can be repeated.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.backend.resolve()))
    from app.services.label_ocr import extract_image_data
    try:
        from app.services.label_extraction import validate_extraction
    except ModuleNotFoundError as error:
        if error.name != "app.services.label_extraction":
            raise
        validate_extraction = None

    rows = []
    selected = holdout_samples(args.holdout) if args.holdout else samples(args.cereal)
    for name, image, expected in selected:
        if args.only and name not in args.only:
            continue
        start = perf_counter()
        try:
            extraction = extract_image_data(image)
        except Exception as error:  # noqa: BLE001 - failed scans remain in the benchmark denominator.
            row = {
                "sample": name, "seconds": round(perf_counter() - start, 3), "outcome": "error",
                "error": f"{type(error).__name__}: {error}", "detected": 0,
                "fields_expected": len(expected[1]) if expected else 0, "correct_fields": 0,
            }
            if expected and expected[0]:
                row["correct_basis"] = False
            if expected and expected[2]:
                row["ingredients"] = {"tp": 0, "fp": 0, "fn": len(expected[2])}
            if expected and expected[3]:
                row["correct_name"] = False
        else:
            row = evaluate(name, extraction, expected, perf_counter() - start, validate_extraction)
        rows.append(row)
        print(name, row["outcome"], row.get("correct_fields"), row["seconds"], flush=True)
    if not rows:
        parser.error("No cases matched the selected names")
    durations = sorted(row["seconds"] for row in rows)
    summary = {
        "median_seconds": statistics.median(durations),
        "p95_seconds": durations[math.ceil(len(durations) * .95) - 1],
        "exact": sum(row.get("correct_fields", 0) for row in rows),
        "expected": sum(row.get("fields_expected", 0) for row in rows),
        "outcomes": dict(Counter(row["outcome"] for row in rows)),
        "samples": rows,
    }
    args.output.write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
