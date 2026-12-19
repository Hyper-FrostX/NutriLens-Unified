from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.services import label_ocr
from app.services.label_parser import parse_label_text
from app.services.nutrition_evidence import reconcile_nutrition
from app.services.nutrition_table_ocr import read_grid_cells, reconstruct_spatial_rows
from app.services.ppocr_recognition import decode_ctc
from app.services.ruled_panel_ocr import _amount


def test_ruled_cells_require_printed_decimal_evidence():
    assert _amount([("47", 96), ("47", 94)], "Sugars (g)") is None
    assert _amount([("4.7", 96), ("47", 94)], "Sugars (g)") is None
    assert _amount([("4.7", 96), ("4,7", 94)], "Sugars (g)") == ("4.7", 96)


def test_ppocr_decoder_keeps_repeated_digits_separated_by_a_blank():
    alphabet = ("", "0", ".", "g")
    scores = np.eye(len(alphabet))[[0, 1, 1, 2, 1, 0, 1, 3, 0]]
    assert decode_ctc(scores, alphabet) == ("0.00g", 100)


def test_photo_preserves_unresolved_amounts_as_evidence(monkeypatch):
    monkeypatch.setattr(label_ocr, "configure_tesseract", lambda: "tesseract")
    text = "Nutrition Information\nCholesterol (mg) 0\nSodium (mg) 37\nPer serve % RDA: 2%"
    monkeypatch.setattr(label_ocr.pytesseract, "image_to_data", lambda *args, **kwargs: _tsv_for_text(text))
    buffer = BytesIO()
    Image.new("RGB", (640, 460), "white").save(buffer, format="PNG")
    result = label_ocr.extract_image_data(buffer.getvalue())
    parsed = result["parsed_label"]
    assert parsed["basis"] is None
    sodium = parsed["nutrients"]["sodium_mg"]
    assert sodium["value"] is None
    assert sodium["detected_value"] == 37
    assert sodium["issue"] == "unresolved_nutrition_basis"


def _empty_tsv():
    return {
        "text": [],
        "conf": [],
        "page_num": [],
        "block_num": [],
        "par_num": [],
        "line_num": [],
        "left": [],
        "top": [],
        "width": [],
        "height": [],
    }


def _tsv_for_text(ocr_text: str):
    words = []
    line_ids = []
    tops = []
    for line_index, line in enumerate(ocr_text.splitlines()):
        for word in line.split():
            words.append(word)
            line_ids.append(line_index + 1)
            tops.append(30 + line_index * 60)
    count = len(words)
    return {
        "text": words,
        "conf": ["90"] * count,
        "page_num": ["1"] * count,
        "block_num": ["1"] * count,
        "par_num": ["1"] * count,
        "line_num": [str(value) for value in line_ids],
        "left": [str(20 + index * 45) for index in range(count)],
        "top": [str(value) for value in tops],
        "width": ["40"] * count,
        "height": ["20"] * count,
    }


def _reading_line(text, y, x=20, width=100):
    box = {"x": x, "y": y, "width": width, "height": 15}
    return {
        "text": text, "ocr_confidence": 92, "processing_method": "test_read",
        "processed_coordinates": box,
        "source_coordinates": {**box, "coordinate_space": "exif_oriented_original_pixels"},
    }


def test_table_refinement_keeps_full_photo_fields_and_preserves_conflict_evidence():
    full_lines = [
        _reading_line("Ingredients: oats, milk", 10),
        _reading_line("Per 100 g", 50),
        _reading_line("Sodium 95 mg", 70),
        _reading_line("Total Sugars 0 g", 90),
    ]
    grid_lines = [
        _reading_line("Per 100 g", 50),
        _reading_line("Sodium 85 mg", 70),
        _reading_line("Saturated Fat 1 g", 110),
    ]
    full = parse_label_text("\n".join(line["text"] for line in full_lines))
    grid = parse_label_text("\n".join(line["text"] for line in grid_lines))
    region = {"x": 10, "y": 40, "width": 180, "height": 100}
    reconcile_nutrition(full, full_lines, [], (grid, grid_lines, region, False))
    assert full["ingredients"] == ["oats", "milk"]
    assert full["nutrients"]["sugar_g"]["value"] == 0
    assert full["nutrients"]["saturated_fat_g"]["value"] == 1
    assert full["nutrients"]["sodium_mg"]["value"] is None
    conflict = full["conflicts"][0]
    assert conflict["basis"] == "per_100g"
    assert {item["value"] for item in conflict["alternatives"]} == {85, 95}
    assert all(item["source_coordinates"]["y"] == 70 for item in conflict["alternatives"])


