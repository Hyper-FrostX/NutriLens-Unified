import os
import re
import shutil
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError
from pytesseract import Output, TesseractError, TesseractNotFoundError

from app.services.image_intelligence import (
    ImageVariant,
    create_preprocessed_variants,
    detail_ocr_variant,
    detect_food_symbols,
    printed_panel_variants,
    suppress_table_rules,
)
from app.services.label_parser import _field, nutrition_column_rank, parse_label_text
from app.services.nutrition_table_ocr import read_table, table_regions

ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_IMAGE_PIXELS = 25_000_000
MIN_OCR_IMAGE_DIMENSION = 1200
MAX_OCR_IMAGE_DIMENSION = 3200
OCR_PASS_TIMEOUT = 12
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


def validate_image(image_bytes: bytes) -> None:
    """Decode the uploaded image and verify its actual format and dimensions."""
    try:
        with Image.open(BytesIO(image_bytes)) as image:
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
    except (InvalidImageError, UnsupportedImageFormatError, ImageTooLargeError):
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise InvalidImageError("Uploaded file is not a valid image.") from error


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
) -> tuple[str, list[dict], list[float]]:
    pil_image = _image_to_pil(image)
    try:
        data = pytesseract.image_to_data(
            pil_image, config=config, output_type=Output.DICT, timeout=OCR_PASS_TIMEOUT,
        )
    except TesseractError:
        raise
    except RuntimeError as error:
        raise OCRServiceError("Reading this photo took too long. Crop the label or use a smaller photo.") from error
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


