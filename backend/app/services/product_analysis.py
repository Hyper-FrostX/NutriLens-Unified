import re
from collections import Counter
from collections.abc import Sequence
from copy import deepcopy
from typing import Any

from pydantic import ValidationError

from app.schemas.catalog import canonical_gtin
from app.schemas.personalized_analysis import _NUTRIENT_UNITS
from app.schemas.product_analysis import ProductAnalysisInput
from app.services.additive_detector import detect_additives
from app.services.food_scoring import build_food_scores
from app.services.ingredient_allergen_aliases import (
    ALLERGEN_REFERENCE_URL,
    AMBIGUOUS_ALLERGEN_ALIASES,
    SHELLFISH_GROUPS,
)
from app.services.ingredient_analysis import (
    contains_exact_phrase,
    match_allergen_text,
)
from app.services.label_analysis import analyze_label
from app.services.label_parser import (
    _extract_allergen_declarations,
    _extract_ingredients,
    _validate_amounts,
    label_text_lines,
    split_ingredients_text,
)
from app.services.nutrition import (
    DAILY_REFERENCE_LIMITS,
    has_declared_serving_size,
)
from app.services.nutrition_evidence import recover_scoped_qualifier
from app.services.nutrition_intelligence import (
    _convert_unit,
    build_nutrition_intelligence,
    sodium_from_salt,
)
from app.services.personalized_analysis import (
    _PKU_ALIASES,
    _collect_allergen_findings,
    analyze_personalized_label,
    profile_factors,
)
from app.services.personalized_suitability import (
    dietary_conflict_evidence,
    evaluate_product_suitability,
)
from app.services.product_categories import (
    comparison_guidance,
    comparison_style,
    identify_product_category,
    infer_product_category,
    match_catalog_identity,
)

_COMPARISON_NUTRIENTS = {
    "energy": ("energy_kcal", "lower"),
    "energy_kcal": ("energy_kcal", "lower"),
    "calories": ("energy_kcal", "lower"),
    "sugar": ("sugar_g", "lower"),
    "total_sugar": ("sugar_g", "lower"),
    "added_sugar": ("added_sugar_g", "lower"),
    "sodium": ("sodium_mg", "lower"),
    "salt": ("salt_g", "lower"),
    "total_fat": ("total_fat_g", "lower"),
    "carbohydrates": ("carbohydrates_g", "lower"),
    "saturated_fat": ("saturated_fat_g", "lower"),
    "trans_fat": ("trans_fat_g", "lower"),
    "fiber": ("fiber_g", "higher"),
    "fibre": ("fiber_g", "higher"),
    "protein": ("protein_g", "higher"),
}

_REC_NUTRIENT_UNITS = {
    "energy_kcal": "kcal",
    "total_fat_g": "g",
    "saturated_fat_g": "g",
    "trans_fat_g": "g",
    "carbohydrates_g": "g",
    "sugar_g": "g",
    "added_sugar_g": "g",
    "protein_g": "g",
    "fiber_g": "g",
    "sodium_mg": "mg",
}


def _candidate_nutrition_values(data: ProductAnalysisInput) -> tuple[str | None, dict]:
    intelligence = build_nutrition_intelligence(data)
    if intelligence.get("normalized_basis") not in {"per_100g", "per_100ml"}:
        return None, {}
    source_to_field = {
        "energy": "energy_kcal",
        "total_fat": "total_fat_g",
        "saturated_fat": "saturated_fat_g",
        "trans_fat": "trans_fat_g",
        "carbohydrates": "carbohydrates_g",
        "sugar": "sugar_g",
        "added_sugar": "added_sugar_g",
        "protein": "protein_g",
        "fiber": "fiber_g",
        "sodium": "sodium_mg",
    }
    return intelligence["normalized_basis"], {
        source_to_field[name]: item["value"]
        for name, item in intelligence["nutrient_density_per_100"].items()
        if name in source_to_field
        and item.get("basis") == intelligence["normalized_basis"]
    }


def _catalog_product_analysis_input(product, comparison_basis: str) -> ProductAnalysisInput:
    core_fields = {
        "sugar_g": "sugar_g",
        "added_sugar_g": "added_sugar_g",
        "sodium_mg": "sodium_mg",
        "saturated_fat_g": "saturated_fat_g",
    }
    unit_fields = {
        "sugar_g": "sugar_unit",
        "added_sugar_g": "added_sugar_unit",
        "sodium_mg": "sodium_unit",
        "saturated_fat_g": "saturated_fat_unit",
    }
    core = {}
    additional = {}
    product_basis = comparison_basis
    nutrients = [
        nutrient
        for nutrient in product.nutrients
        if nutrient.basis.value == comparison_basis
    ]
    if not nutrients and getattr(product, "serving_size_text", None):
        nutrients = [
            nutrient
            for nutrient in product.nutrients
            if nutrient.basis.value == "per_serving"
        ]
        if nutrients:
            product_basis = "per_serving"
    for nutrient in nutrients:
        mapped = _COMPARISON_NUTRIENTS.get(
            re.sub(r"[^a-z0-9]+", "_", nutrient.nutrient_name.casefold()).strip("_")
        )
        if mapped is None:
            continue
        field_name, _direction = mapped
        unit = nutrient.unit.casefold().strip()
        if field_name in core_fields:
            core_field = core_fields[field_name]
            core[core_field] = float(nutrient.amount)
            core[unit_fields[core_field]] = unit
            continue
        nutrient_name = (
            "energy_kj"
            if field_name == "energy_kcal" and unit == "kj"
            else field_name
        )
        if nutrient_name not in {
            "energy_kcal",
            "energy_kj",
            "total_fat_g",
            "trans_fat_g",
            "carbohydrates_g",
            "protein_g",
            "fiber_g",
            "salt_g",
        }:
            continue
        additional[nutrient_name] = {
            "value": float(nutrient.amount),
            "unit": unit,
        }
    return ProductAnalysisInput(
        product_name=product.product_name,
        product_category=product.category,
        barcode=getattr(product, "barcode", None) if getattr(product, "barcode_source_url", None) else None,
        basis=product_basis,
        serving_size_text=getattr(product, "serving_size_text", None),
        ingredients=[
            item.original_label_text
            for item in getattr(product, "ingredients", [])
        ] or None,
        ingredients_text=getattr(product, "ingredients_text", None),
        allergens=getattr(product, "declared_allergens", None),
        may_contain=getattr(product, "may_contain", None),
        additional_nutrients=additional,
        **core,
    )


def _ambiguous_table(data):
    if data.corrections_confirmed:
        return False
    processing = (data.extraction_metadata or {}).get("processing")
    return (
        _ambiguous_identity(data)
        or isinstance(processing, dict)
        and bool(processing.get("multiple_table_regions") or processing.get("conflicting_nutrition_panels"))
    )


def _ambiguous_identity(data):
    validation = (data.extraction_metadata or {}).get("validation")
    return not data.corrections_confirmed and isinstance(validation, dict) and bool(validation.get("identity_conflict"))


def _same_product_name(current, candidate, brand):
    def normalized(name):
        return " ".join(re.findall(r"[a-z0-9]+", name.casefold()))

    current_name = normalized(current or "")
    candidate_name = normalized(candidate)
    with_brand = normalized(f"{brand or ''} {candidate}")
    return current_name in {candidate_name, with_brand}


def _possibly_same_product(data, candidate, name, brand):
    if _same_product_name(data.product_name, name, brand):
        return True
    scanned, other = canonical_gtin(data.barcode), canonical_gtin(candidate.barcode)
    if scanned and scanned == other:
        return True
    return bool(not data.product_name and data.brand and brand and data.brand.casefold() == brand.casefold()
                and not (scanned and other))


