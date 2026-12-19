"""Reconcile OCR readings only where their label evidence supports it."""

import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from app.services.label_parser import _field, _validate_amounts, nutrition_column_rank

_QUALIFIER = re.compile(
    r"(?P<operator><=|>=|≤|≥|<|>|less\s+than|not\s+more\s+than|more\s+than|at\s+most|at\s+least)\s*\)?\s*"
    r"(?P<number>\d+(?:[.,]\d+)?|[.,]\d+)", re.I,
)
_QUALIFIER_NAMES = {
    "<": "less_than", "less than": "less_than",
    "<=": "at_most", "≤": "at_most", "not more than": "at_most", "at most": "at_most",
    ">": "greater_than", "more than": "greater_than",
    ">=": "at_least", "≥": "at_least", "at least": "at_least",
}


def recover_scoped_qualifier(item: dict) -> dict | None:
    """Recover a bound only from that same nutrient reading's printed excerpt."""
    if not isinstance(item, dict):
        return None
    if item.get("qualifier") == "trace":
        return {"qualifier": "trace", "value": None, "limit": None}
    if item.get("qualifier") in _QUALIFIER_NAMES.values() and type(item.get("limit")) in {int, float}:
        return {"qualifier": item["qualifier"], "value": None, "limit": item["limit"]}
    source = " ".join(str(item.get("source_text") or "").split())
    match = _QUALIFIER.search(source)
    if not match:
        return None
    try:
        limit = Decimal(match["number"].replace(",", "."))
        observed = item.get("value", item.get("limit"))
        if observed is None and item.get("printed_amount"):
            amount_match = re.search(r"\d+(?:[.,]\d+)?|[.,]\d+", item["printed_amount"])
            observed = Decimal(amount_match[0].replace(",", ".")) if amount_match else None
        else:
            observed = Decimal(str(observed)) if observed is not None else None
    except (InvalidOperation, TypeError, ValueError):
        return None
    if observed is None or observed != limit or not limit.is_finite() or limit < 0:
        return None
    operator = " ".join(match["operator"].casefold().split())
    return {
        "qualifier": _QUALIFIER_NAMES[operator], "value": None,
        "limit": float(limit), "printed_amount": match.group(0),
    }

_MASS_FACTORS = {"g": 1, "mg": .001, "µg": .000001}


def reading_identity(item):
    value, unit = item["value"], item["unit"]
    if isinstance(value, list):
        value = tuple(sorted(_normalize(text) for text in value))
    if isinstance(value, str):
        value = re.sub(r"(?<=\d)[.,](?=\d)", ":", value.casefold())
        value = "".join(character for character in value if character.isalnum() or character == ":")
    limit = item.get("limit")
    if unit in _MASS_FACTORS:
        factor = _MASS_FACTORS[unit]
        value = round(value * factor, 10) if isinstance(value, (int, float)) else value
        limit = round(limit * factor, 10) if limit is not None else None
        unit = "g"
    return value, unit, item.get("qualifier"), limit


def _normalize(value):
    value = re.sub(r"(?<=\d)[.,](?=\d)", ":", value.casefold())
    return "".join(character for character in value if character.isalnum() or character == ":")


def matching_ocr_lines(source_text, lines):
    needles = [normalized for text in (source_text or "").splitlines() if (normalized := _normalize(text))]
    return [line for line in lines if (key := _normalize(line["text"])) and any(
        key == needle or len(needle) >= 5 and needle in key or len(key) >= 5 and key in needle
        for needle in needles
    )]


def _bounds(boxes):
    if not boxes:
        return None
    left = min(box["x"] for box in boxes)
    top = min(box["y"] for box in boxes)
    return {
        "x": left, "y": top,
        "width": max(box["x"] + box["width"] for box in boxes) - left,
        "height": max(box["y"] + box["height"] for box in boxes) - top,
        "coordinate_space": boxes[0]["coordinate_space"],
    }


def _overlap(first, second):
    if not first or not second:
        return False
    for start, extent in (("x", "width"), ("y", "height")):
        width = min(first[start] + first[extent], second[start] + second[extent]) - max(first[start], second[start])
        if width < max(1, .45 * min(first[extent], second[extent])):
            return False
    return True


def _evidence(item, lines, basis):
    matches = matching_ocr_lines(item.get("source_text"), [
        line for line in lines if line.get("nutrition_basis", basis) == basis
    ])
    box = _bounds([line["source_coordinates"] for line in matches])
    confidences = [line["ocr_confidence"] for line in matches if line["ocr_confidence"] is not None]
    amount_confidences = []
    if item["value"] is not None:
        for line in matches:
            for token, confidence in line.get("tokens", []):
                match = re.fullmatch(r"(\d+(?:[.,]\d+)?)(?:[a-zA-Zµμ]+)?[.,*]?", token)
                if match and float(match[1].replace(",", ".")) == item["value"]:
                    amount_confidences.append(confidence)
    confidences = amount_confidences or confidences
    return {
        **item, "basis": basis,
        "ocr_confidence": round(sum(confidences) / len(confidences), 2) if confidences else None,
        "source_coordinates": box or item.get("source_coordinates"),
        "processing_method": ", ".join(dict.fromkeys(line["processing_method"] for line in matches))
        or item.get("processing_method"),
    }


def nutrition_readings(parsed, lines):
    columns = parsed["nutrition_columns"] or [{"basis": parsed["basis"], "nutrients": parsed["nutrients"]}]
    return {entry["basis"]: {
        name: _evidence(item, lines, entry["basis"]) for name, item in entry["nutrients"].items()
    } for entry in columns}


