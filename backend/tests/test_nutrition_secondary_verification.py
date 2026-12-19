from io import BytesIO

from PIL import Image

from app.services import nutrition_secondary_verification as verifier
from app.services.gemini_label import (
    summarize_numeric_verification,
    withhold_unconfirmed_verification_values,
)
from app.services.spatial_text_ocr import SpatialTextLine


def _line(text, box, confidence=95):
    x, y, right, bottom = box
    source_box = {
        "x": x, "y": y, "width": right - x, "height": bottom - y,
        "coordinate_space": "source_pixels",
    }
    return SpatialTextLine(text, confidence, box, source_box)


def test_panel_crop_requires_a_nutrient_cluster_and_returns_original_coordinates(monkeypatch):
    pixels = BytesIO()
    Image.new("RGB", (240, 180), "white").save(pixels, format="PNG")
    lines = [
        _line("Per 100 g", (92, 24, 133, 32)),
        _line("Energy (kcal)", (35, 42, 78, 50)),
        _line("Protein (g)", (35, 56, 77, 64)),
        _line("Sodium (mg)", (35, 70, 81, 78)),
        _line("120", (101, 42, 116, 50)),
        _line("4", (101, 56, 108, 64)),
        _line("90", (101, 70, 116, 78)),
    ]
    monkeypatch.setattr(verifier, "local_detector", lambda: object())
    monkeypatch.setattr(verifier, "read_spatial_nutrition", lambda *args, **kwargs: (None, [], lines))

    result = verifier.nutrition_panel_crop(pixels.getvalue())

    assert result is not None
    assert result["nutrient_headings_detected"] == 3
    assert result["source_coordinates"]["coordinate_space"] == "oriented_source_pixels"
    assert result["source_coordinates"]["x"] < 35
    assert result["source_coordinates"]["y"] < 42
    assert result["image_bytes"].startswith(b"\xff\xd8")


def test_secondary_summary_matches_only_the_same_basis_and_marks_conflicts():
    primary = {"nutrition_columns": [{
        "basis": "per_100g",
        "nutrients": {"sodium_mg": {"value": 95, "unit": "mg"}},
    }]}
    verification = {"nutrition_columns": [
        {"basis": "per_100g", "nutrients": {
            "sodium_mg": {"value": 9.5, "unit": "mg", "source_text": "Sodium 9.5 mg"},
        }},
        {"basis": "per_serving", "nutrients": {
            "sodium_mg": {"value": 3.8, "unit": "mg", "source_text": "Sodium 3.8 mg"},
        }},
    ]}
    crop = {
        "source_coordinates": {"x": 20, "y": 30, "width": 100, "height": 80},
        "nutrient_headings_detected": 8,
    }

    result = summarize_numeric_verification(
        primary, verification, source_photo=1, crop=crop, elapsed_seconds=2.4,
    )

    assert result["status"] == "review_required"
    assert result["readings"][0] == {
        "nutrient": "sodium_mg", "basis": "per_100g", "status": "conflict",
        "primary_value": 95, "primary_unit": "mg", "verification_value": 9.5,
        "verification_unit": "mg", "verification_source_text": "Sodium 9.5 mg", "source_photo": 1,
    }
    assert result["readings"][1]["status"] == "additional_reading"
    assert result["readings"][1]["basis"] == "per_serving"
    assert result["requests_used"] == 1


def test_crop_only_numeric_reading_is_preserved_but_withheld_from_analysis():
    parsed = {
        "basis": "per_serving",
        "nutrients": {"sodium_mg": {"value": 3.8, "unit": "mg"}},
        "extracted_fields": {"nutrients": {"sodium_mg": {"value": 3.8, "unit": "mg"}}},
        "nutrition_columns": [{
            "basis": "per_serving",
            "nutrients": {"sodium_mg": {"value": 3.8, "unit": "mg", "source_text": "Sodium 3.8 mg"}},
        }],
    }
    summary = {"readings": [{"status": "additional_reading", "basis": "per_serving", "nutrient": "sodium_mg"}]}

    withhold_unconfirmed_verification_values(parsed, summary)

    reading = parsed["nutrients"]["sodium_mg"]
    assert reading["value"] is None
    assert reading["detected_value"] == 3.8
    assert reading["issue"] == "single_pass_numeric_reading"
    assert reading["candidates"][0]["verification_pass"] == "targeted_crop_only"