def _report_alternatives(
    data: ProductAnalysisInput,
    products: Sequence,
    *,
    current_user=None,
    knowledge_records=None,
    personalization=(),
) -> dict:
    category_identification = infer_product_category(
        data.product_category,
        data.product_name,
        ingredients=_ingredient_items(data),
        label_text=data.label_text,
        barcode=data.barcode,
        catalog_products=products,
        corrections_confirmed=(
            data.corrections_confirmed
            and bool(data.product_category)
            and data.label_corrections.get("product_category") == data.product_category
        ),
    )
    category = category_identification["category"]
    conditions, allergies = profile_factors(current_user, data.scan_preferences)
    user_profile = getattr(current_user, "health_profile", None)
    preferences = (
        [choice.value for choice in data.scan_preferences.dietary_preferences]
        if data.scan_preferences is not None
        else getattr(user_profile, "dietary_preferences", None) or []
    )
    preferred_goals = (
        [choice.value for choice in data.scan_preferences.nutrition_goals]
        if data.scan_preferences is not None
        else getattr(user_profile, "nutrition_goals", None) or []
    )
    condition_goals = {
        "Diabetes": "lower_sugar",
        "Hypertension": "lower_sodium",
        "High Cholesterol": "lower_saturated_fat",
        "Heart health concerns": "lower_saturated_fat",
        "Heart Health Concerns": "lower_saturated_fat",
        "Heart disease": "lower_saturated_fat",
        "Obesity / Weight Management": "lower_calories",
    }
    concern_goals = {
        "sugar": "lower_sugar", "sodium": "lower_sodium", "saturated_fat": "lower_saturated_fat",
        "trans_fat": "lower_trans_fat",
    }
    priority_goals = list(dict.fromkeys(
        concern_goals[focus] for finding in personalization if (decision := finding.get("decision", {})).get("kind") == "concern"
        and (focus := decision.get("focus_nutrient")) in concern_goals
    ))
    protein_requires_review = bool({"PKU", "Kidney disease"}.intersection(conditions))
    protein_requested = "higher_protein" in preferred_goals or data.recommendation_goal == "higher_protein"
    if protein_requires_review:
        preferred_goals = [goal for goal in preferred_goals if goal != "higher_protein"]
    effective_goal = data.recommendation_goal
    if protein_requires_review and effective_goal == "higher_protein":
        effective_goal = "balanced"
    if effective_goal == "balanced":
        effective_goal = next(iter(priority_goals or preferred_goals), None) or next(
            (condition_goals[condition] for condition in conditions if condition in condition_goals), "balanced"
        )
    goal_guidance = "" if effective_goal == "balanced" else (
        f" For your selected comparison, look for {effective_goal.replace('_', ' ')}."
    )
    base_result = {
        "items": [],
        "category": category,
        "category_identification": category_identification,
        "recommendation_goal": effective_goal,
        "requested_goal": data.recommendation_goal,
        "general_guidance": comparison_guidance(category) + goal_guidance,
    }
    if category in {"soft drinks", "juice"} and any(
        finding.get("decision", {}).get("key") == "sugary_drink" for finding in personalization
    ):
        base_result["general_guidance"] = "Choose water or an unsweetened drink. Compare sugar and total carbohydrates in the same volume."
    elif category and effective_goal in priority_goals:
        nutrient = {"lower_sugar": "total sugar", "lower_sodium": "sodium", "lower_saturated_fat": "saturated fat",
                    "lower_trans_fat": "trans fat"}[effective_goal]
        base_result["general_guidance"] = f"Compare similar products with less {nutrient} on the same basis."
    if allergies or preferences or {"PKU", "Celiac disease"}.intersection(conditions):
        base_result["general_guidance"] += " Check the ingredient list and allergy warnings against your preferences."
    if protein_requested and protein_requires_review:
        base_result["general_guidance"] += " Use your care plan for protein comparisons."
    if not category:
        return {**base_result, "status": "NOT_AVAILABLE",
                "reason": "A comparable product category could not be identified. Check the product name or enter a category in Edit Detected Values."}

    comparison_basis, comparable_current = _candidate_nutrition_values(data)
    if _ambiguous_table(data) or comparison_basis is None or len(comparable_current) < 2:
        return {**base_result, "status": "INSUFFICIENT_DATA",
                "reason": "Confirm at least two nutrient amounts on the same basis. Per-serving values need a serving size in grams or millilitres."}

    recommendations = []
    pipeline = Counter(catalog_records=len(products))
    goal_nutrients = {
        "lower_sugar": "sugar_g",
        "lower_sodium": "sodium_mg",
        "lower_saturated_fat": "saturated_fat_g",
        "lower_trans_fat": "trans_fat_g",
        "lower_carbohydrates": "carbohydrates_g",
        "higher_protein": "protein_g",
        "higher_fiber": "fiber_g",
        "lower_calories": "energy_kcal",
    }
    ranked_goals = list(dict.fromkeys([
        effective_goal, *priority_goals, *preferred_goals,
        *(condition_goals[condition] for condition in conditions if condition in condition_goals),
        *(["lower_carbohydrates"] if "Diabetes" in conditions else []),
        *(["lower_sodium"] if "Heart disease" in conditions else []),
    ]))
    targets = [goal_nutrients[goal] for goal in ranked_goals if goal in goal_nutrients]
    priority_targets = {goal_nutrients[goal] for goal in priority_goals}
    base_result["comparison_goals"] = [goal for goal in ranked_goals if goal in goal_nutrients]
    relevant_nutrients = {
        "sugar_g", "added_sugar_g", "sodium_mg", "saturated_fat_g",
        "energy_kcal", "fiber_g", "protein_g", "carbohydrates_g", "trans_fat_g",
    }
    scanned_style = comparison_style(category, data.product_name)
    for product in products:
        if isinstance(product, dict):
            candidate_input = product.get("input", product)
            if not isinstance(candidate_input, dict) or not candidate_input.get("corrections_confirmed"):
                pipeline["unreviewed_saved_products"] += 1
                continue
            try:
                candidate_data = _label_evidence(ProductAnalysisInput.model_validate(candidate_input))
            except ValidationError:
                pipeline["invalid_saved_products"] += 1
                continue
            product_name = candidate_data.product_name or product.get("product_name")
            brand = candidate_data.brand or product.get("brand")
        else:
            if not getattr(product, "source_url", None):
                pipeline["records_without_source"] += 1
                continue
            product_name = product.product_name
            brand = product.brand
            candidate_data = _catalog_product_analysis_input(product, comparison_basis)

        if not product_name or _possibly_same_product(data, candidate_data, product_name, brand):
            pipeline["same_or_unidentified_product"] += 1
            continue
        pipeline["identified_candidates"] += 1
        candidate_category = identify_product_category(
            candidate_data.product_category, product_name, ingredients=_ingredient_items(candidate_data),
            label_text=candidate_data.label_text,
        )
        if candidate_category != category:
            pipeline["category_mismatch"] += 1
            continue
        # A dry noodle pack and its prepared soup have different nutrient densities.
        if category in {"instant noodles", "instant pasta"} and _prepared_noodles(data) != _prepared_noodles(candidate_data):
            pipeline["preparation_basis_mismatch"] += 1
            continue
        source_style = comparison_style(category, data.product_name)
        candidate_style = comparison_style(category, product_name)
        if category in {"breakfast cereals", "milk", "yogurt"} and source_style and candidate_style and source_style != candidate_style:
            pipeline["subcategory_mismatch"] += 1
            continue
        candidate_basis, candidate_values = _candidate_nutrition_values(candidate_data)
        if candidate_basis != comparison_basis:
            pipeline["measurement_basis_mismatch"] += 1
            continue

        shared = set(comparable_current) & set(candidate_values)
        if len(shared) < 2:
            pipeline["insufficient_shared_nutrients"] += 1
            continue
        if targets and not shared.intersection(targets):
            pipeline["missing_goal_nutrient"] += 1
            continue
        improvements = []
        tradeoffs = []
        for field_name in sorted(shared):
            current_value = comparable_current[field_name]
            alternative_value = candidate_values[field_name]
            better_when = "higher" if field_name in {"fiber_g", "protein_g"} else "lower"
            is_better = (
                alternative_value > current_value
                if better_when == "higher"
                else alternative_value < current_value
            )
            is_worse = (
                alternative_value < current_value
                if better_when == "higher"
                else alternative_value > current_value
            )
            difference = abs(alternative_value - current_value)
            # A catalog suggestion needs a difference visible on an ordinary
            # label and large enough to matter in this comparison.
            resolution = {"energy_kcal": 1, "sodium_mg": 5}.get(field_name, .1)
            if is_better and difference + 1e-9 >= max(resolution, .05 * current_value):
                improvements.append(
                    {
                        "nutrient": field_name,
                        "current_value": current_value,
                        "alternative_value": alternative_value,
                        "unit": (
                            "mg"
                            if field_name == "sodium_mg"
                            else "kcal"
                            if field_name == "energy_kcal"
                            else "g"
                        ),
                        "basis": comparison_basis,
                    }
                )
            elif is_worse:
                tradeoffs.append(
                    {
                        "nutrient": field_name,
                        "current_value": current_value,
                        "alternative_value": alternative_value,
                        "unit": (
                            "mg"
                            if field_name == "sodium_mg"
                            else "kcal"
                            if field_name == "energy_kcal"
                            else "g"
                        ),
                        "basis": comparison_basis,
                    }
                )
        improved_fields = {item["nutrient"] for item in improvements}
        goal_improvements = [name for name in targets if name in improved_fields]
        if targets and not goal_improvements:
            pipeline["no_selected_goal_improvement"] += 1
            continue
        if priority_targets and data.recommendation_goal == "balanced" and not priority_targets.intersection(improved_fields):
            pipeline["no_priority_improvement"] += 1
            continue
        goal_nutrient = next(iter(goal_improvements), None)
        core_nutrients = {"sugar_g", "added_sugar_g", "sodium_mg", "saturated_fat_g"}
        core_improved = any(item["nutrient"] in core_nutrients for item in improvements)
        core_worsened = any(item["nutrient"] in core_nutrients for item in tradeoffs)
        if goal_nutrient is None and core_worsened and not core_improved:
            pipeline["tradeoff_outweighs_improvement"] += 1
            continue
        if any(item["nutrient"] in relevant_nutrients for item in improvements):
            profile_warnings = _candidate_profile_warnings(
                candidate_data, current_user if data.scan_preferences is None else None,
                allergies, conditions, preferences, knowledge_records,
            )
            if any(warning["type"] in {"potential_conflict", "identity_needs_review"} for warning in profile_warnings):
                pipeline["preference_conflict_or_uncertain"] += 1
                continue
            has_profile_factors = bool(allergies or conditions or preferences or preferred_goals or (
                data.scan_preferences is None and getattr(user_profile, "ingredient_exclusions", None)
            ))
            available_candidate_values = set(candidate_values)
            missing_nutrients = sorted(
                set(
                    (
                        "energy_kcal",
                        "total_fat_g",
                        "saturated_fat_g",
                        "trans_fat_g",
                        "carbohydrates_g",
                        "sugar_g",
                        "added_sugar_g",
                        "protein_g",
                        "fiber_g",
                        "sodium_mg",
                    )
                )
                - available_candidate_values
            )
            ingredients_available = bool(candidate_data.ingredients or candidate_data.ingredients_text)
            declared_allergens = candidate_data.allergens or []
            may_contain_declarations = candidate_data.may_contain or []
            candidate_source = (
                product.get("source_provenance") or "user_saved_analysis"
                if isinstance(product, dict)
                else {
                    "source_name": getattr(product, "source_name", None),
                    "source_url": getattr(product, "source_url", None),
                    "source_license": getattr(product, "source_license", None),
                    "verified_on": str(product.verified_on) if getattr(product, "verified_on", None) else None,
                    "verification_level": getattr(product, "verification_level", None),
                    "completeness": (getattr(product, "source_metadata", None) or {}).get("completeness"),
                    "markets": (getattr(product, "source_metadata", None) or {}).get("markets"),
                }
            )
            if isinstance(candidate_source, dict) and not any(candidate_source.values()):
                candidate_source = "catalog_source_not_recorded"
            evidence_level = (
                candidate_source.get("verification_level")
                if isinstance(candidate_source, dict)
                else None
            )
            evidence_rank = {
                "manufacturer": 0,
                "user_confirmed": 1,
                "curated": 2,
                "community": 3,
            }.get(evidence_level, 4)
            goal_current_value = comparable_current.get(goal_nutrient)
            goal_alternative_value = candidate_values.get(goal_nutrient)
            goal_improvement_amount = abs(goal_current_value - goal_alternative_value) if goal_nutrient else 0
            comparison_details = [
                {
                    "nutrient": field_name,
                    "current_value": comparable_current[field_name],
                    "alternative_value": candidate_values[field_name],
                    "unit": (
                        "mg"
                        if field_name == "sodium_mg"
                        else "kcal"
                        if field_name == "energy_kcal"
                        else "g"
                    ),
                    "basis": comparison_basis,
                    "direction": (
                        "higher_is_preferred"
                        if field_name in {"fiber_g", "protein_g"}
                        else "lower_is_preferred"
                    ),
                }
                for field_name in sorted(shared)
            ]
            candidate_style = comparison_style(category, product_name)
            style_gap = int(bool(scanned_style and candidate_style != scanned_style))
            ranking_key = (
                style_gap,
                sum(item["type"] == "precautionary_warning" for item in profile_warnings),
                sum(item["type"] == "needs_review" for item in profile_warnings),
                sum(item["nutrient"] in priority_targets for item in tradeoffs),
                -len(priority_targets.intersection(improved_fields)),
                -len(goal_improvements),
                -sum(len(targets) - targets.index(name) for name in goal_improvements),
                sum(item["nutrient"] in targets for item in tradeoffs),
                -goal_improvement_amount if goal_nutrient else -sum(
                    item["nutrient"] in {"sugar_g", "sodium_mg", "saturated_fat_g"} for item in improvements
                ),
                -sum(
                    (item["current_value"] - item["alternative_value"]) / DAILY_REFERENCE_LIMITS[item["nutrient"]]
                    for item in improvements if item["nutrient"] in DAILY_REFERENCE_LIMITS
                ),
                -len(improvements),
                len(tradeoffs),
                len(missing_nutrients),
                evidence_rank,
                not bool(re.search(r"\b(?:india|indian)\b", str(getattr(product, "source_name", "") or ""), re.I)),
                product_name.casefold(),
            )
            selection_reasons = [
                (
                    f"Compared on {goal_nutrient.replace('_g', '').replace('_mg', '').replace('_kcal', '')}: "
                    f"{goal_alternative_value} versus {goal_current_value} {_REC_NUTRIENT_UNITS.get(goal_nutrient, 'g')} "
                    f"per 100 {comparison_basis.removeprefix('per_100')}."
                    if goal_nutrient
                    else f"Improves {len(improvements)} of {len(shared)} shared label values without an aggregate health score."
                ),
                (
                    "An ingredient list is available."
                    if ingredients_available
                    else "Ingredient list is missing; ingredient transparency could not be assessed."
                ),
            ]
            if not declared_allergens or not may_contain_declarations:
                selection_reasons.append("Allergen or cross-contact information is incomplete. Check the current package.")
            if tradeoffs:
                selection_reasons.append(
                    f"{len(tradeoffs)} nutritional trade-off(s) are listed."
                )
            if missing_nutrients:
                selection_reasons.append(
                    f"Missing candidate nutrient values: {', '.join(missing_nutrients)}."
                )
            recommendations.append(
                {
                    "product": product_name,
                    "brand": brand,
                    "image_url": getattr(product, "image_url", None),
                    "improvements": improvements,
                    "tradeoffs": tradeoffs,
                    "compared_nutrients": sorted(shared),
                    "nutritional_values_considered": comparison_details,
                    "selection_reasons": selection_reasons,
                    "ingredient_transparency": {
                        "ingredient_list": (
                            "provided" if ingredients_available else "not_provided"
                        ),
                        "declared_allergens": "provided" if candidate_data.allergens is not None else "not_provided",
                        "may_contain": "provided" if candidate_data.may_contain is not None else "not_provided",
                        "meaning": "Field availability only; it is not an ingredient safety or completeness determination.",
                    },
                    "allergen_declarations": {
                        "declared": declared_allergens,
                        "may_contain": may_contain_declarations,
                        "cross_contact": candidate_data.cross_contact or [],
                        "status": "provided" if declared_allergens and may_contain_declarations else "incomplete",
                    },
                    "source_provenance": candidate_source,
                    "recommendation_goal": effective_goal,
                    "requested_goal": data.recommendation_goal,
                    "profile_compatibility": (
                        "NEEDS_REVIEW"
                        if profile_warnings
                        else "NO_CONFLICT_FOUND"
                        if has_profile_factors
                        else "NOT_EVALUATED"
                    ),
                    "profile_warnings": profile_warnings,
                    "improved_goals": [goal for goal in ranked_goals if goal_nutrients.get(goal) in goal_improvements],
                    "profile_limitation": (
                        "No text conflict found is not a safety or suitability conclusion; review full labels and unassessed profile factors."
                        if has_profile_factors
                        else "No personal preferences were provided."
                    ),
                    "data_completeness": {
                        "shared_nutrient_count": len(shared),
                        "missing_nutrients": missing_nutrients,
                        "unknown_values_are_not_estimated": True,
                    },
                    "reason": (
                        (
                            f"This stored product improves the {effective_goal.replace('_', ' ')} comparison target; "
                            if goal_nutrient is not None
                            else "This stored product improves at least one shared nutrient; "
                        )
                        + "review the listed trade-offs, missing fields, and full label."
                    ),
                    "limitation": (
                        "This is a nutrient comparison, not a medical, safety, "
                        "or overall-health recommendation."
                    ),
                    "_ranking_key": ranking_key,
                }
            )
            pipeline["eligible"] += 1
    recommendations.sort(key=lambda item: item["_ranking_key"])
    unique = {}
    for item in recommendations:
        key = (item["product"].casefold(), (item["brand"] or "").casefold())
        unique.setdefault(key, item)
    recommendations = list(unique.values())
    if not recommendations:
        base_result["candidate_pipeline"] = dict(pipeline)
        reason_by_stage = (
            ("preference_conflict_or_uncertain", "Matching products were excluded because their ingredient or allergy evidence conflicts with, or is incomplete for, selected preferences."),
            ("measurement_basis_mismatch", "Matching products are available, but their nutrition values use a different or unknown measurement basis."),
            ("insufficient_shared_nutrients", "Matching products are available, but fewer than two nutrient values can be compared on the same basis."),
            ("no_selected_goal_improvement", "Comparable products are available, but none improves the selected nutrition goal."),
            ("tradeoff_outweighs_improvement", "Comparable products are available, but their nutrition trade-offs outweigh the supported improvements."),
            ("category_mismatch", f"No sourced catalog products are currently classified as {category}."),
        )
        for stage, explanation in reason_by_stage:
            if pipeline[stage]:
                base_result["reason"] = explanation
                break
        return {
            **base_result,
            "status": "NOT_AVAILABLE",
            "reason": base_result.get("reason", "No comparable sourced products passed the available nutrition and preference checks."),
        }
    return {
        **base_result,
        "status": "POTENTIAL_ALTERNATIVES",
        "items": [
            {key: value for key, value in item.items() if key != "_ranking_key"}
            for item in recommendations[:3]
        ],
        "candidate_pipeline": dict(pipeline),
        "reason": "Candidates use only actual stored product nutrient values.",
        "comparison_basis": comparison_basis,
        "recommendation_goal": effective_goal,
        "requested_goal": data.recommendation_goal,
        "comparison_goals": base_result["comparison_goals"],
        "ranking_method": (
            "Candidates with known profile conflicts are excluded. Candidates are ranked by product style and review needs, then "
            "selected-goal improvement (or lower sugar, sodium and saturated fat for balanced), "
            "trade-offs, missing nutrients, and product name. No aggregate food-quality score is used."
        ),
    }


