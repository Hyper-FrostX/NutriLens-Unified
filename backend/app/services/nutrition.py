
import math
import re
from typing import Optional

# Explicit conversion assumption:
# 1 teaspoon of sugar is approximately 4 grams.
GRAMS_PER_TEASPOON_SUGAR = 4.0

# The score retains its historical reference amounts. The 50 g total sugar
# comparator is project-defined. FSSAI uses 50 g for added sugar only.
DAILY_REFERENCE_LIMITS = {
    "sugar_g": 50.0,
    "sodium_mg": 2000.0,
    "saturated_fat_g": 22.0,
}
FSSAI_LABEL_REFERENCE_URL = (
    "https://stg-old.fssai.gov.in/upload/uploadfiles/files/"
    "Comp_Labelling%20Display_Version%20VIII_09_09_2025.pdf#page=10"
)

# Project-configurable contribution bands. These are informational bands
# against the references above, not official nutrition grades.
EXCESS_CONTRIBUTION_BANDS = {
    "lower_max_percent": 15.0,
    "moderate_max_percent": 30.0,
}
HEALTH_SCORE_WEIGHTS = {
    "sugars": 35.0,
    "sodium": 35.0,
    "saturated_fat": 30.0,
}
HEALTH_SCORE_MINIMUM_CATEGORIES = 2
HEALTH_SCORE_VERSION = "labellens-health-score-v2"
HEALTH_SCORE_FORMULA = (
    "For each assessed category, penalty = min(category weight, "
    "category weight * comparison amount / project reference). "
    "Metric servings are converted to per 100 g or per 100 ml. Other "
    "clearly declared serving sizes support a serving-only score. "
    "Score = max(0, round(100 - sum(penalties))). At least two of three "
    "categories must be assessable. Total sugar is preferred; added sugar "
    "is used as a lower bound on the sugar penalty when total sugar is unavailable."
)
EXCESS_THRESHOLD_SOURCE = (
    "FSSAI adult label references: 50 g added sugar, 2,000 mg sodium, "
    "22 g saturated fat. LabelLens defines the 50 g total sugar "
    "comparison and the contribution bands."
)
_SERVING_SIZE_PATTERN = re.compile(
    r"^\s*(?:about\s+|approx\.?\s*)?"
    r"(?:\d+(?:\.\d+)?|\d+\s*/\s*\d+)\s*"
    r"(?:g|gms?|grams?|kg|ml|millilit(?:er|re)s?|l|lit(?:er|re)s?|"
    r"oz|ounces?|fl\.?\s*oz|cups?|tbsp|tsp|pieces?|packs?|packet(?:s)?|"
    r"cookies?|bars?|slices?|bottles?|cans?|servings?|portions?|"
    r"pouches?|biscuits?|scoops?|containers?|items?|units?)"
    r"(?:\s*\([^)]*\))?\s*$"
    r"|^\s*(?:about\s+|approx\.?\s*)?\d+(?:\.\d+)?\s*.*?\(\s*\d+(?:\.\d+)?\s*(?:g|grams?|kg|ml|l|oz|fl\.?\s*oz)\s*\)\s*$",
    re.IGNORECASE,
)
_METRIC_AMOUNT = (
    r"(?P<amount>\d+(?:[.,]\d+)?)\s*"
    r"(?P<unit>kg|g|gms?|grams?|ml|millilit(?:er|re)s?|l|lit(?:er|re)s?)\b"
)
_CONVERTIBLE_SERVING_SIZE_PATTERN = re.compile(
    rf"^\s*(?:(?:about|approx\.?)\s+)?{_METRIC_AMOUNT}\s*(?:\([^)]*\))?\s*$", re.I,
)
_METRIC_IN_PARENS_PATTERN = re.compile(rf"\(\s*{_METRIC_AMOUNT}\s*\)\s*$", re.I)
_NET_QUANTITY_PATTERN = re.compile(
    r"^(?:net (?:wt\.?|weight|quantity|volume|contents?)\s*[:.]?\s*)?"
    r"(\d+(?:\.\d+|,\d{1,2})?\s*(?:kg|g(?:ms?)?|grams?|ml|millilit(?:er|re)s?|l|lit(?:er|re)s?))$", re.I,
)


