import secrets

import pytest
from fastapi.testclient import TestClient

from app.database.config import get_db, get_optional_db
from app.models import Allergen, User, UserAllergen
from app.schemas.product_analysis import ProductAnalysisInput
from app.security.tokens import create_access_token
from app.services.product_analysis import (
    _label_evidence,
    analyze_product,
    answer_product_question,
)
from main import app

client = TestClient(app)


@pytest.mark.parametrize(("source", "value", "qualifier", "limit"), [
    ("Sodium (mg) (not more than) 640", 640, "at_most", 640),
    ("Sodium <0.1 mg", 0.1, "less_than", 0.1),
    ("Sodium ≤ 500 mg", 500, "at_most", 500),
    ("Sodium at least 10 mg", 10, "at_least", 10),
])
def test_historical_scoped_qualifier_evidence_is_recovered_and_withheld(source, value, qualifier, limit):
    data = ProductAnalysisInput(
        product_name="Label sample", basis="per_100g", sodium_mg=value, sodium_unit="mg",
        extraction_metadata={"nutrition_columns": [{"basis": "per_100g", "nutrients": {
            "sodium_mg": {"value": value, "unit": "mg", "source_text": source},
        }}]},
    )
    normalized = _label_evidence(data)
    assert normalized.sodium_mg is None
    reading = normalized.extraction_metadata["nutrition_columns"][0]["nutrients"]["sodium_mg"]
    assert (reading["value"], reading["limit"], reading["qualifier"]) == (None, limit, qualifier)
    assert reading["printed_amount"]


def test_scoped_qualifier_does_not_match_different_number_or_user_correction():
    metadata = {"nutrition_columns": [{"basis": "per_100g", "nutrients": {
        "sodium_mg": {"value": 650, "unit": "mg", "source_text": "Sodium <640 mg"},
    }}]}
    data = ProductAnalysisInput(basis="per_100g", sodium_mg=650, sodium_unit="mg", extraction_metadata=metadata)
    assert _label_evidence(data).sodium_mg == 650
    corrected = data.model_copy(update={"corrections_confirmed": True})
    assert _label_evidence(corrected).sodium_mg == 650


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("sodium caseinate", {"Dairy"}),
        ("whey protein isolate", {"Dairy"}),
        ("Cocoa butter, coconut cream, butter beans", set()),
        ("wheat starch", {"Wheat", "Gluten"}),
        ("modified tapioca starch, buckwheat flour", set()),
        ("roasted groundnuts", {"Peanuts"}),
        ("Edible Vegetable Oil (Cotton Seed, Corn, Palmolein, Ground Nut and Rice Bran)", {"Peanuts"}),
        ("ground-nuts, almonds", {"Peanuts", "Tree nuts"}),
        ("ground nut oil, mixed nuts", {"Peanuts", "Tree nuts"}),
        ("almond flour", {"Tree nuts"}),
        ("soya lecithin", {"Soy"}),
        ("sunflower lecithin, INS 322(i)", set()),
        ("dried ovalbumin", {"Eggs"}),
        ("bonito powder", {"Fish"}),
        ("shrimp paste", {"Shellfish"}),
        ("squid", {"Shellfish"}),
        ("tahini", {"Sesame"}),
        ("mustard seed", {"Mustard"}),
        ("celeriac", {"Celery"}),
        ("lupin flour", {"Lupin"}),
        ("potassium metabisulphite", {"Sulphites"}),
        ("nutmeg, coconut, rice milk", set()),
    ],
)
def test_allergen_alias_precision_on_readable_ingredient_cases(words, expected):
    report = analyze_product(ProductAnalysisInput(ingredients_text=words))
    assert {match["allergen"] for match in report["allergen_analysis"]["ingredient_matches"]} == expected


def test_allergen_report_preserves_shellfish_group_and_suspected_evidence():
    report = analyze_product(ProductAnalysisInput(
        ingredients_text="edible starch, squid, albumin",
        allergens=["Prawns"], may_contain=["Dairy"], cross_contact=["Peanuts"],
    ))["allergen_analysis"]
    assert report["declared_allergens"]["matches"][0]["subgroup"] == "Crustaceans"
    assert report["may_contain"]["matches"][0]["source"] == "may_contain"
    assert report["cross_contact"]["matches"][0]["source"] == "cross_contact"
    assert {item["allergen"]: (item["subgroup"], item["evidence_status"]) for item in report["ingredient_matches"]} == {
        "Shellfish": ("Molluscs", "label_text_match"),
        "Eggs": (None, "needs_verification"),
    }


def test_unconfirmed_mixed_package_evidence_withholds_all_derived_claims():
    input_data = ProductAnalysisInput(
        basis="per_100g", sugar_g=20, sugar_unit="g", sodium_mg=100, sodium_unit="mg",
        product_name="Biscuits", ingredients_text="wheat flour",
        extraction_metadata={"validation": {"identity_conflict": True}},
    )
    report = analyze_product(input_data)
    assert report["product"]["name"] is None
    assert report["nutrition"]["health_score"]["status"] == "unavailable"
    assert report["allergen_analysis"]["status"] == "insufficient_information"
    verified = analyze_product(input_data.model_copy(update={"corrections_confirmed": True}))
    assert verified["nutrition"]["health_score"]["status"] == "available"
    assert verified["allergen_analysis"]["status"] == "findings"


def test_offline_question_answers_serving_and_unavailable_sodium():
    context = analyze_product(ProductAnalysisInput(
        basis="per_100g", serving_size_text="2 pieces (40 g)", servings_per_package="3",
        sugar_g=10, sugar_unit="g",
    ))
    assert "2 pieces (40 g)" in answer_product_question("What is the serving size?", context)["answer"]
    assert "3 servings" in answer_product_question("How many servings in the package?", context)["answer"]
    assert "4 g per serving" in answer_product_question("How much sugar per serving?", context)["answer"]
    assert answer_product_question("How much sodium is there?", context)["status"] == "unknown"
    context["extraction_metadata"] = {
        "nutrition_columns": [{"basis": "per_serving", "nutrients": {
            "sugar_g": {"value": None, "limit": 0.1, "unit": "g", "qualifier": "less_than",
                        "source_text": "Total sugars <0.1 g"},
        }}],
    }
    qualified = answer_product_question("How much sugar per serving?", context)["answer"]
    assert "less than 0.1 g per serving" in qualified
    assert "4 g per serving" not in qualified


