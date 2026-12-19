import asyncio

from app.services import open_food_facts as off


def test_gtin_validates_check_digit_and_leading_zero():
    assert off._valid_gtin("012345678905")
    assert not off._valid_gtin("012345678904")
    assert not off._valid_gtin("123abc")


def test_disabled_provider_is_optional(monkeypatch):
    monkeypatch.setenv("OPEN_FOOD_FACTS_ENABLED", "false")
    assert asyncio.run(off.lookup_barcode("012345678905")) is None


def test_normalized_record_keeps_source_and_license_provenance():
    normalized = off._normalize({"code": "012345678905", "product_name": "Sample"})
    assert normalized["name"] == "Sample"
    assert normalized["source"] == "Open Food Facts"
    assert "ODbL" in normalized["data_license"]
    assert "CC BY-SA" in normalized["image_license"]
