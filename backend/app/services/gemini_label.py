"""Structured Gemini label observations and the LabelLens evidence adapter."""

import re
from collections import defaultdict
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.services.label_parser import (
    _ALLERGEN_HEADING,
    _BASIS_PATTERNS,
    _DECLARATION,
    _MASS_IN_GRAMS,
    _NUTRIENT_DEFINITIONS,
    _extract_allergen_declarations,
    _extract_serving_size,
    _field,
    _normalize_unit,
    _number,
    _qualifier_from_limit,
    _validate_amounts,
    label_text_lines,
    nutrition_column_rank,
    split_ingredients_text,
)
from app.services.nutrition import metric_serving_amount
from app.services.nutrition_evidence import reading_identity

Basis = Literal["per_100g", "per_100ml", "per_serving", "per_package"]
ReadingStatus = Literal["read", "unreadable", "missing", "conflicting"]
PhotoNumber = Annotated[int, Field(ge=1, le=4)]
SourceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]
PackageField = Literal[
    "product_name", "brand", "printed_category", "serving_size_text", "servings_per_package",
    "ingredients_text", "additive_identifiers", "allergens", "may_contain", "cross_contact",
    "fssai_license_number", "net_quantity", "dietary_declaration", "manufacturer_details",
    "batch_or_lot", "manufacturing_date", "packing_date", "best_before_date", "expiry_use_by_date",
    "storage_instructions", "country_of_origin", "consumer_care_information",
]
NutrientName = Literal[
    "sugar_g", "added_sugar_g", "sodium_mg", "saturated_fat_g", "energy_kcal", "energy_kj",
    "total_fat_g", "trans_fat_g", "carbohydrates_g", "protein_g", "fiber_g", "salt_g", "cholesterol_mg",
]