def withhold_unresolved_basis(nutrients):
    """Retain source readings that do not have a supported amount header."""
    for field in nutrients.values():
        if field["value"] is not None:
            field.update(detected_value=field["value"], value=None, issue="unresolved_nutrition_basis")
        elif field.get("qualifier"):
            candidate = dict(field)
            field.pop("qualifier")
            field.pop("limit", None)
            field.update(candidates=[candidate], issue="unresolved_nutrition_basis")


def _usable(item):
    return item["value"] is not None or item.get("qualifier")


def _confidence(item):
    return item.get("ocr_confidence") or 0


def _same_panel(anchor, candidate):
    for name, first in anchor.items():
        second = candidate[name]
        if _usable(first) and _usable(second) and reading_identity(first) == reading_identity(second) and _overlap(
            first["source_coordinates"], second["source_coordinates"],
        ):
            return True
    return False


def _resolve_column(anchor, alternates, basis, conflicts, grid_box=None, earlier=None):
    anchor_box = grid_box or _bounds([
        item["source_coordinates"] for item in anchor.values() if _usable(item) and item["source_coordinates"]
    ])
    compatible = [column for column in alternates if column is earlier or _same_panel(anchor, column)]
    resolved = {}
    for name, original in anchor.items():
        if original.get("issue") == "ambiguous_decimal":
            resolved[name] = original
            continue
        preserved = earlier[name] if earlier else None
        if preserved and (not _usable(preserved) or not _overlap(grid_box, preserved["source_coordinates"])):
            preserved = None
        groups = defaultdict(list)
        if _usable(original):
            groups[reading_identity(original)].append(original)
        for column in compatible:
            item = column[name]
            if preserved is item or _usable(item) and _confidence(item) >= 65 and _overlap(
                original["source_coordinates"] or anchor_box, item["source_coordinates"],
            ):
                groups[reading_identity(item)].append(item)

        supported = [items for items in groups.values() if len(items) > 1 or _confidence(items[0]) >= 80]
        selected = original if _usable(original) or not preserved else preserved
        challenger = len(supported) == 1 and _usable(selected) and _confidence(selected) >= 40 and (
            reading_identity(selected) != reading_identity(supported[0][0])
        )
        if challenger or len(supported) > 1:
            options = [max(items, key=_confidence) for items in supported]
            if challenger:
                options.insert(0, selected)
            conflicts.append({"field": f"nutrients.{name}", "basis": basis, "alternatives": options})
            selected = {**_field(None), "issue": "conflicting_ocr_passes", "candidates": options}
        elif len(supported) == 1 and (not _usable(selected) or _confidence(selected) < 40):
            selected = max(supported[0], key=_confidence)
        if selected.get("ocr_confidence") is not None and _confidence(selected) < 40 and selected["value"] is not None:
            selected = {**selected, "detected_value": selected["value"], "value": None, "issue": "low_confidence"}
        if len(groups) > 1 and not selected.get("candidates"):
            selected = {**selected, "candidates": [max(items, key=_confidence) for items in groups.values()]}
        resolved[name] = selected
    _validate_amounts(resolved, basis)
    return resolved


def reconcile_nutrition(parsed, lines, alternate_passes, grid=None, *, grid_decimal_issues=()):
    """Retain the full-image fields and reconcile explicit nutrition columns."""
    original = nutrition_readings(parsed, lines)
    alternates = [nutrition_readings(entry["parsed"], entry["lines"]) for entry in alternate_passes]
    conflicts = []
    basis_field = parsed["extracted_fields"]["basis"]
    columns = {basis: _resolve_column(column, [entry[basis] for entry in alternates if basis in entry and basis], basis, conflicts)
               for basis, column in original.items()}
    if grid:
        grid_parsed, grid_lines, grid_box, isolated = grid
        basis_readings = matching_ocr_lines(basis_field.get("source_text"), lines)
        anchored_header = any(_overlap(grid_box, line["source_coordinates"]) for line in basis_readings)
        for basis, column in nutrition_readings(grid_parsed, grid_lines).items():
            comparable = [entry[basis] for entry in [original, *alternates] if basis in entry and not isolated]
            earlier = original.get(basis) if anchored_header and not isolated else None
            if basis in original and earlier is None and not any(_same_panel(column, entry) for entry in comparable):
                # Keep disjoint text readings available to review without fusing panels.
                parsed.setdefault("other_nutrition_readings", []).append({"basis": basis, "nutrients": columns[basis]})
            conflicts[:] = [entry for entry in conflicts if entry["basis"] != basis]
            columns[basis] = _resolve_column(column, comparable, basis, conflicts, grid_box=grid_box, earlier=earlier)
        if None in columns and len(columns) > 1:
            if any(item.get("source_text") for item in columns[None].values()):
                parsed.setdefault("other_nutrition_readings", []).append({"basis": None, "nutrients": columns[None]})
            del columns[None]

    for basis, name, issue in grid_decimal_issues:
        column = columns.get(basis)
        if not column:
            continue
        reading = column[name]
        if _usable(reading) and _overlap(reading.get("source_coordinates"), issue["source_coordinates"]):
            column[name] = {**issue, "basis": basis}
    basis = max(columns, key=lambda key: nutrition_column_rank(key, columns[key], parsed["serving_size_text"]))
    parsed.update(
        nutrients=columns[basis], basis=basis, conflicts=conflicts,
        nutrition_columns=[{"basis": key, "nutrients": values} for key, values in columns.items() if key],
    )
    if grid and basis not in original:
        basis_field = grid[0]["extracted_fields"]["basis"]
    parsed["extracted_fields"].update(nutrients=columns[basis], basis={**basis_field, "value": basis})
