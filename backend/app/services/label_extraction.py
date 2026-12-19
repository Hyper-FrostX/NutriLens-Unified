"""Combine packaging evidence and decide which readings are ready for analysis."""

import re
from collections import defaultdict
from copy import deepcopy

from app.schemas.catalog import canonical_gtin
from app.services.label_parser import _field, _validate_amounts, nutrition_column_rank
from app.services.nutrition_evidence import reading_identity

_PACKAGE_FIELDS = (
    "product_name", "brand", "serving_size_text", "servings_per_package", "ingredients_text",
    "ingredients", "allergens", "may_contain", "cross_contact", "fssai_license_number", "net_quantity", "dietary_declaration",
)


def _normalize(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def _combine(name, readings, conflicts, *, basis=None):
    usable = [(photo, item) for photo, item in readings if item["value"] is not None or item.get("qualifier")]
    unresolved = [
        {**option, "source_image": photo} for photo, item in readings if item.get("issue") == "conflicting_ocr_passes"
        for option in item.get("candidates", [])
    ]
    if not usable and not unresolved:
        return next(({**item, "source_image": photo} for photo, item in readings if item.get("source_text")), _field(None))
    if not unresolved and len({reading_identity(item) for _, item in usable}) == 1:
        return {**usable[0][1], "source_images": [photo for photo, _ in usable]}
    alternatives = [
        {**item, "source_image": photo} for photo, item in usable
    ] + unresolved
    conflicts.append({"field": name, "basis": basis, "alternatives": alternatives})
    return {**_field(None), "issue": "conflicting_images", "candidates": alternatives}


def _select_dominant_ingredient_reading(images):
    candidates = []
    for photo, image in images:
        fields = image["parsed_label"]["extracted_fields"]
        text = fields["ingredients_text"]
        ingredients = fields["ingredients"]
        value = text.get("value")
        items = ingredients.get("value")
        if not isinstance(value, str) or not isinstance(items, list):
            continue
        candidates.append((len(items), len(value.strip()), photo, text, ingredients))

    if len(candidates) < 2:
        return None
    candidates.sort(key=lambda candidate: (candidate[0], candidate[1]))
    best, runner_up = candidates[-1], candidates[-2]
    # Keep one photo only when both its parsed list and source text clearly dominate.
    if (
        best[0] < 3
        or best[1] < 80
        or best[0] < runner_up[0] * 2
        or best[1] < runner_up[1] * 2
    ):
        return None
    return best


def merge_barcode_evidence(images):
    barcodes = [{**code, "source_image": photo} for photo, image in images for code in image.get("barcodes", [])]
    barcodes = [item for item in barcodes if canonical_gtin(item["value"])]
    unique_codes = {canonical_gtin(item["value"]) for item in barcodes}
    barcode_field = _field(barcodes[0]["value"], source_text=barcodes[0]["value"]) if len(unique_codes) == 1 else _field(None)
    barcode_conflict = []
    if len(unique_codes) > 1:
        barcode_conflict.append({"field": "barcode", "basis": None, "alternatives": barcodes})
    return barcodes, barcode_field, barcode_conflict


def merge_image_data(images):
    """Merge usable fields with explicit per-photo and per-basis provenance."""
    first = images[0][1]
    barcodes, barcode_field, barcode_conflict = merge_barcode_evidence(images)
    if len(images) == 1:
        photo, _ = images[0]
        label = first["parsed_label"]
        label.update(barcodes=barcodes, barcode=barcode_field)
        label["conflicts"] = barcode_conflict + [dict(conflict, alternatives=[
            {**item, "source_image": photo} for item in conflict["alternatives"]
        ]) for conflict in label.get("conflicts", [])]
        for key in ("fields", "regions", "ocr_passes"):
            first[key] = [{**entry, "source_image": photo} for entry in first[key]]
        for column in label["nutrition_columns"] or [{"nutrients": label["nutrients"]}]:
            for item in column["nutrients"].values():
                if item.get("source_coordinates"):
                    item["source_image"] = photo
        return first

    parsed = deepcopy(first["parsed_label"])
    fields = parsed["extracted_fields"]
    conflicts = barcode_conflict
    identity_conflict = bool(barcode_conflict)
    selected_ingredients = None
    for name in _PACKAGE_FIELDS:
        readings = [(photo, image["parsed_label"]["extracted_fields"][name]) for photo, image in images]
        if name in {"allergens", "may_contain", "cross_contact"}:
            present = [(photo, item) for photo, item in readings if item["value"]]
            if identity_conflict:
                alternatives = [{**item, "source_image": photo} for photo, item in present]
                if alternatives:
                    conflicts.append({"field": name, "basis": None, "alternatives": alternatives})
                    fields[name] = {
                        **_field(None), "issue": "conflicting_images",
                        "candidates": alternatives,
                    }
                else:
                    fields[name] = _field(None)
            else:
                fields[name] = {
                    **_field(
                        list(dict.fromkeys(value for _, item in present for value in item["value"])) or None,
                        source_text="\n".join(item["source_text"] for _, item in present if item["source_text"]) or None,
                    ),
                    "source_images": [photo for photo, _ in present],
                }
        else:
            fields[name] = _combine(name, readings, conflicts)
            if name in {"product_name", "brand"} and fields[name].get("issue") == "conflicting_images":
                identity_conflict = True
            if identity_conflict and name in {"ingredients_text", "ingredients"}:
                fields[name] = _field(None)
            elif name == "ingredients_text" and fields[name].get("issue") == "conflicting_images":
                selected_ingredients = _select_dominant_ingredient_reading(images)
                if selected_ingredients:
                    _, _, photo, text, ingredients = selected_ingredients
                    fields[name] = {
                        **text, "issue": "conflicting_images", "needs_review": True,
                        "source_image": photo, "source_images": [photo],
                    }
            elif (
                name == "ingredients"
                and fields[name].get("issue") == "conflicting_images"
                and selected_ingredients
            ):
                _, _, photo, _, ingredients = selected_ingredients
                fields[name] = {
                    **ingredients, "issue": "conflicting_images", "needs_review": True,
                    "source_image": photo, "source_images": [photo],
                }
        parsed[name] = fields[name]["value"] if name in {"ingredients", "ingredients_text", "serving_size_text"} else fields[name]

    columns = defaultdict(list)
    other_readings = []
    unrelated_panels = False
    for photo, image in images:
        label = image["parsed_label"]
        other_readings.extend({**reading, "source_image": photo} for reading in label.get("other_nutrition_readings", []))
        for column in label["nutrition_columns"] or [{"basis": label["basis"], "nutrients": label["nutrients"]}]:
            columns[column["basis"]].append((photo, column["nutrients"]))
    nutrition = {}
    identity_conflict = identity_conflict or any(
        item["field"] in {"product_name", "barcode", "brand"} for item in conflicts
    )
    names = {photo: _normalize(image["parsed_label"]["product_name"]["value"] or "") for photo, image in images}
    for basis, readings in columns.items():
        anchor_photo, anchor = max(readings, key=lambda entry: nutrition_column_rank(
            basis, entry[1], parsed["serving_size_text"],
        ))
        labels = {name for name, item in anchor.items() if item["value"] is not None or item.get("qualifier")}
        same_panel = [(anchor_photo, anchor, True)]
        for photo, candidate in readings:
            if photo == anchor_photo:
                continue
            same_name = bool(names[photo] and names[photo] == names[anchor_photo])
            shared = sum(candidate[name]["value"] not in (None, 0) and reading_identity(anchor[name]) == reading_identity(candidate[name])
                         for name in labels)
            comparable = not identity_conflict and (same_name or shared >= 2)
            same_panel.append((photo, candidate, comparable))
            if not comparable and any(item["value"] is not None for item in candidate.values()):
                unrelated_panels = unrelated_panels or bool(basis)
                other_readings.append({"basis": basis, "source_image": photo, "nutrients": candidate})
        nutrition[basis] = {name: _combine(f"nutrients.{name}", [
            (photo, column[name]) for photo, column, compatible in same_panel
            if compatible or name in labels and not identity_conflict and column[name]["value"] is not None
        ], conflicts, basis=basis) for name in anchor}
    for basis, column in nutrition.items():
        _validate_amounts(column, basis, serving_size=parsed["serving_size_text"],
                          net_quantity=fields.get("net_quantity", {}).get("value"))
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
        barcode=barcode_field, barcodes=barcodes, other_nutrition_readings=other_readings,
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
        "processing": {
            **first["processing"],
            "multiple_table_regions": any(image["processing"].get("multiple_table_regions") for _, image in images),
            "conflicting_nutrition_panels": unrelated_panels or any(
                image["processing"].get("conflicting_nutrition_panels") for _, image in images
            ),
        },
    }