def metric_serving_amount(text: str | None) -> tuple[float, str] | None:
    """Return an explicitly declared serving in grams or millilitres."""
    if not text:
        return None
    match = _CONVERTIBLE_SERVING_SIZE_PATTERN.fullmatch(text) or _METRIC_IN_PARENS_PATTERN.search(text)
    if match is None:
        return None
    amount = float(match.group("amount").replace(",", "."))
    unit = match.group("unit").casefold()
    if unit == "kg" or unit.startswith("l"):
        amount *= 1000
    if not math.isfinite(amount) or amount <= 0:
        return None
    return amount, "per_100g" if unit in {"kg", "g", "gm", "gms", "gram", "grams"} else "per_100ml"


def metric_package_amount(text: str | None) -> tuple[float, str] | None:
    match = _NET_QUANTITY_PATTERN.fullmatch((text or "").strip())
    return metric_serving_amount(match[1]) if match else None


def has_declared_serving_size(text: str | None) -> bool:
    if metric_serving_amount(text) is not None:
        return True
    if not text or not _SERVING_SIZE_PATTERN.fullmatch(text):
        return False
    numbers = re.search(r"(\d+(?:\.\d+)?)(?:\s*/\s*(\d+))?", text)
    if numbers is None:
        return False
    return float(numbers[1]) > 0 and (numbers[2] is None or int(numbers[2]) > 0)


def convert_per_serving_to_100_basis(
    value: float,
    serving_size_text: str | None,
) -> dict[str, float | str] | None:
    """Convert only when a per-serving mass or volume uses known metric units."""
    if not math.isfinite(value) or value < 0:
        raise ValueError("Nutrient values must be finite and non-negative.")
    metric = metric_serving_amount(serving_size_text)
    if metric is None:
        return None
    serving_amount, basis = metric
    normalized = value / serving_amount * 100
    if not math.isfinite(normalized):
        return None
    return {
        "value": round(normalized, 4),
        "basis": basis,
    }


def sugar_to_teaspoons(sugar_g: float) -> float:
    """Convert grams of sugar into approximate teaspoons."""
    if not math.isfinite(sugar_g):
        raise ValueError("Sugar must be finite.")

    if sugar_g < 0:
        raise ValueError("Sugar cannot be negative.")

    return round(sugar_g / GRAMS_PER_TEASPOON_SUGAR, 2)


def assess_nutrient(
    value: Optional[float],
    daily_limit: float,
) -> dict:
    """
    Assess a nutrient amount against a daily reference limit.

    Initial project-defined bands:
    - good: below 15%
    - caution: 15% through 30%
    - high: above 30%

    The percentage is meaningful only when the value and limit
    use the same unit and represent comparable quantities.
    """
    if not math.isfinite(daily_limit):
        raise ValueError("Daily reference limit must be finite.")

    if value is None:
        return {
            "value": None,
            "percentage_of_daily_limit": None,
            "level": "unknown",
        }

    if not math.isfinite(value):
        raise ValueError("Nutrient values must be finite.")

    if value < 0:
        raise ValueError("Nutrient values cannot be negative.")

    if daily_limit <= 0:
        raise ValueError("Daily reference limit must be positive.")

    percentage = (value / daily_limit) * 100

    if percentage < 15:
        level = "good"
    elif percentage <= 30:
        level = "caution"
    else:
        level = "high"

    return {
        "value": value,
        "percentage_of_daily_limit": round(percentage, 2),
        "level": level,
    }