@pytest.mark.parametrize(("qualifier", "phrase"), [
    ("less_than", "less than 0.1 g"),
    ("at_most", "at most 0.1 g"),
    ("greater_than", "greater than 0.1 g"),
    ("at_least", "at least 0.1 g"),
])
def test_offline_question_preserves_a_qualified_saved_label_reading(qualifier, phrase):
    context = {
        "nutrition": {
            "basis": "per_100g",
            "reported_nutrients": {"sugar_g": {"value": 5, "unit": "g"}},
        },
        "extraction_metadata": {"nutrition_columns": [{
            "basis": "per_100g",
            "nutrients": {
                "sugar_g": {
                    "value": None, "limit": 0.1, "unit": "g", "qualifier": qualifier,
                    "source_text": f"Sugar {phrase}",
                },
            },
        }]},
    }

    answer = answer_product_question("How much sugar is there?", context)

    assert answer["status"] == "answered"
    assert f"{phrase} per 100 g" in answer["answer"]
    assert "not an exact amount" in answer["answer"]
    assert answer["evidence"]["label_reading"]["qualifier"] == qualifier


def test_offline_question_preserves_trace_without_inventing_a_numeric_amount():
    context = {
        "nutrition": {"basis": "per_100g", "reported_nutrients": {}},
        "extraction_metadata": {"nutrition_columns": [{
            "basis": "per_100g",
            "nutrients": {"sugar_g": {"value": None, "unit": "g", "qualifier": "trace"}},
        }]},
    }

    answer = answer_product_question("How much sugar is there?", context)

    assert answer["status"] == "answered"
    assert "trace per 100 g" in answer["answer"]
    assert "not a numeric amount" in answer["answer"]


def test_offline_question_does_not_choose_a_conflicting_saved_reading():
    context = {
        "nutrition": {
            "basis": "per_100g",
            "reported_nutrients": {"sugar_g": {"value": 5, "unit": "g"}},
        },
        "extraction_metadata": {"nutrition_columns": [{
            "basis": "per_100g",
            "nutrients": {"sugar_g": {"value": None, "issue": "conflicting"}},
        }]},
    }

    answer = answer_product_question("How much sugar is there?", context)

    assert answer["status"] == "unknown"
    assert "conflicting readings" in answer["answer"]


@pytest.mark.parametrize(("preference_group", "factor_type", "value", "support"), [
    *[("health_conditions", "condition", value, support) for value, support in (
        ("Diabetes", {}), ("Hypertension", {}), ("Heart disease", {}), ("Kidney disease", {}),
        ("Celiac disease", {"ingredients_text": "Wheat flour, sugar"}),
        ("PKU", {"ingredients_text": "Aspartame, water"}),
    )],
    *[("allergens", "allergen", value, {"allergens": [declared]}) for value, declared in (
        ("Dairy", "Milk"), ("Peanuts", "Groundnuts"), ("Tree nuts", "Almond"), ("Soy", "Soybean"),
        ("Wheat", "Wheat"), ("Gluten", "Barley"), ("Eggs", "Egg"), ("Fish", "Fish"),
        ("Shellfish", "Shrimp"), ("Sesame", "Sesame"),
    )],
    *[("dietary_preferences", "dietary_preference", value, {"ingredients_text": ingredients}) for value, ingredients in (
        ("Vegetarian", "Chicken broth"), ("Vegan", "Milk solids"), ("Gluten-free", "Wheat flour"),
        ("Dairy-free", "Milk solids"),
    )],
    *[("nutrition_goals", "nutrition_goal", goal, {}) for goal in (
        "lower_sugar", "lower_sodium", "lower_saturated_fat", "lower_calories", "higher_protein", "higher_fiber",
    )],
])
def test_each_scan_preference_uses_evidence_without_changing_the_product_score(preference_group, factor_type, value, support):
    data = dict(basis="per_100g", serving_size_text="40 g", sugar_g=25, sugar_unit="g",
                sodium_mg=880, sodium_unit="mg", saturated_fat_g=11, saturated_fat_unit="g",
                additional_nutrients={key: {"value": amount, "unit": unit} for key, amount, unit in (
                    ("energy_kcal", 420, "kcal"), ("protein_g", 8, "g"),
                    ("carbohydrates_g", 50, "g"), ("fiber_g", 4, "g"),
                )}, **support)
    general = analyze_product(ProductAnalysisInput.model_validate({**data, "scan_preferences": {}}))
    selected = analyze_product(ProductAnalysisInput.model_validate({
        **data, "scan_preferences": {preference_group: [value]},
    }))
    assert selected["nutrition"]["health_score"] == general["nutrition"]["health_score"]
    assert general["food_intelligence"]["personal_suitability"]["assessments"] == []
    finding, = selected["food_intelligence"]["personal_suitability"]["assessments"]
    assert finding["factor"] == f"{factor_type}:{value}"
    assert finding["explanation"] and finding["recommendation"]
    assert finding.get("nutrients") or finding.get("evidence")
    if factor_type == "allergen":
        assert finding["evidence_state"] == "confirmed_presence"


@pytest.mark.parametrize(("question", "phrase"), [
    ("Hello!", "Hi!"),
    ("How much sugar in two servings?", "8 g for 2 servings"),
    ("What if I eat two servings?", "8 g for 2 servings"),
    ("How many calories are in this packet?", "448 kcal in the whole package"),
    ("How much fibre will I get?", "3 g per 100 g"),
    ("Does this contain milk?", "package declares Milk"),
    ("Does this contain peanuts?", "package says it may contain Peanuts"),
    ("Does this contain sesame?", "doesn’t confirm"),
    ("Why did it receive this score?", "Health Score"),
])
def test_consumer_questions_use_the_report_and_requested_portion(question, phrase):
    context = analyze_product(ProductAnalysisInput(
        basis="per_100g", serving_size_text="40 g", net_quantity="160gm",
        sugar_g=10, sugar_unit="g", sodium_mg=200, sodium_unit="mg",
        saturated_fat_g=4, saturated_fat_unit="g", allergens=["Milk"], may_contain=["Peanuts"],
        additional_nutrients={"energy_kcal": {"value": 280, "unit": "kcal"},
                              "fiber_g": {"value": 3, "unit": "g"}},
    ))
    context["previous_nutrient"] = "sugar"
    assert phrase in answer_product_question(question, context)["answer"]