def _prepared_noodles(data):
    # As-prepared panels use a different comparison even if both are per 100 g.
    processing = (data.extraction_metadata or {}).get("processing")
    if isinstance(processing, dict) and processing.get("nutrition_as_prepared"):
        return True
    return bool(re.search(
        r"\b(?:as prepared|when prepared|per 100 [gm]l? prepared|after preparation)\b",
        data.label_text or "", re.I,
    ))


def _candidate_profile_warnings(data, user, allergies, conditions, preferences, knowledge_records=None):
    ingredients = _ingredient_items(data) or []
    direct = [*ingredients, *(data.allergens or [])]
    precautions = [*(data.may_contain or []), *(data.cross_contact or [])]
    restrictions = [(f"allergen:{name}", (name,)) for name in allergies]
    if "Celiac disease" in conditions:
        restrictions.append(("condition:Celiac disease", ("Gluten",)))
    dietary_terms = {
        "Gluten-free": ("Gluten",), "Dairy-free": ("Dairy",),
        "Vegetarian": ("Eggs", "Fish", "Shellfish"),
        "Vegan": ("Dairy", "Eggs", "Fish", "Shellfish"),
    }
    restrictions.extend(
        (f"dietary_preference:{preference}", dietary_terms.get(preference, ())) for preference in preferences
    )
    warnings = []
    identity = data.product_name or ""
    for factor, terms in restrictions:
        findings = _collect_allergen_findings(
            allergen_names=terms, ingredient_items=ingredients,
            declared_allergens=data.allergens, may_contain=data.may_contain, cross_contact=data.cross_contact,
            knowledge_records=knowledge_records,
        )
        confirmed = [item["matched_text"] for item in findings if item["severity"] == "detected_concern"]
        possible = [item["matched_text"] for item in findings if item["severity"] != "detected_concern"]
        identity_warning = any(
            (alias := match_allergen_text(term, identity)) and (term, alias) not in AMBIGUOUS_ALLERGEN_ALIASES
            for term in terms
        )
        if factor.startswith("dietary_preference:"):
            preference = factor.split(":", 1)[1]
            confirmed.extend(dietary_conflict_evidence(data, preference, direct))
            identity_warning = identity_warning or bool(dietary_conflict_evidence(data, preference, [identity]))
        warnings.append({
            "type": "potential_conflict" if confirmed else "identity_needs_review" if identity_warning
            else "precautionary_warning" if possible else "needs_review",
            "factor": factor,
            "matched_label_text": list(dict.fromkeys([*confirmed, *possible])),
        })
    profile = getattr(user, "health_profile", None)
    exact_restrictions = [(f"ingredient_exclusion:{term}", (term,))
                          for term in getattr(profile, "ingredient_exclusions", None) or []]
    if "PKU" in conditions:
        exact_restrictions.append(("condition:PKU", _PKU_ALIASES))
    for factor, terms in exact_restrictions:
        confirmed = [text for text in direct if any(contains_exact_phrase(text, term) for term in terms)]
        possible = [text for text in precautions if any(contains_exact_phrase(text, term) for term in terms)]
        warnings.append({
            "type": "potential_conflict" if confirmed else "precautionary_warning" if possible else "needs_review",
            "factor": factor,
            "matched_label_text": list(dict.fromkeys([*confirmed, *possible])),
        })
    return warnings


