import math
from decimal import Decimal
from typing import Any

from app.services.nutrition import metric_package_amount, metric_serving_amount

NUTRITION_INTELLIGENCE_VERSION = "label-lens-nutrition-intelligence-v1"

_FIELDS = {
    "energy_kcal": ("kcal", "energy"),
    "energy_kj": ("kj", "energy_kj"),
    "total_fat_g": ("g", "total_fat"),
    "saturated_fat_g": ("g", "saturated_fat"),
    "trans_fat_g": ("g", "trans_fat"),
    "carbohydrates_g": ("g", "carbohydrates"),
    "sugar_g": ("g", "sugar"),
    "added_sugar_g": ("g", "added_sugar"),
    "protein_g": ("g", "protein"),
    "fiber_g": ("g", "fiber"),
    "sodium_mg": ("mg", "sodium"),
    "salt_g": ("g", "salt"),
    "cholesterol_mg": ("mg", "cholesterol"),
    "potassium_mg": ("mg", "potassium"),
    "phosphorus_mg": ("mg", "phosphorus"),
    "phenylalanine_mg": ("mg", "phenylalanine"),
}
_CANONICAL_FIELDS = {canonical for key, (_, canonical) in _FIELDS.items()
                     if key not in {"energy_kj", "potassium_mg", "phosphorus_mg", "phenylalanine_mg"}}


def _convert_unit(value: float, unit: str | None, expected: str) -> float | None:
    if not math.isfinite(value) or value < 0 or not unit:
        return None
    normalized = unit.casefold().replace(" ", "").replace("μ", "µ")
    conversions = {
        ("mg", "g"): "0.001",
        ("g", "mg"): "1000",
        ("µg", "mg"): "0.001",
        ("µg", "g"): "0.000001",
    }
    if normalized == expected:
        return value
    if (normalized, expected) == ("kj", "kcal"):
        return float(Decimal(str(value)) / Decimal("4.184"))
    factor = conversions.get((normalized, expected))
    if factor is None:
        return None
    converted = float(Decimal(str(value)) * Decimal(factor))
    return converted if math.isfinite(converted) else None


def sodium_from_salt(data: Any) -> float | None:
    """Convert declared salt to sodium equivalent (salt / 2.5)."""
    salt = data.additional_nutrients.get("salt_g")
    if salt is None or salt.value is None:
        return None
    grams = _convert_unit(salt.value, salt.unit, "g")
    sodium = float(Decimal(str(grams)) * 400) if grams is not None else None
    return sodium if sodium is not None and math.isfinite(sodium) else None


def _source_values(data: Any) -> dict[str, tuple[float, str | None]]:
    values: dict[str, tuple[float, str | None]] = {}
    primary = {
        "sugar_g": (data.sugar_g, data.sugar_unit),
        "added_sugar_g": (data.added_sugar_g, data.added_sugar_unit),
        "sodium_mg": (data.sodium_mg, data.sodium_unit),
        "saturated_fat_g": (data.saturated_fat_g, data.saturated_fat_unit),
    }
    for name, (value, unit) in primary.items():
        if value is not None:
            values[name] = (value, unit)

    for name, item in data.additional_nutrients.items():
        value = item.value
        if value is not None and name in _FIELDS:
            # Explicit primary fields take precedence over duplicate extras.
            values.setdefault(name, (value, item.unit))
    sodium_entry = values.get("sodium_mg")
    if sodium_entry is None or _convert_unit(*sodium_entry, "mg") is None:
        sodium = sodium_from_salt(data)
        if sodium is not None:
            values["sodium_mg"] = (sodium, "mg")
    return values


