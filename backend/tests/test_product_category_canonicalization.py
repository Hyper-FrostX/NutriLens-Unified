from types import SimpleNamespace

import pytest

from app.services.product_categories import (
    identify_product_category,
    infer_product_category,
)


@pytest.mark.parametrize(("declared", "name", "expected"), [
    ("Sweet Biscuits", "Digestive biscuits", "biscuits"),
    ("Potato Crisps", "Salted potato crisps", "potato chips"),
    ("Carbonated Beverages", "Cola", "soft drinks"),
    ("Diet Carbonated Beverage", "Cola", "soft drinks"),
    ("Instant Noodle Products", "Masala noodles", "instant noodles"),
    ("Cocoa and chocolate product", "Dark chocolate", "chocolate"),
    ("Pasteurised toned milk", "Toned milk", "milk"),
    ("Ready to eat savouries (proprietary food)", "Mixture", "savory snacks"),
])
def test_canonicalizes_verified_declared_category_terms(declared, name, expected):
    assert identify_product_category(declared, name) == expected


def test_generic_legal_classification_falls_through_to_identity_evidence():
    assert identify_product_category(
        "proprietary food", "Masala noodles",
    ) == "instant noodles"


def test_label_identity_evidence_can_classify_a_drink_without_a_product_name():
    assert identify_product_category(
        None, None, label_text="Coke\nPER 100 ml\nContains caffeine",
    ) == "soft drinks"


def test_whey_powder_requires_both_whey_evidence_and_scoop_context():
    assert identify_product_category(
        None, None,
        label_text="Serving size 1 rounded scoop (35 g)\nWhey Protein concentrate and isolate",
    ) == "protein powder"
    assert identify_product_category(None, None, label_text="Whey protein listed in ingredients") is None


def test_community_barcode_category_is_a_suggestion_and_keeps_source():
    product = SimpleNamespace(
        barcode="8901262180115", barcode_source_url="https://off.example/product/1",
        category="paneer", product_name="Malai Paneer", source_name="Open Food Facts",
        source_url="https://off.example/product/1", verification_level="community",
    )
    result = infer_product_category(
        barcode="8901262180115", catalog_products=[product],
    )
    assert result["category"] == "paneer"
    assert result["confidence"] == "suggested"
    assert result["evidence_source"] == "exact_catalog_barcode"
    assert result["source_name"] == "Open Food Facts"


def test_ambiguous_barcode_category_stays_unknown():
    products = [SimpleNamespace(
        barcode="8901262180115", barcode_source_url="https://off.example/product/1",
        category=category, product_name=name,
    ) for category, name in (("paneer", "Malai Paneer"), ("milk", "Toned Milk"))]
    result = infer_product_category(barcode="8901262180115", catalog_products=products)
    assert result["category"] is None
    assert result["confidence"] == "unknown"


def test_user_confirmed_category_has_confirmed_confidence():
    result = infer_product_category(
        "paneer", corrections_confirmed=True,
    )
    assert result == {
        "category": "paneer",
        "confidence": "confirmed",
        "evidence_source": "package_evidence",
    }


@pytest.mark.parametrize(("name", "expected"), [
    ("Sweetened chocolate milk drink", "milk"),
    ("Strawberry yogurt", "yogurt"),
    ("Flavored oats", "breakfast cereals"),
    ("Whey protein bar", "protein bars"),
    ("Whey protein powder", "protein powder"),
    ("Fruit juice", "juice"),
])
def test_subcategories_remain_distinct(name, expected):
    assert identify_product_category(None, name) == expected