class _StrictReading(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Observation(_StrictReading):
    status: ReadingStatus
    source_text: SourceText | None
    photos: list[PhotoNumber] = Field(max_length=4)


class PackageReading(Observation):
    field: PackageField
    value: SourceText | None


class NutrientReading(Observation):
    nutrient: NutrientName
    amount_text: Annotated[str, StringConstraints(max_length=80)] | None
    unit_text: Annotated[str, StringConstraints(max_length=30)] | None


class NutritionColumn(Observation):
    basis: Basis | None
    nutrients: list[NutrientReading] = Field(max_length=52)


class PhotoText(_StrictReading):
    photo: PhotoNumber
    text: SourceText | None


class GeminiLabel(_StrictReading):
    fields: list[PackageReading] = Field(max_length=100)
    nutrition_columns: list[NutritionColumn] = Field(max_length=12)
    photo_text: list[PhotoText] = Field(max_length=4)


# Nested array and integer bounds can exceed Gemini's constrained-decoding
# state limit. Keep the field types and enums in the provider schema, and
# enforce the full bounds with Pydantic when the response arrives.
_LOCAL_SCHEMA_CONSTRAINTS = {"title", "minLength", "maxLength", "minItems", "maxItems", "minimum", "maximum"}


def _gemini_schema(node):
    if isinstance(node, dict):
        return {key: _gemini_schema(value) for key, value in node.items() if key not in _LOCAL_SCHEMA_CONSTRAINTS}
    if isinstance(node, list):
        return [_gemini_schema(item) for item in node]
    return node


RESPONSE_SCHEMA = _gemini_schema(GeminiLabel.model_json_schema())

_PACKAGE_LIMITS = {
    "product_name": 200, "brand": 120, "printed_category": 120, "serving_size_text": 100,
    "servings_per_package": 60, "net_quantity": 60, "dietary_declaration": 100,
}
_REPEATABLE = {"allergens", "may_contain", "cross_contact", "additive_identifiers"}
_DECLARATION_FIELDS = ("allergens", "may_contain", "cross_contact")
_AMOUNT = re.compile(
    r"(?P<limit><=|>=|≤|≥|<|>|not more than|less than|at most|more than|at least)?\s*"
    r"(?P<value>\d{1,3}(?:,\d{3}){1,2}(?:\.\d{1,8})?|\d{1,8}(?:[.,]\d{1,8})?|[.,]\d{1,8})",
    re.I,
)
_ADDITIVE_CODE = r"[0-9]{3,4}[a-z]?(?:\s*\([ivx]+\))?"
_ADDITIVE_IDENTIFIER = re.compile(rf"(?:INS\s*[-:]?\s*|E\s*[- ]?){_ADDITIVE_CODE}", re.I)


def _compact(text):
    return re.sub(r"\s+", "", (text or "").casefold())


def _source(value, source_text):
    return bool(value and _compact(value) in _compact(source_text))


def _reading(observation, value=None, unit=None):
    photos = list(dict.fromkeys(observation.photos))
    item = _field(value, unit, observation.source_text)
    item.update(source_images=photos, source_image=photos[0] if photos else None, reading_status=observation.status)
    if observation.status in {"unreadable", "conflicting"}:
        item["issue"] = observation.status
    return item


def _resolve(name, readings, conflicts, *, basis=None, repeatable=False):
    candidates = [item for item in readings if item["value"] is not None or item.get("qualifier")]
    explicit_conflict = any(item.get("issue") == "conflicting" for item in readings)
    missing = next((item for item in readings if item.get("issue") == "unreadable"), None)
    if explicit_conflict or (not repeatable and len({reading_identity(item) for item in candidates}) > 1):
        conflicts.append({"field": name, "basis": basis, "alternatives": readings})
        return {**_field(None), "issue": "conflicting_images", "candidates": readings}
    if not candidates:
        return missing or (readings[0] if readings else _field(None))
    first = candidates[0]
    values = list(dict.fromkeys(item["value"] for item in candidates)) if repeatable else first["value"]
    combined = {**first, "value": values, "source_images": list(dict.fromkeys(
        photo for item in candidates for photo in item["source_images"]
    ))}
    if repeatable:
        combined["source_text"] = "\n".join(dict.fromkeys(item["source_text"] for item in candidates))
    return combined


def summarize_numeric_verification(primary, verification, *, source_photo, crop, elapsed_seconds):
    """Describe same-basis agreement or disagreement between two scan passes."""
    primary_columns = {
        column["basis"]: column["nutrients"]
        for column in primary.get("nutrition_columns", []) if column.get("basis")
    }
    compared = []
    for column in verification.get("nutrition_columns", []):
        basis = column.get("basis")
        if not basis:
            continue
        original = primary_columns.get(basis, {})
        for nutrient, second in column.get("nutrients", {}).items():
            if second.get("value") is None:
                continue
            first = original.get(nutrient, {})
            if first.get("value") is None:
                status = "additional_reading"
            else:
                status = (
                    "agrees"
                    if reading_identity(first) == reading_identity(second)
                    else "conflict"
                )
            compared.append({
                "nutrient": nutrient, "basis": basis, "status": status,
                "primary_value": first.get("value"), "primary_unit": first.get("unit"),
                "verification_value": second.get("value"), "verification_unit": second.get("unit"),
                "verification_source_text": second.get("source_text"),
                "source_photo": source_photo,
            })
    status = (
        "review_required" if any(item["status"] in {"conflict", "additional_reading"} for item in compared)
        else "cross_checked" if any(item["status"] == "agrees" for item in compared)
        else "no_comparable_readings"
    )
    return {
        "status": status,
        "method": "Second Gemini read of an automatically detected nutrition-panel crop",
        "source_photo": source_photo,
        "source_coordinates": crop["source_coordinates"],
        "nutrient_headings_detected": crop["nutrient_headings_detected"],
        "elapsed_ms": round(elapsed_seconds * 1000),
        "requests_used": 1,
        "readings": compared,
        "unreadable_or_unmatched_values_are_not_inferred": True,
    }


def withhold_unconfirmed_verification_values(parsed, summary):
    """Keep crop-only numeric readings visible for review, outside analysis."""
    for reading in summary.get("readings", []):
        if reading.get("status") != "additional_reading":
            continue
        basis, nutrient = reading.get("basis"), reading.get("nutrient")
        column = next((item for item in parsed.get("nutrition_columns", [])
                       if item.get("basis") == basis), None)
        if not column:
            continue
        item = column.get("nutrients", {}).get(nutrient)
        if not item or item.get("value") is None:
            continue
        value = item["value"]
        candidate = {
            "value": value, "unit": item.get("unit"),
            "source_text": item.get("source_text"),
            "source_image": item.get("source_image"),
            "verification_pass": "targeted_crop_only",
        }
        item.update(
            detected_value=value, value=None, issue="single_pass_numeric_reading",
            candidates=[candidate],
        )
        if parsed.get("basis") == basis:
            parsed.setdefault("nutrients", {})[nutrient] = item
            parsed.setdefault("extracted_fields", {}).setdefault("nutrients", {})[nutrient] = item
    return parsed


def _package_reading(observation):
    value = observation.value if observation.status in {"read", "conflicting"} else None
    limit = _PACKAGE_LIMITS.get(observation.field, 10000)
    if value and observation.field == "serving_size_text" and not _source(value, observation.source_text):
        printed, _, _ = _extract_serving_size(label_text_lines(observation.source_text or ""))
        metric = metric_serving_amount(value)
        value = printed if metric and metric == metric_serving_amount(printed) else None
        # Some tables print the unit in the heading, as in “Serving size (g) 20”.
        if value and len(value) <= limit:
            return _reading(observation, value)
    if value and (len(value) > limit or not _source(value, observation.source_text)):
        value = None
    if observation.field == "fssai_license_number" and value and not re.fullmatch(r"[0-9]{14}", re.sub(r"[\s-]", "", value)):
        value = None
    if observation.field == "additive_identifiers" and value:
        # Some labels print a parenthesized number beside the ingredient.
        # Retain that number exactly as printed, without adding a prefix.
        bare_code = re.fullmatch(_ADDITIVE_CODE, value, re.I) and (
            _source(f"({value})", observation.source_text) or re.search(r"\([ivx]+\)$", value, re.I)
        )
        if not bare_code and not _ADDITIVE_IDENTIFIER.fullmatch(value):
            value = None
    item = _reading(observation, value)
    if observation.status == "read" and value is None:
        item["issue"] = "unreadable"
    return item


def _nutrient_reading(observation):
    expected = _NUTRIENT_DEFINITIONS[observation.nutrient][1]
    unit = _normalize_unit(observation.unit_text)
    item = _reading(observation, unit=unit)
    raw_amount = (observation.amount_text or "").strip()
    item.update(printed_amount=observation.amount_text, printed_unit=observation.unit_text)
    if observation.status not in {"read", "conflicting"}:
        return item
    amount = _AMOUNT.fullmatch(raw_amount)
    printed_value = amount["value"] if amount else raw_amount
    printed = re.escape(" ".join(printed_value.casefold().split())).replace(r"\ ", r"\s+")
    source = (observation.source_text or "").casefold()
    if observation.nutrient in {"energy_kcal", "energy_kj"}:
        source = re.split(r"\b(?:energy|calories) from fat\b", source, maxsplit=1)[0]
    if not printed_value or not re.search(
        rf"(?<![\d.,]){printed}(?![\d.,]|\s*%)", source,
    ):
        if observation.status == "read":
            item["issue"] = "unreadable"
        return item
    if raw_amount.casefold() in {"trace", "traces"}:
        item["qualifier"] = "trace"
        return item
    valid_unit = _source(observation.unit_text, source) and (
        unit == expected or (expected in _MASS_IN_GRAMS and unit in _MASS_IN_GRAMS)
    )
    if not amount or not valid_unit:
        item["issue"] = item.get("issue") or ("unresolved_nutrition_unit" if amount else "unreadable")
        return item
    value = _number(amount["value"])
    limit = amount["limit"]
    if not limit:
        bounded_source = re.search(
            rf"(?<![\d.,])(?P<limit><=|>=|≤|≥|<|>|(?:\(\s*)?(?:not\s+more\s+than|less\s+than|at\s+most|more\s+than|at\s+least)(?:\s*\))?)"
            rf"\s*{printed}(?![\d.,]|\s*%)",
            source,
            re.I,
        )
        limit = bounded_source.group("limit").strip(" ()") if bounded_source else None
    if amount["limit"] and not limit:
        item["issue"] = "unreadable"
        return item
    if limit:
        qualifier = _qualifier_from_limit(limit)
        if qualifier:
            item.update(limit=value, qualifier=qualifier)
        else:
            item["issue"] = "ambiguous_reading"
    else:
        item["value"] = value
    return item


def _printed_basis(column):
    if column.status != "read" or not column.basis or not column.source_text:
        return None
    heading = column.source_text.strip()
    if re.search(r"%|\b(?:RDA|RI|DV|daily value|reference intake)\b", heading, re.I):
        return None
    if _BASIS_PATTERNS[column.basis].search(heading):
        return column.basis
    label = {"per_100g": r"100\s*g(?:rams?)?", "per_100ml": r"100\s*ml"}.get(column.basis)
    return column.basis if label and re.fullmatch(label, heading, re.I) else None


def adapt_gemini_label(evidence: GeminiLabel, photo_data, model):
    """Translate joint observations, withholding ambiguous amounts from analysis."""
    photo_numbers = {index for index, _ in photo_data}
    observations = [*evidence.fields, *evidence.nutrition_columns]
    observations.extend(row for column in evidence.nutrition_columns for row in column.nutrients)
    if (
        any(not set(observation.photos) <= photo_numbers or (
            observation.status != "missing" and not observation.photos
        ) or (
            observation.status == "read" and not observation.source_text
        ) for observation in observations)
        or any(photo.photo not in photo_numbers for photo in evidence.photo_text)
    ):
        raise ValueError("Invalid photo evidence")

    conflicts = []
    package = defaultdict(list)
    for observation in evidence.fields:
        if observation.field in _DECLARATION_FIELDS and observation.status == "read":
            # A normalized list can differ in punctuation or inflection from the
            # package. Parse the transcribed declaration, retaining its scope.
            lines = label_text_lines(observation.source_text)
            declarations = _extract_allergen_declarations(lines)
            if any(item["value"] for item in declarations):
                for name, declaration in zip(_DECLARATION_FIELDS, declarations, strict=True):
                    for value in declaration["value"] or []:
                        package[name].append(_reading(observation.model_copy(
                            update={"source_text": declaration["source_text"]},
                        ), value))
                continue
            if any(_DECLARATION.match(line) or _ALLERGEN_HEADING.match(line) for line in lines):
                package[observation.field].append({**_reading(observation), "issue": "unreadable"})
                continue
        readings = [observation]
        if observation.field == "additive_identifiers" and observation.value:
            readings = [
                observation.model_copy(update={"value": code.strip()})
                for code in re.split(r"[,;]", observation.value)
            ]
        package[observation.field].extend(_package_reading(reading) for reading in readings)
    fields = {
        name: _resolve(name, package[name], conflicts, repeatable=name in _REPEATABLE)
        for name in get_args(PackageField)
    }
    text_field = fields["ingredients_text"]
    ingredients = split_ingredients_text(text_field["value"]) if text_field["value"] else None
    # A visible fragment must never stand in for the full declaration.
    if text_field["value"] and not ingredients:
        fields["ingredients_text"] = {**text_field, "value": None, "issue": "unreadable"}
    fields["ingredients"] = {**fields["ingredients_text"], "value": ingredients}

    groups = defaultdict(lambda: defaultdict(list))
    headings = defaultdict(list)
    unresolved = []
    for column in evidence.nutrition_columns:
        basis = _printed_basis(column)
        rows = defaultdict(list)
        for row in column.nutrients:
            rows[row.nutrient].append(_nutrient_reading(row))
        if basis is None:
            readings = {
                name: _resolve(f"nutrients.{name}", rows[name], conflicts)
                for name in _NUTRIENT_DEFINITIONS
            }
            for item in readings.values():
                if item["value"] is not None:
                    item.update(detected_value=item["value"], value=None, issue="unresolved_nutrition_basis")
            if rows:
                unresolved.append({"basis": None, "nutrients": readings, "basis_evidence": _reading(column)})
            continue
        headings[basis].append(_reading(column, basis))
        group = groups[basis]
        for name, items in rows.items():
            group[name].extend(items)

    columns = []
    serving_size = fields["serving_size_text"]["value"]
    for basis, rows in groups.items():
        nutrients = {
            name: _resolve(f"nutrients.{name}", rows[name], conflicts, basis=basis)
            for name in _NUTRIENT_DEFINITIONS
        }
        _validate_amounts(nutrients, basis, serving_size=serving_size, net_quantity=fields["net_quantity"]["value"])
        serving_conflict = fields["serving_size_text"].get("issue") == "conflicting_images"
        if basis == "per_serving" and serving_conflict:
            for item in nutrients.values():
                if item["value"] is not None:
                    item.update(detected_value=item["value"], value=None, issue="conflicting_serving_sizes")
        columns.append({"basis": basis, "nutrients": nutrients, "basis_evidence": _resolve("basis", headings[basis], conflicts)})

    selected = max(columns, key=lambda column: nutrition_column_rank(
        column["basis"], column["nutrients"], serving_size,
    ), default=None) or (unresolved[0] if unresolved else {
        "basis": None, "nutrients": {name: _field(None) for name in _NUTRIENT_DEFINITIONS}, "basis_evidence": _field(None),
    })
    fields.update(basis=selected["basis_evidence"], nutrients=selected["nutrients"])

    # Regulatory checks use supporting print for accepted fields. Raw per-photo
    # transcriptions remain available as evidence, including disputed readings.
    packaging_text = "\n".join(dict.fromkeys(
        item["source_text"] for name, item in fields.items()
        if name not in {"ingredients", "nutrients"} and item.get("source_text") and item["value"] is not None
    ))
    excerpts = defaultdict(list)
    for photo in evidence.photo_text:
        if photo.text:
            excerpts[photo.photo].append(photo.text)
    photo_text = [
        {"photo": index, "text": "\n".join(dict.fromkeys(snippets))}
        for index, snippets in excerpts.items()
    ]
    raw_text = "\n\n".join(photo["text"] for photo in photo_text)
    sources = [(name, item) for name, item in fields.items() if name != "nutrients"]
    sources.extend((f"nutrients.{name}", item) for name, item in selected["nutrients"].items())
    image_fields = [
        {
            "field_name": name, "field_type": "nutrition" if name.startswith("nutrients.") else "packaging",
            "value": item["value"], "source_text": item["source_text"],
            "source_image": photo, "confidence_state": "UNAVAILABLE", "ocr_confidence": None,
            "processing_method": "gemini_vision", "review_status": "NEEDS_MANUAL_REVIEW",
        }
        for name, item in sources for photo in item.get("source_images", []) if item["source_text"]
    ]
    symbols = [
        {**data["symbol_detection"], "source_image": index} for index, data in photo_data
        if any(data["symbol_detection"][name]["status"] == "DETECTED" for name in ("vegetarian", "non_vegetarian"))
    ]
    scalar_fields = {"ingredients_text", "ingredients", "serving_size_text", "basis"}
    parsed = {
        **{name: item["value"] if name in scalar_fields else item for name, item in fields.items()},
        "nutrition_columns": columns, "other_nutrition_readings": unresolved,
        "extracted_fields": fields, "conflicts": conflicts,
        "review_required_fields": [name for name, item in sources if item.get("issue") not in {None, "missing"}],
        "ocr_text": packaging_text,
        "printed_text_by_photo": photo_text,
        "vision_provider": "gemini", "model_used": model,
    }
    return {
        "parsed_label": parsed, "ocr_text": packaging_text, "raw_ocr_text": raw_text,
        "fields": image_fields, "regions": [], "ocr_passes": [],
        "ocr_quality": {"mean_word_confidence": None, "confidence_basis": "Gemini does not report OCR confidence."},
        "symbol_detection": symbols[0] if len(symbols) == 1 else {"image_inspected": True},
        "processing": {"method": "gemini_vision", "multiple_table_regions": False, "conflicting_nutrition_panels": False},
    }


def product_scan_compliance_evidence(data):
    """Rebuild inspection inputs from validated report values and bounded print evidence."""
    metadata = data.extraction_metadata or {}
    validation = metadata.get("validation")
    if metadata.get("scan_mode") != "ai" or isinstance(validation, dict) and validation.get("identity_conflict"):
        return None
    printed_evidence = metadata.get("printed_evidence")
    submitted = printed_evidence if isinstance(printed_evidence, dict) else (data.extracted_fields or {})
    nutrient_sources = submitted.get("nutrients")
    if not isinstance(nutrient_sources, dict):
        nutrient_sources = {}

    def source(entry):
        text = entry.get("source_text") if isinstance(entry, dict) else None
        return text[:2000] if isinstance(text, str) else None

    unit_fields = {
        "sugar_g": "sugar_unit", "added_sugar_g": "added_sugar_unit",
        "saturated_fat_g": "saturated_fat_unit", "sodium_mg": "sodium_unit",
    }
    nutrients = {}
    for name in _NUTRIENT_DEFINITIONS:
        unit_field = unit_fields.get(name)
        additional = data.additional_nutrients.get(name)
        value = getattr(data, name) if unit_field else additional.value if additional else None
        unit = getattr(data, unit_field) if unit_field else additional.unit if additional else None
        nutrients[name] = _field(value, unit, source(nutrient_sources.get(name)))
    fields = {
        name: _field(getattr(data, name), source_text=source(submitted.get(name)))
        for name in (
            "product_name", "net_quantity", "dietary_declaration", "servings_per_package", "brand",
            "basis", "serving_size_text", "ingredients_text", "allergens", "may_contain", "cross_contact",
        )
    }
    fields["ingredients"] = {
        **fields["ingredients_text"],
        "value": data.ingredients or (split_ingredients_text(data.ingredients_text) if data.ingredients_text else None),
    }
    for name in (
        "fssai_license_number", "manufacturer_details", "batch_or_lot", "storage_instructions",
        "consumer_care_information", "country_of_origin",
    ):
        item = submitted.get(name)
        printed = source(item)
        value = item.get("value") if isinstance(item, dict) else None
        fields[name] = _field(value if isinstance(value, str) and _source(value, printed) else None, source_text=printed)
    fields["nutrients"] = nutrients
    scalar_fields = {"ingredients_text", "ingredients", "serving_size_text", "basis"}
    return {
        **{name: item["value"] if name in scalar_fields else item for name, item in fields.items()},
        "vision_provider": "gemini", "extracted_fields": fields,
    }