def test_consumer_questions_use_displayed_columns_and_follow_the_selected_portion():
    context = analyze_product(ProductAnalysisInput(
        basis="per_100g", sugar_g=10, sugar_unit="g", serving_size_text="35 g",
        additional_nutrients={"energy_kj": {"value": 1680, "unit": "kJ"}},
    ))
    context.update(displayed_nutrition={
        "per_serving": {"sugar_g": {"value": 4, "unit": "g"}},
        "custom": {"sugar_g": {"value": 7.5, "unit": "g"}},
    }, displayed_portion="custom")
    first = answer_product_question("How much sugar per serving?", context)
    assert "4 g per serving" in first["answer"]
    context["previous_nutrient"] = first["evidence"]["requested_nutrient"]
    assert "8 g for 2 servings" in answer_product_question("What about two servings?", context)["answer"]
    assert "7.5 g for the selected portion" in answer_product_question("What about this portion?", context)["answer"]
    assert "1,680 kJ" in answer_product_question("How much energy in kJ?", context)["answer"]


def test_bounded_label_readings_answer_two_servings_without_becoming_exact():
    context = analyze_product(ProductAnalysisInput(
        basis="per_serving", sugar_g=0.1, sugar_unit="g", serving_size_text="30 g",
        extraction_metadata={"nutrition_columns": [{"basis": "per_serving", "nutrients": {
            "sugar_g": {"value": 0.1, "limit": 0.1, "unit": "g", "qualifier": "less_than",
                        "source_text": "Total sugars <0.1 g"},
        }}]},
    ))
    context["extraction_metadata"] = {"nutrition_columns": [{"basis": "per_serving", "nutrients": {
        "sugar_g": {"value": None, "limit": 0.1, "unit": "g", "qualifier": "less_than",
                    "source_text": "Total sugars <0.1 g"},
    }}]}
    assert "less than 0.1 g per serving" in answer_product_question("How much sugar?", context)["answer"]
    assert "less than 0.2 g for 2 servings" in answer_product_question("How much sugar in two servings?", context)["answer"]


def test_incompatible_package_units_and_contradictory_manual_sugars_are_withheld():
    report = analyze_product(ProductAnalysisInput(
        basis="per_100g", net_quantity="250 mL", sugar_g=2, sugar_unit="g",
        added_sugar_g=9, added_sugar_unit="g", sodium_mg=2, sodium_unit="mg",
        corrections_confirmed=True,
    ))
    assert set(report["nutrition"]["withheld_nutrients"]) == {"sugar_g", "added_sugar_g"}
    assert report["nutrition"]["health_score"]["status"] == "unavailable"
    assert report["food_intelligence"]["nutrition"]["per_package"] == {}


def test_closed_up_tree_nut_spelling_preserves_precautionary_scope():
    report = analyze_product(ProductAnalysisInput(
        ingredients_text="Sugar, groundnut flour", may_contain=["Treenuts"],
        scan_preferences={"allergens": ["Peanuts", "Tree nuts"]},
    ))
    findings = {entry["factor"]: entry for entry in report["food_intelligence"]["personal_suitability"]["assessments"]}
    assert findings["allergen:Peanuts"]["evidence_state"] == "confirmed_presence"
    assert findings["allergen:Tree nuts"]["evidence_state"] == "possible_presence"


@pytest.mark.parametrize(
    ("preference", "label"),
    [("Vegan", {"label_text": "Not suitable for vegans."}),
     ("Vegetarian", {"ingredients_text": "wheat, egg solids"})],
)
def test_dietary_preference_flags_explicit_conflicting_label_evidence(preference, label):
    report = analyze_product(ProductAnalysisInput.model_validate({
        **label, "scan_preferences": {"dietary_preferences": [preference]},
    }))
    assessment = report["food_intelligence"]["personal_suitability"]["assessments"][0]
    assert assessment["status"] == "potential_conflict"
    assert assessment["evidence"]["matched_label_text"]


def test_guest_scan_preferences_reuse_rules_without_changing_the_general_health_score():
    payload = {
        "basis": "per_100g", "sugar_g": 28, "sugar_unit": "g", "added_sugar_g": 25,
        "added_sugar_unit": "g", "sodium_mg": 820, "sodium_unit": "mg",
        "saturated_fat_g": 11, "saturated_fat_unit": "g",
        "ingredients_text": "Wheat flour, milk powder", "may_contain": ["Peanuts"],
        "label_text": "Vegetarian",
    }
    general = client.post("/analyze/product", json=payload).json()
    selected = {"health_conditions": ["Diabetes", "Hypertension"],
                "allergens": ["Dairy", "Peanuts"], "dietary_preferences": ["Vegetarian"],
                "nutrition_goals": ["lower_sodium"]}
    personalized = client.post("/analyze/product", json={**payload, "scan_preferences": selected})
    assert personalized.status_code == 200
    report = personalized.json()
    assert general["nutrition"]["health_score"] == report["nutrition"]["health_score"]
    assessment = report["food_intelligence"]["personal_suitability"]
    by_factor = {item["factor"]: item for item in assessment["assessments"]}
    for factor in ("condition:Diabetes", "condition:Hypertension", "allergen:Dairy",
                   "allergen:Peanuts", "nutrition_goal:lower_sodium"):
        assert by_factor[factor]["status"] == "potential_conflict"
    assert by_factor["allergen:Peanuts"]["evidence"][0]["detection_source"] == "may_contain_statement"
    assert by_factor["dietary_preference:Vegetarian"]["status"] == "matches"
    missing = client.post("/analyze/product", json={"scan_preferences": selected}).json()
    assert missing["food_intelligence"]["personal_suitability"]["score_status"] == "insufficient_data"


def test_removing_guest_allergy_recalculates_existing_report_without_allergy_factor():
    payload = {
        "basis": "per_100g",
        "ingredients_text": "Wheat flour, milk powder",
        "may_contain": ["Peanuts"],
        "scan_preferences": {
            "health_conditions": ["Diabetes"],
            "allergens": ["Dairy", "Peanuts"],
            "dietary_preferences": ["Vegetarian"],
            "nutrition_goals": ["lower_sodium"],
        },
    }
    removed = client.post(
        "/analyze/product",
        json={
            **payload,
            "scan_preferences": {
                **payload["scan_preferences"],
                "allergens": ["Peanuts"],
            },
        },
    )
    assert removed.status_code == 200
    factors = {
        item["factor"]: item
        for item in removed.json()["food_intelligence"]["personal_suitability"]["assessments"]
    }
    assert "allergen:Dairy" not in factors
    assert "allergen:Peanuts" in factors


