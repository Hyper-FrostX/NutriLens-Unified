import cv2
import numpy as np
import pytest

from app.services import spatial_text_ocr as spatial
from app.services.label_parser import parse_label_text
from app.services.ruled_panel_ocr import (
    _cell_glyphs,
    _render_cell,
    prepare_cell,
    read_cell_strip,
)


def line(text, x, y, width, *, height=16, slope=0.):
    return spatial.SpatialTextLine(
        text, 97., (x, y, x + width, y + height),
        {"x": x, "y": y, "width": width, "height": height,
         "coordinate_space": "exif_oriented_original_pixels"},
        slope,
    )


def test_detector_postprocess_clips_boxes_to_source():
    probability = np.zeros((32, 64), np.float32)
    cv2.rectangle(probability, (0, 4), (26, 12), .9, cv2.FILLED)
    cv2.rectangle(probability, (44, 21), (63, 30), .45, cv2.FILLED)
    regions = spatial._detector_boxes(probability, 2, 2, 128, 64)
    assert len(regions) == 1
    assert regions[0]["box"][0] == 0
    assert regions[0]["box"][2] > 52


@pytest.mark.parametrize("heading, field", [
    ("4.Protein", "protein_g"), ("OF WHICH SUGARS32", "sugar_g"),
    ("SaturatedFattyAcids 1.2g", "saturated_fat_g"), ("Cholestera", "cholesterol_mg"),
])
def test_heading_recognition_keeps_attached_amount(heading, field):
    assert spatial._nutrient_heading(heading)[0] == field


def test_unsupported_rows_hold_their_own_amounts():
    lines = [line("Per 100 g", 144, 10, 85)]
    for y, heading, amount in (
        (40, "Total Fat", "16.3 g"), (65, "Saturated Fat", None),
        (90, "Monounsaturated Fatty Acids", "8.41 g"), (115, "PUFA", "1.9 g"),
        (140, "Trans Fat", "0.1 g"), (165, "Protein", "3.0 g"),
    ):
        lines.append(line(heading, 8, y, 123))
        if amount:
            lines.append(line(amount, 162, y, 55))
    [column] = spatial.sequence_nutrition_rows(lines)
    assert column[0] == "per_100g"
    assert {heading.text: value.text for heading, value in column[2]} == {
        "Total Fat": "16.3 g", "Trans Fat": "0.1 g", "Protein": "3.0 g",
    }


def test_detached_amount_before_unsupported_heading_stays_unassigned():
    label = parse_label_text(
        "Nutrition Information Per 100 g\nTotal Fat 19.6 g\n5.50\n"
        "Saturated Fatty Acids\n9.64 g\nMonounsaturated Fatty Acids\n"
        "2.8 g\nPolyunsaturated Fatty Acids\nTrans Fat 0 g"
    )
    assert label["nutrients"]["saturated_fat_g"]["value"] is None
    assert label["nutrients"]["total_fat_g"]["value"] == 19.6
    assert label["nutrients"]["trans_fat_g"]["value"] == 0


@pytest.mark.parametrize("headers, expected", [
    ([("Per 100 g", 160, 75), ("Per Serving", 270, 78), ("% RDA Per Serve", 365, 90)],
     {"per_100g": "4.1 g", "per_serving": "1.3 g"}),
    ([("Per 100 ml", 160, 75), ("Per Package", 270, 78), ("% Daily Value", 365, 90)],
     {"per_100ml": "4.1 g", "per_package": "1.3 g"}),
    ([("Per 100 g Per Serving", 125, 225)], {}),
    ([("Per 100 g", 125, 225)], {}),
    ([("Per 100 g", 160, 75), ("Per 100 g", 270, 78)], {}),
    ([("% RDA Per Serve", 160, 75), ("% Daily Value", 270, 78)], {}),
])
def test_columns_require_a_unique_printed_header(headers, expected):
    lines = [line(text, x, 10, width) for text, x, width in headers]
    for y, heading in ((40, "Saturated Fat"), (65, "Total Fat"), (90, "Protein")):
        lines.extend([line(heading, 8, y, 100), line("4.1 g", 172, y, 45),
                      line("1.3 g", 280, y, 45), line("2", 390, y, 20)])
    columns = spatial.sequence_nutrition_rows(lines)
    assert {basis: rows[0][1].text for basis, _, rows, _ in columns if basis} == expected