def calculate_health_score(
    *,
    sugar_g: float | None,
    added_sugar_g: float | None,
    sodium_mg: float | None,
    saturated_fat_g: float | None,
    basis: str | None,
    units: dict[str, str | None],
    serving_size_text: str | None,
) -> dict:
    """Calculate the experimental Label Lens score from valid reported data."""
    candidates = {
        "total_sugar": (sugar_g, units.get("total_sugar"), "g"),
        "added_sugar": (added_sugar_g, units.get("added_sugar"), "g"),
        "sodium": (sodium_mg, units.get("sodium"), "mg"),
        "saturated_fat": (
            saturated_fat_g,
            units.get("saturated_fat"),
            "g",
        ),
    }
    valid_basis = basis in {"per_serving", "per_100g", "per_100ml"}
    serving_size_valid = has_declared_serving_size(serving_size_text)
    metric = metric_serving_amount(serving_size_text) if basis == "per_serving" else None
    comparison_basis = metric[1] if metric else basis if valid_basis else None

    def valid_candidate(name: str) -> bool:
        value, unit, expected_unit = candidates[name]
        return (
            value is not None
            and math.isfinite(value)
            and value >= 0
            and unit == expected_unit
        )

    category_inputs: list[tuple[str, str, float, str, float]] = []
    sugar_name = (
        "total_sugar"
        if valid_candidate("total_sugar")
        else "added_sugar"
        if valid_candidate("added_sugar")
        else None
    )
    if sugar_name is not None:
        category_inputs.append(
            (
                "sugars",
                "Total sugar" if sugar_name == "total_sugar" else "Added sugar",
                candidates[sugar_name][0],
                candidates[sugar_name][1],
                DAILY_REFERENCE_LIMITS["sugar_g"],
            )
        )
    for name, label, reference_key in (
        ("sodium", "Sodium", "sodium_mg"),
        ("saturated_fat", "Saturated fat", "saturated_fat_g"),
    ):
        if valid_candidate(name):
            category_inputs.append(
                (
                    name,
                    label,
                    candidates[name][0],
                    candidates[name][1],
                    DAILY_REFERENCE_LIMITS[reference_key],
                )
            )

    unavailable_reasons = []
    if not valid_basis:
        unavailable_reasons.append(
            "Confirm a per-serving, per-100 g or per-100 ml declaration to calculate the score."
        )
    elif basis == "per_serving" and not serving_size_valid:
        unavailable_reasons.append(
            "A clear, non-zero serving size is required for per-serving data."
        )

    valid_categories = category_inputs if valid_basis and (
        basis != "per_serving" or serving_size_valid
    ) else []
    missing = [
        label for key, label in (("sugars", "total or added sugar"), ("sodium", "sodium or salt"),
                                ("saturated_fat", "saturated fat"))
        if key not in {item[0] for item in category_inputs}
    ]
    if missing:
        unavailable_reasons.append(f"Missing usable label values for {', '.join(missing)}.")
    factors = []
    total_penalty = 0.0
    factor_basis = (
        f"per serving ({serving_size_text.strip()})"
        if basis == "per_serving" and serving_size_text
        else "per 100 g"
        if basis == "per_100g"
        else "per 100 ml"
        if basis == "per_100ml"
        else "unconfirmed basis"
    )
    for category, label, value, unit, reference in valid_categories:
        weight = HEALTH_SCORE_WEIGHTS[category]
        equivalent = convert_per_serving_to_100_basis(value, serving_size_text) if metric else None
        if metric and equivalent is None:
            continue
        compared_value = equivalent["value"] if equivalent else value
        penalty = weight * min(compared_value / reference, 1)
        total_penalty += penalty
        factors.append(
            {
                "category": category,
                "nutrient": label,
                "value": value,
                "unit": unit,
                "basis": basis,
                "comparison_value": compared_value,
                "comparison_basis": comparison_basis,
                "serving_size_text": (
                    serving_size_text if basis == "per_serving" else None
                ),
                "reference_value": reference,
                "weight": weight,
                "penalty": round(penalty, 2),
                "explanation": (
                    f"{label} is {value:g} {unit} {factor_basis}. "
                    + (f"The comparison uses {compared_value:g} {unit} per 100 "
                       f"{'g' if comparison_basis == 'per_100g' else 'ml'}. " if equivalent else "")
                    + f"That contributes a {penalty:.2f}-point penalty on a {weight:g}-point scale."
                ),
            }
        )
    completeness = {
        "assessed": len(factors),
        "total": len(HEALTH_SCORE_WEIGHTS),
        "text": f"{len(factors)} of {len(HEALTH_SCORE_WEIGHTS)} nutrient categories assessed",
    }

    if len(factors) < HEALTH_SCORE_MINIMUM_CATEGORIES:
        if not valid_categories:
            unavailable_reasons.append(
                "No nutrient category has both a usable value and unit."
            )
        else:
            unavailable_reasons.append(
                "At least two valid nutrient categories are required."
            )
        return {
            "status": "unavailable",
            "score_version": HEALTH_SCORE_VERSION,
            "comparison_basis": None,
            "score": None,
            "data_completeness": completeness,
            "factors": factors,
            "missing_categories": missing,
            "explanation": " ".join(unavailable_reasons),
            "formula": HEALTH_SCORE_FORMULA,
        }

    score = max(0, round(100 - total_penalty))
    missing_weight = sum(
        weight for category, weight in HEALTH_SCORE_WEIGHTS.items()
        if category not in {factor["category"] for factor in factors}
    )
    if sugar_name == "added_sugar":
        sugar_factor = next((factor for factor in factors if factor["category"] == "sugars"), None)
        if sugar_factor:
            missing_weight += HEALTH_SCORE_WEIGHTS["sugars"] - sugar_factor["penalty"]
            missing.append("total sugar (added sugar provides a lower bound)")
    score_interval = {
        "min": max(0, round(100 - total_penalty - missing_weight)),
        "max": score,
    }
    return {
        "status": "available",
        "score_version": HEALTH_SCORE_VERSION,
        "comparison_basis": comparison_basis,
        "score": score,
        "coverage": "partial" if missing_weight else "full",
        "score_interval": score_interval,
        "classification": None if missing_weight else "Higher" if score >= 75 else "Moderate" if score >= 45 else "Lower",
        "missing_categories": missing,
        "data_completeness": completeness,
        "factors": factors,
        "explanation": (
            "Experimental LabelLens assessment using the available nutrient values. "
            + ("Compare products only on the same per-100 basis."
               if comparison_basis in {"per_100g", "per_100ml"}
               else "This score applies to the declared serving only.")
        ),
        "formula": HEALTH_SCORE_FORMULA,
    }


