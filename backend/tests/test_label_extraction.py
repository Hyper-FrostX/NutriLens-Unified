import pytest

from app.services.gemini_label import GeminiLabel, adapt_gemini_label
from app.services.label_extraction import merge_image_data
from app.services.label_parser import parse_label_text


def _vision_label(*, fields=(), nutrients=(), heading="Per 100 g"):
    evidence = GeminiLabel.model_validate({
        "fields": list(fields), "photo_text": [],
        "nutrition_columns": [{"basis": "per_100g", "status": "read", "source_text": heading,
                               "photos": [1], "nutrients": list(nutrients)}] if nutrients else [],
    })
    symbols = {"vegetarian": {"status": "NOT_DETECTED"}, "non_vegetarian": {"status": "NOT_DETECTED"}}
    return adapt_gemini_label(evidence, [(1, {"symbol_detection": symbols})], "gemini-test")["parsed_label"]


@pytest.mark.parametrize(("claim", "expected"), [("25 g", "25 g"), ("250 g", None), ("25 mL", None)])
def test_gemini_serving_amount_can_use_unit_printed_in_heading(claim, expected):
    evidence = _vision_label(fields=[{
        "field": "serving_size_text", "status": "read", "value": claim,
        "source_text": "Serving size (g) 25", "photos": [1],
    }])
    assert evidence["serving_size_text"] == expected
    assert evidence["extracted_fields"]["serving_size_text"]["source_text"] == "Serving size (g) 25"


@pytest.mark.parametrize(("source", "value", "declared", "precautionary"), [
    ("Contains Milk, Peanut and Soy. May contain Almonds.", "Milk, Peanuts, Soy", ["Milk", "Peanut and Soy"], ["Almonds"]),
    ("Allergen information: Milk, wheat.", "milk and wheat", ["Milk", "wheat"], None),
    ("May contain milk.", "milk", None, ["milk"]),
    ("Contains no milk.", "milk", None, None),
    ("Contains added flavour hazelnut.", "hazelnut", None, None),
])
def test_vision_declaration_uses_scope_and_spelling_from_print(source, value, declared, precautionary):
    label = _vision_label(fields=[{"field": "allergens", "status": "read", "source_text": source,
                                   "photos": [1], "value": value}])
    assert label["allergens"]["value"] == declared
    assert label["may_contain"]["value"] == precautionary


@pytest.mark.parametrize(("source", "text", "unit", "name", "expected"), [
    ("Energy 138 kcal Energy from Fat 16 kcal", "16", "kcal", "energy_kcal", None),
    ("Energy 138 kcal Energy from Fat 16 kcal", "138", "kcal", "energy_kcal", 138),
    ("Energy 420 kJ / 100 kcal", "420", "kJ", "energy_kj", 420),
    ("Sodium (mg) 0 %", "0", "mg", "sodium_mg", None),
    ("Sodium (mg) 0", "0", "mg", "sodium_mg", 0),
    ("Protein 4,7 g", "4,7", "g", "protein_g", 4.7),
])
def test_vision_accepts_only_a_supported_amount(source, text, unit, name, expected):
    label = _vision_label(nutrients=[{"nutrient": name, "status": "read", "source_text": source,
                                      "photos": [1], "amount_text": text, "unit_text": unit}])
    assert label["nutrients"][name]["value"] == expected


@pytest.mark.parametrize(("source", "text", "qualifier", "limit"), [
    ("-Saturated Fat (g) (not more than) 8.2", "8.2", "at_most", 8.2),
    ("-Trans Fat (g) (not more than) 0.13", "0.13", "at_most", 0.13),
    ("-Saturated Fat (g) (not more than) 6.2", "6.2", "at_most", 6.2),
    ("-Trans Fat (g) (not more than) 0.10", "0.10", "at_most", 0.1),
])
def test_vision_preserves_qualifier_from_cited_nutrient_row(source, text, qualifier, limit):
    label = _vision_label(nutrients=[{
        "nutrient": "saturated_fat_g" if "Saturated" in source else "trans_fat_g",
        "status": "read", "source_text": source, "photos": [1],
        "amount_text": text, "unit_text": "g",
    }])

    reading = label["nutrients"]["saturated_fat_g" if "Saturated" in source else "trans_fat_g"]
    assert reading["value"] is None
    assert reading["limit"] == limit
    assert reading["qualifier"] == qualifier


def test_vision_does_not_apply_a_non_adjacent_bound_to_an_exact_amount():
    label = _vision_label(nutrients=[{
        "nutrient": "trans_fat_g", "status": "read",
        "source_text": "Trans Fat (g) 0.13; saturated fat not more than 8.2 g",
        "photos": [1], "amount_text": "0.13", "unit_text": "g",
    }])

    reading = label["nutrients"]["trans_fat_g"]
    assert reading["value"] == 0.13
    assert reading.get("qualifier") is None