def validate_extraction(parsed, image_data):
    nutrients = parsed["nutrients"]
    values = {name for name, item in nutrients.items() if item["value"] is not None}
    missing = []
    if not parsed["basis"] and (
        values or any(item.get("issue") == "unresolved_nutrition_basis" for item in nutrients.values())
    ):
        missing.append("basis")
    if parsed["basis"] == "per_serving" and not parsed["serving_size_text"]:
        missing.append("serving_size_text")
    if not values:
        missing.append("nutrition")
    if not parsed["ingredients"]:
        missing.append("ingredients")
    uncertain = [name for name, item in nutrients.items() if item.get("issue")]
    identity_conflict = any(item["field"] in {"product_name", "barcode", "brand"} for item in parsed.get("conflicts", []))
    score_ready = bool(
        parsed["basis"] and not image_data["processing"].get("multiple_table_regions")
        and not image_data["processing"].get("conflicting_nutrition_panels")
        and not identity_conflict
        and (parsed["basis"] != "per_serving" or parsed["serving_size_text"])
        and nutrition_column_rank(parsed["basis"], nutrients, parsed["serving_size_text"])[0] >= 2
    )
    usable = values or parsed["ingredients"] or parsed.get("barcodes") or any(
        parsed["extracted_fields"].get(name, {}).get("value") for name in _PACKAGE_FIELDS
    ) or any(item.get("qualifier") for item in nutrients.values())
    package_review = parsed.get("scan_mode") == "ai" and any(
        field.get("issue") == "unreadable" for name, field in parsed["extracted_fields"].items()
        if name != "nutrients"
    )
    if parsed.get("conflicts") or parsed.get("other_nutrition_readings") or uncertain or "basis" in missing or image_data["processing"].get("multiple_table_regions"):
        outcome = "review_required"
    elif not usable:
        outcome = "insufficient"
    elif package_review:
        outcome = "review_required"
    elif score_ready and len(values) >= 7 and not missing:
        outcome = "successful"
    else:
        outcome = "partial"
    return outcome, {
        "nutrition_fields_detected": len(values), "missing": missing,
        "uncertain": uncertain, "score_ready": score_ready,
        "identity_conflict": identity_conflict,
    }