def analyze_nutrition(
    sugar_g: Optional[float],
    sodium_mg: Optional[float],
    saturated_fat_g: Optional[float],
    basis: str,
) -> dict:
    """
    Analyze nutrition values using their stated measurement basis.

    basis must be 'per_serving', 'per_100g', or 'per_100ml'.
    Values must all refer to the same basis.
    """
    if basis not in {"per_serving", "per_100g", "per_100ml"}:
        raise ValueError(
            "Basis must be 'per_serving', 'per_100g', or 'per_100ml'."
        )

    nutrients = {
        "sugar": assess_nutrient(
            sugar_g, DAILY_REFERENCE_LIMITS["sugar_g"]
        ),
        "sodium": assess_nutrient(
            sodium_mg, DAILY_REFERENCE_LIMITS["sodium_mg"]
        ),
        "saturated_fat": assess_nutrient(
            saturated_fat_g,
            DAILY_REFERENCE_LIMITS["saturated_fat_g"],
        ),
    }

    percentage_context = {
        "per_serving": (
            "Percentages represent contribution to the project's daily "
            "reference from one reported serving."
        ),
        "per_100g": (
            "Percentages represent contribution to the project's daily "
            "reference from 100 g of the product."
        ),
        "per_100ml": (
            "Percentages represent contribution to the project's daily "
            "reference from 100 ml of the product."
        ),
    }[basis]

    return {
        "basis": basis,
        "percentage_context": percentage_context,
        "nutrients": nutrients,
        "sugar_teaspoons": (
            sugar_to_teaspoons(sugar_g)
            if sugar_g is not None
            else None
        ),
        "note": (
            "Thresholds and good/caution/high bands are preliminary, "
            "project-defined informational references only. They are not "
            "official nutritional, health, medical, or regulatory grades, "
            "and are not medical advice."
        ),
    }