def test_spatial_rows_reconnect_label_and_amount_in_the_same_row():
    lines = [
        _reading_line("Per 100 g", 20), _reading_line("Sodium", 40), _reading_line("50 mg", 41, x=180),
        _reading_line("Total Sugars", 60), _reading_line("0 g", 60, x=180),
        _reading_line("Net weight 120 g", 100),
    ]
    rows = reconstruct_spatial_rows(lines)
    result = parse_label_text("\n".join(line["text"] for line in rows))
    assert result["nutrients"]["sodium_mg"]["value"] == 50
    assert result["nutrients"]["sugar_g"]["value"] == 0
    assert len(rows) == 3


def test_disagreeing_decimal_cells_cannot_restore_the_full_photo_integer():
    def read_cells(_image, _bands, _bounds, _origin, mode):
        texts = {
            "labels": ["Nutrient", "Saturated Fat (g)", "Total Sugars (g)", "Sodium (mg)"],
            "amounts": ["Per 100 g", "20", "5", "120"],
            "alternate_amounts": ["Per 100 g", "2.0", "5", "120"],
        }
        return {index: _reading_line(text, index * 20) for index, text in enumerate(texts[mode])}

    parsed, _, lines = read_grid_cells(None, [0, 60, 120], list(range(0, 140, 20)), (0, 0), read_cells)
    full_lines = [_reading_line("Per 100 g", 0), _reading_line("Saturated Fat (g) 20", 20)]
    full = parse_label_text("\n".join(line["text"] for line in full_lines))
    reconcile_nutrition(full, full_lines, [], (parsed, lines, {"x": 0, "y": 0, "width": 120, "height": 120}, False))
    saturated = full["nutrients"]["saturated_fat_g"]
    assert saturated["value"] is None
    assert saturated["issue"] == "ambiguous_decimal"
    assert saturated["raw_tokens"] == ["20", "2.0"]
    assert saturated["source_coordinates"]["y"] == 20


@pytest.mark.parametrize(("format_name", "digits", "gtin"), [
    ("EAN13", "8901234567890", "08901234567890"),
    ("EAN8", "96385074", "00000096385074"),
    ("UPCA", "012345678905", "00012345678905"),
    ("UPCE", "01234558", "00012345000058"),
])
def test_barcode_decoder_returns_gtin_coordinates_without_catalog_claim(format_name, digits, gtin):
    import zxingcpp

    code = zxingcpp.create_barcode(digits, getattr(zxingcpp, format_name))
    image = Image.fromarray(zxingcpp.write_barcode_to_image(code, scale=3))
    results = label_ocr.read_retail_barcodes(image.rotate(90, expand=True))
    assert len(results) == 1
    assert results[0]["gtin"] == gtin
    if format_name == "UPCE":
        assert results[0]["printed_value"] == digits
    assert results[0]["source_coordinates"]["coordinate_space"] == "exif_oriented_original_pixels"


def test_configure_tesseract_prefers_environment_variable(monkeypatch):
    configured_path = r"C:\Custom\Tesseract\tesseract.exe"
    monkeypatch.setenv("TESSERACT_CMD", configured_path)
    monkeypatch.setattr(
        label_ocr.shutil,
        "which",
        lambda candidate: configured_path if candidate == configured_path else None,
    )

    result = label_ocr.configure_tesseract()

    assert result == configured_path
    assert label_ocr.pytesseract.pytesseract.tesseract_cmd == configured_path


def test_configure_tesseract_discovers_from_path(monkeypatch):
    path_executable = r"C:\FromPath\tesseract.exe"
    monkeypatch.delenv("TESSERACT_CMD", raising=False)
    monkeypatch.setattr(label_ocr.shutil, "which", lambda _: path_executable)

    result = label_ocr.configure_tesseract()

    assert result == path_executable
    assert label_ocr.pytesseract.pytesseract.tesseract_cmd == path_executable


def test_configure_tesseract_uses_standard_windows_path(monkeypatch, tmp_path):
    standard_executable = tmp_path / "tesseract.exe"
    standard_executable.touch()
    monkeypatch.delenv("TESSERACT_CMD", raising=False)
    monkeypatch.setattr(label_ocr.os, "name", "nt")
    monkeypatch.setattr(label_ocr.shutil, "which", lambda _: None)
    monkeypatch.setattr(
        label_ocr,
        "STANDARD_WINDOWS_TESSERACT_PATH",
        standard_executable,
    )

    result = label_ocr.configure_tesseract()

    assert result == str(standard_executable)
    assert label_ocr.pytesseract.pytesseract.tesseract_cmd == result


def test_configure_tesseract_rejects_an_invalid_explicit_path(monkeypatch):
    monkeypatch.setenv("TESSERACT_CMD", r"C:\Missing\tesseract.exe")
    monkeypatch.setattr(label_ocr.shutil, "which", lambda _: None)

    assert label_ocr.configure_tesseract() is None


