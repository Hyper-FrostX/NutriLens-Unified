import re
from typing import Any

from app.services.ingredient_allergen_aliases import AMBIGUOUS_ALLERGEN_ALIASES
from app.services.ingredient_analysis import contains_exact_phrase, match_allergen_text
from app.services.label_parser import split_ingredients_text
from app.services.nutrition import FSSAI_LABEL_REFERENCE_URL
from app.services.personalized_analysis import (
    _collect_allergen_findings,
    profile_factors,
)

_GOAL_THRESHOLDS = {
    "lower_sugar": {
        "field": "sugar",
        "basis": "per_100",
        "direction": "at_most",
        "value": 5.0,
        "unit": "g",
    },
    "lower_sodium": {
        "field": "sodium",
        "basis": "per_100",
        "direction": "at_most",
        "value": 120.0,
        "unit": "mg",
    },
    "lower_saturated_fat": {
        "field": "saturated_fat",
        "basis": "per_100",
        "direction": "at_most",
        "value": 1.5,
        "unit": "g",
    },
    "lower_calories": {
        "field": "energy",
        "basis": "per_serving",
        "direction": "at_most",
        "value": 200.0,
        "unit": "kcal",
    },
    "higher_protein": {
        "field": "protein",
        "basis": "per_serving",
        "direction": "at_least",
        "value": 5.0,
        "unit": "g",
    },
    "higher_fiber": {
        "field": "fiber",
        "basis": "per_serving",
        "direction": "at_least",
        "value": 3.0,
        "unit": "g",
    },
}


# FSSAI's non-vegetarian label definition includes eggs and excludes milk.
_NON_VEGETARIAN_TERMS = ("Eggs", "Fish", "Shellfish", "gelatin", "chicken", "beef", "pork", "lard")
_DIETARY_CONFLICT_TERMS = {
    "vegetarian": _NON_VEGETARIAN_TERMS,
    "vegan": (*_NON_VEGETARIAN_TERMS, "Dairy", "honey", "beeswax", "shellac"),
    "gluten-free": ("Gluten",),
    "dairy-free": ("Dairy",),
}
_DIETARY_CLAIMS = {
    "vegetarian": r"vegetarians?",
    "vegan": r"vegans?",
    "gluten-free": r"gluten[ -]+free",
    "dairy-free": r"dairy[ -]+free",
}
_NUTRIENT_NAMES = {
    "carbohydrates": "Total carbohydrates", "sugar": "Total sugars", "added_sugar": "Added sugars",
    "sodium": "Sodium", "saturated_fat": "Saturated fat", "energy": "Calories", "protein": "Protein",
    "fiber": "Dietary fibre", "trans_fat": "Trans fat", "potassium": "Potassium",
    "phosphorus": "Phosphorus", "phenylalanine": "Phenylalanine",
}
_GUIDANCE = {
    "Diabetes": "https://www.cdc.gov/diabetes/healthy-eating/diabetes-meal-planning.html",
    "Hypertension": "https://www.heart.org/en/healthy-living/healthy-eating/eat-smart/sodium/how-much-sodium-should-i-eat-per-day/",
    "Heart disease": "https://www.heart.org/en/healthy-living/healthy-eating/eat-smart/nutrition-basics/understanding-food-nutrition-labels",
    "Kidney disease": "https://www.niddk.nih.gov/health-information/kidney-disease/chronic-kidney-disease-ckd/healthy-eating-adults-chronic-kidney-disease",
    "Celiac disease": "https://www.niddk.nih.gov/health-information/digestive-diseases/celiac-disease/eating-diet-nutrition",
    "PKU": "https://www.fda.gov/food/food-additives-petitions/aspartame-and-other-sweeteners-food",
}
_CLAIMS_GUIDE = "https://www.fssai.gov.in/docs/food-law/regulations/Compendium_Advertising_Claims_Regulations_14_12_2022.pdf#page=9"
_ALLERGY_GUIDE = "https://www.fda.gov/consumers/consumer-updates/have-food-allergies-read-label"
_FRONT_OF_PACK_GUIDE = "https://assets.publishing.service.gov.uk/media/5a80cd03ed915d74e33fc7c5/FoP_Nutrition_labelling_UK_guidance.pdf"
_CONDITION_NUTRIENTS = {
    "Diabetes": ("carbohydrates", "sugar", "added_sugar"),
    "Hypertension": ("sodium",),
    "Heart disease": ("saturated_fat", "trans_fat", "sodium"),
    "Kidney disease": ("sodium", "protein", "potassium", "phosphorus"),
}
_TEXT_EVIDENCE = {
    "confirmed_presence": ("high", "The ingredient list or a printed declaration identifies this match."),
    "possible_presence": ("review", "The ingredient name is ambiguous or the printed statement says it may be present."),
    "cross_contact": ("review", "A shared equipment or facility declaration identifies a cross-contact risk."),
    "no_detected_evidence": ("unknown", "The available label text contains no match. Confirm the full label before relying on it."),
    "insufficient_information": ("unknown", "The available package text is too limited to assess this preference."),
}