def analyze_excess_nutrients(
    *,
    sugar_g: float | None,
    added_sugar_g: float | None,
    sodium_mg: float | None,
    saturated_fat_g: float | None,
    basis: str | None,
    units: dict[str, str | None],
    serving_size_text: str | None,
) -> list[dict]:
    """Return cautious, per-nutrient contribution assessments for a label."""
    definitions = (
        ("total_sugar", "Total sugar", sugar_g, "g", "sugar_g"),
        ("added_sugar", "Added sugar", added_sugar_g, "g", "sugar_g"),
        ("sodium", "Sodium", sodium_mg, "mg", "sodium_mg"),
        (
            "saturated_fat",
            "Saturated fat",
            saturated_fat_g,
            "g",
            "saturated_fat_g",
        ),
    )
    valid_basis = basis in {"per_serving", "per_100g", "per_100ml"}
    serving_size_known = has_declared_serving_size(serving_size_text)
    serving = metric_serving_amount(serving_size_text)
    assessments = []

    for nutrient, label, value, expected_unit, reference_key in definitions:
        unit = units.get(nutrient)
        reference = DAILY_REFERENCE_LIMITS[reference_key]
        assessment = {
            "nutrient": nutrient,
            "value": value,
            "unit": unit,
            "basis": basis,
            "project_reference_value": reference,
            "project_reference_unit": expected_unit,
            "threshold_explanation": (
                f"Configured project reference: {reference:g} {expected_unit} "
                f"per day. Lower contribution is below "
                f"{reference * EXCESS_CONTRIBUTION_BANDS['lower_max_percent'] / 100:g} "
                f"{expected_unit}; Moderate is "
                f"{reference * EXCESS_CONTRIBUTION_BANDS['lower_max_percent'] / 100:g} "
                f"to {reference * EXCESS_CONTRIBUTION_BANDS['moderate_max_percent'] / 100:g} "
                f"{expected_unit}; High is above "
                f"{reference * EXCESS_CONTRIBUTION_BANDS['moderate_max_percent'] / 100:g} "
                f"{expected_unit} on the reported basis."
            ),
            "status": "Unable to assess",
            "explanation": "",
            "threshold_source": EXCESS_THRESHOLD_SOURCE,
            "reference_kind": "project_total_sugar_comparator" if nutrient == "total_sugar" else "fssai_adult_label_reference",
            "reference_source_url": None if nutrient == "total_sugar" else FSSAI_LABEL_REFERENCE_URL,
            "contribution_value": None,
            "contribution_basis": None,
            "needs_review": True,
            "percentage_of_project_reference": None,
            "equivalent_value": None,
            "equivalent_basis": None,
        }

        if value is None:
            assessment["explanation"] = (
                f"{label} was not available as a readable label value; "
                "a missing value is not treated as zero."
            )
        elif not math.isfinite(value) or value < 0:
            raise ValueError(f"{label} must be finite and non-negative.")
        elif unit != expected_unit:
            assessment["explanation"] = (
                f"The unit for {label.lower()} is missing or unclear, so "
                "its contribution cannot be assessed."
            )
        elif not valid_basis:
            assessment["explanation"] = (
                "Confirm a per-serving, per-100 g or per-100 ml declaration "
                "to calculate a contribution."
            )
        elif basis == "per_serving" and not serving_size_known:
            assessment["explanation"] = (
                "The serving size is missing or unclear. Confirm the amount "
                "and unit shown on the label before interpreting this value."
            )
        else:
            contribution_value = value
            contribution_basis = basis
            if serving and serving[1] == basis:
                contribution_value = value * (serving[0] / 100)
                contribution_basis = "per_serving"
            if not math.isfinite(contribution_value):
                assessment["explanation"] = "The stated serving and nutrient amount could not be converted."
                assessments.append(assessment)
                continue
            contribution = assess_nutrient(contribution_value, reference)
            equivalent = (
                convert_per_serving_to_100_basis(value, serving_size_text)
                if basis == "per_serving"
                else None
            )
            if equivalent is not None:
                assessment["equivalent_value"] = equivalent["value"]
                assessment["equivalent_basis"] = equivalent["basis"]
            percentage = contribution["percentage_of_daily_limit"]
            if not math.isfinite(percentage):
                assessment["explanation"] = "The nutrient amount is outside the supported calculation range."
                assessments.append(assessment)
                continue
            assessment["contribution_value"] = contribution_value
            assessment["contribution_basis"] = contribution_basis
            assessment["percentage_of_project_reference"] = percentage
            assessment["needs_review"] = False
            if percentage < EXCESS_CONTRIBUTION_BANDS["lower_max_percent"]:
                assessment["status"] = "Lower contribution"
                band_explanation = (
                    f"below {EXCESS_CONTRIBUTION_BANDS['lower_max_percent']:g}% "
                    "of the project's configured daily reference"
                )
            elif (
                percentage
                <= EXCESS_CONTRIBUTION_BANDS["moderate_max_percent"]
            ):
                assessment["status"] = "Moderate"
                band_explanation = (
                    f"{EXCESS_CONTRIBUTION_BANDS['lower_max_percent']:g}% to "
                    f"{EXCESS_CONTRIBUTION_BANDS['moderate_max_percent']:g}% "
                    "of the project's configured daily reference"
                )
            else:
                assessment["status"] = "High"
                band_explanation = (
                    f"more than "
                    f"{EXCESS_CONTRIBUTION_BANDS['moderate_max_percent']:g}% "
                    "of the project's configured daily reference"
                )
            readable_basis = (
                f"per serving ({serving_size_text.strip()})"
                if contribution_basis == "per_serving"
                else "per 100 g"
                if basis == "per_100g"
                else "per 100 ml"
            )
            assessment["explanation"] = (
                f"{contribution_value:g} {unit} {readable_basis} is "
                f"{percentage:g}% of the daily comparison reference. "
                f"The LabelLens band is {band_explanation}."
            )

        assessments.append(assessment)

    return assessments