def build_nutrition_intelligence(data: Any, *, excess_nutrients: list | None = None,
                                printed_per_serving: dict | None = None) -> dict:
    source_values = _source_values(data)
    normalized_basis = data.basis if data.basis in {"per_100g", "per_100ml"} else None
    serving = metric_serving_amount(data.serving_size_text)
    if data.basis == "per_serving" and serving is not None:
        normalized_basis = serving[1]
    energy = source_values.get("energy_kcal")
    energy_kj = source_values.pop("energy_kj", None)
    converted_from_kj = bool(energy_kj and (not energy or _convert_unit(*energy, "kcal") is None))
    if converted_from_kj:
        source_values["energy_kcal"] = energy_kj

    density: dict[str, dict] = {}
    per_serving: dict[str, dict] = {}
    for name, (raw_value, raw_unit) in source_values.items():
        expected, canonical = _FIELDS[name]
        value = _convert_unit(raw_value, raw_unit, expected)
        if value is None:
            continue
        per_serving_value = None
        if data.basis == "per_serving":
            per_serving_value = value
        elif (
            data.basis in {"per_100g", "per_100ml"}
            and serving is not None
            and serving[1] == data.basis
        ):
            per_serving_value = value * (serving[0] / 100)
        if per_serving_value is not None and math.isfinite(per_serving_value):
            per_serving[canonical] = {
                "value": per_serving_value,
                "unit": expected,
                "source": "label_value" if data.basis == "per_serving" else "calculated_from_metric_serving_size",
                "converted_from_kj": name == "energy_kcal" and converted_from_kj,
            }
        if normalized_basis and data.basis in {"per_100g", "per_100ml"}:
            density[canonical] = {
                "value": value,
                "unit": expected,
                "basis": data.basis,
                "source_basis": data.basis,
                "normalization": "converted_from_kj" if name == "energy_kcal" and converted_from_kj else "reported_per_100",
            }
        elif data.basis == "per_serving" and serving is not None:
            normalized = value / serving[0] * 100
            if not math.isfinite(normalized):
                continue
            density[canonical] = {
                "value": normalized,
                "unit": expected,
                "basis": normalized_basis,
                "source_basis": "per_serving",
                "normalization": (
                    "converted_from_kj_and_metric_serving_size" if name == "energy_kcal" and converted_from_kj
                    else "calculated_from_metric_serving_size"
                ),
            }

    package = metric_package_amount(getattr(data, "net_quantity", None))
    per_package = {}
    if package and package[1] == normalized_basis:
        per_package = {
            name: {"value": amount["value"] * (package[0] / 100), "unit": amount["unit"],
                   "source": "calculated_for_package", "basis": "per_package"}
            for name, amount in density.items() if math.isfinite(amount["value"] * (package[0] / 100))
        }
    elif data.basis == "per_package":
        per_package = {
            canonical: {"value": value, "unit": expected, "source": "label_value", "basis": "per_package"}
            for name, (raw_value, raw_unit) in source_values.items()
            for expected, canonical in [_FIELDS[name]]
            if (value := _convert_unit(raw_value, raw_unit, expected)) is not None
        }
    for name, item in (printed_per_serving or {}).items():
        if name not in _FIELDS or name == "energy_kj" or item["value"] is None:
            continue
        expected, canonical = _FIELDS[name]
        value = _convert_unit(item["value"], item["unit"], expected)
        if value is not None:
            per_serving[canonical] = {"value": value, "unit": expected, "basis": "per_serving", "source": "label_value"}
    ratios = {}
    energy = density.get("energy")
    protein = density.get("protein")
    sugar = density.get("sugar")
    if energy and energy["value"] > 0 and protein and protein["basis"] == energy["basis"]:
        ratio = protein["value"] / energy["value"] * 100
        if math.isfinite(ratio):
            ratios["protein_g_per_100_kcal"] = round(ratio, 3)
    if energy and energy["value"] > 0 and sugar and sugar["basis"] == energy["basis"]:
        ratio = sugar["value"] / energy["value"] * 400
        if math.isfinite(ratio):
            ratios["sugar_energy_percent"] = round(ratio, 2)

    observations = []
    comparable = density or per_serving
    for nutrient, parent, message in (
        ("added_sugar", "sugar", "Added sugar exceeds total sugar."),
        ("sugar", "carbohydrates", "Total sugar exceeds carbohydrates."),
        ("saturated_fat", "total_fat", "Saturated fat exceeds total fat."),
        ("trans_fat", "total_fat", "Trans fat exceeds total fat."),
    ):
        value, comparison = comparable.get(nutrient), comparable.get(parent)
        if value is not None and comparison is not None and value["value"] > comparison["value"]:
            observations.append(
                {
                    "type": "LABEL_VALUE_INCONSISTENCY",
                    "nutrient": nutrient,
                    "message": f"{message} Check the declared values and units.",
                    "values": {"reported": value, "comparison": comparison},
                }
            )
    if excess_nutrients:
        observations.extend(
            {
                "type": "EXISTING_PROJECT_REFERENCE_ASSESSMENT",
                **item,
            }
            for item in excess_nutrients
        )

    return {
        "version": NUTRITION_INTELLIGENCE_VERSION,
        "status": (
            "available"
            if density or per_serving or per_package
            else "insufficient_data"
        ),
        "reported_basis": data.basis,
        "normalized_basis": normalized_basis,
        "nutrient_density_per_100": density,
        "per_serving": per_serving,
        "per_package": per_package,
        "ratios": ratios,
        "ratio_methods": {
            "protein_g_per_100_kcal": (
                "protein_g_per_100 * 100 / energy_kcal_per_100"
            ),
            "sugar_energy_percent": (
                "sugar_g_per_100 * 4 kcal/g * 100 / energy_kcal_per_100; "
                "4 kcal/g is an approximate calculation factor"
            ),
        },
        "observations": observations,
        "missing_or_unusable_fields": sorted(
            set(_CANONICAL_FIELDS)
            - set(density)
            - set(per_serving)
            - set(per_package)
        ),
        "limitations": [
            "Unit or basis conversions are performed only for recognized units and a stated metric serving size.",
            "Mass and volume bases (per 100 g and per 100 ml) are not treated as interchangeable.",
            "Derived densities do not establish nutrient quality, recommended intake, or medical suitability.",
        ],
    }