def _label_evidence(data):
    if data.corrections_confirmed:
        return data
    updates = {}
    if data.label_text:
        lines = label_text_lines(data.label_text)
        if not {"ingredients", "ingredients_text"} & data.model_fields_set:
            ingredients_text, _ = _extract_ingredients(lines)
            if ingredients_text:
                updates["ingredients_text"] = ingredients_text[:20000]
        for field, item in zip(
            ("allergens", "may_contain", "cross_contact"),
            _extract_allergen_declarations(lines), strict=True,
        ):
            if field not in data.model_fields_set and item["value"]:
                updates[field] = item["value"][:100]
    metadata = deepcopy(data.extraction_metadata or {})
    columns = metadata.get("nutrition_columns")
    bounded_fields = set()
    for column in columns if isinstance(columns, list) else []:
        if not isinstance(column, dict) or column.get("basis") != data.basis:
            continue
        nutrients = column.get("nutrients")
        if not isinstance(nutrients, dict):
            continue
        for name, item in nutrients.items():
            if not isinstance(item, dict):
                continue
            recovered = recover_scoped_qualifier(item)
            if not recovered:
                continue
            if not item.get("qualifier"):
                item.update(recovered)
                item["source"] = item.get("source") or "printed_label_excerpt"
            else:
                item["value"] = None
            bounded_fields.add(name)
    if bounded_fields:
        primary = {"sugar_g", "added_sugar_g", "sodium_mg", "saturated_fat_g"}
        for name in bounded_fields & primary:
            updates[name] = None
        additional = dict(data.additional_nutrients)
        for name in bounded_fields - primary:
            if name in additional:
                additional[name] = additional[name].model_copy(update={"value": None})
        updates["additional_nutrients"] = additional
        metadata["nutrition_columns"] = columns
        updates["extraction_metadata"] = metadata
    return data.model_copy(update=updates)


def _ingredient_items(data: ProductAnalysisInput) -> list[str] | None:
    if data.ingredients is not None:
        return list(data.ingredients)
    if data.ingredients_text is not None:
        return split_ingredients_text(data.ingredients_text)
    return None


def _printed_serving_column(data, withheld):
    column = (data.extraction_metadata or {}).get("printed_per_serving")
    if (not isinstance(column, dict) or data.basis not in {"per_100g", "per_100ml"} or data.corrections_confirmed
            or not has_declared_serving_size(data.serving_size_text) or _ambiguous_table(data) or _ambiguous_identity(data)):
        return {}
    amounts = {
        name: {"value": reading["value"], "unit": reading["unit"]}
        for name, reading in column.items() if name not in withheld and isinstance(reading, dict)
        and type(reading.get("value")) in {int, float} and 0 <= reading["value"] <= 1e12
        and isinstance(reading.get("unit"), str)
    }
    _validate_amounts(amounts, "per_serving", serving_size=data.serving_size_text)
    return amounts


def _allergen_status(
    canonical_name: str,
    knowledge_records: list[dict] | None,
) -> str:
    for record in knowledge_records or []:
        if (
            record.get("__allergen_catalog__")
            and record.get("canonical_name", "").casefold()
            == canonical_name.casefold()
        ):
            return record.get("verification_status", "REVIEW_REQUIRED")
    return "REVIEW_REQUIRED"


def _allergen_matches(
    texts: Sequence[str] | None,
    *,
    source: str,
    knowledge_records: list[dict] | None,
) -> list[dict]:
    records = knowledge_records or []
    if not any(record.get("__allergen_catalog__") for record in records):
        from app.data.ingredient_knowledge import get_curated_ingredient_records

        records = [
            *records,
            *(
                record
                for record in get_curated_ingredient_records()
                if record.get("__allergen_catalog__")
            ),
        ]
    matches = []
    seen = set()
    for text in texts or []:
        for record in records:
            if not record.get("__allergen_catalog__"):
                continue
            canonical_name = record["canonical_name"]
            matched_alias = match_allergen_text(
                canonical_name,
                text,
                knowledge_records=records,
            )
            key = (canonical_name.casefold(), source, text.casefold())
            if matched_alias and key not in seen:
                seen.add(key)
                suspected = source == "partial_ingredient" or (canonical_name, matched_alias) in AMBIGUOUS_ALLERGEN_ALIASES
                subgroup = next((group for group, aliases in SHELLFISH_GROUPS.items() if matched_alias in aliases), None)
                matches.append(
                    {
                        "allergen": canonical_name,
                        "matched_text": text,
                        "matched_alias": matched_alias,
                        "source": source,
                        "evidence_status": "needs_verification" if suspected else "label_text_match",
                        "subgroup": subgroup if canonical_name == "Shellfish" else None,
                        "verification_status": _allergen_status(
                            canonical_name,
                            records,
                        ),
                        "interpretation": (
                            "Label text match only; it does not establish "
                            "presence, absence, exposure, or individual "
                            "suitability."
                        ),
                    }
                )
    return matches


def _declaration_section(
    declarations: Sequence[str] | None,
    *,
    source: str,
    knowledge_records: list[dict] | None,
) -> dict:
    return {
        "status": "provided" if declarations else "not_provided",
        "label_text": list(declarations or []),
        "matches": _allergen_matches(
            declarations,
            source=source,
            knowledge_records=knowledge_records,
        ),
        "note": (
            "A listed declaration is reported separately from ingredients; "
            "a missing or unmatched declaration does not establish allergen absence."
        ),
    }


