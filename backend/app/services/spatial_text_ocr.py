"""Border-independent text-region detection and spatial row reconstruction."""

import logging
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from statistics import median
from threading import Lock
from time import monotonic

import cv2
import numpy as np

from app.services.label_parser import (
    _ALLERGEN_HEADING,
    _DECLARATION,
    _INGREDIENT_STOP,
    _INGREDIENTS,
    _NUTRIENT_PATTERNS,
    _REFERENCE_INTAKE,
    _UNSUPPORTED_NUTRIENT_START,
    _basis_matches,
    _compact_label,
    _field,
    _same_heading,
    nutrition_column_rank,
    parse_label_text,
)
from app.services.nutrition_evidence import _bounds, reading_identity
from app.services.nutrition_table_ocr import _CELL_NUMBER, _combine_tables
from app.services.ppocr_assets import DETECTOR, RUNTIME, verify_asset
from app.services.ppocr_recognition import local_recognizer
from app.services.ruled_panel_ocr import prepare_cell

_, DETECTOR_REVISION, _DETECTOR_DIR, DETECTOR_FILES = DETECTOR
_DEFAULT_DIRECTORY = RUNTIME / _DETECTOR_DIR
_LOG = logging.getLogger(__name__)
_SESSION_LOCK = Lock()


@lru_cache(maxsize=1)
def _load_detector(directory):
    if not (directory / "inference.onnx").is_file():
        return None
    try:
        import onnxruntime as ort

        for filename, expected in DETECTOR_FILES.items():
            verify_asset(directory / filename, expected)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        session = ort.InferenceSession(
            str(directory / "inference.onnx"), options, providers=["CPUExecutionProvider"],
        )
        shape = session.get_inputs()[0].shape
        if len(shape) != 4 or shape[1] != 3 or session.get_outputs()[0].shape[1] != 1:
            raise ValueError("PP-OCRv5 detector input shape is unexpected")
        return session
    except Exception as exc:  # noqa: BLE001 - the existing Tesseract path remains available.
        _LOG.warning("PP-OCRv5 detector could not initialize: %s", exc)
        return None


def local_detector():
    directory = Path(os.environ.get("LABELLENS_PPOCR_DET_MODEL_DIR") or _DEFAULT_DIRECTORY).resolve()
    with _SESSION_LOCK:
        return _load_detector(directory)


@dataclass(frozen=True)
class SpatialTextLine:
    text: str
    confidence: float
    box: tuple[int, int, int, int]
    source_box: dict
    slope: float = 0.
    fragments: tuple = ()


def _resize_for_detection(image, limit=960):
    height, width = image.shape[:2]
    ratio = min(1.0, limit / max(height, width))
    target = (
        max(32, int(round(width * ratio / 32) * 32)),
        max(32, int(round(height * ratio / 32) * 32)),
    )
    resized = cv2.resize(image, target, interpolation=cv2.INTER_LINEAR)
    return resized, target, (width / target[0], height / target[1])


def _detector_boxes(probability, scale_x, scale_y, source_width, source_height):
    binary = np.where(probability > .3, 255, 0).astype(np.uint8)
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:1000]:
        if cv2.contourArea(contour) < 8:
            continue
        rect = cv2.minAreaRect(contour)
        if min(rect[1]) < 3:
            continue
        polygon = cv2.boxPoints(rect)
        corners = np.rint(polygon).astype(np.int32)
        x, y, width, height = cv2.boundingRect(corners)
        left, top = max(0, x), max(0, y)
        patch = probability[top:y+height, left:x+width]
        mask = np.zeros(patch.shape, dtype=np.uint8)
        cv2.fillConvexPoly(mask, corners - [left, top], 1)
        score = cv2.mean(patch, mask=mask)[0]
        if score < .6:
            continue
        center = np.mean(polygon, axis=0)
        expanded = center + (polygon - center) * 1.5
        points = expanded * np.array([scale_x, scale_y])
        if cv2.contourArea(points.astype(np.float32)) < 16:
            continue
        edges = np.roll(points, -1, axis=0) - points
        dx, dy = max(edges, key=lambda edge: abs(edge[0]))
        box = (
            max(0, int(round(points[:, 0].min()))),
            max(0, int(round(points[:, 1].min()))),
            min(source_width, int(round(points[:, 0].max()))),
            min(source_height, int(round(points[:, 1].max()))),
        )
        if box[2] - box[0] < 3 or box[3] - box[1] < 3:
            continue
        boxes.append({
            "score": score,
            "box": box,
            "slope": float(dy / dx) if dx and abs(dy) < .35 * abs(dx) else 0.,
        })
    return sorted(boxes, key=lambda item: (item["box"][1], item["box"][0]))