def test_product_analysis_composes_existing_services_and_keeps_declarations_distinct():
    response = client.post(
        "/analyze/product",
        json={
            "product_name": "Oat snack",
            "sugar_g": 10,
            "added_sugar_g": 4,
            "sodium_mg": 500,
            "saturated_fat_g": 2,
            "basis": "per_100g",
            "sugar_unit": "g",
            "added_sugar_unit": "g",
            "sodium_unit": "mg",
            "saturated_fat_unit": "g",
            "ingredients_text": "Oats, milk powder, E 300, potassium sorbate",
            "allergens": ["Soy"],
            "may_contain": ["Peanuts"],
            "explanation_level": "detailed",
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["product"]["name"] == "Oat snack"
    assert result["nutrition"]["health_score"]["score"] == 82
    assert result["nutrition"]["health_score"]["score"] == client.post(
        "/analyze/label",
        json={
            "sugar_g": 10,
            "added_sugar_g": 4,
            "sodium_mg": 500,
            "saturated_fat_g": 2,
            "basis": "per_100g",
            "sugar_unit": "g",
            "added_sugar_unit": "g",
            "sodium_unit": "mg",
            "saturated_fat_unit": "g",
        },
    ).json()["health_score"]["score"]
    verification = result["ingredients"]["verification_statuses"]
    assert verification["ingredients"]
    assert verification["additives"]
    assert all(
        item["verification_status"] in {
            "VERIFIED",
            "PROVISIONAL",
            "REVIEW_REQUIRED",
            "UNVERIFIED",
        }
        for item in verification["ingredients"] + verification["additives"]
    )
    assert result["allergen_analysis"]["declared_allergens"]["label_text"] == ["Soy"]
    assert result["allergen_analysis"]["may_contain"]["label_text"] == ["Peanuts"]
    assert result["allergen_analysis"]["declared_allergens"]["matches"][0]["source"] == (
        "declared_allergen"
    )
    assert result["allergen_analysis"]["may_contain"]["matches"][0]["source"] == (
        "may_contain"
    )
    assert result["allergen_analysis"]["personal_suitability"]["status"] == (
        "NOT_EVALUATED"
    )
    assert result["alternatives"]["status"] == "NOT_AVAILABLE"
    scores = result["food_intelligence"]["scores"]["scores"]
    assert scores["nutrition_quality"]["status"] == "available"
    assert scores["protein_quality"]["status"] == "insufficient_data"
    assert scores["ingredient_transparency"]["score"] == 100
    assert result["food_intelligence"]["personal_suitability"]["status"] == (
        "INSUFFICIENT_INFORMATION"
    )
    assert result["food_intelligence"]["nutrition"]["normalized_basis"] == "per_100g"
    assert result["completeness"]["status"] == "complete_for_submitted_fields"
    assert "not medical advice" in result["note"]
    assert "FSSAI score" not in result["note"]


def test_product_analysis_reports_unavailable_score_and_missing_inputs():
    response = client.post("/analyze/product", json={})

    assert response.status_code == 200
    result = response.json()
    assert result["nutrition"]["health_score"]["status"] == "unavailable"
    assert result["nutrition"]["health_score"]["score"] is None
    assert "ingredients" in result["completeness"]["missing_fields"]
    assert result["allergen_analysis"]["declared_allergens"]["status"] == (
        "not_provided"
    )
    assert result["allergen_analysis"]["may_contain"]["status"] == "not_provided"


def test_product_question_answers_only_supported_context_intents():
    context = {
        "product": {"name": "Oat snack"},
        "nutrition": {
            "basis": "per_100g",
            "excess_nutrients": [],
            "health_score": {"status": "unavailable", "score": None},
        },
        "ingredients": {
            "analysis": {"ingredients": []},
            "additive_analysis": {"matched_additives": []},
            "verification_statuses": {"ingredients": [], "additives": []},
        },
        "allergen_analysis": {
            "declared_allergens": {"label_text": ["Milk"], "matches": []},
            "may_contain": {"label_text": ["Peanuts"], "matches": []},
            "personal_suitability": {"status": "NOT_EVALUATED"},
        },
        "alternatives": {"status": "NOT_AVAILABLE"},
    }

    allergens = client.post(
        "/analyze/product/question",
        json={"question": "Does it say may contain peanuts?", "context": context},
    ).json()
    assert allergens["intent"] == "allergens"
    assert allergens["status"] == "answered"
    assert allergens["evidence"]["declared_allergens"] == ["Milk"]
    assert allergens["evidence"]["may_contain"] == ["Peanuts"]

    unknown = client.post(
        "/analyze/product/question",
        json={"question": "Will it cure my illness?", "context": context},
    ).json()
    assert unknown["status"] == "unknown"
    assert "not provide medical advice" in unknown["answer"]

    missing = client.post(
        "/analyze/product/question",
        json={"question": "What is the carbon footprint?", "context": context},
    ).json()
    assert missing["intent"] == "unsupported"
    assert missing["status"] == "unknown"

    diabetes = client.post(
        "/analyze/product/ask",
        json={
            "question": "Is this suitable for someone with diabetes?",
            "context": {
                "personalized_suitability": {"status": "NOT_EVALUATED"},
            },
            "explanation_level": "detailed",
        },
    ).json()
    assert diabetes["intent"] == "personal_suitability"
    assert diabetes["status"] == "unknown"
    assert "medical advice" in diabetes["answer"]
    assert diabetes["limitations"]

    limitations = client.post(
        "/analyze/product/ask",
        json={
            "question": "What are the limitations?",
            "context": {"limitations": ["Ingredients text is unavailable."]},
        },
    ).json()
    assert limitations["intent"] == "limitations"
    assert limitations["evidence"] == ["Ingredients text is unavailable."]

    additive_code = client.post(
        "/analyze/product/ask",
        json={"question": "What does INS 621 mean?", "context": {}},
    ).json()
    assert additive_code["intent"] == "additive_code"
    assert additive_code["status"] == "answered"
    assert additive_code["evidence"]["verification_status"] in {
        "VERIFIED",
        "PROVISIONAL",
        "REVIEW_REQUIRED",
        "UNVERIFIED",
    }


def test_product_question_requires_bounded_context():
    response = client.post(
        "/analyze/product/question",
        json={"question": "What is the score?", "context": {"text": "x" * 50_001}},
    )

    assert response.status_code == 422


def test_product_ask_endpoint_uses_optional_provider_without_exposing_key(
    monkeypatch,
):
    from app.services import product_assistant

    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_API_KEY", "server-only-test-key")
    monkeypatch.setenv("AI_MODEL", "test-model")
    monkeypatch.setenv("AI_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setattr(
        product_assistant,
        "_request_provider",
        lambda **_kwargs: {
            "intent": "product_question",
            "status": "answered",
            "answer": "The submitted product is an oat snack.",
            "evidence": [{"path": "/product/name", "value": "Oat snack"}],
            "missing_information": [],
            "limitations": ["AI output is not independently verified."],
            "response_mode": "AI_GENERATED",
            "provider_status": "AVAILABLE",
            "provider": "openai",
            "model": "test-model",
        },
    )

    payload = {"question": "What is this product?", "context": {"product": {"name": "Oat snack"}}}
    local_response = client.post("/analyze/product/ask", json=payload)
    assert local_response.json()["response_mode"] == "DETERMINISTIC_FALLBACK"
    response = client.post("/analyze/product/ask", json={**payload, "allow_external": True})

    assert response.status_code == 200
    result = response.json()
    assert result["response_mode"] == "AI_GENERATED"
    assert result["evidence"][0]["value"] == "Oat snack"
    assert "server-only-test-key" not in response.text


def test_product_alternatives_use_only_matching_stored_nutrients():
    response = client.post(
        "/analyze/product",
        json={
            "product_name": "Current bar",
            "basis": "per_100g",
            "sugar_g": 20,
            "sugar_unit": "g",
            "sodium_mg": 500,
            "sodium_unit": "mg",
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["alternatives"]["status"] == "NOT_AVAILABLE"

    from app.schemas.product_analysis import ProductAnalysisInput
    from app.services.product_analysis import _report_alternatives

    data = ProductAnalysisInput(
        product_name="Current protein bar",
        basis="per_100g",
        sugar_g=20,
        sugar_unit="g",
        sodium_mg=500,
        sodium_unit="mg",
    )
    alternatives = _report_alternatives(
        data,
        [
            {
                "product_name": "Stored bar",
                "input": {
                    "product_name": "Stored bar",
                    "product_category": "protein bars",
                    "corrections_confirmed": True,
                    "basis": "per_100g",
                    "sugar_g": 10,
                    "sugar_unit": "g",
                    "sodium_mg": 400,
                    "sodium_unit": "mg",
                },
            },
            {
                "product_name": "Noncomparable",
                "input": {
                    "product_name": "Noncomparable",
                    "product_category": "protein bars",
                    "corrections_confirmed": True,
                    "basis": "per_100ml",
                    "sugar_g": 1,
                    "sugar_unit": "g",
                    "sodium_mg": 1,
                    "sodium_unit": "mg",
                },
            },
        ],
    )
    assert alternatives["status"] == "POTENTIAL_ALTERNATIVES"
    assert [item["product"] for item in alternatives["items"]] == ["Stored bar"]
    assert alternatives["items"][0]["tradeoffs"] == []


def test_authenticated_product_analysis_saves_and_lists_scan_history(
    db_session,
    monkeypatch,
):
    secret = secrets.token_urlsafe(48)
    monkeypatch.setenv("JWT_SECRET_KEY", secret)
    user = User(
        name="History User",
        email="history@example.com",
        password_hash="unused-test-hash",
    )
    db_session.add(user)
    db_session.flush()
    token, _ = create_access_token(user.id)

    def override_session():
        yield db_session

    previous_db = app.dependency_overrides.get(get_db)
    previous_optional_db = app.dependency_overrides.get(get_optional_db)
    app.dependency_overrides[get_db] = override_session
    app.dependency_overrides[get_optional_db] = override_session
    try:
        with TestClient(app) as authenticated_client:
            nutrition_columns = [{
                "basis": "per_100g",
                "nutrients": {
                    "sugar_g": {
                        "value": None,
                        "limit": 0.1,
                        "unit": "g",
                        "qualifier": "less_than",
                        "source_text": "Sugar <0.1 g",
                    },
                    "added_sugar_g": {
                        "value": None,
                        "limit": 0.2,
                        "unit": "g",
                        "qualifier": "at_most",
                        "source_text": "Added sugar ≤0.2 g",
                    },
                    "sodium_mg": {
                        "value": None,
                        "limit": 10,
                        "unit": "mg",
                        "qualifier": "greater_than",
                        "source_text": "Sodium >10 mg",
                    },
                    "saturated_fat_g": {
                        "value": None,
                        "limit": 0.3,
                        "unit": "g",
                        "qualifier": "at_least",
                        "source_text": "Saturated fat ≥0.3 g",
                    },
                    "trans_fat_g": {
                        "value": None,
                        "unit": "g",
                        "qualifier": "trace",
                        "source_text": "Trans fat traces",
                    },
                    "fiber_g": {
                        "value": None,
                        "unit": "g",
                        "issue": "conflicting",
                        "source_text": "Dietary fibre 1 g / 2 g",
                    },
                },
            }]
            response = authenticated_client.post(
                "/analyze/product",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "product_name": "Saved oat bar",
                    "ingredients_text": "oats, honey",
                    "basis": "per_100g",
                    "extraction_metadata": {"nutrition_columns": nutrition_columns},
                    "save_to_history": True,
                },
            )
            assert response.status_code == 200
            scan_id = response.json()["saved_scan_id"]

            history = authenticated_client.get(
                "/scans",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert history.status_code == 200
            scans = history.json()
            assert len(scans) == 1
            assert scans[0]["id"] == scan_id
            assert scans[0]["extracted_label"]["extracted_data"]["product_name"] == (
                "Saved oat bar"
            )
            saved_input = scans[0]["analysis_reports"][0]["analysis_data"]["input"]
            assert saved_input["extraction_metadata"]["nutrition_columns"] == nutrition_columns

            repeated = authenticated_client.post(
                "/analyze/product",
                headers={"Authorization": f"Bearer {token}"},
                json={**saved_input, "save_to_history": True},
            )
            assert repeated.status_code == 200
            reopened = authenticated_client.get(
                "/scans",
                headers={"Authorization": f"Bearer {token}"},
            )
            saved_inputs = [
                scan["analysis_reports"][0]["analysis_data"]["input"]
                for scan in reopened.json()
            ]
            assert len(saved_inputs) == 2
            assert all(
                item["extraction_metadata"]["nutrition_columns"] == nutrition_columns
                for item in saved_inputs
            )
    finally:
        if previous_db is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_db
        if previous_optional_db is None:
            app.dependency_overrides.pop(get_optional_db, None)
        else:
            app.dependency_overrides[get_optional_db] = previous_optional_db


def test_authenticated_profile_drives_product_suitability(
    db_session,
    monkeypatch,
):
    secret = secrets.token_urlsafe(48)
    monkeypatch.setenv("JWT_SECRET_KEY", secret)
    user = User(
        name="Allergy User",
        email="allergy@example.com",
        password_hash="unused-test-hash",
    )
    peanut = Allergen(name="Peanuts", category="major")
    user.allergen_selections = [UserAllergen(allergen=peanut)]
    db_session.add(user)
    db_session.flush()
    token, _ = create_access_token(user.id)

    def override_session():
        yield db_session

    previous_optional_db = app.dependency_overrides.get(get_optional_db)
    app.dependency_overrides[get_optional_db] = override_session
    try:
        with TestClient(app) as authenticated_client:
            response = authenticated_client.post(
                "/analyze/product",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "ingredients_text": "peanut flour, sugar",
                    "basis": "per_100g",
                },
            )
        assert response.status_code == 200
        result = response.json()
        assert result["personalized_suitability"]["status"] == "UNSUITABLE"
        assert result["allergen_analysis"]["personal_suitability"]["details"][
            "profile_factors"
        ]["allergens"] == ["Peanuts"]
    finally:
        if previous_optional_db is None:
            app.dependency_overrides.pop(get_optional_db, None)
        else:
            app.dependency_overrides[get_optional_db] = previous_optional_db

@pytest.mark.parametrize(("allergen", "label_ingredient"), [
    ("Dairy", "milk solids"), ("Peanuts", "ground nut"), ("Tree nuts", "cashews"),
    ("Soy", "soy lecithin"), ("Wheat", "maida"), ("Gluten", "barley malt"),
    ("Eggs", "egg solids"), ("Fish", "anchovy"), ("Shellfish", "shrimp"), ("Sesame", "tahini"),
])
def test_selected_allergens_return_specific_confirmed_ingredient_evidence(allergen, label_ingredient):
    result = analyze_product(ProductAnalysisInput(
        ingredients_text=f"Rice flour, {label_ingredient}",
        scan_preferences={"allergens": [allergen]},
    ))
    personal = result["food_intelligence"]["personal_suitability"]
    assessment, = personal["assessments"]
    assert assessment["factor"] == f"allergen:{allergen}"
    assert assessment["concern_level"] == "high"
    assert assessment["evidence_state"] == "confirmed_presence"
    assert assessment["evidence"][0]["matched_text"] == label_ingredient
    assert assessment["recommendation"]
    assert personal["status"] == "UNSUITABLE_BASED_ON_USER_PREFERENCES"


@pytest.mark.parametrize(("fields", "state"), [
    ({"ingredients_text": "rice, ground nut"}, "no_detected_evidence"),
    ({"ingredients_text": "rice, vegetable oil (nuts"}, "possible_presence"),
    ({"ingredients_text": "rice, nuts"}, "possible_presence"),
    ({"may_contain": ["cashews"]}, "possible_presence"),
    ({"cross_contact": ["Shared equipment with cashews"]}, "cross_contact"),
    ({}, "insufficient_information"),
    ({"extraction_metadata": {"ingredient_evidence": "partial"}}, "insufficient_information"),
    ({"ingredients_text": "cashews", "extraction_metadata": {"conflicting_fields": ["ingredients_text"]}}, "possible_presence"),
])
def test_personal_allergy_distinguishes_ambiguity_contact_and_missing_evidence(fields, state):
    report = analyze_product(ProductAnalysisInput(**fields, scan_preferences={"allergens": ["Tree nuts"]}))
    personal = report["food_intelligence"]["personal_suitability"]
    assert personal["assessments"][0]["evidence_state"] == state
    assert personal["assessments"][0]["concern_level"] != "high"
    assert personal["status"] in {"NEEDS_REVIEW", "POTENTIAL_CONFLICT"}


@pytest.mark.parametrize(("preference", "field", "value", "state"), [
    ("Vegetarian", "ingredients_text", "rice, fish sauce", "confirmed_presence"),
    ("Vegan", "ingredients_text", "oats, whey", "confirmed_presence"),
    ("Gluten-free", "may_contain", ["barley"], "possible_presence"),
    ("Dairy-free", "cross_contact", ["Shared equipment with milk"], "cross_contact"),
    ("Dairy-free", "label_text", "Dairy-free", "printed_claim"),
    ("Gluten-free", "label_text", "Not gluten-free", "confirmed_presence"),
])
def test_dietary_preferences_distinguish_claims_and_conflicts(preference, field, value, state):
    report = analyze_product(ProductAnalysisInput(
        **{field: value}, scan_preferences={"dietary_preferences": [preference]},
    ))
    item, = report["food_intelligence"]["personal_suitability"]["assessments"]
    assert item["evidence_state"] == state
    assert item["explanation"] and item["recommendation"]


@pytest.mark.parametrize(("condition", "label"), [
    ("Diabetes", "Total carbohydrates"), ("Hypertension", "Sodium"),
    ("Heart disease", "Saturated fat"), ("Kidney disease", "Protein"),
    ("Celiac disease", None), ("PKU", None),
])
def test_health_conditions_use_declared_nutrients_and_ingredients(condition, label):
    report = analyze_product(ProductAnalysisInput(
        basis="per_100g", serving_size_text="50 g",
        sugar_g=24, sugar_unit="g", sodium_mg=720, sodium_unit="mg", saturated_fat_g=10, saturated_fat_unit="g",
        additional_nutrients={"carbohydrates_g": {"value": 40, "unit": "g"}, "protein_g": {"value": 16, "unit": "g"}},
        ingredients_text="wheat flour, aspartame, potassium chloride",
        scan_preferences={"health_conditions": [condition]},
    ))
    item, = report["food_intelligence"]["personal_suitability"]["assessments"]
    assert item["recommendation"]
    if label:
        assert any(amount["label"] == label and amount["basis"] == "per_serving" for amount in item["nutrients"])
    if condition == "Diabetes":
        assert next(amount["value"] for amount in item["nutrients"] if amount["label"] == label) == 20
        assert "per serving" in answer_product_question("What about diabetes?", report)["answer"]
    if condition == "Kidney disease":
        assert "individual" in item["recommendation"] or "dietitian" in item["recommendation"]
        assert item["evidence"]["matches"][0]["matched_text"] == "potassium chloride"
    if condition == "PKU":
        assert "does not estimate" in item["explanation"]
        assert [amount["nutrient"] for amount in item["nutrients"]] == ["protein"]
        assert item["decision"]["focus_nutrient"] is None
    if condition in {"Celiac disease", "PKU"}:
        assert item["evidence_state"] == "confirmed_presence"


@pytest.mark.parametrize(("goal", "label", "value", "basis"), [
    ("lower_sugar", "Total sugars", 25, "per_100g"), ("lower_sodium", "Sodium", 600, "per_100g"),
    ("lower_saturated_fat", "Saturated fat", 5, "per_100g"), ("lower_calories", "Calories", 125, "per_serving"),
    ("higher_protein", "Protein", 6, "per_serving"), ("higher_fiber", "Dietary fibre", 4, "per_serving"),
])
def test_nutrition_goals_show_quantity_basis_and_comparison_guide(goal, label, value, basis):
    payload = dict(
        basis="per_100g", serving_size_text="50 g",
        sugar_g=25, sugar_unit="g", sodium_mg=600, sodium_unit="mg", saturated_fat_g=5, saturated_fat_unit="g",
        additional_nutrients={
            "energy_kcal": {"value": 250, "unit": "kcal"}, "protein_g": {"value": 12, "unit": "g"},
            "fiber_g": {"value": 8, "unit": "g"},
        },
    )
    report = analyze_product(ProductAnalysisInput(**payload, scan_preferences={"nutrition_goals": [goal]}))
    item, = report["food_intelligence"]["personal_suitability"]["assessments"]
    amount, = item["nutrients"]
    assert (amount["label"], amount["value"], amount["basis"]) == (label, value, basis)
    assert item["recommendation"] and item["evidence"]["threshold"]


def test_missing_serving_and_conflicting_nutrient_values_are_not_used_as_goal_amounts():
    payload = dict(
        basis="per_100g", sugar_g=25, sugar_unit="g",
        additional_nutrients={"protein_g": {"value": 12, "unit": "g"}, "carbohydrates_g": {"value": 10, "unit": "g"}},
        scan_preferences={"health_conditions": ["Diabetes"], "nutrition_goals": ["lower_sugar", "higher_protein"]},
    )
    report = analyze_product(ProductAnalysisInput(**payload))
    by_factor = {item["factor"]: item for item in report["food_intelligence"]["personal_suitability"]["assessments"]}
    assert "Total carbohydrates are unavailable" in by_factor["condition:Diabetes"]["explanation"]
    assert by_factor["nutrition_goal:lower_sugar"]["evidence_state"] == "insufficient_information"
    protein = by_factor["nutrition_goal:higher_protein"]
    assert protein["status"] == "unknown" and protein["nutrients"][0]["basis"] == "per_100g"


@pytest.mark.parametrize(("fields", "preferences", "expected"), [
    ({"basis": "per_100ml", "product_category": "soft drinks", "serving_size_text": "200 mL",
      "sugar_g": 11.7, "sugar_unit": "g", "ingredients_text": "Carbonated water, sugar"},
     {"health_conditions": ["Diabetes"], "nutrition_goals": ["lower_sugar"]},
     {"condition:Diabetes": ("concern", "sugary_drink"), "nutrition_goal:lower_sugar": ("concern", "sugary_drink")}),
    ({"basis": "per_100ml", "product_category": "soft drinks", "sugar_g": 0, "sugar_unit": "g",
      "ingredients_text": "Carbonated water, aspartame"}, {"health_conditions": ["Diabetes", "PKU"]},
     {"condition:Diabetes": ("consideration", "carbohydrate_portion"), "condition:PKU": ("conflict", "pku")}),
    ({"basis": "per_100g", "sodium_mg": 740, "sodium_unit": "mg", "saturated_fat_g": 7, "saturated_fat_unit": "g"},
     {"health_conditions": ["Hypertension", "Heart disease"]},
     {"condition:Hypertension": ("concern", "high_sodium"), "condition:Heart disease": ("concern", "high_saturated_fat")}),
    ({"ingredients_text": "Oats, milk powder"}, {"allergens": ["Dairy"], "dietary_preferences": ["Vegan", "Dairy-free"]},
     {"allergen:Dairy": ("conflict", "contains:dairy"), "dietary_preference:Vegan": ("conflict", "contains:dairy"),
      "dietary_preference:Dairy-free": ("conflict", "contains:dairy")}),
    ({"ingredients_text": "Rice flour, sunflower oil"}, {"allergens": ["Fish"]},
     {"allergen:Fish": ("no_signal", "allergens:no_detected_evidence")}),
    ({"ingredients_text": "Rice flour", "allergens": ["Milk"], "extraction_metadata": {"ingredient_evidence": "partial"}},
     {"allergens": ["Fish", "Dairy"]}, {"allergen:Fish": ("incomplete", "allergens:insufficient_information"),
                                       "allergen:Dairy": ("conflict", "contains:dairy")}),
    ({"basis": "per_100ml", "sodium_mg": 10.1, "sodium_unit": "mg",
      "additional_nutrients": {"protein_g": {"value": 0, "unit": "g"}}},
     {"nutrition_goals": ["lower_sodium", "higher_protein", "higher_fiber"]},
     {"nutrition_goal:lower_sodium": ("positive", "lower_sodium"), "nutrition_goal:higher_protein": ("consideration", "higher_protein"),
      "nutrition_goal:higher_fiber": ("incomplete", "higher_fiber")}),
])
def test_personalized_decisions_are_specific_to_supported_label_evidence(fields, preferences, expected):
    general = analyze_product(ProductAnalysisInput(**fields))
    report = analyze_product(ProductAnalysisInput(**fields, scan_preferences=preferences))
    assert report["nutrition"]["health_score"] == general["nutrition"]["health_score"]
    items = report["food_intelligence"]["personal_suitability"]["assessments"]
    assert {item["factor"]: (item["decision"]["kind"], item["decision"]["key"]) for item in items} == expected
    for item in items:
        decision = item["decision"]
        assert set(decision["related_preferences"]) == {
            peer["factor"] for peer in items if peer != item and peer["decision"]["key"] == decision["key"]
        }
    if "condition:PKU" in expected:
        assert "phenylalanine" not in {amount["nutrient"] for item in items for amount in item.get("nutrients", [])}


def test_personalization_uses_printed_serving_quantities_and_preserves_score_basis():
    values = dict(basis="per_100g", serving_size_text="30 g", sugar_g=10, sugar_unit="g", sodium_mg=500,
                  sodium_unit="mg", additional_nutrients={"carbohydrates_g": {"value": 36, "unit": "g"}},
                  extraction_metadata={"printed_per_serving": {
        "carbohydrates_g": {"value": 11, "unit": "g"}, "sugar_g": {"value": 3.2, "unit": "g"},
    }})
    report = analyze_product(ProductAnalysisInput(**values, scan_preferences={"health_conditions": ["Diabetes"]}))
    item, = report["food_intelligence"]["personal_suitability"]["assessments"]
    assert item["nutrients"][0]["value"] == 11
    assert report["food_intelligence"]["nutrition"]["per_serving"]["sugar"]["value"] == 3.2
    assert report["nutrition"]["health_score"] == analyze_product(ProductAnalysisInput(**values))["nutrition"]["health_score"]


def test_dietary_status_requires_product_level_declaration():
    report = analyze_product(ProductAnalysisInput(
        ingredients_text="gluten-free oats, sugar", label_text="Ingredients: gluten-free oats, sugar",
        scan_preferences={"health_conditions": ["Celiac disease"], "dietary_preferences": ["Gluten-free"]},
    ))
    assert all(item["status"] != "matches" for item in report["food_intelligence"]["personal_suitability"]["assessments"])


def test_all_preferences_preserve_conflicts_and_never_turn_missing_values_into_matches():
    preferences = {
        "health_conditions": ["Diabetes", "Hypertension", "Heart disease", "Kidney disease", "Celiac disease", "PKU"],
        "allergens": ["Dairy", "Peanuts", "Tree nuts", "Soy", "Wheat", "Gluten", "Eggs", "Fish", "Shellfish", "Sesame"],
        "dietary_preferences": ["Vegetarian", "Vegan", "Gluten-free", "Dairy-free"],
        "nutrition_goals": ["lower_sugar", "lower_sodium", "lower_saturated_fat", "lower_calories", "higher_protein", "higher_fiber"],
    }
    report = analyze_product(ProductAnalysisInput(ingredients_text="milk powder, wheat flour", scan_preferences=preferences))
    items = report["food_intelligence"]["personal_suitability"]["assessments"]
    assert len({item["factor"] for item in items}) == 26
    assert not any(item["decision"]["kind"] == "positive" for item in items)
    assert {item["factor"] for item in items if item["decision"]["key"] == "contains:dairy"} == {
        "allergen:Dairy", "dietary_preference:Dairy-free", "dietary_preference:Vegan",
    }
    assert report["nutrition"]["health_score"]["status"] == "unavailable"


def test_clear_all_overrides_saved_profile_and_keeps_general_health_score():
    from types import SimpleNamespace

    user = SimpleNamespace(
        health_condition_selections=[SimpleNamespace(condition=SimpleNamespace(name="Diabetes"))],
        allergen_selections=[SimpleNamespace(allergen=None, custom_allergen_name="oats")],
        health_profile=SimpleNamespace(
            dietary_preferences=["Vegan"], nutrition_goals=["higher_protein"],
            ingredient_exclusions=["palm oil"], calorie_goal_kcal=2000, protein_goal_g=40,
        ),
    )
    payload = dict(
        basis="per_100g", sugar_g=25, sugar_unit="g", sodium_mg=400, sodium_unit="mg",
        saturated_fat_g=4, saturated_fat_unit="g", ingredients_text="oats, milk powder",
    )
    general = analyze_product(ProductAnalysisInput(**payload))
    selected = analyze_product(ProductAnalysisInput(**payload), current_user=user)
    cleared = analyze_product(ProductAnalysisInput(**payload, scan_preferences={}), current_user=user)
    assert selected["food_intelligence"]["personal_suitability"]["profile_configured"]
    assert cleared["food_intelligence"]["personal_suitability"]["assessments"] == []
    assert cleared["food_intelligence"]["personal_suitability"]["profile_configured"] is False
    assert cleared["nutrition"]["health_score"] == selected["nutrition"]["health_score"] == general["nutrition"]["health_score"]

def test_combined_alternative_goals_rank_multiple_improvements_and_exclude_confirmed_allergens():
    from app.services.product_analysis import _report_alternatives

    current = ProductAnalysisInput(
        product_name="Current bar", product_category="protein bars", basis="per_100g",
        sugar_g=20, sugar_unit="g", sodium_mg=600, sodium_unit="mg",
        additional_nutrients={"protein_g": {"value": 5, "unit": "g"}},
        scan_preferences={"nutrition_goals": ["lower_sugar", "higher_protein"], "allergens": ["Peanuts"]},
    )

    def candidate(name, sugar, protein, ingredients, **declarations):
        return {"product_name": name, "input": {
            "product_category": "protein bars", "basis": "per_100g", "corrections_confirmed": True,
            "sugar_g": sugar, "sugar_unit": "g", "sodium_mg": 500, "sodium_unit": "mg",
            "additional_nutrients": {"protein_g": {"value": protein, "unit": "g"}},
            "ingredients_text": ingredients, **declarations,
        }}

    alternatives = _report_alternatives(current, [
        candidate("Sugar comparison bar", 8, 4, "oats"),
        candidate("Two-goal bar", 12, 12, "oats"),
        candidate("Peanut bar", 1, 20, "oats, ground nut"),
        candidate("Shared facility bar", 5, 16, "oats", cross_contact=["Shared facility with peanuts"]),
    ])
    first, second, third = alternatives["items"]
    assert first["product"] == "Two-goal bar"
    assert first["improved_goals"] == ["lower_sugar", "higher_protein"]
    assert first["profile_compatibility"] == "NEEDS_REVIEW"
    assert second["product"] == "Sugar comparison bar"
    assert third["product"] == "Shared facility bar"
    assert third["profile_warnings"][0]["type"] == "precautionary_warning"

def test_impossible_sodium_mass_is_withheld_without_guessing_milligrams():
    data = dict(basis="per_100g", sodium_mg=815, sugar_g=1, sugar_unit="g",
                saturated_fat_g=14.7, saturated_fat_unit="g",
                scan_preferences={"health_conditions": ["Hypertension"]})
    disputed = analyze_product(ProductAnalysisInput(**data, sodium_unit="g"))
    assert disputed["nutrition"]["withheld_nutrients"]["sodium_mg"] == {
        "detected_value": 815, "unit": "g", "basis": "per_100g", "issue": "implausible_amount",
    }
    assert "sodium_mg" not in disputed["nutrition"]["reported_nutrients"]
    item, = disputed["food_intelligence"]["personal_suitability"]["assessments"]
    assert "nutrients" not in item
    supported = analyze_product(ProductAnalysisInput(**data, sodium_unit="mg"))
    assert supported["nutrition"]["reported_nutrients"]["sodium_mg"] == {"value": 815, "unit": "mg"}