def analyze_product(
    data: ProductAnalysisInput,
    *,
    knowledge_records: list[dict] | None = None,
    current_user=None,
    stored_products: Sequence = (),
) -> dict:
    identity_conflict = _ambiguous_identity(data)
    if identity_conflict:
        data = data.model_copy(update=dict.fromkeys((
            "product_name", "brand", "product_category", "barcode", "ingredients",
            "ingredients_text", "allergens", "may_contain", "cross_contact", "label_text",
        )))
    else:
        data = _label_evidence(data)
    ingredient_items = _ingredient_items(data)
    ingredients_available = bool(ingredient_items)
    identity, identity_source = match_catalog_identity(
        stored_products, product_name=data.product_name, brand=data.brand,
        label_text=data.label_text, barcode=data.barcode,
    )
    exact_identity = identity_source in {"catalog_barcode_match", "catalog_exact_label_match"}
    category = identify_product_category(
        data.product_category,
        data.product_name, ingredients=ingredient_items, label_text=data.label_text,
    )
    if category is None and identity and exact_identity:
        category = identify_product_category(identity.category)
    photographed_identity = (data.extraction_metadata or {}).get("scan_mode") == "ai"
    data = data.model_copy(update={
        "product_category": category,
        "product_name": identity.product_name if identity and exact_identity and not (data.corrections_confirmed or photographed_identity) else (
            data.product_name or (identity.product_name if identity and exact_identity else None)
        ),
        "brand": data.brand or (identity.brand if identity and exact_identity else None),
    })
    readings = {name: {"value": item.value, "unit": item.unit} for name, item in data.additional_nutrients.items()}
    readings.update({
        name: {"value": getattr(data, name), "unit": getattr(data, unit_field)}
        for name, unit_field in _NUTRIENT_UNITS.items()
    })
    _validate_amounts(readings, data.basis, serving_size=data.serving_size_text, net_quantity=data.net_quantity)
    withheld = {
        name: {"detected_value": item["detected_value"], "unit": item["unit"], "basis": data.basis, "issue": item["issue"]}
        for name, item in readings.items() if item.get("issue")
    }
    if withheld:
        data = data.model_copy(update={
            **dict.fromkeys(field for name, unit in _NUTRIENT_UNITS.items() if name in withheld for field in (name, unit)),
            "additional_nutrients": {name: item for name, item in data.additional_nutrients.items() if name not in withheld},
        })
    reported = {}
    updates = {}
    for name, unit_field in _NUTRIENT_UNITS.items():
        value, unit = getattr(data, name), getattr(data, unit_field)
        if value is None:
            continue
        reported[name] = {"value": value, "unit": unit}
        expected = "mg" if name == "sodium_mg" else "g"
        normalized = _convert_unit(value, unit, expected)
        if normalized is not None:
            updates.update({name: normalized, unit_field: expected})
    salt_sodium = sodium_from_salt(data) if "sodium_mg" not in updates else None
    if salt_sodium is not None:
        updates.update(sodium_mg=salt_sodium, sodium_unit="mg")
    if _ambiguous_table(data):
        updates.update(basis=None)
    analysis_input = data.model_copy(update=updates)
    general = analyze_label(analysis_input, knowledge_records=knowledge_records)
    ingredient_analysis = general["ingredient_analysis"]
    additive_analysis = detect_additives(
        ingredient_items, label_identifiers=None if identity_conflict else data.additive_identifiers,
    )

    ingredient_verification = [
        {
            "label_text": item["original_label_text"],
            "matched_name": item["matched_name"],
            "verification_status": item.get("verification_status", "UNVERIFIED"),
            "match_quality": item["match_quality"],
        }
        for item in ingredient_analysis["ingredients"]
    ]
    additive_verification = [
        {
            "name": item["name"],
            "verification_status": item["verification_status"],
        }
        for item in additive_analysis["matched_additives"]
    ]
    ingredient_matches = _allergen_matches(
        ingredient_items or ([data.ingredients_text] if data.ingredients_text else None),
        source="ingredient" if ingredients_available else "partial_ingredient",
        knowledge_records=knowledge_records,
    )
    declared = _declaration_section(
        data.allergens,
        source="declared_allergen",
        knowledge_records=knowledge_records,
    )
    may_contain = _declaration_section(
        data.may_contain,
        source="may_contain",
        knowledge_records=knowledge_records,
    )

    cross_contact = _declaration_section(data.cross_contact, source="cross_contact", knowledge_records=knowledge_records)
    has_allergen_evidence = bool(ingredients_available or data.allergens or data.may_contain or data.cross_contact)

    missing_fields = []
    for field, available in (
        ("nutrient_basis", bool(data.basis)),
        ("ingredients", ingredients_available),
        ("allergen_declarations", bool(data.allergens or data.may_contain or data.cross_contact)),
        ("may_contain_declaration", bool(data.may_contain or data.cross_contact)),
    ):
        if not available:
            missing_fields.append(field)
    missing_fields.extend(
        f"nutrients.{name}"
        for name, value in (
            ("sugar_g", data.sugar_g),
            ("added_sugar_g", data.added_sugar_g),
            ("sodium_mg", data.sodium_mg),
            ("saturated_fat_g", data.saturated_fat_g),
        )
        if value is None
    )
    health_score = general["health_score"]
    if identity_conflict:
        health_score["explanation"] = "The photos contain conflicting product details. Verify that the readings belong to one package."
    elif _ambiguous_table(data):
        health_score["explanation"] = "Multiple nutrition tables were detected. Confirm which readings apply to the product."
    if salt_sodium is not None:
        for factor in health_score["factors"]:
            if factor["category"] == "sodium":
                factor["source"] = "derived_from_declared_salt"
    metadata = data.extraction_metadata or {}
    factor_fields = {
        "Total sugar": "sugar_g", "Added sugar": "added_sugar_g", "Sodium": "sodium_mg",
        "Saturated fat": "saturated_fat_g",
    }
    scored_fields = {
        "nutrients." + ("salt_g" if factor.get("source") == "derived_from_declared_salt"
                        else factor_fields[factor["nutrient"]])
        for factor in health_score["factors"]
    }
    scores_by_field = {}
    entries = metadata.get("fields")
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or entry.get("field_name") not in scored_fields:
            continue
        confidence = entry.get("ocr_confidence")
        if isinstance(confidence, (int, float)) and 0 <= confidence <= 100:
            scores_by_field.setdefault(entry["field_name"], []).append(confidence)
    quality = metadata.get("ocr_quality")
    word_confidence = quality.get("mean_word_confidence") if isinstance(quality, dict) else None
    health_score["input_quality"] = {
        "source": "user_reviewed" if data.corrections_confirmed else (
            "gemini" if metadata.get("scan_mode") == "ai" else "ocr" if metadata else "submitted"
        ),
        "lowest_scoring_field_confidence": (
            min(min(scores) for scores in scores_by_field.values())
            if scored_fields and scores_by_field.keys() == scored_fields else None
        ),
        "ocr_word_confidence": (
            word_confidence if isinstance(word_confidence, (int, float)) and 0 <= word_confidence <= 100 else None
        ),
    }
    profile_result = (
        analyze_personalized_label(
            current_user,
            analysis_input,
            knowledge_records=knowledge_records,
            scan_preferences=data.scan_preferences,
        )
        if current_user is not None or data.scan_preferences is not None
        else None
    )
    nutrition_intelligence = build_nutrition_intelligence(
        analysis_input,
        excess_nutrients=general["excess_nutrients"],
        printed_per_serving=_printed_serving_column(data, withheld),
    )
    if salt_sodium is not None:
        for field in ("nutrient_density_per_100", "per_serving", "per_package"):
            amount = nutrition_intelligence[field].get("sodium")
            if amount is not None and not (field == "per_serving" and data.basis != "per_serving" and amount["source"] == "label_value"):
                amount["derived_from_salt"] = True
    food_personal_suitability = evaluate_product_suitability(
        user=current_user,
        data=analysis_input,
        intelligence=nutrition_intelligence,
        legacy_profile_analysis=profile_result,
        knowledge_records=knowledge_records,
    )
    food_scores = build_food_scores(
        nutrition_intelligence,
        data=data,
        personalized_suitability=food_personal_suitability,
    )
    if profile_result is None:
        personal_suitability = {
            "status": "NOT_EVALUATED",
            "reason": "No personal preferences were supplied.",
        }
    elif profile_result["personal_suitability"]["status"] == "unknown":
        personal_suitability = {
            "status": "INSUFFICIENT_DATA",
            "details": profile_result["personal_suitability"],
        }
    elif profile_result["personal_suitability"]["status"] == "no_profile_factors":
        outcome = food_personal_suitability["status"]
        personal_suitability = {
            "status": outcome if food_personal_suitability["profile_configured"] else "NOT_EVALUATED",
            "details": profile_result["personal_suitability"],
        }
    elif profile_result["personal_suitability"]["detected_concerns"]:
        personal_suitability = {
            "status": "UNSUITABLE",
            "details": profile_result["personal_suitability"],
        }
    elif profile_result["personal_suitability"]["warnings"]:
        personal_suitability = {
            "status": "CAUTION",
            "details": profile_result["personal_suitability"],
        }
    else:
        personal_suitability = {
            "status": "INSUFFICIENT_DATA",
            "details": profile_result["personal_suitability"],
            "reason": "The available label evidence is insufficient to establish suitability or allergen absence.",
        }

    completeness = {
        "status": "complete_for_submitted_fields" if not missing_fields else "partial",
        "provided_fields": [
            field
            for field, available in (
                ("product_name", bool(data.product_name)),
                ("nutrient_basis", bool(data.basis)),
                ("ingredients", ingredients_available),
                ("allergen_declarations", bool(data.allergens or data.may_contain or data.cross_contact)),
                ("may_contain_declaration", bool(data.may_contain or data.cross_contact)),
            )
            if available
        ],
        "missing_fields": missing_fields,
        "health_score_data": health_score["data_completeness"],
        "limitations": [
            "Analysis uses submitted label text and values; it does not verify the physical package.",
            "Ingredient and additive matching does not infer concentration, quantity, or exposure.",
            "A missing or unmatched ingredient/allergen is not evidence of absence or safety.",
            "The health score uses only the existing project-configured nutrient method and is not an official grade or medical advice.",
            *(
                ["No personal preferences were supplied."]
                if profile_result is None
                else ["Personal analysis is limited to the supported profile rules."]
            ),
            (
                "Only actual catalog products and this user's saved reports were considered for alternatives."
                if current_user is not None
                else "Only actual catalog products were considered for alternatives."
            ),
        ],
    }
    summary = (
        "Label-only informational analysis; no medical or safety conclusion is made."
    )
    if data.explanation_level == "detailed":
        summary += (
            f" {health_score['data_completeness']['text']}; "
            f"{len(ingredient_verification)} ingredient matches and "
            f"{len(additive_verification)} additive matches have explicit "
            "verification statuses."
        )

    return {
        "product": {
            "name": data.product_name, "brand": data.brand, "category": category, "net_quantity": data.net_quantity,
            "dietary_declaration": data.dietary_declaration, "servings_per_package": data.servings_per_package,
            "barcode": data.barcode,
            "barcode_status": "verified_match" if identity_source == "catalog_barcode_match" else (
                "unmatched_or_unverified" if data.barcode else "not_provided"
            ),
            "identity_status": (
                "exact_catalog_match" if exact_identity else "probable_catalog_match" if identity
                else "probable_category" if category else "unidentified"
            ),
            "identity_source": identity_source or ("submitted_label" if data.product_name else None),
            "catalog_match": {
                "name": identity.product_name,
                "brand": identity.brand,
                "source_url": identity.source_url,
                "barcode_source_url": identity.barcode_source_url,
                "verified_on": str(identity.verified_on),
            } if identity else None,
        },
        "nutrition": {
            "basis": general["basis"],
            "serving_size_text": data.serving_size_text,
            "serving_size_confirmed": has_declared_serving_size(data.serving_size_text),
            "excess_nutrients": general["excess_nutrients"],
            "health_score": health_score,
            "reported_nutrients": reported,
            "withheld_nutrients": withheld,
            "additional_nutrients": {
                name: nutrient.model_dump()
                for name, nutrient in data.additional_nutrients.items()
                if nutrient.value is not None
            },
            "method_note": general["note"],
        },
        "ingredients": {
            "text": data.ingredients_text,
            "items": ingredient_items or [],
            "analysis": ingredient_analysis,
            "additive_analysis": additive_analysis,
            "verification_statuses": {
                "ingredients": ingredient_verification,
                "additives": additive_verification,
            },
        },
        "allergen_analysis": {
            "status": "findings" if ingredient_matches or data.allergens or data.may_contain or data.cross_contact
                      else "no_findings" if has_allergen_evidence else "insufficient_information",
            "ingredients_available": ingredients_available,
            "reference_url": ALLERGEN_REFERENCE_URL,
            "ingredient_matches": ingredient_matches,
            "declared_allergens": declared,
            "may_contain": may_contain,
            "cross_contact": cross_contact,
            "personal_suitability": personal_suitability,
        },
        "personalized_suitability": personal_suitability,
        "alternatives": _report_alternatives(
            data,
            stored_products,
            current_user=current_user,
            knowledge_records=knowledge_records,
            personalization=food_personal_suitability["assessments"],
        ),
        "food_intelligence": {
            "nutrition": nutrition_intelligence,
            "scores": food_scores,
            "personal_suitability": food_personal_suitability,
        },
        "completeness": completeness,
        "explanation_level": data.explanation_level,
        "summary": summary,
        "note": (
            "Informational label analysis only; not medical advice, a "
            "regulatory or official grade, or a product safety determination."
        ),
    }


