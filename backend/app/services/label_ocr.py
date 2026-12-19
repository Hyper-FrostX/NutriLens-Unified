import logging
import os
import re
import shutil
from contextlib import contextmanager
from copy import deepcopy
from functools import partial
from io import BytesIO
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError
from pytesseract import Output, TesseractError, TesseractNotFoundError

from app.services.hybrid_table_ocr import read_hybrid_columns
from app.services.image_intelligence import (
    ImageVariant,
    assess_photo_quality,
    create_preprocessed_variants,
    detail_ocr_variant,
    detect_food_symbols,
    printed_panel_variants,
    suppress_table_rules,
)
from app.services.label_barcode import read_retail_barcodes
from app.services.label_parser import (
    _INLINE_NUTRITION,
    _basis_matches,
    _field,
    nutrition_column_rank,
    parse_label_text,
)
from app.services.nutrition_evidence import (
    nutrition_readings,
    reading_identity,
    reconcile_nutrition,
    withhold_unresolved_basis,
)
from app.services.nutrition_table_ocr import (
    read_grid_cells,
    read_table,
    reconstruct_spatial_rows,
    table_regions,
)
from app.services.ppocr_recognition import local_recognizer
from app.services.ruled_panel_ocr import read_cell_strip, read_ruled_panel, ruled_panels
from app.services.spatial_text_ocr import (
    ingredient_paragraph,
    local_detector,
    read_spatial_nutrition,
)

ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_IMAGE_PIXELS = 25_000_000
MIN_OCR_IMAGE_DIMENSION = 1200
MAX_OCR_IMAGE_DIMENSION = 3200
OCR_PASS_TIMEOUT = 12
OCR_IMAGE_BUDGET = 28
OCR_SCAN_BUDGET = 45
_LOG = logging.getLogger(__name__)
STANDARD_WINDOWS_TESSERACT_PATH = Path(
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)


class InvalidImageError(ValueError):
    pass


class UnsupportedImageFormatError(ValueError):
    pass


class ImageTooLargeError(ValueError):
    pass


class OCRServiceError(RuntimeError):
    pass


class OCRPassTimeout(OCRServiceError):
    pass


def configure_tesseract() -> str | None:
    """Configure pytesseract from an explicit path, PATH, or Windows default."""
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    configured_path = os.environ.get("TESSERACT_CMD")
    if configured_path:
        configured_path = configured_path.strip().strip('"')
        discovered_path = shutil.which(configured_path)
        if discovered_path is None:
            try:
                if Path(configured_path).is_file():
                    discovered_path = configured_path
            except (OSError, ValueError):
                discovered_path = None
        if discovered_path is None:
            return None
        pytesseract.pytesseract.tesseract_cmd = discovered_path
        return discovered_path

    discovered_path = shutil.which("tesseract")
    if discovered_path:
        pytesseract.pytesseract.tesseract_cmd = discovered_path
        return discovered_path

    if os.name == "nt" and STANDARD_WINDOWS_TESSERACT_PATH.is_file():
        discovered_path = str(STANDARD_WINDOWS_TESSERACT_PATH)
        pytesseract.pytesseract.tesseract_cmd = discovered_path
        return discovered_path

    return None


def _resize_for_ocr(image: Image.Image) -> Image.Image:
    width, height = image.size
    longest_dimension = max(width, height)
    if longest_dimension < MIN_OCR_IMAGE_DIMENSION:
        scale = min(2, MIN_OCR_IMAGE_DIMENSION / longest_dimension)
    elif longest_dimension > MAX_OCR_IMAGE_DIMENSION:
        scale = MAX_OCR_IMAGE_DIMENSION / longest_dimension
    else:
        return image

    return image.resize(
        (max(1, round(width * scale)), max(1, round(height * scale))),
        Image.Resampling.LANCZOS,
    )


def _preprocess_image(image: Image.Image) -> Image.Image:
    """Create a grayscale, contrast-normalized copy with light noise reduction."""
    grayscale = _resize_for_ocr(image.convert("L"))
    denoised = grayscale.filter(ImageFilter.MedianFilter(size=3))
    return ImageOps.autocontrast(denoised, cutoff=1)


def _merge_ocr_text(*results: str) -> str:
    """Preserve OCR lines in order while dropping normalized duplicates."""
    lines: list[str] = []
    seen: set[str] = set()
    for result in results:
        for line in result.splitlines():
            normalized = "".join(character.casefold() for character in line if character.isalnum())
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            lines.append(line)
    return "\n".join(lines)