def _assessment(
    factor: str,
    status: str,
    explanation: str,
    evidence: Any = None,
    *,
    concern_level: str | None = None,
    evidence_state: str | None = None,
    recommendation: str | None = None,
    nutrients: list[dict] | None = None,
    decision: dict | None = None,
) -> dict:
    result = {
        "factor": factor,
        "status": status,
        "explanation": explanation,
        "concern_level": concern_level or {
            "potential_conflict": "moderate", "matches": "information", "unknown": "unknown",
        }[status],
        "evidence_state": evidence_state or "label_comparison",
        "recommendation": recommendation,
    }
    if evidence is not None:
        result["evidence"] = evidence
    if nutrients:
        result["nutrients"] = nutrients
    if decision:
        result["decision"] = decision
    return result


def _decision(kind, key, title, *, focus=None, references=(), completeness="available", basis=None):
    return {"kind": kind, "key": key, "title": title, "focus_nutrient": focus,
            "basis": basis, "references": list(dict.fromkeys(references)), "evidence_completeness": completeness}


def _printed_claim(data, preference):
    pattern = _DIETARY_CLAIMS[preference]
    lines = [getattr(data, "dietary_declaration", None) or "", *(data.label_text or "").splitlines()]
    return next((line.strip() for line in lines if re.fullmatch(
        rf"\s*(?:suitable\s+for\s+)?(?:certified\s+)?{pattern}\s*[.!]?\s*", line, re.I,
    )), None)


def _label_text(data: Any) -> str:
    sections = [
        data.label_text or "",
        getattr(data, "dietary_declaration", None) or "",
        data.ingredients_text or "",
        " ".join(data.ingredients or []),
        " ".join(data.allergens or []),
        " ".join(data.may_contain or []),
        " ".join(getattr(data, "cross_contact", None) or []),
    ]
    corrections = data.label_corrections or {}
    if data.corrections_confirmed:
        sections.extend(
            str(value)
            for key, value in corrections.items()
            if key in {"ingredients_text", "allergens", "may_contain", "cross_contact"}
            and value is not None
        )
    return " ".join(sections).casefold()


def dietary_conflict_evidence(data: Any, preference: str, direct_ingredients: list[str]) -> list[str]:
    preference = preference.casefold()
    terms = _DIETARY_CONFLICT_TERMS.get(preference)
    if terms is None:
        return []
    evidence = [
        text for text in direct_ingredients if any(
            (alias := match_allergen_text(term, text)) and (term, alias) not in AMBIGUOUS_ALLERGEN_ALIASES
            for term in terms
        )
    ]
    labels = r"(?:veg(?:etarian)?s?|vegans?)" if preference == "vegan" else _DIETARY_CLAIMS[preference]
    statement = re.search(rf"\b(?:non[\s-]*|not\s+(?:suitable\s+for\s+)?)({labels})\b", _label_text(data))
    if statement:
        evidence.append(statement.group())
    if preference in {"vegetarian", "vegan"} and data.corrections_confirmed and data.symbol_review == "NON_VEGETARIAN":
        evidence.append("Non-vegetarian declaration confirmed during review")
    return list(dict.fromkeys(evidence))


def _text_state(findings, *, complete_ingredients, conflicting=False):
    if conflicting:
        return "insufficient_information"
    if any(item["severity"] == "detected_concern" for item in findings):
        return "confirmed_presence"
    if any(item["detection_source"] == "cross_contact" for item in findings):
        return "cross_contact"
    if findings:
        return "possible_presence"
    return "no_detected_evidence" if complete_ingredients else "insufficient_information"


def _condition_amounts(intelligence, names, *, prefer_serving):
    serving = intelligence.get("per_serving", {})
    density = intelligence.get("nutrient_density_per_100", {})
    conflicts = {
        name for item in intelligence.get("observations", [])
        if item.get("type") == "LABEL_VALUE_INCONSISTENCY"
        for name in (item["nutrient"], {
            "added_sugar": "sugar", "sugar": "carbohydrates", "saturated_fat": "total_fat", "trans_fat": "total_fat",
        }.get(item["nutrient"]))
    }
    result = []
    for name in names:
        if name in conflicts:
            continue
        if prefer_serving and (amount := serving.get(name)):
            result.append({**amount, "basis": "per_serving", "label": _NUTRIENT_NAMES[name], "nutrient": name})
        elif amount := density.get(name):
            result.append({**amount, "label": _NUTRIENT_NAMES[name], "nutrient": name})
        elif amount := serving.get(name):
            result.append({**amount, "basis": "per_serving", "label": _NUTRIENT_NAMES[name], "nutrient": name})
    return result