_QUESTION_ALLERGEN = re.compile(
    r"\b(?:tree nuts?|peanuts?|ground\s*nuts?|milk|dairy|gluten|wheat|soya?|sesame|"
    r"eggs?|fish|shellfish|crustaceans?|mollus[ck]s?|shrimps?|prawns?|almonds?|"
    r"hazelnuts?|cashews?|nuts?|mustard|sulphites?|sulfites?)\b"
)
_QUESTION_NUTRIENTS = (
    (r"added sugars?", "added_sugar", "added_sugar_g", "Added sugar"),
    (r"sugars?", "sugar", "sugar_g", "Total sugar"),
    (r"sodium", "sodium", "sodium_mg", "Sodium"),
    (r"salt", "salt", "salt_g", "Salt"),
    (r"saturated fat", "saturated_fat", "saturated_fat_g", "Saturated fat"),
    (r"trans fat", "trans_fat", "trans_fat_g", "Trans fat"),
    (r"fat", "total_fat", "total_fat_g", "Total fat"),
    (r"protein", "protein", "protein_g", "Protein"),
    (r"fibre|fiber", "fiber", "fiber_g", "Dietary fibre"),
    (r"kj|kilojoules?", "energy_kj", "energy_kj", "Energy"),
    (r"energy|calories|kcal", "energy", "energy_kcal", "Calories"),
    (r"carbohydrates?|carbs?", "carbohydrates", "carbohydrates_g", "Carbohydrates"),
    (r"cholesterol", "cholesterol", "cholesterol_mg", "Cholesterol"),
)
_PORTION_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_QUESTION_BASIS = {"per_100g": "per 100 g", "per_100ml": "per 100 mL",
                   "per_serving": "per serving", "per_package": "in the whole package",
                   "custom": "for the selected portion"}


def _spoken_amount(value, unit):
    if 0 < value < .0001:
        number = "<0.0001"
    else:
        places = 1 if value >= 10 else 2 if value >= 1 else 4
        number = f"{value:,.{places}f}".rstrip("0").rstrip(".")
    return f"{number} {'kJ' if unit == 'kj' else unit}"