def detect_text_regions(session, image):
    """Run the official PP-OCRv5 mobile detector and return source-space boxes."""
    resized, _, (scale_x, scale_y) = _resize_for_detection(image)
    normalized = resized.astype(np.float32) / 255
    normalized = (normalized - np.array([.485, .456, .406], dtype=np.float32)) / np.array(
        [.229, .224, .225], dtype=np.float32
    )
    probability = session.run(None, {session.get_inputs()[0].name: normalized.transpose(2, 0, 1)[None]})[0][0, 0]
    return _detector_boxes(probability, scale_x, scale_y, image.shape[1], image.shape[0])


def _crop(image, box):
    left, top, right, bottom = box
    left, top = max(0, left - 4), max(0, top - 4)
    right, bottom = min(image.shape[1], right + 5), min(image.shape[0], bottom + 5)
    return image[top:bottom, left:right]


def _normalize_full_row(text):
    text = re.sub(r"^\s*(?:\d{1,2}[.)]\s*|[*•·]\s*)", "", text)
    text = re.sub(r"\bkcall\b", "kcal", text, flags=re.I)
    text = re.sub(r"\b(?:cholestera[l]?|cholesteral)(?=\d|\b)", "cholesterol", text, flags=re.I)
    text = re.sub(r"\bproten(?=\d|\b)", "protein", text, flags=re.I)
    text = re.sub(r"fatty\s*acids?\b", "fatty acids", text, flags=re.I)
    text = re.sub(r"\bof\s*which\s*", "", text, flags=re.I)
    return text.strip()


def _unsupported_heading(text):
    return bool(_UNSUPPORTED_NUTRIENT_START.match(_normalize_full_row(text)))


def _nutrient_heading(text):
    clean = _normalize_full_row(text)
    if _unsupported_heading(clean):
        return None
    if "/" in clean:
        *translations, final = clean.split("/")
        heading = re.match(r"^\s*([^\W\d_][^\d.(:]*?)(?=\s*(?:[.(]|:\s*|\d|$))", final)
        if heading:
            label = _compact_label(heading[1].strip())
            if all(_same_heading(_compact_label(part.strip()), label) for part in translations):
                clean = label + " " + final[heading.end():].lstrip(". ")
    for field, pattern in _NUTRIENT_PATTERNS.items():
        if (match := pattern.match(clean)) and (not match["rest"] or _is_amount(match["rest"])):
            label = match["label"]
            if match["label_unit"]:
                label += f" ({match['label_unit']})"
            return field, label, match["rest"]
    return None


def _is_amount(text):
    return _amount_match(text) is not None


def _amount_match(text):
    clean = re.sub(r"kcall\b", "kcal", text.strip(" \t|·•_[]"), flags=re.I)
    clean = re.sub(r"^\.{2,}\s*(?=\d)", "", clean)
    return _CELL_NUMBER.fullmatch(clean)


def recognize_text_regions(image, regions, *, deadline=float("inf")):
    """Recognize detected regions with the existing persistent PP recognizer."""
    model = local_recognizer()
    if model is None:
        return []
    crops = {}
    for index, region in enumerate(regions):
        crop_image = _crop(image, region["box"])
        if min(crop_image.shape) >= 3:
            crops[index] = crop_image
    reads = model.read(crops, deadline=deadline)
    lines = []
    for index, region in enumerate(regions):
        text, confidence = reads.get(index, ("", 0))
        if not text:
            continue
        left, top, right, bottom = region["box"]
        lines.append(SpatialTextLine(
            text=text,
            confidence=confidence,
            box=(left, top, right, bottom),
            source_box={
                "x": left, "y": top, "width": right - left, "height": bottom - top,
                "coordinate_space": "exif_oriented_original_pixels",
            },
            slope=region.get("slope", 0.),
        ))
    return lines