def _sweet_drink(data, amounts, density, ingredients):
    sugar = density.get("sugar", {})
    if data.product_category not in {"soft drinks", "juice"} or sugar.get("basis") != "per_100ml":
        return False
    added = any(item["nutrient"] == "added_sugar" and item["value"] > 0 for item in amounts)
    sweetened = added or any(re.match(r"^(?:added |cane |refined )?(?:sugar|sucrose|glucose syrup)\b", item, re.I)
                             for item in ingredients)
    return sugar["value"] > 2.5 and (sweetened or data.product_category == "juice")


def _condition_decision(condition, data, intelligence, amounts, ingredients):
    density = {item["nutrient"]: item for item in _condition_amounts(
        intelligence, ("sugar", "saturated_fat", "sodium"), prefer_serving=False,
    ) if item["basis"] in {"per_100g", "per_100ml"}}
    by_name = {item["nutrient"]: item for item in amounts}
    references = (_GUIDANCE[condition],)
    focus = amounts[0] if amounts else None
    completeness = "complete" if len(amounts) == len(_CONDITION_NUTRIENTS[condition]) else "partial" if amounts else "missing"

    def finding(kind, key, title, reason, action, primary=focus, *, reference=None):
        return (reason, action, _decision(
            kind, key, title, focus=primary and primary["nutrient"], basis=primary and primary["basis"],
            completeness=completeness, references=(*references, reference) if reference else references,
        ))

    if condition == "Diabetes":
        if _sweet_drink(data, amounts, density, ingredients):
            return finding("concern", "sugary_drink", "Choose a lower-sugar drink",
                           "Sugars count toward the total carbohydrates in your portion.",
                           "Choose water or an unsweetened drink.", by_name.get("sugar"), reference=_CLAIMS_GUIDE)
        sugar = density.get("sugar", {})
        if sugar.get("basis") == "per_100g" and sugar["value"] > 22.5:
            return finding("concern", "high_sugar", "High in sugar",
                           "Sugars count toward the total carbohydrates in your portion.",
                           "Compare lower-sugar options and check total carbs for your portion.", by_name["sugar"],
                           reference=_FRONT_OF_PACK_GUIDE)
        if focus:
            sweetener = any(re.search(r"\b(?:aspartame|sucralose|acesulfame|steviol glycosides|saccharin)\b", item, re.I)
                            for item in ingredients)
            if by_name.get("sugar", {}).get("value") == 0:
                reason = "The label reports zero sugar." + (" A sweetener is listed." if sweetener else "")
                title = "Zero sugar reported · Check total carbs"
            else:
                title, reason = "Check carbs for your portion", "Total carbohydrates include sugars and starches."
            if "carbohydrates" not in by_name:
                reason += " Total carbohydrates are unavailable."
            return finding("consideration", "carbohydrate_portion", title, reason,
                           "Use the total carbs for the amount you plan to have.", by_name.get("carbohydrates") or focus)
    elif condition in {"Hypertension", "Heart disease"}:
        # Adult label references support serving comparisons. Density comparisons
        # use the UK high bands when no verified serving is available.
        comparisons = [("sodium", 2000, 600, 300)]
        if condition == "Heart disease":
            comparisons = [("saturated_fat", 22, 5, 2.5), *comparisons]
        for nutrient, reference, solid, liquid in comparisons:
            amount, per_100 = by_name.get(nutrient, {}), density.get(nutrient, {})
            if not amount:
                continue
            serving_high = amount["basis"] == "per_serving" and amount["value"] >= .20 * reference
            density_high = amount["basis"] != "per_serving" and per_100.get("value", 0) > (
                liquid if per_100.get("basis") == "per_100ml" else solid
            )
            if serving_high or density_high:
                label = _NUTRIENT_NAMES[nutrient].lower()
                action = f"Compare similar products with less {label} on the same basis."
                rule = FSSAI_LABEL_REFERENCE_URL if serving_high else _FRONT_OF_PACK_GUIDE
                return finding("concern", f"high_{nutrient}", f"Choose an option with less {label}",
                               "The verified amount is high on the label comparison used here.", action, amount, reference=rule)
        trans = by_name.get("trans_fat")
        if condition == "Heart disease" and trans and trans["value"] > 0:
            return finding("concern", "trans_fat", "Trans fat is listed", "The label reports a measurable amount of trans fat.",
                           "Compare similar products with less trans fat.", trans)
        if condition == "Hypertension" and density.get("sodium", {}).get("value", float("inf")) <= 120:
            return finding("positive", "lower_sodium", "Low sodium on this label",
                           "The sodium amount meets the label comparison for low sodium.",
                           "Compare sodium in equal portions.", by_name["sodium"], reference=_CLAIMS_GUIDE)
        if focus:
            nutrient = "sodium" if condition == "Hypertension" else "saturated fat, trans fat and sodium"
            return finding("consideration", condition, f"Compare {nutrient}",
                           "The available amounts help compare similar foods.",
                           "Use the same measurement basis when comparing products.")
    elif condition == "Kidney disease":
        missing_minerals = [name for name in ("potassium", "phosphorus") if name not in by_name]
        additive = next((item for item in ingredients if re.search(r"\b\w*phosphates?\b|\bphosphoric acid\b|\bpotassium chloride\b", item, re.I)), None)
        if focus or additive:
            reason = " and ".join(missing_minerals).capitalize() + " amounts are unavailable." if missing_minerals else "The label reports both potassium and phosphorus."
            if additive:
                reason += " A phosphate ingredient or potassium chloride is listed."
            return finding("consideration", "kidney_plan", "Check the amounts your kidney plan tracks", reason,
                           "Compare with your individual kidney care plan and check the label for missing amounts.",
                           by_name.get("potassium") or by_name.get("phosphorus") or focus)
    return finding("incomplete", condition, {
        "Diabetes": "Carbohydrate information unavailable", "Hypertension": "Sodium information unavailable",
        "Heart disease": "Heart-related label values unavailable", "Kidney disease": "Kidney-related label values unavailable",
    }[condition], "Total carbohydrates are unavailable or need review." if condition == "Diabetes"
                   else "The label does not give enough usable amounts for this comparison.",
                   "Check the nutrition panel on the package.")