def test_extract_text_reports_missing_tesseract_without_running_ocr(
    monkeypatch, tmp_path
):
    image_bytes = BytesIO()
    Image.new("RGB", (2, 2), color="white").save(image_bytes, format="PNG")
    monkeypatch.delenv("TESSERACT_CMD", raising=False)
    monkeypatch.setattr(label_ocr.shutil, "which", lambda _: None)
    monkeypatch.setattr(
        label_ocr,
        "STANDARD_WINDOWS_TESSERACT_PATH",
        tmp_path / "missing-tesseract.exe",
    )

    def unexpected_ocr_call(*args, **kwargs):
        pytest.fail("OCR should not run when no executable is discoverable")

    monkeypatch.setattr(
        label_ocr.pytesseract,
        "image_to_string",
        unexpected_ocr_call,
    )

    with pytest.raises(label_ocr.OCRServiceError, match="TESSERACT_CMD"):
        label_ocr.extract_text(image_bytes.getvalue())


def test_extract_text_reports_invalid_configured_tesseract_path(
    monkeypatch, tmp_path
):
    image_bytes = BytesIO()
    Image.new("RGB", (2, 2), color="white").save(image_bytes, format="PNG")
    monkeypatch.setenv("TESSERACT_CMD", str(tmp_path / "missing-tesseract.exe"))
    monkeypatch.setattr(label_ocr.shutil, "which", lambda _: None)

    with pytest.raises(label_ocr.OCRServiceError, match="does not point"):
        label_ocr.extract_text(image_bytes.getvalue())


def test_preprocess_image_resizes_but_bounds_ocr_dimensions():
    small = Image.new("RGB", (100, 200), color="white")
    large = Image.new("RGB", (4000, 2000), color="white")

    assert label_ocr._preprocess_image(small).size == (200, 400)
    assert label_ocr._preprocess_image(large).size == (3200, 1600)


def test_extract_text_applies_exif_orientation_before_ocr(monkeypatch):
    image_bytes = BytesIO()
    image = Image.new("RGB", (300, 100), color="white")
    exif = Image.Exif()
    exif[274] = 6
    image.save(image_bytes, format="JPEG", exif=exif)
    observed_images = []
    monkeypatch.setattr(label_ocr, "configure_tesseract", lambda: "tesseract")
    monkeypatch.setattr(
        label_ocr.pytesseract,
        "image_to_data",
        lambda candidate, **kwargs: observed_images.append(candidate.size) or _empty_tsv(),
    )

    label_ocr.extract_text(image_bytes.getvalue())

    assert observed_images[0] == (200, 600)


def test_extract_text_uses_multiple_preprocessed_ocr_passes(
    monkeypatch,
):
    image_bytes = BytesIO()
    Image.new("RGB", (1000, 1000), color=(255, 225, 0)).save(
        image_bytes,
        format="PNG",
    )
    observed_images = []

    monkeypatch.setattr(label_ocr, "configure_tesseract", lambda: "tesseract")

    def fake_image_to_data(image, config, **kwargs):
        observed_images.append((image.copy(), config))
        return _tsv_for_text(
            "Ingredients: oats\nServing Size: 25 g\n"
            "Saturated Fat 0.8 g 4%\nSodium 249 mg 11%\n"
            "Total Sugars 3.4 g 3%\nAdded Sugars 1.5 g 2%\n"
        )

    monkeypatch.setattr(
        label_ocr.pytesseract,
        "image_to_data",
        fake_image_to_data,
    )

    result = label_ocr.extract_image_data(image_bytes.getvalue())

    assert len(observed_images) >= 2
    assert observed_images[0][0].size == (1200, 1200)
    assert observed_images[0][0].mode in {"RGB", "L"}
    assert observed_images[0][1] == "--psm 6"
    assert result["processing"]["ocr_strategies_run"] >= 2
    assert result["processing"]["original_image_unchanged"] is True
    assert result["ocr_text"].count("Serving Size: 25 g") == 1
    assert "Saturated Fat 0.8 g 4%" in result["ocr_text"]
    assert "Sodium 249 mg 11%" in result["ocr_text"]
    assert "Total Sugars 3.4 g 3%" in result["ocr_text"]