def _extract_right_region_text(image: Image.Image) -> str:
    """OCR the right half as a supplemental pass for narrow label columns."""
    width, height = image.size
    right_region = image.crop((width // 2, 0, width, height))
    enhanced = ImageOps.autocontrast(right_region.convert("L"), cutoff=1)
    scale = max(1, min(2, 1200 // max(1, enhanced.width)))
    if scale > 1:
        enhanced = enhanced.resize(
            (enhanced.width * scale, enhanced.height * scale),
            Image.Resampling.LANCZOS,
        )
    return pytesseract.image_to_string(enhanced, config="--psm 6")


@contextmanager
def _open_label_image(image_bytes):
    try:
        image = Image.open(BytesIO(image_bytes))
    except Image.DecompressionBombError as error:
        raise ImageTooLargeError("Image dimensions exceed the 25-megapixel limit.") from error
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise InvalidImageError("Uploaded file is not a valid image.") from error
    with image:
        try:
            if image.format not in ALLOWED_IMAGE_FORMATS:
                raise UnsupportedImageFormatError(
                    "Supported image formats are JPEG, PNG, and WebP."
                )

            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise ImageTooLargeError(
                    "Image dimensions exceed the 25-megapixel limit."
                )

            image.load()
        except (UnsupportedImageFormatError, ImageTooLargeError):
            raise
        except (OSError, ValueError) as error:
            raise InvalidImageError("Uploaded file is not a valid image.") from error
        yield image


def validate_image(image_bytes: bytes) -> None:
    """Decode the uploaded image and verify its actual format and dimensions."""
    with _open_label_image(image_bytes):
        pass


_REGION_PATTERNS = {
    "product_name": re.compile(
        r"\b(?:product\s+name|name\s+of\s+(?:the\s+)?(?:product|food)|food\s+name)\b",
        re.IGNORECASE,
    ),
    "ingredients": re.compile(r"\bingredients?\b", re.IGNORECASE),
    "nutrition": re.compile(
        r"\b(?:nutrition|energy|protein|carbohydrates?|total\s+fat|"
        r"saturated\s+fat|trans\s+fat|sugars?|sodium|salt|per\s*100\s*(?:g|ml))\b",
        re.IGNORECASE,
    ),
    "allergen": re.compile(r"\b(?:allergens?|contains|may\s+contain|shared\s+equipment|cross[- ](?:contact|contamination)|(?:facility|factory|equipment)\s+that)\b", re.IGNORECASE),
    "fssai_license": re.compile(r"\bfssai\b", re.IGNORECASE),
    "date_markings": re.compile(
        r"\b(?:mfg|mfd|manufactur|pkd|packed\s+on|best\s*before|expiry|exp\.?|use\s*by)\b",
        re.IGNORECASE,
    ),
    "net_quantity": re.compile(
        r"\b(?:net\s*(?:qty|quantity|weight|contents?)|quantity)\b",
        re.IGNORECASE,
    ),
    "manufacturer": re.compile(
        r"\b(?:manufactured|packed|marketed|imported|distributed)\s+by\b",
        re.IGNORECASE,
    ),
    "consumer_care": re.compile(
        r"\b(?:consumer|customer)\s*(?:care|complaint|service)|\bhelpline\b",
        re.IGNORECASE,
    ),
}
_FIELD_REGION = {
    "product_name": "product_name",
    "basis": "nutrition",
    "serving_size_text": "nutrition",
    "ingredients_text": "ingredients",
    "ingredients": "ingredients",
    "allergens": "allergen",
    "may_contain": "allergen",
    "cross_contact": "allergen",
    "fssai_license_number": "fssai_license",
    "nutrients": "nutrition",
}


def _image_to_pil(image: np.ndarray) -> Image.Image:
    if image.ndim == 2:
        return Image.fromarray(image)
    if image.shape[2] == 3:
        return Image.fromarray(image)
    return Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGRA2RGBA))


def _map_ocr_box(
    x: int,
    y: int,
    width: int,
    height: int,
    *,
    transform: np.ndarray,
    source_size: tuple[int, int],
    crop_offset: tuple[int, int] = (0, 0),
) -> dict:
    x += crop_offset[0]
    y += crop_offset[1]
    corners = np.array(
        [
            [x, y],
            [x + width, y],
            [x + width, y + height],
            [x, y + height],
        ],
        dtype=np.float32,
    ).reshape(-1, 1, 2)
    inverse = np.linalg.inv(transform.astype(np.float64)).astype(np.float32)
    mapped = cv2.perspectiveTransform(corners, inverse).reshape(-1, 2)
    source_width, source_height = source_size
    left = max(0, min(source_width, int(np.floor(mapped[:, 0].min()))))
    top = max(0, min(source_height, int(np.floor(mapped[:, 1].min()))))
    right = max(left, min(source_width, int(np.ceil(mapped[:, 0].max()))))
    bottom = max(top, min(source_height, int(np.ceil(mapped[:, 1].max()))))
    return {
        "x": left,
        "y": top,
        "width": right - left,
        "height": bottom - top,
        "coordinate_space": "exif_oriented_original_pixels",
    }


def _parse_ocr_data(
    data: dict,
    *,
    variant: ImageVariant,
    source_size: tuple[int, int],
    crop_offset: tuple[int, int] = (0, 0),
) -> tuple[list[dict], list[float]]:
    grouped = {}
    confidences = []
    texts = data.get("text", [])
    for index, raw_text in enumerate(texts):
        text = str(raw_text).strip()
        if not text:
            continue
        try:
            confidence = float(data.get("conf", [])[index])
        except (IndexError, TypeError, ValueError):
            confidence = None
        if confidence is not None and confidence >= 0:
            confidences.append(confidence)
        key = tuple(
            values[index] if isinstance(values, (list, tuple)) and index < len(values) else 0
            for values in (
                data.get(name)
                for name in ("page_num", "block_num", "par_num", "line_num")
            )
        )
        item = grouped.setdefault(
            key,
            {
                "words": [],
                "confidences": [],
                "tokens": [],
                "left": [],
                "top": [],
                "right": [],
                "bottom": [],
            },
        )
        item["words"].append(text)
        if confidence is not None and confidence >= 0:
            item["confidences"].append(confidence)
            item["tokens"].append((text, confidence))
        try:
            left = int(data["left"][index])
            top = int(data["top"][index])
            right = left + int(data["width"][index])
            bottom = top + int(data["height"][index])
        except (IndexError, KeyError, TypeError, ValueError):
            continue
        item["left"].append(left)
        item["top"].append(top)
        item["right"].append(right)
        item["bottom"].append(bottom)

    lines = []
    for item in grouped.values():
        if not item["left"]:
            continue
        x = min(item["left"])
        y = min(item["top"])
        width = max(item["right"]) - x
        height = max(item["bottom"]) - y
        processed_box = {
            "x": x + crop_offset[0],
            "y": y + crop_offset[1],
            "width": width,
            "height": height,
        }
        lines.append(
            {
                "text": " ".join(item["words"]),
                "ocr_confidence": (
                    round(sum(item["confidences"]) / len(item["confidences"]), 2)
                    if item["confidences"]
                    else None
                ),
                "processing_method": variant.method,
                "tokens": item["tokens"],
                "processed_coordinates": processed_box,
                "source_coordinates": _map_ocr_box(
                    x,
                    y,
                    width,
                    height,
                    transform=variant.source_to_processed,
                    source_size=source_size,
                    crop_offset=crop_offset,
                ),
            }
        )
    return lines, confidences


def _regions_from_lines(
    lines: list[dict],
    *,
    processed_size: tuple[int, int],
    source_size: tuple[int, int],
    transform: np.ndarray,
) -> list[dict]:
    processed_width, processed_height = processed_size
    matched = {
        region_type: [
            line for line in lines if pattern.search(line["text"])
        ]
        for region_type, pattern in _REGION_PATTERNS.items()
    }
    if not matched["product_name"]:
        top_lines = [
            line
            for line in lines
            if line["processed_coordinates"]["y"] < processed_height * 0.22
        ]
        if top_lines:
            matched["product_name"] = [top_lines[0]]

    regions = []
    for region_type, anchors in matched.items():
        if not anchors:
            continue
        anchor = min(anchors, key=lambda item: item["processed_coordinates"]["y"])
        anchor_box = anchor["processed_coordinates"]
        if region_type in {"ingredients", "nutrition"}:
            y = max(0, anchor_box["y"] - 8)
            end_y = min(processed_height, y + int(processed_height * 0.36))
            supporting = [
                line for line in lines
                if y <= line["processed_coordinates"]["y"] <= end_y
            ]
            x, right = 0, processed_width
        elif region_type == "product_name":
            x, y = 0, 0
            right, end_y = processed_width, min(
                processed_height,
                max(int(processed_height * 0.24), anchor_box["y"] + anchor_box["height"] * 4),
            )
            supporting = [
                line for line in lines
                if line["processed_coordinates"]["y"] <= end_y
            ]
        else:
            pad_x = max(16, int(processed_width * 0.025))
            pad_y = max(10, int(processed_height * 0.012))
            x = max(0, anchor_box["x"] - pad_x)
            y = max(0, anchor_box["y"] - pad_y)
            right = min(processed_width, anchor_box["x"] + anchor_box["width"] + pad_x * 2)
            end_y = min(processed_height, anchor_box["y"] + anchor_box["height"] + pad_y * 2)
            supporting = anchors

        region_width = max(1, right - x)
        region_height = max(1, end_y - y)
        region_box = _map_ocr_box(
            x,
            y,
            region_width,
            region_height,
            transform=transform,
            source_size=source_size,
        )
        region_text = "\n".join(
            dict.fromkeys(
                line["text"]
                for line in sorted(
                    supporting,
                    key=lambda item: (
                        item["processed_coordinates"]["y"],
                        item["processed_coordinates"]["x"],
                    ),
                )
            )
        )
        confidences = [
            line["ocr_confidence"]
            for line in supporting
            if line["ocr_confidence"] is not None
        ]
        regions.append(
            {
                "region_type": region_type,
                "source_coordinates": region_box,
                "extracted_text": region_text,
                "ocr_confidence": (
                    round(sum(confidences) / len(confidences), 2)
                    if confidences
                    else None
                ),
                "confidence_state": (
                    "MEDIUM_CONFIDENCE"
                    if confidences
                    else "NEEDS_MANUAL_REVIEW"
                ),
                "processing_method": anchor["processing_method"],
                "review_status": "NEEDS_MANUAL_REVIEW",
                "processed_coordinates": {
                    "x": x,
                    "y": y,
                    "width": region_width,
                    "height": region_height,
                },
            }
        )
    return regions


def _region_crops(image: np.ndarray, regions: list[dict]) -> list[tuple[str, np.ndarray, tuple[int, int]]]:
    useful_types = {
        "ingredients",
        "nutrition",
        "allergen",
        "fssai_license",
        "date_markings",
        "net_quantity",
        "manufacturer",
    }
    crops = []
    seen = set()
    for region in regions:
        region_type = region["region_type"]
        if region_type not in useful_types or region_type in seen:
            continue
        box = region["processed_coordinates"]
        x, y = box["x"], box["y"]
        width, height = box["width"], box["height"]
        if width <= 0 or height <= 0:
            continue
        crops.append((region_type, image[y : y + height, x : x + width], (x, y)))
        seen.add(region_type)
    return crops[:7]


def _normalize_search_text(value: str) -> str:
    return "".join(character.casefold() for character in value if character.isalnum())


def _field_metadata(parsed: dict, lines: list[dict], regions: list[dict]) -> list[dict]:
    fields = []
    extracted_fields = parsed.get("extracted_fields", {})
    for field_name, field_value in extracted_fields.items():
        if field_name == "nutrients":
            source_fields = [
                (f"nutrients.{name}", item, "nutrient")
                for name, item in field_value.items()
            ]
        else:
            kind = (
                "ingredient"
                if field_name in {"ingredients", "ingredients_text"}
                else "allergen"
                if field_name in {"allergens", "may_contain", "cross_contact"}
                else "license"
                if field_name == "fssai_license_number"
                else "nutrition"
                if field_name in {"basis", "serving_size_text"}
                else field_name
            )
            source_fields = [(field_name, field_value, kind)]
        for qualified_name, item, field_type in source_fields:
            if not isinstance(item, dict):
                item = {"value": item, "source_text": None, "confidence": None}
            value = item.get("value")
            source_text = item.get("source_text")
            search_source = _normalize_search_text(source_text or "")
            matching_lines = [
                line for line in lines
                if search_source
                and (
                    _normalize_search_text(line["text"]) in search_source
                    or search_source in _normalize_search_text(line["text"])
                )
            ]
            confidences = [
                line["ocr_confidence"]
                for line in matching_lines
                if line["ocr_confidence"] is not None
            ]
            if qualified_name.startswith("nutrients.") and value is not None:
                # Line confidence can be dominated by borders, percent signs and
                # other nearby print. Use the amount's confidence when available.
                amount = float(value)
                amount_confidences = []
                for line in matching_lines:
                    for token, token_confidence in line.get("tokens", []):
                        match = re.fullmatch(r"(\d+(?:[.,]\d+)?)(?:[a-zA-Zµμ]+)?[.,*]?", token)
                        if match and float(match[1].replace(",", ".")) == amount:
                            amount_confidences.append(token_confidence)
                if amount_confidences:
                    confidences = amount_confidences
            ocr_confidence = (
                round(sum(confidences) / len(confidences), 2)
                if confidences
                else None
            )
            if value is None:
                confidence_state = (
                    "NEEDS_MANUAL_REVIEW"
                    if source_text
                    else "NOT_DETECTED"
                )
            elif ocr_confidence is None:
                confidence_state = "NEEDS_MANUAL_REVIEW"
            elif ocr_confidence >= 85:
                confidence_state = "HIGH_CONFIDENCE"
            elif ocr_confidence >= 60:
                confidence_state = "MEDIUM_CONFIDENCE"
            else:
                confidence_state = "LOW_CONFIDENCE"

            region_type = _FIELD_REGION.get(field_name)
            region = next(
                (entry for entry in regions if entry["region_type"] == region_type),
                None,
            )
            fields.append(
                {
                    "field_name": qualified_name,
                    "field_type": field_type,
                    "extracted_value": value,
                    "original_value": item.get("detected_value", value),
                    "ocr_confidence": ocr_confidence,
                    "confidence_state": confidence_state,
                    "processing_method": (
                        ", ".join(
                            dict.fromkeys(line["processing_method"] for line in matching_lines)
                        )
                        if matching_lines
                        else "multi_pass_ocr"
                    ),
                    "source_region": (
                        {
                            key: region[key]
                            for key in (
                                "region_type",
                                "source_coordinates",
                                "extracted_text",
                                "processing_method",
                            )
                        }
                        if region
                        else None
                    ),
                    "source_text": source_text,
                    "review_status": (
                        "NOT_DETECTED"
                        if value is None and not source_text
                        else "NEEDS_MANUAL_REVIEW"
                        if confidence_state in {"LOW_CONFIDENCE", "NEEDS_MANUAL_REVIEW"}
                        or item.get("needs_review", True)
                        else "PENDING_USER_REVIEW"
                    ),
                }
            )
    return fields


def _mean_confidence(confidences: list[float]) -> float | None:
    if not confidences:
        return None
    return round(sum(confidences) / len(confidences), 2)


def _run_ocr(
    image: np.ndarray,
    *,
    variant: ImageVariant,
    source_size: tuple[int, int],
    config: str,
    crop_offset: tuple[int, int] = (0, 0),
    timeout: float = OCR_PASS_TIMEOUT,
) -> tuple[str, list[dict], list[float]]:
    pil_image = _image_to_pil(image)
    try:
        data = pytesseract.image_to_data(
            pil_image, config=config, output_type=Output.DICT, timeout=timeout,
        )
    except TesseractError:
        raise
    except RuntimeError as error:
        raise OCRPassTimeout("Reading this photo took too long. Crop the label or use a smaller photo.") from error
    lines, confidences = _parse_ocr_data(
        data,
        variant=variant,
        source_size=source_size,
        crop_offset=crop_offset,
    )
    return "\n".join(line["text"] for line in lines), lines, confidences


def _label_coverage(parsed: dict) -> int:
    fields = parsed["extracted_fields"]
    return (
        sum(item["value"] is not None for item in parsed["nutrients"].values())
        + sum(bool(fields[name]["value"]) for name in (
            "product_name", "ingredients", "allergens", "may_contain", "cross_contact", "fssai_license_number",
        ))
        + 2 * bool(parsed["basis"])
    )


def _product_title(lines: list[dict], height: int) -> dict | None:
    """Recognize a prominent product heading when a label panel corroborates it."""
    if not lines:
        return None
    heading = min(lines, key=lambda line: line["processed_coordinates"]["y"])
    text = heading["text"].strip()
    box = heading["processed_coordinates"]
    if not (
        (heading["ocr_confidence"] or 0) >= 87 and box["y"] < .18 * height
        and 2 <= len(text.split()) <= 9 and 8 <= len(text) <= 120
        and re.fullmatch(r"[^\W\d_][\w &'’().-]+", text)
        and not re.match(r"(?:high|low|made|with|no|now|contains|natural)\b", text, re.I)
        and not any(pattern.search(text) for pattern in _REGION_PATTERNS.values())
        and re.search(r"\b(?:biscuits?|cookies?|crisps?|chips?|noodles?|ramen|chocolate|cereals?|milk|yogurt|juice|drinks?|soda|cola|protein powder|crackers?|namkeen|mixture|bars?)\b", text, re.I)
    ):
        return None
    body = [line["processed_coordinates"]["height"] for line in lines if line is not heading]
    prominence = 1.05 if text.isupper() else 1.2
    if body and box["height"] < prominence * float(np.median(body)):
        return None
    return _field(text, source_text=text)


def _quarter_turn(variant: ImageVariant, angle: int) -> ImageVariant:
    if not angle:
        return variant
    height, width = variant.image.shape[:2]
    flag, matrix = {
        90: (cv2.ROTATE_90_CLOCKWISE, [[0, -1, height - 1], [1, 0, 0], [0, 0, 1]]),
        180: (cv2.ROTATE_180, [[-1, 0, width - 1], [0, -1, height - 1], [0, 0, 1]]),
        270: (cv2.ROTATE_90_COUNTERCLOCKWISE, [[0, 1, 0], [-1, 0, width - 1], [0, 0, 1]]),
    }[angle]
    return ImageVariant(
        image=cv2.rotate(variant.image, flag),
        method=f"quarter_turn_{angle}",
        source_to_processed=np.array(matrix) @ variant.source_to_processed,
        skew_correction_degrees=0,
        perspective_corrected=False,
    )


def _same_ruled_region(first, second):
    for axis, size in (("x", "width"), ("y", "height")):
        shared = min(first[axis] + first[size], second[axis] + second[size]) - max(first[axis], second[axis])
        if shared < .85 * min(first[size], second[size]):
            return False
    return True


def _read_ruled_grid(normalized, passes, recognize, deadline, *, cell_reader=None):
    # Blue and black print retain separation from pale packaging in the red
    # channel. Locate rules at thumbnail scale and read the source pixels.
    source = np.ascontiguousarray(np.asarray(normalized)[:, :, 0])

    def map_cell(x, y, w, h, transform):
        return _map_ocr_box(x, y, w, h, transform=transform, source_size=normalized.size)

    candidates = []
    sources = [source]
    if cell_reader:
        gray = cv2.cvtColor(np.asarray(normalized), cv2.COLOR_RGB2GRAY)
        sources.extend((255 - source, gray))
    for panel_source, panel in ((pixels, panel) for pixels in sources for panel in ruled_panels(pixels)):
        if monotonic() >= deadline - 2:
            break
        x, y, w, h = panel.bounds
        panel_box = map_cell(x, y, w, h, panel.transform)
        if not panel_box["width"] or not panel_box["height"]:
            continue
        if any(_same_ruled_region(panel_box, box) and sum(
            field["value"] is not None for field in parsed["nutrients"].values()
        ) >= 5 for parsed, _, _, box in candidates):
            continue
        headers = []
        for entry in passes:
            for line in entry["lines"]:
                box = line["source_coordinates"]
                if box and _basis_matches(line["text"]) and (
                    panel_box["x"] <= box["x"] + box["width"] / 2 <= panel_box["x"] + panel_box["width"]
                    and panel_box["y"] - panel_box["height"] * .05 <= box["y"]
                    <= panel_box["y"] + panel_box["height"] * .24
                ):
                    headers.append((0, line["text"], line["ocr_confidence"] or 0))
        candidate = read_ruled_panel(panel_source, panel, recognize, map_cell, headers,
                                     cell_reader=cell_reader, deadline=deadline)
        if candidate:
            if candidates:
                earlier, _, _, earlier_box = candidates[0]
                parsed = candidate[0]
                if not _same_ruled_region(panel_box, earlier_box):
                    return None
                if cell_reader and parsed["basis"] != earlier["basis"] and None in (parsed["basis"], earlier["basis"]):
                    if parsed["basis"]:
                        candidates = [(*candidate, panel_box)]
                    continue
                if parsed["basis"] != earlier["basis"]:
                    return None
                for field, amount in parsed["nutrients"].items():
                    previous = earlier["nutrients"][field]
                    if amount["value"] is not None and previous["value"] is not None and (
                        (amount["value"], amount["unit"]) != (previous["value"], previous["unit"])
                    ):
                        return None
            candidates.append((*candidate, panel_box))
    return max(candidates, key=lambda row: nutrition_column_rank(
        row[0]["basis"], row[0]["nutrients"], row[0]["serving_size_text"],
    ), default=None)


def extract_image_data(image_bytes: bytes, *, cell_reader=None, scan_deadline=float("inf")) -> dict:
    """Run local multi-pass OCR and return evidence-preserving image metadata."""
    try:
        started = monotonic()
        deadline = min(started + OCR_IMAGE_BUDGET, scan_deadline)
        if deadline - started <= .15:
            raise OCRPassTimeout("The scan's OCR time budget was reached before this photo could be read.")
        timings = {}
        with _open_label_image(image_bytes) as image:
            exif_orientation = image.getexif().get(274, 1)
            oriented = ImageOps.exif_transpose(image)
            if "A" in oriented.getbands() or "transparency" in oriented.info:
                pixels = oriented.convert("RGBA")
                normalized = Image.new("RGB", pixels.size, "white")
                normalized.paste(pixels, mask=pixels.getchannel("A"))
            else:
                normalized = oriented.convert("RGB")
        if configure_tesseract() is None:
            if os.environ.get("TESSERACT_CMD"):
                raise OCRServiceError(
                    "TESSERACT_CMD is set but does not point to an existing "
                    "Tesseract executable. Correct it or unset it, then "
                    "install Tesseract on PATH."
                )
            raise OCRServiceError(
                "Local Tesseract OCR is unavailable. Set TESSERACT_CMD to "
                "the full path of tesseract.exe, install Tesseract on PATH, "
                "or install it at the standard Windows location."
            )

        source_size = normalized.size
        if cell_reader is None and (model := local_recognizer()):
            cell_reader = partial(read_hybrid_columns, model=model, deadline=deadline)
        variants, processing = create_preprocessed_variants(normalized)
        timings["image_preprocessing"] = monotonic() - started
        passes = []
        completed_recognitions = 0

        def recognize(variant, psm, *, image=None, offset=(0, 0), extra_config=""):
            nonlocal completed_recognitions
            remaining = deadline - monotonic()
            if remaining <= .15:
                return "", [], []
            started_pass = monotonic()
            try:
                result = _run_ocr(
                    variant.image if image is None else image, variant=variant, source_size=source_size,
                    config=f"--psm {psm}{extra_config}", crop_offset=offset,
                    timeout=min(OCR_PASS_TIMEOUT, remaining),
                )
                completed_recognitions += 1
                return result
            except OCRPassTimeout:
                return "", [], []
            finally:
                timings["tesseract_recognition"] = timings.get("tesseract_recognition", 0.) + monotonic() - started_pass

        spatial_result = None

        def learned_read():
            nonlocal spatial_result
            if spatial_result is not None:
                return spatial_result
            start = monotonic()
            detector = local_detector() if start < deadline - 2 else None
            timings["learned_fallback_scheduling"] = monotonic() - start
            spatial_result = None, [], []
            if detector is not None:
                try:
                    spatial_result = read_spatial_nutrition(
                        np.asarray(normalized), detector, deadline=deadline, timings=timings,
                        recognize=lambda tiles: read_cell_strip(
                            {key: (pixels, None) for key, pixels in tiles.items() if key[2] == "cell"},
                            True, recognize, deadline=deadline,
                        ),
                    )
                except Exception as exc:  # noqa: BLE001 - local ruled and page evidence remain available.
                    _LOG.warning("PP-OCRv5 spatial read failed: %s", exc)
            return spatial_result

        def read_pass(variant, psm, rotation=0):
            text, lines, confidences = recognize(variant, psm)
            parsed = parse_label_text(text)
            coverage = _label_coverage(parsed)
            mean = _mean_confidence(confidences)
            sideways = bool(lines) and sum(
                line["processed_coordinates"]["height"] > line["processed_coordinates"]["width"] * 1.25
                for line in lines
            ) >= len(lines) * .5
            spatial_lines = []
            if psm in (3, 4, 11) and not sideways and sum(item["value"] is not None for item in parsed["nutrients"].values()) < 7:
                reconstructed = reconstruct_spatial_rows(lines)
                if reconstructed:
                    spatial = parse_label_text("\n".join(line["text"] for line in reconstructed))
                    baseline_rank = nutrition_column_rank(parsed["basis"], parsed["nutrients"], parsed["serving_size_text"])
                    spatial_rank = nutrition_column_rank(spatial["basis"], spatial["nutrients"], parsed["serving_size_text"])
                    if spatial["basis"] and parsed["basis"] in (None, spatial["basis"]) and spatial_rank > baseline_rank and all(
                        item["value"] is None or (item["value"], item["unit"]) == (
                            spatial["nutrients"][name]["value"], spatial["nutrients"][name]["unit"],
                        ) for name, item in parsed["nutrients"].items()
                    ):
                        for name in ("basis", "nutrients", "nutrition_columns"):
                            parsed[name] = spatial[name]
                        parsed["extracted_fields"].update(basis=spatial["extracted_fields"]["basis"], nutrients=spatial["nutrients"])
                        coverage = _label_coverage(parsed)
                        spatial_lines = reconstructed
            result = {
                "variant": variant, "text": text, "lines": lines + spatial_lines,
                "confidence": mean, "psm": psm, "rotation": rotation,
                "coverage": coverage, "parsed": parsed,
                "sideways": sideways,
                "rank": coverage * 10 + (mean or 0) / 3 - 30 * sideways
                - 5 * sum(bool(item.get("issue")) for item in parsed["nutrients"].values()),
            }
            passes.append(result)
            return result

        rotation = 0
        orientation_reads = {}
        first = read_pass(variants[0], 6)
        if not completed_recognitions:
            first = read_pass(variants[0], 11)
        if first["sideways"] or (first["coverage"] == 0 and (first["confidence"] or 0) < 55):
            # Test the orientation before ruled-panel and enhanced-page reads
            # can spend the remaining budget on an upside-down or sideways label.
            for angle in (90, 180, 270):
                turned = _quarter_turn(variants[0], angle)
                sparse = read_pass(turned, 11, angle)
                orientation_reads[angle] = sparse
                if sparse["parsed"]["basis"] and sparse["coverage"] >= 8 and (sparse["confidence"] or 0) >= 80:
                    read_pass(turned, 6, angle)
                    rotation = angle
                    break
        if not rotation:
            parsed = first["parsed"]
            if not (parsed["basis"] and parsed["ingredients"] and (first["confidence"] or 0) >= 92
                    and not first["sideways"] and first["coverage"] >= 14
                    and sum(item["value"] is not None for item in parsed["nutrients"].values()) >= 8):
                for variant in variants[1:]:
                    result = read_pass(variant, 6)
                    if result["coverage"] >= 11 and (result["confidence"] or 0) >= 88:
                        break
        best = max((entry for entry in passes if entry["rotation"] == rotation), key=lambda result: result["rank"])
        if not completed_recognitions:
            raise OCRPassTimeout("Reading this photo took too long. Crop the label or use a smaller photo.")

        nutrient_count = sum(item["value"] is not None for item in best["parsed"]["nutrients"].values())
        guided_grid = None
        if not rotation and (nutrient_count < 6 or (cell_reader and not best["parsed"]["basis"])) and not best["sideways"]:
            started_ruled = monotonic()
            try:
                guided_grid = _read_ruled_grid(normalized, passes, recognize, deadline, cell_reader=cell_reader)
            except Exception as exc:  # noqa: BLE001 - retry with the existing local recognizer.
                if cell_reader is None:
                    raise
                _LOG.warning("PP-OCRv5 panel read failed: %s", exc)
                guided_grid = _read_ruled_grid(normalized, passes, recognize, deadline)
            timings["ruled_panel"] = monotonic() - started_ruled
        guided_count = (
            sum(item["value"] is not None for item in guided_grid[0]["nutrients"].values())
            if guided_grid and guided_grid[0]["basis"] else 0
        )
        learned_count = 0
        if not rotation and not best["sideways"] and guided_count < 5 and nutrient_count < 7 and (
            nutrient_count >= 1 or best["parsed"]["basis"] or _INLINE_NUTRITION.search(best["text"]) or re.search(
                r"\bnutriti\w{1,6}\s+(?:infor|facts|value)", best["text"], re.I,
            )
        ):
            spatial = learned_read()[0]
            if spatial and spatial[0]["basis"]:
                learned_count = sum(item["value"] is not None for item in spatial[0]["nutrients"].values())
        enough_nutrition = bool(rotation) or guided_count >= 5 or learned_count >= 6
        if best["coverage"] < 8 and not enough_nutrition:
            read_pass(variants[0], 11)
            read_pass(variants[0], 3)
            if best["parsed"]["basis"] and min(source_size) >= 600:
                read_pass(variants[0], 4)
            best = max((entry for entry in passes if entry["rotation"] == 0), key=lambda result: result["rank"])
        elif learned_count >= 6 and not any(entry["parsed"]["ingredients"] for entry in passes) and any(
            re.search(r"\bingredients?\s*[:.]", entry["text"], re.I) for entry in passes
        ):
            # The learned table can end the page retries while an explicit
            # ingredients heading still needs paragraph segmentation.
            read_pass(variants[0], 3)
            best = max(passes, key=lambda result: result["rank"])

        if not enough_nutrition and sum(item["value"] is not None for item in best["parsed"]["nutrients"].values()) < 7:
            original = variants[0]
            without_rules = suppress_table_rules(original.image)
            if without_rules is not None:
                read_pass(ImageVariant(without_rules, "table_rules_suppressed", original.source_to_processed, 0, False), 6)
                best = max((entry for entry in passes if entry["rotation"] == 0), key=lambda result: result["rank"])

        detail = None
        if best["coverage"] < 8 and not enough_nutrition:
            detail = detail_ocr_variant(normalized)
            if detail is not None:
                read_pass(detail, 6)
                best = max((entry for entry in passes if entry["rotation"] == 0), key=lambda result: result["rank"])

        if not enough_nutrition and (best["coverage"] < 3 or best["sideways"] or (best["confidence"] or 0) < 55):
            for angle in (90, 180, 270):
                rotated = _quarter_turn(variants[0], angle)
                sparse = orientation_reads.get(angle) or read_pass(rotated, 11, angle)
                if sparse["coverage"] >= 2:
                    read_pass(rotated, 6, angle)
                elif detail is not None and angle in (90, 270) and min(source_size) >= 320:
                    read_pass(_quarter_turn(detail, angle), 11, angle)
            winner = max(passes, key=lambda result: result["rank"])
            if winner["rotation"] and winner["coverage"] >= max(
                2, best["coverage"] - 1 if best["sideways"] else best["coverage"] + 1
            ):
                rotation = winner["rotation"]
                best = max((entry for entry in passes if entry["rotation"] == rotation),
                           key=lambda result: result["rank"])
        if rotation:
            parsed_turn = best["parsed"]
            if parsed_turn["basis"] and best["coverage"] >= 8 and nutrition_column_rank(
                parsed_turn["basis"], parsed_turn["nutrients"], parsed_turn["serving_size_text"],
            )[0] < 3 and len(variants) > 1:
                enhanced_turn = read_pass(_quarter_turn(variants[1], rotation), 6, rotation)
                if enhanced_turn["rank"] > best["rank"]:
                    best = enhanced_turn

        if best["coverage"] < 8 and not enough_nutrition and len(passes) >= 2:
            for panel in printed_panel_variants(normalized):
                result = read_pass(panel, 6)
                parsed_panel = result["parsed"]
                scoring, has_amount, _, count = nutrition_column_rank(
                    parsed_panel["basis"], parsed_panel["nutrients"], parsed_panel["serving_size_text"]
                )
                if result["confidence"] and result["confidence"] >= 62 and has_amount and count >= 3:
                    if parsed_panel["basis"] and result["rank"] > best["rank"]:
                        best, rotation = result, 0
                    if scoring >= 2 and count >= 6:
                        break

        variant = best["variant"]
        height, width = variant.image.shape[:2]
        regions = _regions_from_lines(
            best["lines"], processed_size=(width, height), source_size=source_size,
            transform=variant.source_to_processed,
        )
        accepted = deepcopy(best["parsed"])
        evidence = list(best["lines"])
        recovered_text = []
        ingredient_replacement = None
        if not accepted["product_name"]["value"]:
            title = _product_title(evidence, height)
            if title:
                accepted["product_name"] = title
                accepted["extracted_fields"]["product_name"] = title
        original_ingredients = next((
            entry for entry in passes if entry["variant"].method == "oriented_original"
            and entry["rotation"] == rotation and entry["parsed"]["ingredients"]
            and (entry["confidence"] or 0) >= 88
        ), None)
        if original_ingredients and original_ingredients is not best and accepted["ingredients"] and (
            len(original_ingredients["parsed"]["ingredients"]) == len(accepted["ingredients"])
        ):
            original = original_ingredients["parsed"]
            ingredient_replacement = (
                accepted["extracted_fields"]["ingredients_text"]["source_text"],
                original["extracted_fields"]["ingredients_text"]["source_text"],
            )
            for field in ("ingredients", "ingredients_text"):
                accepted[field] = original[field]
                accepted["extracted_fields"][field] = original["extracted_fields"][field]
            evidence.extend(original_ingredients["lines"])
        if not accepted["ingredients"]:
            ingredient_candidates = [
                entry for entry in passes
                if entry["rotation"] == rotation and entry["parsed"]["ingredients"]
                and len(entry["parsed"]["ingredients_text"] or "") >= 8
            ]
            if ingredient_candidates:
                ingredient_pass = max(ingredient_candidates, key=lambda entry: entry["rank"])
                for field in ("ingredients", "ingredients_text"):
                    accepted[field] = ingredient_pass["parsed"][field]
                    accepted["extracted_fields"][field] = ingredient_pass["parsed"]["extracted_fields"][field]
                recovered_text.append(accepted["extracted_fields"]["ingredients_text"]["source_text"])
                evidence.extend(ingredient_pass["lines"])
            elif any(region["region_type"] == "ingredients" for region in regions):
                for region_type, crop, offset in _region_crops(variant.image, regions):
                    if region_type != "ingredients":
                        continue
                    text, lines, confidence = recognize(variant, 6, image=crop, offset=offset)
                    parsed_ingredients = parse_label_text(text)
                    if parsed_ingredients["ingredients"] and (_mean_confidence(confidence) or 0) >= 65:
                        for field in ("ingredients", "ingredients_text"):
                            accepted[field] = parsed_ingredients[field]
                            accepted["extracted_fields"][field] = parsed_ingredients["extracted_fields"][field]
                        recovered_text.append(accepted["extracted_fields"]["ingredients_text"]["source_text"])
                        evidence.extend(lines)

        if guided_count >= 5 and rotation == 0 and not accepted["ingredients"]:
            # A strong nutrition read can end the page passes before a
            # nearby ingredient paragraph has been captured.
            box = guided_grid[3]
            end = box["y"]
            top = max(0, end - round(box["height"] * .45))
            if end - top >= max(24, round(source_size[1] * .045)):
                pixels = np.asarray(normalized)
                ingredient_variant = ImageVariant(pixels, "above_nutrition_panel", np.eye(3), 0, False)
                text, lines, confidences = recognize(ingredient_variant, 6, image=pixels[top:end], offset=(0, top))
                paragraph = parse_label_text(text)
                if len(paragraph["ingredients"] or []) >= 2 and (_mean_confidence(confidences) or 0) >= 70:
                    for field in ("ingredients", "ingredients_text"):
                        accepted[field] = paragraph[field]
                        accepted["extracted_fields"][field] = paragraph["extracted_fields"][field]
                    recovered_text.append(accepted["extracted_fields"]["ingredients_text"]["source_text"])
                    evidence.extend(lines)

        for key in ("allergens", "may_contain", "cross_contact"):
            if accepted[key]["value"]:
                continue
            candidates = [
                entry for entry in passes
                if entry["rotation"] == rotation and not entry["sideways"]
                and (entry["confidence"] or 0) >= 70 and entry["parsed"][key]["value"]
            ]
            readings = {tuple(value.casefold() for value in entry["parsed"][key]["value"]) for entry in candidates}
            if len(readings) == 1:
                candidate = max(candidates, key=lambda entry: entry["rank"])
                accepted[key] = accepted["extracted_fields"][key] = candidate["parsed"][key]
                recovered_text.append(accepted[key]["source_text"])
                evidence.extend(candidate["lines"])

        def read_column(column, offset, numeric_method=None):
            xscale = 4 if numeric_method else 3
            enlarged = cv2.resize(column, None, fx=xscale, fy=3, interpolation=cv2.INTER_CUBIC)
            if numeric_method in {"adaptive", "clean"}:
                enlarged = cv2.adaptiveThreshold(enlarged, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 21, 13)
            elif numeric_method == "otsu":
                _, enlarged = cv2.threshold(enlarged, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
            enlarged = cv2.copyMakeBorder(enlarged, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
            config = " -c tessedit_char_whitelist=0123456789.," if numeric_method else ""
            x, y = offset
            place = np.array([[xscale, 0, 12-xscale*x], [0, 3, 12-3*y], [0, 0, 1]])
            column_variant = ImageVariant(
                enlarged, "nutrition_grid_column", place @ grid_variant.source_to_processed,
                grid_variant.skew_correction_degrees, grid_variant.perspective_corrected,
            )
            _, lines, _ = recognize(column_variant, 6, extra_config=config)
            for line in lines:
                box = line["processed_coordinates"]
                box.update(x=x + (box["x"] - 12) / xscale, y=y + (box["y"] - 12) / 3,
                           width=box["width"] / xscale, height=box["height"] / 3)
            return lines

        def read_cells(pixels, bands, bounds, origin, mode):
            left, right = bounds
            inset_x = max(3, min(14, (right - left) // 24))
            left, right = left + inset_x, right - inset_x
            tiles = []
            height = 12
            for index, (top, bottom) in enumerate(bands):
                inset_y = max(3, min(12, (bottom - top) // 10))
                top, bottom = top + inset_y, bottom - inset_y
                if not 7 <= bottom - top <= max(75, pixels.shape[0] // 5):
                    continue
                cell = pixels[top:bottom, left:right]
                scale = min(2.5, 52 / cell.shape[0])
                cell = cv2.resize(cell, None, fx=scale, fy=scale, interpolation=(
                    cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
                ))
                window, offset = (39, 9) if mode == "alternate_amounts" else (25, 11)
                binary = cv2.adaptiveThreshold(cell, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, window, offset)
                tiles.append((index, top, height, scale, binary))
                height += binary.shape[0] + 20
            if not tiles:
                return {}
            strip = np.full((height, max(tile.shape[1] for _, _, _, _, tile in tiles) + 24), 255, np.uint8)
            for _, _, y, _, tile in tiles:
                strip[y:y + tile.shape[0], 12:12 + tile.shape[1]] = tile
            strip_variant = ImageVariant(strip, "nutrition_grid_cells", np.eye(3), 0, False)
            _, lines, _ = recognize(strip_variant, 11 if mode == "labels" else 6)
            results = {}
            x0, y0 = origin
            for index, top, y, scale, tile in tiles:
                matches = [line for line in lines if y <= line["processed_coordinates"]["y"] and (
                    line["processed_coordinates"]["y"] + line["processed_coordinates"]["height"] <= y + tile.shape[0]
                )]
                if not matches:
                    continue
                first = matches[0]
                # Read any wrapped label in the same physical cell; the amount
                # parser below still requires one complete numeric token.
                source_box = _map_ocr_box(
                    x0 + left, y0 + top, right - left, int(round(tile.shape[0] / scale)),
                    transform=grid_variant.source_to_processed, source_size=source_size,
                )
                results[index] = {
                    **first, "text": " ".join(line["text"] for line in matches),
                    "ocr_confidence": _mean_confidence([line["ocr_confidence"] for line in matches]),
                    "source_coordinates": source_box,
                    "tokens": [token for line in matches for token in line["tokens"]],
                }
            return results

        selected_table = None
        grid_reading = None
        grid_decimal_issues = []
        grids = []
        nutrient_count = sum(field["value"] is not None for field in accepted["nutrients"].values())
        accepted_rank = nutrition_column_rank(accepted["basis"], accepted["nutrients"], accepted["serving_size_text"])
        if guided_grid and guided_grid[0]["basis"] and rotation == 0:
            guided, text, lines, box = guided_grid
            if nutrition_column_rank(guided["basis"], guided["nutrients"], accepted["serving_size_text"]) > accepted_rank:
                selected_table = text
                grid_reading = guided, lines, box, False
                evidence.extend(lines)
                regions = [region for region in regions if region["region_type"] != "nutrition"] + [{
                    "region_type": "nutrition", "source_coordinates": box, "extracted_text": text,
                    "ocr_confidence": _mean_confidence([line["ocr_confidence"] for line in lines]),
                    "confidence_state": "MEDIUM_CONFIDENCE", "processing_method": lines[-1]["processing_method"],
                    "review_status": "NEEDS_MANUAL_REVIEW",
                }]
        started_grid = monotonic()
        if grid_reading is None and learned_count < 7 and (nutrient_count < 8 or accepted_rank[0] < 2):
            grid_source = (
                variants[0] if max(source_size) > MAX_OCR_IMAGE_DIMENSION else
                ImageVariant(np.asarray(normalized), "nutrition_grid", np.eye(3), 0, False)
            )
            if detail is not None and max(source_size) <= 400:
                grid_source = detail
            turns = [rotation]
            if best["coverage"] < 3:
                turns.extend(angle for angle in (90, 270, 180, 0) if angle != rotation)
            grid_trials = [(angle, grid_source) for angle in turns]
            if nutrient_count < 4:
                # Alternate geometry can expose a grid lost to low contrast
                # or a slanted panel. Keep numeric pixels derived from the
                # original image even when the detection mask is thresholded.
                grid_trials.extend((rotation, alternate) for alternate in reversed(variants[1:]))
            original_gray = None
            for angle, geometry in grid_trials:
                if monotonic() >= deadline - .15:
                    break
                grid_variant = _quarter_turn(geometry, angle)
                trial_grids = table_regions(grid_variant.image)
                if angle == rotation and len(trial_grids) > len(grids):
                    grids = trial_grids
                if not trial_grids:
                    continue
                if geometry is grid_source:
                    grids_to_read = trial_grids
                else:
                    if original_gray is None:
                        original_gray = cv2.cvtColor(np.asarray(normalized), cv2.COLOR_RGB2GRAY)
                    gray = cv2.warpPerspective(
                        original_gray, grid_variant.source_to_processed,
                        (grid_variant.image.shape[1], grid_variant.image.shape[0]),
                        flags=cv2.INTER_CUBIC, borderValue=255,
                    )
                    grids_to_read = [
                        (crop, edges, (x, y), rows, gray[y:y+crop.shape[0], x:x+crop.shape[1]])
                        for crop, edges, (x, y), rows, _ in trial_grids
                    ]
                tables = []
                for grid in grids_to_read:
                    crop, edges, origin, rows, original = grid
                    table = read_grid_cells(original, edges, rows, origin, read_cells)
                    fallback = None
                    if table is None or sum(item["value"] is not None for item in table[0]["nutrients"].values()) < 6:
                        fallback = read_table(crop, edges, origin, original, read_column)
                    for candidate in (table, fallback):
                        if candidate:
                            grid_decimal_issues.extend((column["basis"], name, item)
                                for column in candidate[0]["nutrition_columns"]
                                for name, item in column["nutrients"].items()
                                if item.get("issue") == "ambiguous_decimal" and len(item["raw_tokens"]) > 1)
                    if fallback and (table is None or nutrition_column_rank(
                        fallback[0]["basis"], fallback[0]["nutrients"], accepted["serving_size_text"],
                    ) > nutrition_column_rank(table[0]["basis"], table[0]["nutrients"], accepted["serving_size_text"])):
                        table = fallback
                    if table:
                        tables.append((table, grid))
                # Separate complete grids can describe different products or
                # preparations. Never combine their values.
                if len(tables) != 1:
                    continue
                (parsed_table, table_text, table_lines), grid = tables[0]
                if nutrition_column_rank(parsed_table["basis"], parsed_table["nutrients"], accepted["serving_size_text"]) <= (
                    nutrition_column_rank(accepted["basis"], accepted["nutrients"], accepted["serving_size_text"])
                ):
                    continue
                isolated_grid = angle != rotation or len(trial_grids) > 1
                grids = trial_grids
                rotation = angle
                selected_table = table_text
                evidence.extend(table_lines)
                crop, _, (x, y), _, _ = grid
                grid_box = _map_ocr_box(
                    x, y, crop.shape[1], crop.shape[0],
                    transform=grid_variant.source_to_processed, source_size=source_size,
                )
                grid_reading = parsed_table, table_lines, grid_box, isolated_grid
                regions = [region for region in regions if region["region_type"] != "nutrition"] + [{
                    "region_type": "nutrition",
                    "source_coordinates": grid_box,
                    "extracted_text": table_text,
                    "ocr_confidence": _mean_confidence([line["ocr_confidence"] for line in table_lines]),
                    "confidence_state": "MEDIUM_CONFIDENCE",
                    "processing_method": table_lines[-1]["processing_method"] if table_lines else "nutrition_grid_cells",
                    "review_status": "NEEDS_MANUAL_REVIEW",
                }]
                break

        timings["ruled_grid_fallback"] = monotonic() - started_grid
        current = grid_reading[0] if grid_reading else accepted
        current_rank = nutrition_column_rank(current["basis"], current["nutrients"], accepted["serving_size_text"])
        spatial_unresolved = []
        spatial_passes = []
        if rotation == 0 and (spatial_result is not None or not current["basis"] or current_rank[-1] < 7):
            spatial, spatial_unresolved, spatial_regions = learned_read()
            if spatial and spatial[0]["basis"]:
                spatial_parsed, spatial_text, spatial_lines, spatial_box = spatial
                spatial_rank = nutrition_column_rank(
                    spatial_parsed["basis"], spatial_parsed["nutrients"], accepted["serving_size_text"],
                )
                if spatial_rank > current_rank and grid_reading is None:
                    grid_reading = spatial_parsed, spatial_lines, spatial_box, False
                    selected_table = spatial_text
                    evidence.extend(spatial_lines)
                    regions = [region for region in regions if region["region_type"] != "nutrition"] + [{
                        "region_type": "nutrition",
                        "source_coordinates": spatial_box,
                        "extracted_text": spatial_text,
                        "ocr_confidence": _mean_confidence([line["ocr_confidence"] for line in spatial_lines]),
                        "confidence_state": "MEDIUM_CONFIDENCE",
                        "processing_method": "ppocr_detector",
                        "review_status": "NEEDS_MANUAL_REVIEW",
                    }]
                elif grid_reading is None or not grid_reading[3]:
                    spatial_passes.append({"parsed": spatial_parsed, "lines": spatial_lines})
            if not accepted["ingredients"] and monotonic() < deadline - 1 and (
                paragraph := ingredient_paragraph(spatial_regions)
            ):
                learned, box = paragraph
                y, h = box["y"], box["height"]
                x, w = box["x"], box["width"]
                pixels = np.asarray(normalized)
                paragraph_variant = ImageVariant(pixels, "ppocr_ingredient_region", np.eye(3), 0, False)
                text, lines, confidence = recognize(paragraph_variant, 6, image=pixels[y:y+h, x:x+w], offset=(x, y))
                confirmed = parse_label_text(text)
                independent = {_normalize_search_text(item) for item in learned["ingredients"]}
                verified = {_normalize_search_text(item) for item in confirmed["ingredients"] or []}
                if len(independent & verified) >= 2 and (_mean_confidence(confidence) or 0) >= 68:
                    for field in ("ingredients", "ingredients_text"):
                        accepted[field] = confirmed[field]
                        accepted["extracted_fields"][field] = confirmed["extracted_fields"][field]
                    for field in ("allergens", "may_contain", "cross_contact"):
                        if not accepted[field]["value"] and confirmed[field]["value"] == learned[field]["value"]:
                            accepted[field] = accepted["extracted_fields"][field] = confirmed[field]
                    recovered_text.append(text)
                    evidence.extend(lines)

        started_reconcile = monotonic()
        reconcile_nutrition(accepted, best["lines"], [
            entry for entry in passes if entry is not best and entry["rotation"] == best["rotation"] and not entry["sideways"]
        ] + spatial_passes, grid_reading, grid_decimal_issues=grid_decimal_issues)
        for unknown, transcript, lines in spatial_unresolved:
            readings = nutrition_readings(unknown, lines)[None]
            withhold_unresolved_basis(readings)
            accepted.setdefault("other_nutrition_readings", []).append({"basis": None, "nutrients": readings})
            recovered_text.append(transcript)
            evidence.extend(lines)
        timings["evidence_reconciliation"] = monotonic() - started_reconcile
        if guided_grid and not guided_grid[0]["basis"] and rotation == 0:
            unknown, transcript, lines, _ = guided_grid
            readings = nutrition_readings(unknown, lines)[None]
            if accepted["basis"]:
                withhold_unresolved_basis(readings)
                accepted.setdefault("other_nutrition_readings", []).append({"basis": None, "nutrients": readings})
            else:
                for name, field in readings.items():
                    previous = accepted["nutrients"][name]
                    if field["value"] is not None and (
                        previous["value"] is None or reading_identity(previous) == reading_identity(field)
                    ):
                        accepted["nutrients"][name] = field
                accepted["extracted_fields"]["nutrients"] = accepted["nutrients"]
                evidence.extend(lines)
            recovered_text.append(transcript)
        ocr_text = "\n".join(dict.fromkeys(filter(None, [best["text"], *recovered_text])))
        if ingredient_replacement:
            ocr_text = ocr_text.replace(*ingredient_replacement, 1)
        if not accepted["basis"]:
            withhold_unresolved_basis(accepted["nutrients"])
        if not accepted["fssai_license_number"]["value"]:
            license_candidates = [
                entry for entry in passes
                if entry["rotation"] == rotation and entry["parsed"]["fssai_license_number"]["value"]
            ]
            numbers = {entry["parsed"]["fssai_license_number"]["value"] for entry in license_candidates}
            if len(numbers) == 1:
                number = next(iter(numbers))
                corroboration = sum(
                    any(number in re.sub(r"[\s-]+", "", line)
                        for line in entry["text"].splitlines() if re.search(r"\blic\b|\bfssai\b", line, re.I))
                    for entry in passes if entry["rotation"] == rotation
                )
                if corroboration >= 2:
                    candidate = max(license_candidates, key=lambda entry: entry["rank"])
                    field = candidate["parsed"]["fssai_license_number"]
                    accepted["fssai_license_number"] = field
                    accepted["extracted_fields"]["fssai_license_number"] = field
                    ocr_text = ocr_text.rstrip() + "\n" + field["source_text"]
                    evidence.extend(candidate["lines"])
        accepted["ocr_text"] = ocr_text
        fields = _field_metadata(accepted, evidence, regions)
        # Keep very weak text in the review metadata even when it is too
        # uncertain for automatic ingredient or nutrient analysis.
        for field in fields:
            confidence = field["ocr_confidence"]
            if confidence is None or confidence >= 40:
                continue
            name = field["field_name"]
            if name in {"allergens", "may_contain", "cross_contact"}:
                accepted[name]["value"] = None
            elif name in {"ingredients", "ingredients_text"}:
                for key in ("ingredients", "ingredients_text"):
                    accepted[key] = None
                    accepted["extracted_fields"][key]["value"] = None
        return {
            "ocr_text": ocr_text,
            "parsed_label": accepted,
            "raw_ocr_text": "\n\n".join(dict.fromkeys(filter(None, [*(entry["text"].strip() for entry in passes), selected_table]))),
            "regions": [
                {key: value for key, value in region.items() if key != "processed_coordinates"}
                for region in regions
            ],
            "fields": fields,
            "barcodes": read_retail_barcodes(normalized),
            "photo_quality": assess_photo_quality(normalized),
            "symbol_detection": detect_food_symbols(normalized.rotate(-rotation, expand=True) if rotation else normalized),
            "processing": {
                **processing,
                "orientation_corrected": exif_orientation not in (None, 1) or bool(rotation),
                "orientation_rotation_degrees": rotation,
                "orientation_handling": "EXIF is applied first. Weak reads are checked at three additional orientations.",
                "selected_variant": variant.method,
                "ocr_strategies_run": len(passes),
                "time_budget_reached": monotonic() >= deadline - .15,
                "region_ocr_runs": selected_table is not None,
                "multiple_table_regions": len(grids) > 1,
                "conflicting_nutrition_panels": any(
                    column["basis"] and column["basis"] == accepted["basis"]
                    for column in accepted.get("other_nutrition_readings", [])
                ) or bool(best["parsed"].get("other_nutrition_readings")),
                "original_image_unchanged": True,
                "stage_seconds": {key: round(value, 4) for key, value in timings.items()
                                  if not key.endswith("_regions")},
                "detected_text_regions": timings.get("detected_text_regions", 0),
                "recognized_text_regions": timings.get("recognized_text_regions", 0),
            },
            "ocr_quality": {
                "mean_word_confidence": best["confidence"],
                "confidence_basis": "Tesseract word-level TSV confidence for the selected pass; not calibrated field correctness.",
            },
            "ocr_passes": [
                {
                    "processing_method": entry["variant"].method,
                    "page_segmentation_mode": entry["psm"],
                    "mean_word_confidence": entry["confidence"],
                    "line_count": len(entry["lines"]),
                    "text": entry["text"],
                }
                for entry in passes
            ] + ([{
                "processing_method": grid_reading[1][-1]["processing_method"] if grid_reading[1] else "nutrition_grid_column",
                "text": selected_table,
            }] if selected_table else []),
        }
    except OCRServiceError:
        raise
    except cv2.error as error:
        raise OCRServiceError(
            "OpenCV could not preprocess this image. Try a smaller, clearer label image."
        ) from error
    except TesseractNotFoundError as error:
        raise OCRServiceError(
            "The configured Tesseract executable could not be launched. "
            "Check that TESSERACT_CMD points to an accessible executable."
        ) from error
    except TesseractError as error:
        if "Failed loading language" in str(error) or "Error opening data file" in str(error):
            raise OCRServiceError(
                "Tesseract could not load its English language data. Install eng.traineddata and check TESSDATA_PREFIX."
            ) from error
        raise OCRServiceError("Local Tesseract OCR could not process this image.") from error
    except (RuntimeError, np.linalg.LinAlgError) as error:
        raise OCRServiceError(
            "Local image preprocessing could not process this label. Try a clearer image."
        ) from error


def extract_text(image_bytes: bytes) -> str:
    """Compatibility wrapper returning the OCR text used for label analysis."""
    return extract_image_data(image_bytes)["ocr_text"]