def _row_evidence(text, parts, *, basis=None, alternatives=()):
    box = _bounds([part.source_box for part in parts])
    raw = [fragment for part in parts for fragment in (part.fragments or (part,))]
    return {
        "text": text,
        "ocr_confidence": min(part.confidence for part in parts),
        "processing_method": "ppocr_detector",
        "nutrition_basis": basis,
        "tokens": [(part.text, part.confidence) for part in raw],
        "source_coordinates": box,
        "regions": [{"text": part.text, "source_coordinates": part.source_box} for part in raw],
        "alternate_text": list(alternatives),
    }


def _center(line):
    left, top, right, bottom = line.box
    return (left + right) / 2, (top + bottom) / 2


def _height(line):
    return line.box[3] - line.box[1]


def spatial_rows(lines):
    """Order neighboring paragraph fragments with vertical and horizontal overlap checks."""
    rows = []
    for line in sorted(lines, key=lambda item: (_center(item)[1], item.box[0])):
        x, y = _center(line)
        matches = []
        for row in rows[-4:]:
            anchor = row[0]
            ax, ay = _center(anchor)
            horizontal_gap = max(line.box[0] - anchor.box[2], anchor.box[0] - line.box[2])
            if 0 <= horizontal_gap <= 1.5 * _height(anchor):
                distance = abs(y - ay - anchor.slope * (x - ax))
                if distance <= .42 * min(_height(line), _height(anchor)):
                    matches.append((distance, row))
        if matches:
            min(matches, key=lambda item: item[0])[1].append(line)
        else:
            rows.append([line])
    return [sorted(row, key=lambda item: item.box[0]) for row in rows]


def ingredient_paragraph(lines):
    """Locate an explicitly headed paragraph and retain its source reading order."""
    for anchor in (line for line in lines if line.confidence >= 78 and _INGREDIENTS.match(line.text)):
        left, top, right, bottom = anchor.box
        height = _height(anchor)
        candidates = [
            line for line in lines if line.confidence >= 67
            and top - .4 * height <= _center(line)[1] <= bottom + 9 * height
            and line.box[0] >= left - .5 * height
            and line.box[0] <= right + max(3 * height, right - left)
        ]
        paragraph = []
        previous_bottom = top
        for row in spatial_rows(candidates):
            if not paragraph and anchor not in row:
                continue
            text = " ".join(line.text for line in row)
            y = min(line.box[1] for line in row)
            if paragraph and (y - previous_bottom > 1.2 * height or (
                _INGREDIENT_STOP.match(text) and not (_DECLARATION.match(text) or _ALLERGEN_HEADING.match(text))
            )):
                break
            paragraph.append(_row_evidence(text, row))
            previous_bottom = max(line.box[3] for line in row)
        if paragraph:
            parsed = parse_label_text("\n".join(row["text"] for row in paragraph))
            if len(parsed["ingredients"] or []) >= 2:
                return parsed, _bounds([row["source_coordinates"] for row in paragraph])
    return None


