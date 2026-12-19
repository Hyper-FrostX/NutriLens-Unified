from scripts.sync_open_food_facts import normalize_product


def _product(**overrides):
    return {
        "code": "8901058017687", "product_name": "Example Oats", "brands": "Example",
        "countries_tags": ["en:india"], "categories_tags_en": ["oats"],
        "nutriments": {
            "energy-kcal_100g": 380, "sugars_100g": 1.2,
            "sodium_100g": 9.5, "saturated-fat_100g": 1.9,
        },
        "ingredients_text": "Whole grain oats", "allergens_tags": ["en:oats"],
        "traces_tags": ["en:milk"], "last_modified_t": 1700000000,
        "completeness": 0.9,
    } | overrides


def test_off_sync_keeps_provenance_and_missing_nutrients_unknown():
    row = normalize_product(_product(nutriments={
        "energy-kcal_100g": 150, "sugars_100g": 1.2, "sodium_100g": 9.5,
        "saturated-fat_100g": 1.9,
    }), "breakfast cereals")
    assert row["record_state"] == "review_required"
    assert "ODbL" in row["source_license"]
    assert "DbCL" in row["source_license"]
    assert row["markets"] == ["en:india"]
    assert row["nutrients"]["sugar"]["amount"] == "1.2"
    assert row["nutrients"]["energy"]["amount"] == "150"
    assert "protein" not in row["nutrients"]
    assert row["reviewed_on"] is None


def test_off_sync_rejects_unmarketed_and_implausible_data():
    assert normalize_product(_product(countries_tags=["en:united-states"]), "breakfast cereals") is None
    assert normalize_product(_product(nutriments={
        "sugars_100g": 1.2, "sodium_100g": 9.5, "saturated-fat_100g": 101,
    }), "breakfast cereals") is None
