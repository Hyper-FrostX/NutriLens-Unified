"""Find a bounded, high-resolution nutrition-panel crop for a second reading."""

from __future__ import annotations

import re
from io import BytesIO
from statistics import median
from time import monotonic

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.services.label_ocr import _open_label_image
from app.services.label_parser import _NUTRIENT_PATTERNS, _basis_matches
from app.services.spatial_text_ocr import (
    local_detector,
    read_spatial_nutrition,
)

_HEADING_HINTS = (
    ("energy_kcal", re.compile(r"^\s*(?:ener(?:gy|gr)|calories?)\b", re.I)),
    ("protein_g", re.compile(r"^\s*prot(?:ein|en)\b", re.I)),
    ("added_sugar_g", re.compile(r"^\s*(?:added\s+sugar|includes?\s+added\s+sugar)\b", re.I)),
    ("sugar_g", re.compile(r"^\s*(?:total\s+)?sugars?\b", re.I)),
    ("saturated_fat_g", re.compile(r"^\s*(?:saturated|sat\.?\s*)fat\b", re.I)),
    ("trans_fat_g", re.compile(r"^\s*trans\s+fat\b", re.I)),
    ("total_fat_g", re.compile(r"^\s*total\s+fa(?:t|\b)", re.I)),
    ("carbohydrates_g", re.compile(r"^\s*(?:total\s+)?carbohydrat\w*\b", re.I)),
    ("fiber_g", re.compile(r"^\s*(?:total\s+dietary\s+)?fib(?:er|re)\b", re.I)),
    ("sodium_mg", re.compile(r"^\s*sod[i1l]um\b", re.I)),
    ("salt_g", re.compile(r"^\s*salt\b", re.I)),
    ("cholesterol_mg", re.compile(r"^\s*cholesterol\b", re.I)),
)


def _heading(line):
    text = line.text.strip(" |_")
    for name, pattern in _HEADING_HINTS:
        if pattern.search(text):
            return name
    for name, pattern in _NUTRIENT_PATTERNS.items():
        match = pattern.match(text)
        if match:
            return name
    return None


def _header(line):
    text = line.text.strip().casefold()
    if _basis_matches(line.text):
        return True
    # The 100 g label is often separated from "Per" by the OCR line detector.
    return bool(re.fullmatch(r"100\s*(?:g|ml)", text))


def nutrition_panel_crop(image_bytes: bytes, *, budget_seconds: float = 7.0):
    """Return an enlarged crop and original-image box, or None when ambiguous.

    This helper never guesses a panel from product branding: it requires at
    least three independent nutrient headings in one spatial cluster.
    """
    detector = local_detector()
    if detector is None:
        return None
    started = monotonic()
    try:
        with _open_label_image(image_bytes) as image:
            oriented = ImageOps.exif_transpose(image).convert("RGB")
            pixels = np.asarray(oriented)
        _, _, lines = read_spatial_nutrition(
            pixels,
            detector,
            deadline=started + budget_seconds,
            timings={},
        )
    except Exception:  # noqa: BLE001 - optional verification must not block AI Scan.
        return None
    if monotonic() >= started + budget_seconds or not lines:
        return None

    headings = [(line, _heading(line)) for line in lines if line.confidence >= 50]
    headings = [(line, name) for line, name in headings if name]
    if len({name for _, name in headings}) < 3:
        return None
    scale = median(max(1, line.box[3] - line.box[1]) for line, _ in headings)
    clusters = []
    for line, name in sorted(headings, key=lambda item: (item[0].box[1], item[0].box[0])):
        center_y = (line.box[1] + line.box[3]) / 2
        if not clusters or center_y - clusters[-1][-1][0] > max(6.0 * scale, 40):
            clusters.append([])
        clusters[-1].append((center_y, line, name))
    cluster = max(clusters, key=lambda items: len({name for _, _, name in items}))
    selected = [line for _, line, _ in cluster]
    if len({name for _, _, name in cluster}) < 3:
        return None

    top_heading = min((line.box[1] + line.box[3]) / 2 for line in selected)
    bottom_heading = max((line.box[1] + line.box[3]) / 2 for line in selected)
    left_label = min(line.box[0] for line in selected)
    right_label = max(line.box[2] for line in selected)
    label_width = max(1, right_label - left_label)
    headers = [
        line for line in lines
        if line.confidence >= 45 and _header(line)
        and top_heading - 5 * scale <= (line.box[1] + line.box[3]) / 2 < top_heading
        and abs((line.box[0] + line.box[2]) / 2 - (left_label + right_label) / 2) < 5 * label_width
    ]
    top_reference = min([top_heading, *((line.box[1] + line.box[3]) / 2 for line in headers)])
    image_height, image_width = pixels.shape[:2]
    x1 = max(0, int(left_label - 1.5 * scale))
    x2 = min(image_width, int(right_label + max(1.5 * label_width, 7 * scale)))
    y1 = max(0, int(top_reference - 4.0 * scale))
    y2 = min(image_height, int(bottom_heading + 2.4 * scale))
    if x2 - x1 < 45 or y2 - y1 < 40:
        return None

    crop = pixels[y1:y2, x1:x2]
    factor = min(4.0, 1200 / max(crop.shape[:2]))
    if factor > 1:
        crop = cv2.resize(
            crop,
            (round(crop.shape[1] * factor), round(crop.shape[0] * factor)),
            interpolation=cv2.INTER_CUBIC,
        )
    output = BytesIO()
    Image.fromarray(crop).save(output, format="JPEG", quality=96)
    return {
        "image_bytes": output.getvalue(),
        "source_coordinates": {
            "x": x1, "y": y1, "width": x2 - x1, "height": y2 - y1,
            "coordinate_space": "oriented_source_pixels",
        },
        "nutrient_headings_detected": len({name for _, _, name in cluster}),
        "header_detected": bool(headers),
        "crop_processing_seconds": round(monotonic() - started, 3),
    }