def extract_image_data(image_bytes: bytes) -> dict:
    """Run local multi-pass OCR and return evidence-preserving image metadata."""
    try:
        validate_image(image_bytes)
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

        with Image.open(BytesIO(image_bytes)) as image:
            exif_orientation = image.getexif().get(274, 1)
            oriented = ImageOps.exif_transpose(image)
            if "A" in oriented.getbands() or "transparency" in oriented.info:
                pixels = oriented.convert("RGBA")
                normalized = Image.new("RGB", pixels.size, "white")
                normalized.paste(pixels, mask=pixels.getchannel("A"))
            else:
                normalized = oriented.convert("RGB")
        source_size = normalized.size
        variants, processing = create_preprocessed_variants(normalized)
        passes = []

        def read_pass(variant, psm, rotation=0, offset=(0, 0)):
            text, lines, confidences = _run_ocr(
                variant.image, variant=variant, source_size=source_size,
                config=f"--psm {psm}", crop_offset=offset,
            )
            parsed = parse_label_text(text)
            coverage = _label_coverage(parsed)
            mean = _mean_confidence(confidences)
            sideways = bool(lines) and sum(
                line["processed_coordinates"]["height"] > line["processed_coordinates"]["width"] * 1.25
                for line in lines
            ) >= len(lines) * .5
            result = {
                "variant": variant, "text": text, "lines": lines,
                "confidence": mean, "psm": psm, "rotation": rotation,
                "coverage": coverage, "parsed": parsed,
                "sideways": sideways,
                "rank": coverage * 10 + (mean or 0) / 3 - 30 * sideways
                - 5 * sum(bool(item.get("issue")) for item in parsed["nutrients"].values()),
            }
            passes.append(result)
            return result

        for index, variant in enumerate(variants):
            result = read_pass(variant, 6)
            if index >= 1 and result["coverage"] >= 11 and (result["confidence"] or 0) >= 88:
                break
        best = max(passes, key=lambda result: result["rank"])
        if best["coverage"] < 8:
            read_pass(variants[0], 11)
            read_pass(variants[0], 3)
            if best["parsed"]["basis"] and min(source_size) >= 600:
                read_pass(variants[0], 4)
            best = max(passes, key=lambda result: result["rank"])

        if sum(item["value"] is not None for item in best["parsed"]["nutrients"].values()) < 7:
            original = variants[0]
            without_rules = suppress_table_rules(original.image)
            if without_rules is not None:
                read_pass(ImageVariant(without_rules, "table_rules_suppressed", original.source_to_processed, 0, False), 6)
                best = max(passes, key=lambda result: result["rank"])

        detail = None
        if best["coverage"] < 8:
            detail = detail_ocr_variant(normalized)
            if detail is not None:
                read_pass(detail, 6)
                best = max(passes, key=lambda result: result["rank"])

        rotation = 0
        if best["coverage"] < 3 or best["sideways"] or (best["confidence"] or 0) < 55:
            for angle in (90, 180, 270):
                rotated = _quarter_turn(variants[0], angle)
                sparse = read_pass(rotated, 11, angle)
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

        if best["coverage"] < 8 and len(passes) >= 2:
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
        accepted = best["parsed"]
        evidence = list(best["lines"])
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
                evidence.extend(ingredient_pass["lines"])
            elif any(region["region_type"] == "ingredients" for region in regions):
                for region_type, crop, offset in _region_crops(variant.image, regions):
                    if region_type != "ingredients":
                        continue
                    text, lines, confidence = _run_ocr(
                        crop, variant=variant, source_size=source_size, config="--psm 6", crop_offset=offset,
                    )
                    parsed_ingredients = parse_label_text(text)
                    if parsed_ingredients["ingredients"] and (_mean_confidence(confidence) or 0) >= 65:
                        for field in ("ingredients", "ingredients_text"):
                            accepted[field] = parsed_ingredients[field]
                            accepted["extracted_fields"][field] = parsed_ingredients["extracted_fields"][field]
                        evidence.extend(lines)

        recovered_text = []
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
            config = "--psm 6" + (" -c tessedit_char_whitelist=0123456789.," if numeric_method else "")
            data = pytesseract.image_to_data(
                _image_to_pil(enlarged), config=config, output_type=Output.DICT, timeout=OCR_PASS_TIMEOUT,
            )
            x, y = offset
            place = np.array([[xscale, 0, 12-xscale*x], [0, 3, 12-3*y], [0, 0, 1]])
            column_variant = ImageVariant(
                enlarged, "nutrition_grid_column", place @ grid_variant.source_to_processed,
                grid_variant.skew_correction_degrees, grid_variant.perspective_corrected,
            )
            lines, _ = _parse_ocr_data(data, variant=column_variant, source_size=source_size)
            for line in lines:
                box = line["processed_coordinates"]
                box.update(x=x + (box["x"] - 12) / xscale, y=y + (box["y"] - 12) / 3,
                           width=box["width"] / xscale, height=box["height"] / 3)
            return lines

        selected_table = None
        selected_table_data = None
        grids = []
        table_only = False
        nutrient_count = sum(field["value"] is not None for field in accepted["nutrients"].values())
        if nutrient_count < 8 or nutrition_column_rank(accepted["basis"], accepted["nutrients"], accepted["serving_size_text"])[0] < 2:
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
            for angle, geometry in grid_trials:
                grid_variant = _quarter_turn(geometry, angle)
                trial_grids = table_regions(grid_variant.image)
                if angle == rotation and len(trial_grids) > len(grids):
                    grids = trial_grids
                if not trial_grids:
                    continue
                if geometry is grid_source:
                    grids_to_read = trial_grids
                else:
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
                tables = [
                    (table, grid) for grid in grids_to_read
                    if (table := read_table(*grid[:3], grid[4], read_column)) is not None
                ]
                # Separate complete grids can describe different products or
                # preparations. Never combine their values.
                if len(tables) != 1:
                    continue
                (parsed_table, table_text, table_lines), grid = tables[0]
                if nutrition_column_rank(parsed_table["basis"], parsed_table["nutrients"], accepted["serving_size_text"]) <= (
                    nutrition_column_rank(accepted["basis"], accepted["nutrients"], accepted["serving_size_text"])
                ):
                    continue
                for field in ("basis", "nutrients"):
                    accepted[field] = parsed_table[field]
                    accepted["extracted_fields"][field] = parsed_table["extracted_fields"][field]
                accepted["nutrition_columns"] = parsed_table["nutrition_columns"]
                table_only = angle != rotation or len(trial_grids) > 1
                grids = trial_grids
                rotation = angle
                selected_table = table_text
                selected_table_data = parsed_table
                evidence.extend(table_lines)
                crop, _, (x, y), _, _ = grid
                regions = [region for region in regions if region["region_type"] != "nutrition"] + [{
                    "region_type": "nutrition",
                    "source_coordinates": _map_ocr_box(
                        x, y, crop.shape[1], crop.shape[0],
                        transform=grid_variant.source_to_processed, source_size=source_size,
                    ),
                    "extracted_text": table_text,
                    "ocr_confidence": _mean_confidence([line["ocr_confidence"] for line in table_lines]),
                    "confidence_state": "MEDIUM_CONFIDENCE",
                    "processing_method": "nutrition_grid_column",
                    "review_status": "NEEDS_MANUAL_REVIEW",
                }]
                break

        ocr_text = "\n".join(dict.fromkeys([best["text"], *recovered_text]))
        if ingredient_replacement:
            ocr_text = ocr_text.replace(*ingredient_replacement, 1)
        if table_only:
            accepted = selected_table_data
            ocr_text = selected_table
        elif grids and selected_table is None and not accepted["basis"]:
            # A recognized grid without a readable header has no reliable
            # attribution for any standalone number or percentage.
            for field in accepted["nutrients"].values():
                field["value"] = None
        if not table_only and not accepted["fssai_license_number"]["value"]:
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
            if name.startswith("nutrients."):
                item = accepted["nutrients"][name.split(".", 1)[1]]
                if item["value"] is not None:
                    item.update(detected_value=item["value"], value=None, issue="low_confidence")
            elif name in {"allergens", "may_contain", "cross_contact"}:
                accepted[name]["value"] = None
            elif name in {"ingredients", "ingredients_text"}:
                for key in ("ingredients", "ingredients_text"):
                    accepted[key] = None
                    accepted["extracted_fields"][key]["value"] = None
        return {
            "ocr_text": ocr_text,
            "parsed_label": accepted,
            "raw_ocr_text": "\n\n".join(dict.fromkeys(entry["text"] for entry in passes if entry["text"].strip())),
            "regions": [
                {key: value for key, value in region.items() if key != "processed_coordinates"}
                for region in regions
            ],
            "fields": fields,
            "symbol_detection": detect_food_symbols(normalized.rotate(-rotation, expand=True) if rotation else normalized),
            "processing": {
                **processing,
                "orientation_corrected": exif_orientation not in (None, 1) or bool(rotation),
                "orientation_rotation_degrees": rotation,
                "orientation_handling": "EXIF is applied first. Weak reads are checked at three additional orientations.",
                "selected_variant": variant.method,
                "ocr_strategies_run": len(passes),
                "region_ocr_runs": selected_table is not None,
                "multiple_table_regions": len(grids) > 1,
                "original_image_unchanged": True,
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
            ] + ([{"processing_method": "nutrition_grid_column", "text": selected_table}] if selected_table else []),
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