@pytest.mark.parametrize("caption, basis", [
    ("Lower calorie: contains 30% less", "per_100ml"),
    ("% Daily Value", None),
])
def test_marketing_percentage_is_not_a_nutrition_column_caption(caption, basis):
    lines = [line(caption, 0, 6, 235), line("Per 100 ml", 154, 26, 78)]
    for y, heading in ((60, "Fat"), (85, "Carbohydrate"), (110, "Protein")):
        lines.extend([line(heading, 8, y, 100), line("4.1 g", 172, y, 45)])
    columns = spatial.sequence_nutrition_rows(lines)
    assert next((key for key, _, _, _ in columns if key), None) == basis


@pytest.mark.parametrize("second", ["85 kcal", "85 kJ", "85 g"])
def test_stacked_energy_requires_a_complementary_printed_unit(second):
    lines = [line("Per 100 ml", 154, 8, 78), line("Energy", 8, 45, 75),
             line("358 kJ", 172, 45, 45), line(second, 172, 64, 45)]
    for y, heading in ((94, "Fat"), (119, "Carbohydrate"), (144, "Protein")):
        lines.extend([line(heading, 8, y, 100), line("4.1 g", 172, y, 45)])
    [column] = spatial.sequence_nutrition_rows(lines)
    energy = [amount.text for heading, amount in column[2] if heading.text == "Energy"]
    assert energy == (["358 kJ", second] if second.endswith("kcal") else ["358 kJ"])


def test_oversized_cell_keeps_small_separate_decimal_ink():
    pixels = np.full((600, 300), 230, np.uint8)
    cv2.rectangle(pixels, (115, 219), (119, 298), 15, cv2.FILLED)
    cv2.rectangle(pixels, (128, 295), (132, 299), 15, cv2.FILLED)
    cv2.rectangle(pixels, (141, 219), (145, 298), 15, cv2.FILLED)
    glyphs = _cell_glyphs(pixels)
    assert glyphs is not None
    contrast, mask, _ = glyphs
    # The decimal remains a distinct dark component between the strokes.
    assert cv2.connectedComponents((mask != 0).astype(np.uint8))[0] == 4
    assert contrast.shape == mask.shape
    for grayscale in (False, True):
        np.testing.assert_array_equal(_render_cell(glyphs, grayscale), prepare_cell(pixels, grayscale))


def test_cell_strip_does_not_prepare_an_expired_crop():
    assert read_cell_strip({0: (np.empty((0, 0)), None)}, True, None, deadline=0) == {}


def test_decimal_and_conflict_preserve_observed_digits():
    assert spatial._choose_row_text("Protein", [("16.59", 97)], [("16.5 g", 93)])[0] == "16.5 g"
    assert spatial._choose_row_text("Protein", [("16.59", 97)], [])[0] is None
    text, candidates = spatial._choose_row_text("Protein", [("16.59g", 97)], [("16.5 g", 93)])
    assert text is None
    assert {candidate["value"] for candidate in candidates} == {16.59, 16.5}


def test_split_amount_retains_both_detected_boxes():
    headings = [line("Protein", 8, 40, 75), line("Total Fat", 8, 65, 75), line("Total Sugars", 8, 90, 75)]
    digit, unit = line("2.5", 170, 40, 30), line("g", 205, 40, 8)
    amounts = [digit, unit, line("3.8 g", 172, 65, 42), line("3.0 g", 172, 90, 42)]
    [column] = spatial.sequence_nutrition_rows([line("Per 100 g", 150, 10, 85), *headings, *amounts])
    reading = next(amount for heading, amount in column[2] if heading.text == "Protein")
    assert reading.text == "2.5 g"
    assert reading.fragments == (digit, unit)


def test_detector_absence_leaves_local_ocr_available(monkeypatch, tmp_path):
    monkeypatch.setenv("LABELLENS_PPOCR_DET_MODEL_DIR", str(tmp_path))
    assert spatial.local_detector() is None


def test_ingredient_paragraph_preserves_compounds_and_explicit_declarations():
    parsed, box = spatial.ingredient_paragraph([
        line("Ingredients: wheat flour, chocolate chips", 12, 20, 210),
        line("(cocoa, sugar), sunflower oil.", 12, 43, 190),
        line("May contain milk.", 12, 66, 170),
        line("Nutritional Information", 12, 89, 180),
        line("Contact customer service", 12, 112, 180),
    ])
    assert parsed["ingredients"] == ["wheat flour", "chocolate chips (cocoa, sugar)", "sunflower oil."]
    assert parsed["may_contain"]["value"] == ["milk"]
    assert box["height"] == 62