def _basis_headers(lines, headings, scale):
    top = min(_center(line)[1] for line in headings)
    headers = []
    percentages = []
    nearby = [line for line in lines if line.confidence >= 62
              and top - 7 * scale <= _center(line)[1] < top - .43 * scale]
    for line in nearby:
        matches = _basis_matches(line.text)
        if not matches and re.fullmatch(r"\s*por\s*/\s*per\s*", line.text, re.I):
            fragments = [
                item for item in nearby
                if re.fullmatch(r"\s*100\s*(?:g|ml)\s*", item.text, re.I)
                and 0 < _center(item)[1] - _center(line)[1] <= 2 * scale
                and abs(_center(item)[0] - _center(line)[0]) <= scale
            ]
            if len(fragments) == 1:
                amount = fragments[0]
                box = _bounds([line.source_box, amount.source_box])
                line = SpatialTextLine(
                    f"{line.text} {amount.text}", min(line.confidence, amount.confidence),
                    (box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"]),
                    box, fragments=(line, amount),
                )
                matches = _basis_matches(line.text)
        if len(matches) > 1:
            # A combined caption does not identify individual columns.
            return [], [], True
        if matches:
            headers.append((line, matches[0][2]))
        elif re.search(rf"\b{_REFERENCE_INTAKE}\b", line.text, re.I) or re.match(r"^[\s*|(\[]*%", line.text):
            # A percentage in a nearby marketing sentence is not a column caption.
            percentages.append(line)
    return headers, percentages, False


def _amount_columns(lines, headings, scale):
    """Group right-aligned amounts at a tolerance proportional to local type size."""
    left = median(line.box[0] for line in headings)
    top, bottom = min(line.box[1] for line in headings), max(line.box[3] for line in headings)
    candidates = sorted(
        (line for line in lines if line.confidence >= 64 and _is_amount(line.text)
         and line.box[0] > left + 1.1 * scale
         and top - 1.6 * scale <= _center(line)[1] <= bottom + 1.6 * scale),
        key=lambda line: line.box[2],
    )
    columns = []
    consumed = set()
    for line in candidates:
        if id(line) in consumed:
            continue
        suffixes = [
            suffix for suffix in lines if suffix.confidence >= 80
            and re.fullmatch(r"(?:m?g|[µμ]g|kcal|kj|\.\d+(?:\s*(?:m?g|kcal|kj))?)", suffix.text.strip(), re.I)
            and -.12 * scale <= suffix.box[0] - line.box[2] <= .46 * scale
            and abs(_center(suffix)[1] - _center(line)[1]) <= .34 * scale
        ] if not _amount_match(line.text)["unit"] else []
        if len(suffixes) == 1 and not line.text.lstrip().startswith("."):
            suffix = suffixes[0]
            joiner = "" if suffix.text.lstrip().startswith(".") else " "
            joined = line.text.strip() + joiner + suffix.text.strip()
            if _is_amount(joined):
                consumed.add(id(suffix))
                box = _bounds([line.source_box, suffix.source_box])
                line = SpatialTextLine(
                    joined, min(line.confidence, suffix.confidence),
                    (box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"]),
                    box, line.slope, (line, suffix),
                )
        if not columns or line.box[2] - median(item.box[2] for item in columns[-1]) > 1.15 * scale:
            columns.append([])
        columns[-1].append(line)
    return [column for column in columns if len(column) >= 2]


def _amount_column(columns, headers, percentages, scale):
    """Assign explicit headers only where they identify a unique amount column."""
    positions = [median(line.box[2] for line in column) for column in columns]
    claims = [[] for _ in columns]
    for line, basis in [*headers, *((line, "%") for line in percentages)]:
        left, _, right, _ = line.box
        # A header over several columns cannot identify one of them.
        options = [index for index, x in enumerate(positions) if left - .25 * scale <= x <= right + .3 * scale]
        if len(options) == 1:
            claims[options[0]].append((line, basis))
        elif len(columns) == 1 and basis != "%" and not percentages and len(headers) == 1:
            # A centered table caption can describe its sole amount column.
            claims[0].append((line, basis))
    counts = {}
    for claim in claims:
        for basis in {basis for _, basis in claim} - {"%"}:
            counts[basis] = counts.get(basis, 0) + 1
    result = []
    for column, claim in zip(columns, claims, strict=True):
        bases = {basis for _, basis in claim}
        if "%" in bases:
            continue
        basis = next(iter(bases)) if len(bases) == 1 else None
        header = max((line for line, _ in claim), key=lambda line: line.confidence) if basis else None
        if basis and counts[basis] > 1:
            basis, header = None, None
        result.append((column, basis, header))
    return result


def _associate_rows(headings, amounts, scale):
    """Match both ways in the de-skewed panel, including unsupported headings."""
    long = [line for line in headings if line.box[2] - line.box[0] >= 2.1 * _height(line)]
    slope = median(line.slope for line in long or headings)
    center_x = median(_center(line)[0] for line in amounts)
    heading_y = {id(line): _center(line)[1] + slope * (center_x - _center(line)[0]) for line in headings}
    amount_y = {id(line): _center(line)[1] + slope * (center_x - _center(line)[0]) for line in amounts}
    ladder = sorted(heading_y.values())
    spacing = median(b - a for a, b in pairwise(ladder))
    if spacing <= 0:
        return []
    tolerance = min(.46 * spacing, .68 * scale)
    # Packaging curvature can shift the entire amount column relative to its
    # headings. Fit a bounded shift, then use local overlap to match each cell.
    reference_y = median(ladder)
    y_values = np.array(list(heading_y.values()))
    amount_values = np.array(list(amount_y.values()))
    best_fit = (0., 0., 0.)
    for drift in (0., -.02, .02, -.04, .04, -.06, .06, -.08, .08):
        deltas = amount_values - (y_values + drift * (y_values - reference_y))[:, None]
        shifts = deltas[np.abs(deltas) <= min(1.2 * scale, .95 * spacing)]
        for shift in sorted({0., *shifts}):
            distances = np.abs(deltas - shift).min(axis=1)
            score = np.maximum(0, 1 - distances / tolerance).sum()
            score -= .65 * abs(shift) / spacing + 3 * abs(drift)
            if score > best_fit[0]:
                best_fit = score, shift, drift
    _, offset, drift = best_fit
    pairs = []
    for amount in amounts:
        aleft, _, aright, _ = amount.box
        options = sorted(
            (abs(amount_y[id(amount)] - y - offset - drift * (y - reference_y)), index, heading)
            for index, heading in enumerate(headings)
            if aleft > heading.box[0] and aright > heading.box[2] - .55 * scale
            for y in [heading_y[id(heading)]]
        )
        if not options or options[0][0] > tolerance:
            continue
        distance, _, heading = options[0]
        if len(options) > 1 and options[1][0] - distance < .17 * spacing:
            continue
        pairs.append((heading, amount, distance))
    return [
        (heading, amount) for heading, amount, distance in pairs
        if all(other is amount or row is not heading or other_distance > distance + .17 * spacing
               for row, other, other_distance in pairs)
    ]


def _stacked_energy(pairs, headings, amounts, scale):
    """Retain a second printed energy unit on the same row of a narrow panel."""
    for heading, amount in pairs:
        primary = _amount_match(amount.text)
        if (not re.fullmatch(r"energy", _nutrient_heading(heading.text)[1], re.I)
                or (primary["unit"] or "").casefold() not in {"kj", "kcal"}):
            continue
        y = _center(amount)[1]
        following_heading = min((_center(line)[1] for line in headings if _center(line)[1] > y + .5 * scale),
                                default=y + 2 * scale)
        possible = [
            line for line in amounts if line.confidence >= 82
            and all(line is not used for _, used in pairs)
            and .55 * scale <= _center(line)[1] - y <= 1.55 * scale
            and _center(line)[1] + .45 * scale < following_heading
            and abs(line.box[2] - amount.box[2]) <= .55 * scale
            and (_amount_match(line.text)["unit"] or "").casefold() ==
            ("kcal" if primary["unit"].casefold() == "kj" else "kj")
        ]
        if len(possible) == 1:
            return [(heading, possible[0])]
    return []


def sequence_nutrition_rows(lines):
    """Reconstruct amount columns and keep unsupported rows as spatial barriers."""
    headings = [line for line in lines if line.confidence >= 65 and _nutrient_heading(line.text)]
    # A short standalone brand word such as Salt does not establish a panel.
    if len(headings) < 3:
        return []
    scale = median(_height(line) for line in headings)
    clusters = []
    row_labels = headings + [line for line in lines if _unsupported_heading(line.text)]
    for line in sorted(row_labels, key=lambda item: _center(item)[1]):
        if not clusters or _center(line)[1] - _center(clusters[-1][-1])[1] > 3.5 * scale:
            clusters.append([])
        clusters[-1].append(line)
    result = []
    for geometry in clusters:
        headings = [line for line in geometry if not _unsupported_heading(line.text)]
        if len(headings) < 3:
            continue
        headers, percentages, ambiguous = _basis_headers(lines, geometry, scale)
        columns = _amount_columns(lines, geometry, scale)
        for column, basis, header in _amount_column(columns, headers, percentages, scale):
            pairs = [(heading, amount) for heading, amount in _associate_rows(geometry, column, scale)
                     if not _unsupported_heading(heading.text)]
            if len(pairs) >= 3:
                if basis and len(columns) == 1:
                    pairs.extend(_stacked_energy(pairs, geometry, column, scale))
                result.append((basis if not ambiguous else None, header, pairs, len(columns) == 1))
        # Long detector boxes can already contain a complete row. Their amount
        # can be used with a single explicit caption and a single amount column.
        inline = [line for line in headings if _nutrient_heading(line.text)[2]]
        if len(inline) >= 3 and len(columns) <= 1 and len(headers) == 1 and not ambiguous and not percentages:
            header, basis = headers[0]
            result.append((basis, header, [(line, line) for line in inline], True))
    return result


def _reading(text, heading):
    match = _amount_match(text)
    if not match:
        return None
    amount = match[0]
    label_unit = re.search(r"\(([^()]+)\)$", heading)
    if not match["unit"] and not label_unit and heading.casefold().startswith("calor"):
        amount += " kcal"
    if not match["unit"] and not label_unit and not heading.casefold().startswith("calor"):
        return None
    parsed = parse_label_text(f"{heading} {amount}")
    return next((item for item in parsed["nutrients"].values() if item["value"] is not None or item.get("qualifier")), None)


def _choose_row_text(label, originals, alternates):
    """Withhold incompatible explicit amounts and preserve every raw reading."""
    readings = {}
    for text, confidence in [*originals, *alternates]:
        if confidence < 75 or not (item := _reading(text, label)):
            continue
        identity = reading_identity(item)
        readings.setdefault(identity, []).append((text, confidence, item))
    if len(readings) != 1:
        return None, [max(group, key=lambda entry: entry[1])[2] for group in readings.values()]
    entries = next(iter(readings.values()))
    raw, confidence, _ = max(entries, key=lambda entry: entry[1])
    if len(entries) < 2 and confidence < 82:
        return None, []
    return _amount_match(raw)[0], []


def _recognize_rows(gray, columns, model, recognize, deadline):
    """Batch targeted source crops to verify a short or split amount read."""
    tiles, dark_cells = {}, {}
    for index, (_, _, pairs, single_column) in enumerate(columns):
        for row, (heading, amount) in enumerate(pairs):
            if heading is amount:
                continue
            _, label, _ = _nutrient_heading(heading.text)
            item = _reading(amount.text, label)
            if item and amount.confidence >= 89 and not amount.fragments:
                continue
            # The distinct amount crop stays inside its physical column.
            left, top, right, bottom = amount.box
            height = bottom - top
            overlaps = heading.box[2] > left and bool(_nutrient_heading(heading.text)[2])
            margin = round(height * (.9 if overlaps else .26))
            tiles[index, row, "cell"] = _crop(gray, (
                left - margin, top, right, bottom,
            ))
            cell = tiles[index, row, "cell"]
            if min(cell.shape) >= 3 and np.median(cell) < 115:
                negative = 255 - cv2.normalize(cell, None, 0, 255, cv2.NORM_MINMAX)
                dark_cells[index, row, "clean"] = prepare_cell(negative, False)
                dark_cells[index, row, "binary"] = cv2.threshold(
                    negative, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU,
                )[1]
            if single_column:
                box = (heading.box[0], min(top, heading.box[1]), right, max(bottom, heading.box[3]))
                tiles[index, row, "row"] = _crop(gray, box)
    if not tiles or monotonic() >= deadline:
        return {}, {}
    # Re-read uncertain cells at higher contrast. A digit is never discarded
    # from a raw token. A recognizable printed unit must come from a read.
    clahe = cv2.createCLAHE(clipLimit=2., tileGridSize=(4, 4))
    prepared = {key: clahe.apply(255 - tile if np.median(tile) < 115 else tile)
                for key, tile in tiles.items() if min(tile.shape) >= 3}
    alternates = model.read({**prepared, **dark_cells}, deadline=deadline)
    page_reads = recognize(prepared) if recognize and monotonic() < deadline - .7 else {}
    return alternates, page_reads


def _interpret_columns(gray, lines, model, recognize, deadline):
    columns = sequence_nutrition_rows(lines)
    alternatives, page_reads = _recognize_rows(gray, columns, model, recognize, deadline)
    accepted = []
    unresolved = []
    for index, (basis, header, pairs, _) in enumerate(columns):
        evidence = [_row_evidence(header.text, [header], basis=basis)] if header and basis else []
        conflicts = {}
        for row, (heading, amount) in enumerate(pairs):
            field, label, attached = _nutrient_heading(heading.text)
            cell = attached if heading is amount else amount.text
            cell_reads = [alternatives.get((index, row, kind), ("", 0))
                          for kind in ("cell", "clean", "binary")]
            cell_reads.append(page_reads.get((index, row, "cell"), ("", 0)))
            if heading is not amount and attached and heading.box[2] > amount.box[0]:
                # A tight amount crop can retain the end of the overlapping
                # heading. Remove only a short alphabetic prefix.
                cell_reads = [(re.sub(r"^[A-Za-z]{1,2}\s+(?=\d)", "", text), confidence)
                              for text, confidence in cell_reads]
            full = alternatives.get((index, row, "row"), ("", 0))
            full_heading = _nutrient_heading(full[0])
            if full_heading and full_heading[0] == field:
                cell_reads.append((full_heading[2], full[1]))
            originals = [] if amount.fragments and amount.fragments[-1].text.lstrip().startswith(".") else [
                (cell, amount.confidence),
            ]
            text, disputed = _choose_row_text(label, originals, cell_reads)
            parts = [heading] if heading is amount else [heading, amount]
            raw = [full[0], *(reading[0] for reading in cell_reads)]
            if text:
                evidence.append(_row_evidence(f"{label} {text}", parts, basis=basis, alternatives=raw))
            elif disputed:
                conflicts[field] = {
                    **_field(None, source_text=" ".join(part.text for part in parts)),
                    "issue": "conflicting_ocr_passes", "raw_tokens": [cell, *filter(None, raw)],
                    "source_coordinates": _bounds([part.source_box for part in parts]), "candidates": disputed,
                }
        text = "\n".join(row["text"] for row in evidence)
        parsed = parse_label_text(text)
        if parsed["basis"] != basis:
            continue
        for field, conflict in conflicts.items():
            if parsed["nutrients"][field]["value"] is None:
                parsed["nutrients"][field] = conflict
        count = sum(item["value"] is not None or item.get("qualifier") is not None for item in parsed["nutrients"].values())
        if count < 2:
            continue
        for field in parsed["nutrients"].values():
            matching = [row for row in evidence if row["text"] == field.get("source_text") and row["regions"]]
            if len(matching) == 1:
                field["raw_tokens"] = [item["text"] for item in matching[0]["regions"]]
        (accepted if basis else unresolved).append((parsed, text, evidence))
    if len({entry[0]["basis"] for entry in accepted}) != len(accepted):
        # Overlapping solutions with the same basis must agree on shared fields.
        combined = {}
        for parsed, text, evidence in accepted:
            basis = parsed["basis"]
            previous = combined.get(basis)
            if basis in combined and previous is None:
                continue
            if previous and any(
                item["value"] is not None and previous[0]["nutrients"][key]["value"] is not None
                and reading_identity(item) != reading_identity(previous[0]["nutrients"][key])
                for key, item in parsed["nutrients"].items()
            ):
                combined[basis] = None
            elif not previous or len(evidence) > len(previous[2]):
                combined[basis] = parsed, text, evidence
        accepted = [entry for entry in combined.values() if entry]
    accepted.sort(key=lambda entry: nutrition_column_rank(
        entry[0]["basis"], entry[0]["nutrients"], entry[0]["serving_size_text"],
    ), reverse=True)
    return _combine_tables(accepted) or (unresolved[0] if len(unresolved) == 1 else None), unresolved


def read_spatial_nutrition(image, detector, *, recognize=None, deadline=float("inf"), timings=None):
    """Return verified spatial columns and unassigned raw evidence."""
    timings = timings if timings is not None else {}
    model = local_recognizer()
    if model is None:
        return None, [], []
    start = monotonic()
    bgr = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    regions = detect_text_regions(detector, bgr)
    timings["text_detection"] = monotonic() - start
    start = monotonic()
    lines = recognize_text_regions(gray, regions, deadline=deadline)
    timings["text_region_recognition"] = monotonic() - start
    start = monotonic()
    table, unresolved = _interpret_columns(gray, lines, model, recognize, deadline)
    timings["spatial_reconstruction"] = monotonic() - start
    timings["detected_text_regions"] = len(regions)
    timings["recognized_text_regions"] = len(lines)
    if table:
        parsed, text, rows = table
        box = _bounds([row["source_coordinates"] for row in rows])
        table = parsed, text, rows, box
    return table, unresolved, lines