def answer_product_question(
    question: str,
    context: dict[str, Any],
    *,
    explanation_level: str = "standard",
) -> dict:
    """Answer only a small set of factual questions from submitted report data."""
    normalized = re.sub(r"\s+", " ", question.casefold()).strip()

    def response(intent: str, status: str, answer: str, evidence: Any = None) -> dict:
        result = {
            "intent": intent,
            "status": status,
            "answer": answer,
            "limitations": [
                "Answers are grounded only in the report context submitted with this request.",
                "No LLM provider or external source is used.",
                "This is not medical advice or a product safety determination.",
            ],
            "context_scope": (
                "The answer distinguishes submitted product facts from general "
                "catalog information."
            ),
            "response_mode": "DETERMINISTIC_FALLBACK",
            "provider_status": "NO_GENERATIVE_PROVIDER_CONFIGURED",
            "explanation_level": explanation_level,
        }
        if evidence is not None:
            result["evidence"] = evidence
        return result

    if re.fullmatch(r"(?:hello|hi|hey|good (?:morning|afternoon|evening))[!.\s]*", normalized):
        return response("greeting", "answered", "Hi! Ask me about this product’s nutrition, ingredients or allergens.")

    if re.search(r"\b(alternatives?|substitutes?|similar products?|recommend\w*|comparisons?)\b", normalized):
        alternatives = context.get("alternatives")
        if not isinstance(alternatives, dict):
            alternatives = {"status": "NOT_AVAILABLE"}
        items = alternatives.get("items") or []
        if items:
            return response(
                "alternatives",
                "answered",
                "These stored products have better values for at least one shared nutrient. Review the comparisons, trade-offs, and full product labels.",
                items,
            )
        return response(
            "alternatives",
            "unknown",
            str(alternatives.get("reason") or "The report has no comparable stored alternatives."),
            alternatives,
        )

    suitability_terms = re.search(
        r"\b(profile|my preferences|personal suitability|suitable|my condition|"
        r"diabetes|hypertension|high blood pressure|heart disease|celiac|pku|kidney disease|"
        r"ibs|gout|vegan|vegetarian|dairy.free|gluten.free|my allerg(?:y|ies)|"
        r"higher protein|higher fib(?:er|re)|lower (?:sodium|sugar|calories|saturated fat))\b",
        normalized,
    )
    if suitability_terms:
        allergen_context = context.get("allergen_analysis")
        if not isinstance(allergen_context, dict):
            allergen_context = {}
        food_intelligence = context.get("food_intelligence")
        if not isinstance(food_intelligence, dict):
            food_intelligence = {}
        suitability = (
            (food_intelligence.get("personal_suitability") or {})
            or context.get("personalized_suitability")
            or allergen_context.get(
            "personal_suitability"
            )
        )
        if not isinstance(suitability, dict):
            suitability = {"status": "NOT_EVALUATED"}
        assessments = context.get("personalized_findings") or suitability.get("assessments") or []
        if isinstance(assessments, list):
            labels = {"hypertension": "high blood pressure", "lower_sugar": "lower sugar",
                      "lower_sodium": "lower sodium", "higher_fiber": "higher fibre"}
            selected = [item for item in assessments if isinstance(item, dict) and
                        isinstance(item.get("recommendation"), str) and isinstance(item.get("factor"), str)]
            specific = [
                item for item in selected
                if (name := item["factor"].split(":", 1)[-1].casefold()).replace("_", " ") in normalized
                or labels.get(name, name) in normalized
            ]
            overview_question = re.search(
                r"\b(?:my preferences|profile|personal suitability|my condition|my allerg(?:y|ies)|suitable for me)\b",
                normalized,
            )
            relevant = (specific or (selected if overview_question else []))[:2]
            if relevant:
                lines = []
                for finding in relevant:
                    label = finding["factor"].split(":", 1)[-1]
                    label = labels.get(label.casefold(), label.replace("_", " "))
                    amounts = finding.get("nutrients")
                    decision = finding.get("decision")
                    values = [
                        f"{value['label'].lower()} {_spoken_amount(value['value'], value['unit'])} "
                        f"{_QUESTION_BASIS.get(value['basis'], value['basis'].replace('_', ' '))}"
                        for value in (amounts if isinstance(amounts, list) else []) if isinstance(value, dict)
                        and isinstance(value.get("value"), (float, int))
                        and all(isinstance(value.get(key), str) for key in ("label", "unit", "basis"))
                        and (not isinstance(decision, dict) or value.get("nutrient") == decision.get("focus_nutrient"))
                    ]
                    if isinstance(decision, dict) and isinstance(decision.get("title"), str):
                        portion = context.get("displayed_portion")
                        displayed = context.get("displayed_nutrition")
                        nutrient = decision.get("focus_nutrient")
                        field = next((item[2] for item in _QUESTION_NUTRIENTS if item[1] == nutrient), None)
                        if field and isinstance(displayed, dict) and isinstance(portion, str) and portion in _QUESTION_BASIS:
                            group = displayed.get(portion)
                            amount = group.get(field) if isinstance(group, dict) else None
                            if (isinstance(amount, dict) and type(amount.get("value")) in {int, float}
                                    and 0 <= amount["value"] <= 1e12 and amount.get("unit") in {"g", "mg", "kcal", "kj", "kJ"}):
                                values = [f"{_spoken_amount(amount['value'], amount['unit'])} {_QUESTION_BASIS[portion]}"]
                        lines.append(f"{decision['title']}. " + (f"The label reports {values[0]}. " if values else "")
                                     + f"{finding['recommendation']}")
                        continue
                    explanation = finding.get("explanation", "")
                    evidence = finding.get("evidence")
                    if isinstance(evidence, list):
                        values.extend(str(item["matched_text"]) for item in evidence if isinstance(item, dict) and item.get("matched_text"))
                    elif isinstance(evidence, dict) and isinstance(evidence.get("matched_label_text"), list):
                        values.extend(text for text in evidence["matched_label_text"] if isinstance(text, str))
                    print_evidence = ", ".join(dict.fromkeys(values))
                    lines.append(f"For {label}, {explanation}"
                                 + (f" Label evidence includes {print_evidence}." if print_evidence else "")
                                 + f" {finding['recommendation']}")
                return response("personal_suitability", "answered", " ".join(lines), {"assessments": relevant})
        if (diet := re.search(r"\b(vegan|vegetarian|gluten.free|dairy.free)\b", normalized)):
            product = context.get("product")
            claim = product.get("dietary_declaration") if isinstance(product, dict) else None
            term = diet[1].replace("-", " ")
            if isinstance(claim, str) and re.search(rf"\b{re.escape(term).replace(' ', '[- ]')}\b", claim, re.I):
                return response("personal_suitability", "answered", f"The package states “{claim}”.")
            return response("personal_suitability", "unknown", f"The package evidence doesn’t confirm whether it’s {term}.")
        if assessments:
            return response(
                "personal_suitability", "unknown",
                "Select the relevant preference to see its findings for this label.",
            )
        status = suitability.get("status", "NOT_EVALUATED")
        if status in {
            "UNSUITABLE",
            "CAUTION",
            "SUITABLE",
            "UNSUITABLE_BASED_ON_USER_PREFERENCES",
            "POTENTIAL_CONFLICT",
            "NEEDS_REVIEW",
            "SUITABLE_BASED_ON_AVAILABLE_DATA",
        }:
            return response(
                "personal_suitability",
                "answered",
                f"The available profile rules returned {status}. This is a limited label-text assessment, not medical advice or a clinical suitability decision.",
                suitability,
            )
        return response(
            "personal_suitability",
            "unknown",
            "The label alone can’t answer that. Select the relevant preference to see which label details matter. This is not medical advice.",
            suitability,
        )

    if re.search(
        r"\b(safe|safety|healthy|should i eat|medical|diagnos|illness|disease|cure)\b",
        normalized,
    ):
        return response(
            "safety_or_medical",
            "unknown",
            "The submitted label context cannot determine whether this product is safe or medically suitable. This service does not provide medical advice.",
        )

    allergen_analysis = context.get("allergen_analysis")
    if not isinstance(allergen_analysis, dict):
        allergen_analysis = {}
    if re.search(
        r"\b(allergens?|allergies|allergy|may contain|cross.contact|shared equipment|"
        r"peanuts?|milk|dairy|gluten|wheat|soya?|sesame|eggs?|fish|shellfish|"
        r"crustaceans?|mollus[ck]s?|shrimps?|prawns?|almonds?|nuts?|mustard|sulphites?|sulfites?)\b",
        normalized,
    ):
        declared = allergen_analysis.get("declared_allergens", {})
        may_contain = allergen_analysis.get("may_contain", {})
        cross_contact = allergen_analysis.get("cross_contact")
        if not isinstance(cross_contact, dict):
            cross_contact = {}
        if not isinstance(declared, dict):
            declared = {}
        if not isinstance(may_contain, dict):
            may_contain = {}
        evidence = {
            "ingredient_matches": allergen_analysis.get("ingredient_matches", []),
            "declared_allergens": declared.get("label_text"),
            "declared_matches": declared.get("matches", []),
            "may_contain": may_contain.get("label_text"),
            "may_contain_matches": may_contain.get("matches", []),
            "cross_contact": cross_contact.get("label_text"),
            "cross_contact_matches": cross_contact.get("matches", []),
        }
        target = _QUESTION_ALLERGEN.search(normalized)
        if target:
            for wording, section, match_key in (
                ("The package declares", "declared_allergens", "declared_matches"),
                ("The ingredients list", None, "ingredient_matches"),
                ("The package says it may contain", "may_contain", "may_contain_matches"),
                ("The package gives a shared-equipment or facility warning for", "cross_contact", "cross_contact_matches"),
            ):
                entries = [text for text in (evidence.get(section) or []) if isinstance(text, str)]
                entries.extend(item["matched_text"] for item in evidence[match_key] or [] if isinstance(item, dict)
                               and isinstance(item.get("matched_text"), str) and item.get("evidence_status") != "needs_verification")
                matches = [text.rstrip(".") for text in entries if match_allergen_text(target[0], text)]
                if matches:
                    return response("allergens", "answered", f"{wording} {matches[0]}.", evidence)
            return response("allergens", "unknown", f"The available label doesn’t confirm whether this contains {target[0]}. Check the ingredients and allergy statement.", evidence)
        if not any(
            evidence[key]
            for key in evidence
        ):
            return response(
                "allergens",
                "unknown",
                "This report has no matching allergen evidence. Check the current ingredient list and allergy statements.",
                evidence,
            )
        selected_warnings = context.get("personalized_findings")
        if not isinstance(selected_warnings, list):
            intelligence = context.get("food_intelligence")
            personal = intelligence.get("personal_suitability") if isinstance(intelligence, dict) else None
            selected_warnings = personal.get("assessments") if isinstance(personal, dict) else []
        if not isinstance(selected_warnings, list):
            selected_warnings = []
        selected_warnings = [item for item in selected_warnings if isinstance(item, dict)
                             and str(item.get("factor", "")).startswith("allergen:")
                             and item.get("concern_level") in {"high", "review"}]
        if selected_warnings:
            evidence["personalized_findings"] = selected_warnings[:3]
        return response(
            "allergens",
            "answered",
            ("Some label evidence matches your selected allergies. " if selected_warnings else "") +
            "The report shows the matched ingredients and any allergen declarations or cross-contact warnings.",
            evidence,
        )

    ingredients = context.get("ingredients")
    asked_ingredient = re.search(
        r"\b(?:what is|what does|explain|meaning of)\s+(?:the\s+)?([a-z][a-z0-9 -]{1,60}?)(?:\?|$)",
        normalized,
    )
    if asked_ingredient and isinstance(ingredients, dict):
        analysis = ingredients.get("analysis")
        entries = analysis.get("ingredients", []) if isinstance(analysis, dict) else []
        phrase = asked_ingredient.group(1).strip()
        matched = [
            item
            for item in entries
            if isinstance(item, dict)
            and phrase in " ".join(
                str(item.get(key, ""))
                for key in ("original_label_text", "matched_name", "normalized_name")
            ).casefold()
        ]
        if matched:
            return response(
                "ingredient_explanation",
                "answered",
                "Here is the matching ingredient information included in the submitted analysis. Its presence does not establish amount, exposure, or safety.",
                matched,
            )

    additive_code = re.search(
        r"\b(?:ins|e)\s*[- ]?\s*(\d{3,4}[a-z]?(?:\s*\([ivx]+\))?)(?![a-z0-9])",
        question.casefold(),
    )
    if additive_code:
        from app.services.additive_detector import CURATED_ADDITIVES

        wanted = additive_code.group(1).casefold()
        normalized_wanted = re.sub(r"[^a-z0-9]", "", wanted)
        wanted_e_number = "e" + normalized_wanted
        match = next(
            (
                item
                for item in CURATED_ADDITIVES
                if re.sub(r"[^a-z0-9]", "", str(item.get("ins", "")).casefold())
                == normalized_wanted
                or re.sub(r"[^a-z0-9]", "", str(item.get("e_number", "")).casefold())
                == wanted_e_number
            ),
            None,
        )
        if match is None:
            return response(
                "additive_code",
                "unknown",
                "That additive code was not found in the current catalog. No identity or function is inferred.",
            )
        return response(
            "additive_code",
            "answered",
            "This is general catalog information; it does not establish that the additive is present in the submitted product.",
            {
                "name": match.get("name"),
                "ins": match.get("ins"),
                "e_number": match.get("e_number"),
                "function": match.get("purpose"),
                "verification_status": match.get("verification_status"),
            },
        )

    food_intelligence = context.get("food_intelligence")
    if not isinstance(food_intelligence, dict):
        food_intelligence = {}
    food_scores = food_intelligence.get("scores", {})
    if re.search(r"\b(strengths?|best parts?|highlights?)\b", normalized):
        scores = food_scores.get("scores") if isinstance(food_scores, dict) else None
        if not isinstance(scores, dict):
            return response(
                "product_strengths",
                "unknown",
                "No food-intelligence scores were included in the submitted report context.",
            )
        available = {
            name: item
            for name, item in scores.items()
            if isinstance(item, dict) and item.get("score") is not None
        }
        if not available:
            return response(
                "product_strengths",
                "unknown",
                "The submitted report does not include enough data to identify score indicators.",
                scores,
            )
        return response(
            "product_strengths",
            "answered",
            "These are the available project-defined score indicators. They describe only the supplied label data and are not an overall health or safety judgement.",
            available,
        )

    ingredients = context.get("ingredients")
    if re.search(r"\b(additives?|preservatives?|ingredients?|verification)\b", normalized):
        if isinstance(ingredients, dict):
            if "additive" in normalized or "preservative" in normalized:
                evidence = ingredients.get("additive_analysis")
                key = "additives"
            elif "verification" in normalized:
                evidence = ingredients.get("verification_statuses")
                key = "verification_statuses"
            else:
                evidence = ingredients.get("analysis")
                key = "ingredient_analysis"
        else:
            evidence = None
            key = "ingredients"
        if evidence is None or isinstance(evidence, dict) and evidence.get("status") == "Unavailable":
            return response(
                key,
                "unknown",
                "The submitted context does not include analyzed ingredient or additive results.",
            )
        return response(
            key,
            "answered",
            "Here are the matching results from the submitted context. Additive/ingredient matching does not estimate concentration or exposure.",
            evidence,
        )

    nutrition = context.get("nutrition")
    product = context.get("product")
    portion_match = re.search(r"\b(\d{1,2}|one|two|three|four|five) servings?\b", normalized)
    previous = context.get("previous_nutrient")
    refers_to_display = bool(re.search(r"\b(?:this|the selected|my selected) portion\b", normalized))
    refers_to_serving = bool(re.search(r"\b(?:per|one|each|a) serving\b", normalized))
    if re.search(r"\b(?:main|biggest|top) concern\b|\b(?:eat|have) (?:it |this )?(?:every day|daily)\b|\bgood for me\b", normalized):
        findings = context.get("personalized_findings")
        if not isinstance(findings, list):
            suitability = food_intelligence.get("personal_suitability")
            findings = suitability.get("assessments", []) if isinstance(suitability, dict) else []
        conflict = next((item for item in findings if isinstance(item, dict)
                         and item.get("evidence_state") == "confirmed_presence"
                         and isinstance(item.get("factor"), str) and item["factor"].startswith("allergen:")
                         and isinstance(item.get("explanation"), str)), None) if isinstance(findings, list) else None
        if conflict:
            allergen = conflict["factor"].split(":", 1)[1]
            return response("personal_suitability", "answered",
                            f"Your {allergen} preference has a confirmed conflict. {conflict['explanation']}",
                            {"assessments": [conflict]})
        personal_concern = next((item for item in findings if isinstance(item, dict)
                                 and isinstance(item.get("decision"), dict)
                                 and item["decision"].get("kind") in {"conflict", "concern", "caution"}
                                 and isinstance(item["decision"].get("title"), str)
                                 and isinstance(item.get("recommendation"), str)), None) if isinstance(findings, list) else None
        if personal_concern:
            return response("personal_suitability", "answered",
                            f"{personal_concern['decision']['title']}. {personal_concern['recommendation']}",
                            {"assessments": [personal_concern]})
        score = nutrition.get("health_score", {}) if isinstance(nutrition, dict) else {}
        factors = score.get("factors") or [] if isinstance(score, dict) else []
        dominant = max((item for item in factors if isinstance(item, dict) and isinstance(item.get("penalty"), (int, float))
                        and isinstance(item.get("nutrient"), str)), key=lambda item: item["penalty"], default=None)
        if dominant and dominant["penalty"] > 0:
            nutrient = dominant["nutrient"].lower()
            return response("health_score", "answered", f"{nutrient.capitalize()} has the largest effect on this score. Check how much you plan to eat.")
        return response("health_score", "unknown", "The available label doesn’t establish a main concern. Check the ingredients and the amount you plan to eat.")
    if re.search(r"\b(?:serving size|servings per|how many servings|size of (?:a |one |the )?serving)\b", normalized):
        if re.search(r"\b(?:how many servings|servings per)\b", normalized):
            number = product.get("servings_per_package") if isinstance(product, dict) else None
            if isinstance(number, str) and number.strip():
                return response("serving_size", "answered", f"The label reports {number} servings per package.", {"servings_per_package": number})
            return response("serving_size", "unknown", "The report does not include the number of servings per package.")
        serving = (nutrition.get("serving_size_text") if isinstance(nutrition, dict) else None) or context.get("serving_size_text")
        if isinstance(serving, str) and serving.strip():
            return response("serving_size", "answered", f"The reported serving size is {serving}.", {"serving_size": serving})
        return response("serving_size", "unknown", "The report does not include a readable serving size.")

    if re.search(r"\b(score|penalt(?:y|ies)|points?)\b", normalized):
        score = nutrition.get("health_score") if isinstance(nutrition, dict) else None
        if not isinstance(score, dict) or score.get("status") != "available":
            return response("health_score", "unknown", "The report lacks enough usable nutrient evidence to calculate a Health Score.", score)
        score_text = score.get("score")
        interval = score.get("score_interval")
        if score.get("coverage") == "partial" and isinstance(interval, dict):
            score_text = f"{interval.get('min')}–{interval.get('max')}"
        return response(
            "health_score", "answered",
            f"The experimental LabelLens Health Score is {score_text} out of 100. "
            "The report shows the sugar, sodium and saturated-fat penalties used in the calculation.",
            {"health_score": score},
        )

    if portion_match or (previous and (refers_to_display or refers_to_serving)) or re.search(
        r"\b(nutrition|sugars?|sodium|salt|fat|nutrients?|protein|"
        r"fiber|fibre|energy|calories|kcal|kj|kilojoules?|carbohydrates?|carbs?|cholesterol)\b",
        normalized,
    ):
        if not isinstance(nutrition, dict):
            return response(
                "nutrition",
                "unknown",
                "Analyzed nutrition values and the project health score were not available in the submitted context.",
            )
        evidence = {
            "basis": nutrition.get("basis"),
            "excess_nutrients": nutrition.get("excess_nutrients"),
            "health_score": nutrition.get("health_score"),
            "food_intelligence": food_intelligence.get("nutrition"),
            "food_scores": food_scores.get("scores")
            if isinstance(food_scores, dict)
            else None,
        }
        requested = next((item[1:] for item in _QUESTION_NUTRIENTS
                          if re.search(rf"\b(?:{item[0]})\b", normalized)), None)
        if requested is None and (portion_match or refers_to_display or refers_to_serving):
            requested = next((item[1:] for item in _QUESTION_NUTRIENTS if item[1] == previous), None)
            if requested is None and portion_match:
                requested = ("energy", "energy_kcal", "Calories")
        if requested:
            name, key, label = requested
            normalized_report = food_intelligence.get("nutrition")
            selected_basis = (
                "per_serving" if portion_match or refers_to_serving
                else "per_package" if re.search(r"\b(?:pack|package|packet|bottle|container)\b", normalized)
                else "per_100g" if re.search(r"\b(?:per|in)\s+100\s*g\b", normalized)
                else "per_100ml" if re.search(r"\b(?:per|in)\s+100\s*ml\b", normalized) else None
            )
            if refers_to_display and selected_basis is None and context.get("displayed_portion") in tuple(_QUESTION_BASIS):
                selected_basis = context["displayed_portion"]
            basis = selected_basis or nutrition.get("basis")
            displayed = context.get("displayed_nutrition")
            displayed_group = displayed.get(basis) if isinstance(displayed, dict) and isinstance(basis, str) else None
            amount = displayed_group.get(key) if isinstance(displayed_group, dict) else None
            values = nutrition.get("reported_nutrients" if key in _NUTRIENT_UNITS else "additional_nutrients")
            if amount is None and basis == nutrition.get("basis") and isinstance(values, dict):
                amount = values.get(key)
            if not isinstance(amount, dict) and basis != "custom" and isinstance(normalized_report, dict):
                values = normalized_report.get(basis if basis in {"per_serving", "per_package"} else "nutrient_density_per_100")
                amount = values.get(name) if isinstance(values, dict) else None
                if isinstance(amount, dict):
                    basis = amount.get("basis", basis)
                    if selected_basis and basis != selected_basis:
                        amount = None
            evidence["requested_nutrient"] = name
            extraction = context.get("extraction_metadata")
            columns = extraction.get("nutrition_columns") if isinstance(extraction, dict) else None
            label_reading = next(
                (
                    column.get("nutrients", {}).get(key)
                    for column in columns or []
                    if isinstance(column, dict) and column.get("basis") == basis
                    and isinstance(column.get("nutrients"), dict)
                    and isinstance(column.get("nutrients", {}).get(key), dict)
                ),
                None,
            )
            if isinstance(label_reading, dict) and label_reading.get("issue") == "conflicting":
                evidence["label_reading"] = label_reading
                return response(
                    "nutrition", "unknown",
                    f"The saved label evidence has conflicting readings for {label.lower()}, so no single amount is reported.",
                    evidence,
                )
            if isinstance(label_reading, dict) and label_reading.get("qualifier") == "trace":
                evidence["label_reading"] = label_reading
                basis_label = _QUESTION_BASIS.get(basis, "on the label")
                return response(
                    "nutrition", "answered",
                    f"The label reports {label.lower()} as trace {basis_label}; this is not a numeric amount.",
                    evidence,
                )
            qualifier_text = {
                "less_than": "less than",
                "at_most": "at most",
                "greater_than": "greater than",
                "at_least": "at least",
            }.get(label_reading.get("qualifier")) if isinstance(label_reading, dict) else None
            if (qualifier_text and type(label_reading.get("limit")) in {int, float}
                    and label_reading.get("unit") in {"g", "mg", "kcal", "kj", "kJ", "µg", "μg"}
                    and basis in _QUESTION_BASIS):
                evidence["label_reading"] = label_reading
                count = 1
                if portion_match:
                    word = portion_match[1]
                    count = int(word) if word.isdecimal() else _PORTION_WORDS[word]
                limit = label_reading["limit"] * count
                qualifier_basis = (f"for {count} servings" if count > 1 and basis == "per_serving"
                                   else _QUESTION_BASIS[basis])
                return response(
                    "nutrition", "answered",
                    f"The label reports {label.lower()} as {qualifier_text} "
                    f"{_spoken_amount(limit, label_reading['unit'])} "
                    f"{qualifier_basis}; this is a limit, not an exact amount.",
                    evidence,
                )
            if (isinstance(amount, dict) and type(amount.get("value")) in {int, float}
                    and 0 <= amount["value"] <= 1e12
                    and basis in _QUESTION_BASIS and amount.get("unit") in {"g", "mg", "kcal", "kj", "kJ", "µg", "μg"}):
                signal = next((item for item in nutrition.get("excess_nutrients") or []
                               if isinstance(item, dict) and item.get("nutrient") == ("total_sugar" if name == "sugar" else name)), None)
                count = 1
                if portion_match:
                    word = portion_match[1]
                    count = int(word) if word.isdecimal() else _PORTION_WORDS[word]
                qualifier = f"for {count} servings" if count != 1 else _QUESTION_BASIS[basis]
                verb = "are" if name == "carbohydrates" else "is"
                reading = (f"There are {_spoken_amount(amount['value'] * count, amount['unit'])} {qualifier}."
                           if name == "energy" else f"{label} {verb} {_spoken_amount(amount['value'] * count, amount['unit'])} {qualifier}.")
                if signal and re.search(r"\b(?:percent\w*|daily|contribut\w*)\b|%", normalized):
                    reference = signal.get("project_reference_value")
                    if type(reference) in {int, float} and reference > 0 and amount["unit"] == signal.get("project_reference_unit"):
                        percentage = amount["value"] * count / reference * 100
                        reference_label = "daily reference" if signal.get("reference_kind") == "fssai_adult_label_reference" else "LabelLens guide"
                        reading += f" That’s {percentage:.1f}% of the {reference_label}."
                if count == 1 and signal and signal.get("contribution_basis") == basis and "high" in normalized:
                    reading = f"{signal['status']} for {qualifier.removeprefix('per ')}. {reading}" if signal.get("status") else reading
                if amount.get("derived_from_salt"):
                    reading += " This is calculated from the declared salt."
                return response("nutrition", "answered", reading, evidence)
            return response("nutrition", "unknown", f"The label doesn’t give enough information to calculate {label.lower()} for that portion.", evidence)
        if all(value is None for value in evidence.values()):
            return response(
                "nutrition",
                "unknown",
                "Analyzed nutrition values and the project health score were not available in the submitted context.",
                evidence,
            )
        return response(
            "nutrition",
            "answered",
            "These are the submitted label's analyzed nutrient assessments and existing project health score; the score is not an official grade or medical advice.",
            evidence,
        )

    if re.search(r"\b(product name|product called|name of (?:this )?product)\b", normalized):
        product = context.get("product")
        name = product.get("name") if isinstance(product, dict) else context.get("product_name")
        if not name:
            return response("product_name", "unknown", "A product name was not provided in the submitted context.")
        return response("product_name", "answered", f"The submitted product name is {name}.", {"name": name})

    if re.search(r"\b(limitation|limitations|confidence|data completeness|missing|unreadable|uncertain)\b", normalized):
        limitations = context.get("limitations") or context.get("completeness")
        if limitations is None:
            return response(
                "limitations",
                "unknown",
                "No limitations or completeness details were included in the submitted report context.",
            )
        return response(
            "limitations",
            "answered",
            "These limitations describe missing inputs and boundaries of the submitted analysis.",
            limitations,
        )

    return response(
        "unsupported",
        "unknown",
        "I couldn’t find that in this report. Try asking about a nutrient, ingredient or allergen on the label.",
    )