def _profile_values(user: Any) -> dict:
    profile = getattr(user, "health_profile", None)
    if profile is None:
        return {
            "dietary_preferences": [],
            "ingredient_exclusions": [],
            "nutrition_goals": [],
            "calorie_goal_kcal": None,
            "protein_goal_g": None,
        }
    return {
        "dietary_preferences": list(profile.dietary_preferences or []),
        "ingredient_exclusions": list(profile.ingredient_exclusions or []),
        "nutrition_goals": list(profile.nutrition_goals or []),
        "calorie_goal_kcal": profile.calorie_goal_kcal,
        "protein_goal_g": profile.protein_goal_g,
    }


def evaluate_product_suitability(
    *,
    user: Any,
    data: Any,
    intelligence: dict,
    legacy_profile_analysis: dict | None,
    knowledge_records: list[dict] | None = None,
) -> dict:
    scan_preferences = getattr(data, "scan_preferences", None)
    if user is None and scan_preferences is None:
        return {
            "status": "INSUFFICIENT_INFORMATION",
            "profile_configured": False,
            "assessments": [],
            "profile_alignment_score": None,
            "score_status": "not_evaluated",
            "missing_inputs": ["An authenticated user profile was not available."],
            "explanation": "No profile-based assessment was performed.",
        }

    profile = _profile_values(user)
    conditions, allergens = profile_factors(user, scan_preferences)
    if scan_preferences is not None:
        profile["dietary_preferences"] = list(dict.fromkeys(choice.value for choice in scan_preferences.dietary_preferences))
        profile["nutrition_goals"] = list(dict.fromkeys(choice.value for choice in scan_preferences.nutrition_goals))
        profile.update(ingredient_exclusions=[], calorie_goal_kcal=None, protein_goal_g=None)
    profile_configured = bool(
        conditions
        or allergens
        or profile["dietary_preferences"]
        or profile["ingredient_exclusions"]
        or profile["nutrition_goals"]
        or profile["calorie_goal_kcal"]
        or profile["protein_goal_g"]
    )
    if not profile_configured:
        return {
            "status": "INSUFFICIENT_INFORMATION",
            "profile_configured": False,
            "assessments": [],
            "profile_alignment_score": None,
            "score_status": "not_evaluated",
            "missing_inputs": ["No supported dietary or nutrition preferences are configured."],
            "explanation": "Save supported profile preferences to enable this assessment.",
        }

    assessments = []
    missing = []
    ingredient_values = data.ingredients or split_ingredients_text(data.ingredients_text or "") or []
    partial_ingredients = bool(data.ingredients_text and not ingredient_values)
    direct = list(data.allergens or [])
    declarations_available = bool(direct or data.may_contain or data.cross_contact)
    metadata = getattr(data, "extraction_metadata", None) or {}
    ingredient_scope = metadata.get("ingredient_evidence")
    if not data.corrections_confirmed and ingredient_scope == "partial":
        partial_ingredients = True
    conflict_fields = metadata.get("conflicting_fields")
    conflicts = {field for field in conflict_fields if isinstance(field, str)} if isinstance(conflict_fields, list) else set()
    if data.corrections_confirmed:
        conflicts.clear()

    def label_matches(names):
        findings = _collect_allergen_findings(
            allergen_names=names,
            ingredient_items=ingredient_values or ([data.ingredients_text] if data.ingredients_text else []),
            declared_allergens=data.allergens, may_contain=data.may_contain, cross_contact=data.cross_contact,
            knowledge_records=knowledge_records,
        )
        for finding in findings:
            if (finding["detection_source"] == "ingredient" and (
                partial_ingredients or conflicts.intersection({"ingredients", "ingredients_text"})
            )) or (finding["detection_source"] == "declared_allergen" and "allergens" in conflicts):
                finding.update(severity="warning", category="suspected_match")
        return findings

    def restriction(factor, findings, *, subject):
        kind, preference = factor.split(":", 1)
        diet = kind == "dietary_preference"
        references = (_GUIDANCE[preference],) if preference in _GUIDANCE else (_ALLERGY_GUIDE,)
        state = _text_state(
            findings, complete_ingredients=bool(ingredient_values) and not partial_ingredients,
            conflicting=not findings and bool(conflicts.intersection(
                {"ingredients_text", "ingredients", "allergens", "may_contain", "cross_contact"},
            )),
        )
        level, explanation = _TEXT_EVIDENCE[state]
        completeness = "complete" if ingredient_values and not partial_ingredients else "partial" if findings or declarations_available else "missing"
        if state == "confirmed_presence":
            matched = [item for item in findings if item["severity"] == "detected_concern"]
            allergens_found = {
                "wheat" if item.get("allergen") == "Gluten" and re.search(r"\bwheat\b|\bmaida\b", item.get("matched_alias", ""), re.I)
                else item.get("allergen", "").lower() for item in matched
            } - {""}
            family = next(iter(allergens_found)) if len(allergens_found) == 1 else factor
            label = {"dairy": "milk", "gluten": "gluten-containing ingredients"}.get(family, family)
            title = f"Contains {label}" if family != factor else "Conflicts with your preference"
            recommendation = "Avoid this product if you have this allergy." if kind == "allergen" else (
                "Choose a product that fits this dietary preference." if diet else "Choose a product with verified gluten-free labelling."
            )
            result = _decision("conflict", f"contains:{family}", title, references=references, completeness=completeness)
        elif state in {"possible_presence", "cross_contact"}:
            matches = [item for item in findings if item["detection_source"] == "cross_contact"] if state == "cross_contact" else findings
            family = ",".join(sorted({item.get("allergen", preference) for item in matches}))
            statement = any(item["detection_source"] == "may_contain_statement" for item in matches)
            title = "Shared equipment warning" if state == "cross_contact" else "Possible cross-contact" if statement else "Possible presence"
            if statement and state != "cross_contact":
                explanation = "The package says this allergen may be present."
            recommendation = f"Check the current package or ask the manufacturer if this affects your {subject}."
            result = _decision("caution", f"{state}:{family}", title, references=references, completeness=completeness)
        else:
            recommendation = "Check the full ingredient list and any allergy statements on the package."
            if state == "insufficient_information":
                missing.append(f"label evidence for {preference}")
                recommendation = "Add a clearer ingredient-label photo or check the current package."
            if kind == "allergen":
                title = "Allergen information incomplete" if state == "insufficient_information" else "No matching allergens found in available text"
                key = f"allergens:{state}"
            else:
                title = "Gluten status needs verification" if not diet else "Dietary declarations need verification"
                key = f"dietary:{state}" if diet else factor
            result = _decision("no_signal" if state == "no_detected_evidence" else "incomplete", key, title,
                               references=references, completeness=completeness)
        return _assessment(
            factor, "potential_conflict" if findings else "unknown", explanation, findings,
            concern_level=level, evidence_state=state, recommendation=recommendation, decision=result,
        )

    for allergen in allergens:
        assessments.append(restriction(f"allergen:{allergen}", label_matches([allergen]), subject="allergy"))

    legacy = (legacy_profile_analysis or {}).get("personal_suitability", {})
    by_condition = {item["condition"]: item for item in legacy.get("condition_assessments", [])}
    for condition in conditions:
        factor = f"condition:{condition}"
        if condition == "Celiac disease":
            finding = restriction(factor, label_matches(["Gluten"]), subject="gluten avoidance")
            claim = _printed_claim(data, "gluten-free")
            if (claim and not finding["evidence"] and not conflicts.intersection({"ingredients", "ingredients_text", "allergens", "dietary_declaration"})
                    and not dietary_conflict_evidence(data, "gluten-free", [])):
                finding = _assessment(factor, "matches", "The package carries a gluten-free declaration.", {"claim": claim},
                                      evidence_state="printed_claim", recommendation="Check the current package for this declaration.",
                                      decision=_decision("positive", "claim:gluten-free", "Gluten-free declaration found",
                                                         references=(_GUIDANCE[condition],)))
            assessments.append(finding)
            continue
        if condition == "PKU":
            readings = by_condition.get(condition, {}).get("findings", [])
            findings = [
                {
                    **item["evidence"],
                    "severity": item["severity"],
                }
                for item in readings
            ]
            findings.extend({"matched_text": code, "detection_source": "additive_declaration", "severity": "detected_concern"}
                            for code in data.additive_identifiers
                            if re.fullmatch(r"(?:INS\s*[-:]?\s*|E\s*[- ]?)?951", code, re.I))
            # A dedicated phenylalanine warning can appear outside the ingredient list.
            for line in (data.label_text or "").splitlines():
                if re.search(r"\bcontains\s+(?:a\s+source\s+of\s+)?phenylalanine\b", line, re.I) and not any(
                    line.casefold() == item["matched_text"].casefold() for item in findings
                ):
                    findings.append({"matched_text": line, "detection_source": "declared_allergen", "severity": "detected_concern"})
            finding = restriction(factor, findings, subject="PKU eating plan")
            amounts = _condition_amounts(intelligence, ("phenylalanine", "protein"), prefer_serving=True)
            phe = next((item for item in amounts if item["nutrient"] == "phenylalanine"), None)
            confirmed = finding["evidence_state"] == "confirmed_presence"
            finding["nutrients"] = amounts
            finding["explanation"] = ("The label identifies aspartame or phenylalanine." if confirmed
                                      else "A phenylalanine amount is available on this label." if phe
                                      else "The label does not establish the amount of phenylalanine.")
            finding["explanation"] += " LabelLens does not estimate phenylalanine from protein."
            finding["recommendation"] = "Check the phenylalanine information against your PKU care plan."
            finding["decision"] = _decision(
                "conflict" if confirmed else "caution" if findings else "consideration" if phe else "incomplete", "pku",
                "Aspartame or phenylalanine listed" if confirmed else "Possible phenylalanine source" if findings
                else "Check the labelled phenylalanine amount" if phe else "Phenylalanine amount unavailable",
                focus=phe and "phenylalanine", basis=phe and phe["basis"], references=(_GUIDANCE[condition],),
                completeness="complete" if phe else "partial" if findings or amounts else "missing",
            )
            assessments.append(finding)
            continue
        names = _CONDITION_NUTRIENTS.get(condition)
        if not names:
            result = by_condition.get(condition, {})
            assessments.append(_assessment(
                factor, "potential_conflict" if result.get("findings") else "unknown",
                " ".join(result.get("missing_information", [])) or "Review the available label readings with your care plan.",
                result, recommendation="Check the declared amounts on the current package.",
            ))
            continue
        amounts = _condition_amounts(intelligence, names, prefer_serving=True)
        missing.extend(_NUTRIENT_NAMES[name] for name in names if not any(item["nutrient"] == name for item in amounts))
        explanation, recommendation, decision = _condition_decision(condition, data, intelligence, amounts, ingredient_values)
        signal = decision["kind"] == "concern"
        level = "moderate" if signal else "information" if amounts else "unknown"
        evidence = dict(by_condition.get(condition, {}))
        if condition == "Kidney disease":
            evidence["matches"] = [
                {"matched_text": item, "detection_source": "ingredient"} for item in ingredient_values
                if re.search(r"\b\w*phosphates?\b|\bphosphoric acid\b|\bpotassium chloride\b", item, re.I)
            ]
        assessments.append(_assessment(
            factor, "potential_conflict" if signal else "unknown" if not amounts else "observed",
            explanation, evidence, concern_level=level,
            evidence_state="label_values" if amounts else "insufficient_information",
            recommendation=recommendation, nutrients=amounts, decision=decision,
        ))

    for preference in profile["dietary_preferences"]:
        factor = f"dietary_preference:{preference}"
        normalized = preference.casefold()
        terms = _DIETARY_CONFLICT_TERMS.get(normalized, ())
        matches = label_matches(terms)
        restricted = dietary_conflict_evidence(data, preference, [])
        if restricted:
            matches.extend({
                "matched_text": declaration, "detection_source": "dietary_declaration", "severity": "detected_concern",
            } for declaration in restricted)
        symbol_confirmed = data.corrections_confirmed and data.symbol_review == "VEGETARIAN"
        claim = "Vegetarian symbol confirmed during review" if symbol_confirmed and normalized == "vegetarian" else (
            _printed_claim(data, normalized) if normalized in _DIETARY_CLAIMS and not conflicts.intersection(
                {"dietary_declaration", "ingredients", "ingredients_text", "allergens"},
            ) else None
        )
        if matches or not claim:
            finding = restriction(factor, matches, subject=preference.casefold() + " preference")
            if not matches:
                finding["explanation"] = (
                    f"The available ingredients and declarations do not establish an explicit {preference.casefold()} claim."
                )
            elif claim and not restricted and finding["evidence_state"] == "confirmed_presence":
                finding["explanation"] += " This conflicts with a claim elsewhere on the package. Verify the current label."
            finding["evidence"] = {
                "matched_label_text": list(dict.fromkeys(item["matched_text"] for item in matches)),
                "matches": matches,
                "confirmed_declaration": bool(restricted and data.corrections_confirmed
                                              and data.symbol_review == "NON_VEGETARIAN"),
            }
        else:
            finding = _assessment(
                factor, "matches", f"The package carries a {preference.casefold()} claim.",
                {"claim": claim}, evidence_state="printed_claim",
                recommendation="Check the ingredient list and any separate allergen statements before choosing.",
                decision=_decision("positive", f"claim:{normalized}", f"{preference} declaration found"),
            )
        assessments.append(finding)

    for exclusion in profile["ingredient_exclusions"]:
        matching = [
            item
            for item in ingredient_values
            if contains_exact_phrase(exclusion, item)
        ]
        if matching:
            assessments.append(
                _assessment(
                    f"ingredient_exclusion:{exclusion}",
                    "potential_conflict",
                    "The ingredient text matches a saved exclusion. Check the original label because text extraction may be incomplete.",
                    matching,
                )
            )
        else:
            assessments.append(
                _assessment(
                    f"ingredient_exclusion:{exclusion}",
                    "unknown",
                    "No text match does not establish that the excluded ingredient is absent.",
                )
            )
            missing.append(f"ingredient evidence for {exclusion}")

    per_serving = intelligence.get("per_serving", {})
    for goal in profile["nutrition_goals"]:
        rule = _GOAL_THRESHOLDS.get(goal)
        if rule is None:
            assessments.append(
                _assessment(
                    f"nutrition_goal:{goal}",
                    "unknown",
                    "This saved nutrition goal is not supported by the current rule set.",
                )
            )
            missing.append(f"supported rule for {goal}")
            continue
        field = rule["field"]
        prefer_serving = goal == "higher_protein"
        display_serving = _GOAL_THRESHOLDS[goal]["basis"] == "per_serving"
        amounts = _condition_amounts(intelligence, (field,), prefer_serving=display_serving)
        value = next((amount for amount in _condition_amounts(intelligence, (field,), prefer_serving=prefer_serving) if
                      (amount["basis"] == "per_serving") == prefer_serving), None)
        label = _NUTRIENT_NAMES[field]
        recommendation = f"Compare {label.lower()} in equal portions of similar products."
        reference = _CLAIMS_GUIDE if not prefer_serving else "https://www.fda.gov/food/nutrition-facts-label/daily-value-nutrition-and-supplement-facts-labels"
        if goal == "higher_protein" and {"Kidney disease", "PKU"}.intersection(conditions):
            assessments.append(_assessment(
                f"nutrition_goal:{goal}", "unknown", "A higher-protein choice may conflict with your care plan.",
                concern_level="review", recommendation="Check your protein target with your care team before choosing.",
                nutrients=amounts, decision=_decision("caution", "protein_care_plan", "Check your protein goal with your care plan",
                    focus="protein" if amounts else None, basis=amounts[0]["basis"] if amounts else None,
                    references=tuple(_GUIDANCE[name] for name in ("Kidney disease", "PKU") if name in conditions)),
            ))
            continue
        if goal == "higher_protein" and value is None and amounts and amounts[0]["value"] == 0:
            assessments.append(_assessment(
                f"nutrition_goal:{goal}", "potential_conflict", "The label reports zero protein on the shown basis.",
                recommendation=recommendation, nutrients=amounts,
                decision=_decision("consideration", goal, "Provides little protein for this goal", focus=field,
                                   basis=amounts[0]["basis"], references=(reference,)),
            ))
            continue
        if value is None:
            title = f"{label} information unavailable" if not amounts else f"Compare {label.lower()} on the same basis"
            assessments.append(
                _assessment(
                    f"nutrition_goal:{goal}",
                    "unknown",
                    f"{label} needs a comparable {'serving' if prefer_serving else 'per-100 g or per-100 mL'} reading.",
                    recommendation=recommendation,
                    evidence_state="insufficient_information",
                    nutrients=amounts,
                    decision=_decision("incomplete", goal, title, focus=field if amounts else None,
                                       basis=amounts[0]["basis"] if amounts else None,
                                       completeness="partial" if amounts else "missing"),
                )
            )
            missing.append(f"nutrient data for {goal}")
            continue
        liquid = value["basis"] == "per_100ml"
        threshold = {"lower_sugar": (5, 2.5), "lower_saturated_fat": (1.5, .75),
                     "lower_calories": (40, 20), "higher_fiber": (3, 1.5)}.get(goal, (rule["value"],) * 2)[int(liquid)]
        passes = value["value"] <= threshold if rule["direction"] == "at_most" else value["value"] >= threshold
        if goal == "lower_saturated_fat" and passes and value["value"] > 0:
            energy = intelligence.get("nutrient_density_per_100", {}).get("energy", {})
            passes = 90 * value["value"] <= energy["value"] if energy.get("basis") == value["basis"] else None
        positive, neutral = {
            "lower_sugar": ("Low sugar on this label", "Compare lower-sugar options"),
            "lower_sodium": ("Low sodium on this label", "Compare lower-sodium options"),
            "lower_saturated_fat": ("Low saturated fat on this label", "Compare saturated fat"),
            "lower_calories": ("Lower energy density on this label", "Compare calories for your portion"),
            "higher_protein": ("Contributes protein", "Provides little protein for this goal"),
            "higher_fiber": ("Contributes dietary fibre", "Provides little fibre for this goal"),
        }[goal]
        reason = "This amount meets the label comparison used for this goal." if passes else (
            "Energy is needed to check the saturated fat comparison." if passes is None else
            "Use this amount to compare similar products for your goal."
        )
        decision = _decision("positive" if passes else "incomplete" if passes is None else "consideration",
                             "lower_sodium" if passes and goal == "lower_sodium" else goal,
                             positive if passes else neutral, focus=field, basis=amounts[0]["basis"], references=(reference,),
                             completeness="partial" if passes is None else "complete")
        if goal == "lower_sugar":
            contextual = _condition_decision("Diabetes", data, intelligence,
                _condition_amounts(intelligence, ("sugar", "added_sugar"), prefer_serving=True), ingredient_values)
            if contextual[2]["kind"] == "concern":
                reason, recommendation, decision = contextual
        if not passes and goal in {"lower_sodium", "lower_saturated_fat"}:
            condition = "Hypertension" if goal == "lower_sodium" else "Heart disease"
            contextual = _condition_decision(condition, data, intelligence, amounts, ingredient_values)
            if contextual[2]["kind"] == "concern":
                reason, recommendation, decision = contextual
        assessments.append(
            _assessment(
                f"nutrition_goal:{goal}",
                "matches" if passes else "unknown" if passes is None else "potential_conflict",
                reason,
                {
                    "reported": value,
                    "threshold": {**rule, "value": threshold, "basis": value["basis"]},
                },
                recommendation=recommendation,
                nutrients=amounts,
                decision=decision,
            )
        )

    for nutrient, goal_field in (
        ("energy", "calorie_goal_kcal"),
        ("protein", "protein_goal_g"),
    ):
        if profile[goal_field] is None:
            continue
        value = per_serving.get(nutrient)
        contribution = (
            round(value["value"] * 100 / profile[goal_field], 2)
            if value is not None and profile[goal_field] > 0
            else None
        )
        assessments.append(
            _assessment(
                f"daily_target:{goal_field}",
                "unknown",
                (
                    "A per-serving contribution is shown, but it does not determine "
                    "whether this product fits a daily goal."
                    if value is not None
                    else "A comparable per-serving nutrient value was unavailable."
                ),
                {
                    "label_value_per_serving": value,
                    "user_target_per_day": profile[goal_field],
                    "contribution": contribution,
                },
            )
        )
        if value is None:
            missing.append(f"per-serving {nutrient} for {goal_field}")

    statuses = [item["status"] for item in assessments]
    has_conflict = "potential_conflict" in statuses
    has_unknown = "unknown" in statuses
    explicit_preference_conflict = any(item["evidence_state"] == "confirmed_presence" for item in assessments)
    if explicit_preference_conflict:
        overall = "UNSUITABLE_BASED_ON_USER_PREFERENCES"
    elif has_conflict:
        overall = "POTENTIAL_CONFLICT"
    elif has_unknown:
        overall = "NEEDS_REVIEW"
    else:
        overall = "REVIEWED_LABEL_EVIDENCE"

    evaluated = [
        item for item in assessments
        if item["status"] in {"matches", "potential_conflict"}
    ]
    alignment_score = (
        100
        * sum(item["status"] == "matches" for item in evaluated)
        / len(evaluated)
        if evaluated
        else None
    )
    contributions = {}
    for nutrient, goal_field in (
        ("energy", "calorie_goal_kcal"),
        ("protein", "protein_goal_g"),
    ):
        target = profile.get(goal_field)
        value = per_serving.get(nutrient)
        if target and value and target > 0:
            contributions[goal_field] = {
                "label_amount_per_serving": value,
                "user_target_per_day": target,
                "percent_of_user_target_per_serving": (
                    round(value["value"] * 100 / target, 2)
                    if value["value"] is not None
                    else None
                ),
                "note": "Descriptive contribution only; not a meal or medical recommendation.",
            }

    priority = {"high": 0, "review": 1, "moderate": 2, "unknown": 3, "information": 4}
    assessments.sort(key=lambda item: priority[item["concern_level"]])
    for finding in assessments:
        if decision := finding.get("decision"):
            decision["related_preferences"] = [item["factor"] for item in assessments if item is not finding
                                               and item.get("decision", {}).get("key") == decision["key"]]
    return {
        "status": overall,
        "profile_configured": True,
        "assessments": assessments,
        "profile_alignment_score": round(alignment_score, 1) if alignment_score is not None else None,
        "score_status": "available" if alignment_score is not None else "insufficient_data",
        "score_meaning": (
            "Percentage of evaluated profile factors without a potential conflict "
            "in submitted data; not a safety or clinical suitability score."
        ),
        "missing_inputs": sorted(set(missing)),
        "goal_contributions": contributions,
        "explanation": (
            "Profile rules compare available submitted label data with your preferences. "
            "Unknown or missing evidence does not establish safety or absence."
        ),
    }
