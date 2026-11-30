"""Combine packaging evidence and decide which readings are ready for analysis."""

import re
from collections import defaultdict
from copy import deepcopy

from app.services.label_parser import _field, _validate_amounts, nutrition_column_rank

_MASS_FACTORS = {"g": 1, "mg": .001, "µg": .000001}
_PACKAGE_FIELDS = (
    "product_name", "brand", "serving_size_text", "servings_per_package", "ingredients_text",
    "ingredients", "allergens", "may_contain", "cross_contact", "fssai_license_number", "net_quantity", "dietary_declaration",
)


def _identity(item):
    value, unit = item["value"], item["unit"]
    if isinstance(value, list):
        value = tuple(sorted(_normalize(text) for text in value))
    if isinstance(value, str):
        value = _normalize(value)
    if unit in _MASS_FACTORS:
        factor = _MASS_FACTORS[unit]
        value = round(value * factor, 10) if isinstance(value, (int, float)) else value
        limit = item.get("limit")
        return value, "g", item.get("qualifier"), round(limit * factor, 10) if limit is not None else None
    return value, unit, item.get("qualifier"), item.get("limit")


def _normalize(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def _combine(name, readings, conflicts, *, basis=None):
    usable = [(photo, item) for photo, item in readings if item["value"] is not None or item.get("qualifier")]
    if not usable:
        return next((item for _, item in readings if item.get("source_text")), _field(None))
    if len({_identity(item) for _, item in usable}) == 1:
        return {**usable[0][1], "source_images": [photo for photo, _ in usable]}
    alternatives = [
        {**item, "source_image": photo} for photo, item in usable
    ]
    conflicts.append({"field": name, "basis": basis, "alternatives": alternatives})
    return {**_field(None), "issue": "conflicting_images", "candidates": alternatives}


def merge_image_data(images):
    """Merge usable fields with explicit per-photo and per-basis provenance."""
    first = images[0][1]
    if len(images) == 1:
        return first

    parsed = deepcopy(first["parsed_label"])
    fields = parsed["extracted_fields"]
    conflicts = []
    for name in _PACKAGE_FIELDS:
        readings = [(photo, image["parsed_label"]["extracted_fields"][name]) for photo, image in images]
        if name in {"allergens", "may_contain", "cross_contact"}:
            present = [(photo, item) for photo, item in readings if item["value"]]
            fields[name] = {
                **_field(
                    list(dict.fromkeys(value for _, item in present for value in item["value"])) or None,
                    source_text="\n".join(item["source_text"] for _, item in present if item["source_text"]) or None,
                ),
                "source_images": [photo for photo, _ in present],
            }
        elif name == "ingredients" and any(conflict["field"] == "ingredients_text" for conflict in conflicts):
            fields[name] = _field(None)
        else:
            fields[name] = _combine(name, readings, conflicts)
        parsed[name] = fields[name]["value"] if name in {"ingredients", "ingredients_text", "serving_size_text"} else fields[name]

    columns = defaultdict(lambda: defaultdict(list))
    for photo, image in images:
        label = image["parsed_label"]
        for column in label["nutrition_columns"] or [{"basis": label["basis"], "nutrients": label["nutrients"]}]:
            for name, item in column["nutrients"].items():
                columns[column["basis"]][name].append((photo, item))
    nutrition = {
        basis: {name: _combine(f"nutrients.{name}", readings, conflicts, basis=basis) for name, readings in column.items()}
        for basis, column in columns.items()
    }
    for basis, column in nutrition.items():
        _validate_amounts(column, basis)
    if "per_serving" in nutrition and any(conflict["field"] == "serving_size_text" for conflict in conflicts):
        # A serving is a different physical amount when photos disagree on its size.
        for item in nutrition["per_serving"].values():
            if item["value"] is not None:
                item.update(detected_value=item["value"], value=None, issue="conflicting_serving_sizes")
    basis = max(nutrition, key=lambda key: nutrition_column_rank(
        key, nutrition[key], parsed["serving_size_text"]
    ))
    parsed.update(
        basis=basis, nutrients=nutrition[basis], conflicts=conflicts,
        nutrition_columns=[{"basis": key, "nutrients": values} for key, values in nutrition.items() if key],
    )
    fields.update(basis=_field(basis), nutrients=parsed["nutrients"])
    ocr_text = "\n\n".join(dict.fromkeys(image["ocr_text"].strip() for _, image in images if image["ocr_text"].strip()))
    symbols = [image["symbol_detection"] for _, image in images]
    # Different pictures can contribute declarations, but each symbol's location
    # remains local to its photo. Only use it when a single photo detected one.
    detected_symbols = [symbol for symbol in symbols if symbol and any(
        symbol.get(key, {}).get("status") == "DETECTED" for key in ("vegetarian", "non_vegetarian")
    )]
    confidences = [
        image["ocr_quality"]["mean_word_confidence"] for _, image in images
        if image.get("ocr_quality", {}).get("mean_word_confidence") is not None
    ]
    return {
        **first, "parsed_label": parsed, "ocr_text": ocr_text,
        "ocr_quality": {
            "mean_word_confidence": round(sum(confidences) / len(confidences), 2) if confidences else None,
            "confidence_basis": "Mean of selected Tesseract passes for the submitted photos.",
        },
        "raw_ocr_text": "\n\n".join(image["raw_ocr_text"] for _, image in images),
        "fields": [{**field, "source_image": photo} for photo, image in images for field in image["fields"]],
        "regions": [{**region, "source_image": photo} for photo, image in images for region in image["regions"]],
        "ocr_passes": [{**entry, "source_image": photo} for photo, image in images for entry in image["ocr_passes"]],
        "symbol_detection": detected_symbols[0] if len(detected_symbols) == 1 else None,
        "processing": {**first["processing"], "multiple_table_regions": any(
            image["processing"].get("multiple_table_regions") for _, image in images
        )},
    }


def validate_extraction(parsed, image_data):
    nutrients = parsed["nutrients"]
    values = {name for name, item in nutrients.items() if item["value"] is not None}
    missing = []
    if not parsed["basis"] and values:
        missing.append("basis")
    if parsed["basis"] == "per_serving" and not parsed["serving_size_text"]:
        missing.append("serving_size_text")
    if not values:
        missing.append("nutrition")
    if not parsed["ingredients"]:
        missing.append("ingredients")
    uncertain = [name for name, item in nutrients.items() if item.get("issue")]
    score_ready = bool(
        parsed["basis"] and not image_data["processing"].get("multiple_table_regions")
        and not any(item["field"] == "product_name" for item in parsed.get("conflicts", []))
        and (parsed["basis"] != "per_serving" or parsed["serving_size_text"])
        and nutrition_column_rank(parsed["basis"], nutrients, parsed["serving_size_text"])[0] >= 2
    )
    usable = values or parsed["ingredients"] or any(
        parsed["extracted_fields"].get(name, {}).get("value") for name in _PACKAGE_FIELDS
    ) or any(item.get("qualifier") for item in nutrients.values())
    if parsed.get("conflicts") or uncertain or "basis" in missing or image_data["processing"].get("multiple_table_regions"):
        outcome = "review_required"
    elif not usable:
        outcome = "insufficient"
    elif score_ready and len(values) >= 7 and not missing:
        outcome = "successful"
    else:
        outcome = "partial"
    return outcome, {
        "nutrition_fields_detected": len(values), "missing": missing,
        "uncertain": uncertain, "score_ready": score_ready,
        "identity_conflict": any(item["field"] == "product_name" for item in parsed.get("conflicts", [])),
    }