def test_focused_second_read_disagreement_withholds_nutrient_value():
    evidence = GeminiLabel.model_validate({
        "fields": [], "photo_text": [],
        "nutrition_columns": [
            {"basis": "per_100g", "status": "read", "source_text": "Per 100 g", "photos": [1],
             "nutrients": [{"nutrient": "sodium_mg", "status": "read", "source_text": "Sodium (mg) 95",
                            "photos": [1], "amount_text": "95", "unit_text": "mg"}]},
            {"basis": "per_100g", "status": "read", "source_text": "Per 100 g", "photos": [1],
             "nutrients": [{"nutrient": "sodium_mg", "status": "read", "source_text": "Sodium (mg) 9.5",
                            "photos": [1], "amount_text": "9.5", "unit_text": "mg"}]},
        ],
    })
    symbols = {"vegetarian": {"status": "NOT_DETECTED"}, "non_vegetarian": {"status": "NOT_DETECTED"}}

    result = adapt_gemini_label(evidence, [(1, {"symbol_detection": symbols})], "gemini-test")
    reading = result["parsed_label"]["nutrients"]["sodium_mg"]

    assert reading["value"] is None
    assert reading["issue"] == "conflicting_images"
    assert {candidate["value"] for candidate in reading["candidates"]} == {95, 9.5}


@pytest.mark.parametrize(("amount", "source", "qualifier"), [
    ("0.1", "Protein (g) >0.1", "greater_than"),
    ("0.1", "Protein (g) at least 0.1", "at_least"),
    (">=0.1", "Protein (g) ≥0.1", "at_least"),
])
def test_vision_preserves_lower_bounds_without_creating_exact_values(amount, source, qualifier):
    label = _vision_label(nutrients=[{
        "nutrient": "protein_g", "status": "read", "source_text": source,
        "photos": [1], "amount_text": amount, "unit_text": "g",
    }])

    reading = label["nutrients"]["protein_g"]
    assert reading["value"] is None
    assert reading["limit"] == 0.1
    assert reading["qualifier"] == qualifier


def test_offline_calories_from_fat_can_withhold_an_inconsistent_fat_reading():
    label = parse_label_text(
        "Nutrition Facts\nServing Size 1 scoop (35 g)\nAmount Per Serving\n"
        "Energy 138 kcal Energy from Fat 16 kcal\nSaturated Fat 11 g\nProtein 27 g"
    )
    assert label["nutrients"]["energy_kcal"]["value"] == 138
    assert label["nutrients"]["protein_g"]["value"] == 27
    assert label["nutrients"]["saturated_fat_g"]["value"] is None
    assert label["nutrients"]["saturated_fat_g"]["detected_value"] == 11


def _image_data(text):
    return {
        "parsed_label": parse_label_text(text),
        "barcodes": [],
        "fields": [],
        "regions": [],
        "ocr_passes": [],
        "ocr_text": text,
        "raw_ocr_text": text,
        "symbol_detection": None,
        "ocr_quality": {"mean_word_confidence": None},
        "processing": {
            "multiple_table_regions": False,
            "conflicting_nutrition_panels": False,
        },
    }


def test_merge_selects_complete_ingredient_photo_without_hiding_conflict():
    nutrition = _image_data(
        "Product Name: Cheerios\n"
        "Per serving (28 g)\n"
        "Energy 100 kcal\n"
        "Total Sugars 1 g\n"
        "Sodium 140 mg\n"
        "Saturated Fat 0.5 g\n"
        "Ingredients: W UGar Cals vw: h ole Grain Gate ae oc. a |"
    )
    ingredients = _image_data(
        "Product Name: Cheerios\n"
        "Ingredients: Whole Grain Oats, Corn Starch, Sugar, Salt, "
        "Tripotassium Phosphate, Wheat Starch, Vitamin E (mixed tocopherols) "
        "Added to Preserve Freshness.\n"
        "Vitamins and Minerals: Calcium Carbonate, Iron and Zinc."
    )

    merged = merge_image_data([(1, nutrition), (2, ingredients)])
    label = merged["parsed_label"]
    fields = label["extracted_fields"]

    assert "Wheat Starch" in label["ingredients_text"]
    assert "Vitamins and Minerals" not in label["ingredients_text"]
    assert "Wheat Starch" in label["ingredients"]
    assert fields["ingredients_text"]["source_image"] == 2
    assert fields["ingredients"]["source_image"] == 2
    assert {conflict["field"] for conflict in label["conflicts"]} >= {
        "ingredients_text",
        "ingredients",
    }


def test_merge_withholds_ingredient_and_allergen_evidence_for_conflicting_products():
    first = _image_data(
        "Product Name: Cereal A\n"
        "Ingredients: wheat flour\n"
        "Contains: Wheat"
    )
    second = _image_data(
        "Product Name: Cereal B\n"
        "Ingredients: milk powder\n"
        "Contains: Milk"
    )

    label = merge_image_data([(1, first), (2, second)])["parsed_label"]
    fields = label["extracted_fields"]

    assert fields["ingredients_text"]["value"] is None
    assert fields["ingredients"]["value"] is None
    assert fields["allergens"]["value"] is None
    assert any(conflict["field"] == "product_name" for conflict in label["conflicts"])