def test_extract_text_with_real_tesseract_when_installed():
    if label_ocr.configure_tesseract() is None:
        pytest.skip("Tesseract executable is not installed")
    try:
        label_ocr.pytesseract.get_tesseract_version()
    except (
        label_ocr.TesseractNotFoundError,
        label_ocr.TesseractError,
        OSError,
    ):
        pytest.skip("Tesseract executable is not responding")

    image = Image.new("RGB", (1400, 600), color="white")
    draw = ImageDraw.Draw(image)
    draw.multiline_text(
        (40, 35),
        "Product Name: Oat Crunch\nPer 100 g\nTotal Sugars 4 g\nSodium 80 mg",
        fill="black",
        font=ImageFont.load_default(size=44),
        spacing=18,
    )
    image_bytes = BytesIO()
    image.save(image_bytes, format="PNG")

    result = label_ocr.extract_text(image_bytes.getvalue())

    assert "Product Name: Oat Crunch" in result
    assert "Total Sugars 4g" in result.replace("4 g", "4g")
    assert "Sodium 80 mg" in result


def test_merge_ocr_text_deduplicates_normalized_lines():
    result = label_ocr._merge_ocr_text(
        "Ingredients: oats\nSodium 249 mg",
        "ingredients: oats\nSodium 249 mg\nSugar 3.4 g",
    )

    assert result == (
        "Ingredients: oats\nSodium 249 mg\nSugar 3.4 g"
    )


@pytest.mark.parametrize(("turn", "expected"), [(90, 90), (180, 180), (270, 270)])
def test_local_ocr_corrects_quarter_turns_without_exif(turn, expected):
    if label_ocr.configure_tesseract() is None:
        pytest.skip("Tesseract executable is not installed")
    fixture = Path(__file__).resolve().parents[2] / "tests/fixtures/packaged-label.png"
    buffer = BytesIO()
    with Image.open(fixture) as image:
        image.rotate(turn, expand=True).save(buffer, format="PNG")
    extraction = label_ocr.extract_image_data(buffer.getvalue())
    assert extraction["processing"]["orientation_rotation_degrees"] == expected
    assert extraction["parsed_label"]["basis"] == "per_100g"
    assert extraction["parsed_label"]["nutrients"]["sodium_mg"]["value"] == 820


def test_offline_ocr_uses_a_second_segmentation_mode_after_initial_timeout(monkeypatch):
    if label_ocr.configure_tesseract() is None:
        pytest.skip("Tesseract executable is not installed")
    fixture = Path(__file__).resolve().parents[2] / "tests/fixtures/packaged-label.png"
    original = label_ocr._run_ocr
    configs = []

    def time_out_once(*args, **kwargs):
        configs.append(kwargs["config"])
        if len(configs) == 1:
            raise label_ocr.OCRPassTimeout("First segmentation timed out")
        return original(*args, **kwargs)

    monkeypatch.setattr(label_ocr, "_run_ocr", time_out_once)
    result = label_ocr.extract_image_data(fixture.read_bytes())
    assert configs[:2] == ["--psm 6", "--psm 11"]
    assert result["parsed_label"]["basis"] == "per_100g"
    assert result["parsed_label"]["nutrients"]["sodium_mg"]["value"] == 820


def test_extract_image_data_returns_regions_confidence_and_source_coordinates(monkeypatch):
    image_bytes = BytesIO()
    Image.new("RGB", (500, 400), color="white").save(image_bytes, format="PNG")
    ocr_text = (
        "Product Name: Oat bar\n"
        "Ingredients: oats, honey\n"
        "Per 100 g\n"
        "Total Sugars 4 g"
    )
    monkeypatch.setattr(label_ocr, "configure_tesseract", lambda: "tesseract")
    monkeypatch.setattr(
        label_ocr.pytesseract,
        "image_to_string",
        lambda image, config: ocr_text,
    )
    monkeypatch.setattr(
        label_ocr.pytesseract,
        "image_to_data",
        lambda image, **kwargs: _tsv_for_text(ocr_text),
    )

    result = label_ocr.extract_image_data(image_bytes.getvalue())

    product_field = next(field for field in result["fields"] if field["field_name"] == "product_name")
    assert result["ocr_text"] == ocr_text
    assert product_field["extracted_value"] == "Oat bar"
    assert product_field["ocr_confidence"] == 90
    assert product_field["confidence_state"] == "HIGH_CONFIDENCE"
    assert product_field["review_status"] == "NEEDS_MANUAL_REVIEW"
    assert product_field["source_region"]["source_coordinates"]["coordinate_space"] == (
        "exif_oriented_original_pixels"
    )
    assert {region["region_type"] for region in result["regions"]} >= {
        "product_name",
        "ingredients",
        "nutrition",
    }
    assert result["processing"]["original_image_unchanged"] is True
    assert result["ocr_quality"]["mean_word_confidence"] == 90


def test_parse_ocr_data_handles_incomplete_tsv_columns():
    variant = label_ocr.create_preprocessed_variants(Image.new("RGB", (200, 200)))[0][0]
    lines, confidences = label_ocr._parse_ocr_data(
        {"text": ["only"], "conf": ["bad"]},
        variant=variant,
        source_size=(200, 200),
    )

    assert lines == []
    assert confidences == []
