"""Locate ruled nutrition panels and read their physical cells on source pixels."""

import re
from collections import defaultdict
from dataclasses import dataclass
from time import monotonic

import cv2
import numpy as np

from app.services.image_intelligence import ImageVariant
from app.services.label_parser import (
    _NUTRIENT_PATTERNS,
    _basis_matches,
    _normalize_unit,
    nutrition_column_rank,
    parse_label_text,
)
from app.services.nutrition_table_ocr import (
    _CELL_NUMBER,
    _cell_heading,
    _combine_tables,
    _paired_energy,
)


@dataclass
class RuledPanel:
    bounds: tuple[int, int, int, int]
    columns: list[int]
    rows: list[int]
    horizontal: np.ndarray
    transform: np.ndarray
    scale: float


def _centers(positions, gap):
    return [
        round(float(np.median(group)))
        for group in np.split(positions, np.flatnonzero(np.diff(positions) > gap) + 1)
        if len(group)
    ]


def ruled_panels(source):
    """Find repeated horizontal rules and vertical separators at thumbnail scale."""
    scale = min(1., 1150 / max(source.shape))
    thumbnail = cv2.resize(source, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    height, width = thumbnail.shape
    ink = cv2.adaptiveThreshold(thumbnail, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 8)
    segments = cv2.HoughLinesP(
        ink, 1, np.pi / 360, max(34, width // 19),
        minLineLength=max(30, width // 9), maxLineGap=max(4, width // 95),
    )
    if segments is None:
        return []
    dx, dy = (segments[:, 0, 2:] - segments[:, 0, :2]).T
    horizontal = (np.abs(dx) >= width * .15) & (np.abs(dy) <= np.abs(dx) * .22)
    if np.count_nonzero(horizontal) < 5:
        return []
    lengths = np.abs(dx[horizontal])
    angles = np.degrees(np.arctan(dy[horizontal] / dx[horizontal]))
    votes = sorted(
        ((lengths[np.abs(angles - angle) < 1.45].sum(), angle) for angle in range(-11, 12)),
        reverse=True,
    )
    proposals, tried_angles = [], []
    for weight, seed in votes:
        if weight < 2 * width:
            break
        if any(abs(seed - angle) < 2.5 for angle in tried_angles):
            continue
        tried_angles.append(seed)
        near = np.abs(angles - seed) < 1.45
        angle = round(float(np.average(angles[near], weights=lengths[near])), 1)
        rotate = cv2.getRotationMatrix2D(((width - 1) / 2, (height - 1) / 2), angle, 1.)
        level = cv2.warpAffine(ink, rotate, (width, height), flags=cv2.INTER_NEAREST)
        across = cv2.morphologyEx(level, cv2.MORPH_OPEN, np.ones((1, max(22, width // 21)), np.uint8))
        down = cv2.morphologyEx(level, cv2.MORPH_OPEN, np.ones((max(25, height // 28), 1), np.uint8))
        contours, _ = cv2.findContours(
            cv2.dilate(across | down, np.ones((7, 7), np.uint8)), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE,
        )
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if w < width * .13 or h < height * .10:
                continue
            rows = _centers(np.flatnonzero(np.count_nonzero(across[y:y+h, x:x+w], axis=1) > w * .20), max(3, h * .018))
            columns = _centers(np.flatnonzero(np.count_nonzero(down[y:y+h, x:x+w], axis=0) > h * .15), max(3, w * .025))
            if not (7 <= len(rows) <= 26 and 1 <= len(columns) <= 8):
                continue
            if columns[0] > w * .07:
                columns.insert(0, -min(x, round(w * .1)))
            if columns[-1] < w * .92:
                columns.append(w - 1)
            if len(columns) < 3:
                continue
            proposals.append(RuledPanel(
                (x, y, w, h), [x + col for col in columns], [y + row for row in rows], across,
                np.vstack([rotate, [0, 0, 1]]) @ np.diag([scale, scale, 1]), scale,
            ))
        if len(tried_angles) == 2:
            break
    return sorted(proposals, key=lambda panel: len(panel.rows), reverse=True)[:2]


def _local_rule(mask, y, radius, left, right):
    top, bottom = max(0, y - radius), min(mask.shape[0], y + radius + 1)
    support = np.count_nonzero(mask[top:bottom, left:right], axis=1)
    if not len(support) or max(support) < (right - left) * .2:
        return y
    peaks = _centers(np.flatnonzero(support >= max(support) * .7) + top, 1)
    return min(peaks, key=lambda row: abs(row - y))


def panel_cells(source, panel, *, tight=True):
    """Return cell crops and their bounds in rectified source-resolution pixels."""
    _, _, panel_width, panel_height = panel.bounds
    rectification = np.diag([1 / panel.scale, 1 / panel.scale, 1]) @ panel.transform
    height, width = source.shape
    leveled = cv2.warpAffine(source, rectification[:2], (width, height), flags=cv2.INTER_CUBIC,
                             borderMode=cv2.BORDER_REPLICATE)
    columns = []
    for index, (left, right) in enumerate(zip(panel.columns, panel.columns[1:], strict=False)):
        if right - left < max(11, panel_width * .045):
            continue
        margin = min(7, max(1, round((right - left) * .025)))
        left = 0 if index == 0 and left < 12 else left + margin
        right -= margin
        cells = {}
        for row, (top, bottom) in enumerate(zip(panel.rows, panel.rows[1:], strict=False)):
            height = bottom - top
            if height < max(7, panel_height * .025) or height > panel_height * .34:
                continue
            radius = max(2, int(height * .41))
            start = _local_rule(panel.horizontal, top, radius, left, right)
            end = _local_rule(panel.horizontal, bottom, radius, left, right)
            if end - start < height * .53:
                start, end = top, bottom
            inset = max(1, round((end - start) * (.09 if tight else .045)))
            x0, y0, x1, y1 = [round(v / panel.scale) for v in (left, start + inset, right, end - inset)]
            tile = leveled[y0:y1, x0:x1]
            if min(tile.shape) > 4:
                cells[row] = (tile, (x0, y0, x1 - x0, y1 - y0))
        columns.append(cells)
    return columns, rectification


def _cell_glyphs(tile):
    """Estimate illumination and isolate glyphs on the original pixel grid."""
    height, width = tile.shape
    if np.median(tile) < 99 and np.percentile(tile, 95) > 145:
        tile = 255 - tile
    diameter = max(7, int(height * .5) | 1)
    illumination = tile
    if diameter > 81:
        # Oversized cells only need a coarse background estimate. Keep all
        # glyph pixels at source resolution for thresholding and recognition.
        ratio = 81 / diameter
        illumination = cv2.resize(tile, (max(1, round(width * ratio)), max(1, round(height * ratio))),
                                  interpolation=cv2.INTER_AREA)
        diameter = 81
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (diameter, diameter))
    background = cv2.morphologyEx(illumination, cv2.MORPH_CLOSE, kernel)
    if illumination is not tile:
        background = cv2.resize(background, (width, height), interpolation=cv2.INTER_LINEAR)
    contrast = cv2.divide(tile, np.maximum(background, 1), scale=255)
    _, ink = cv2.threshold(contrast, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    count, components, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    letters = []
    keep = np.full(count, 255, np.uint8)
    keep[0] = 0
    for index, (x, y, w, h, area) in enumerate(stats[1:], 1):
        ruling = (w >= width * .56 and w >= h * 5.5) or (h >= height * .72 and h >= w * 5.5)
        at_edge = x < 2 or y < 2 or x + w > width - 2 or y + h > height - 2
        if ruling or (at_edge and (w >= width * .45 or h >= height * .74)):
            keep[index] = 0
        elif area >= max(4, height * .12) and h >= max(3, height * .11) and w < .85 * width:
            letters.append((int(x), int(y), int(w), int(h)))
    if not letters:
        return None
    x0 = max(0, min(x for x, _, _, _ in letters) - 3)
    y0 = max(0, min(y for _, y, _, _ in letters) - 3)
    x1 = min(width, max(x + w for x, _, w, _ in letters) + 3)
    y1 = min(height, max(y + h for _, y, _, h in letters) + 4)
    mask = keep[components[y0:y1, x0:x1]]
    scale = min(4, max(.55, 30 / np.median([h for _, _, _, h in letters])))
    return contrast[y0:y1, x0:x1], mask, scale


def _render_cell(glyphs, grayscale):
    if glyphs is None:
        return None
    contrast, mask, scale = glyphs
    cropped = np.where(mask, contrast, 255) if grayscale else 255 - mask
    return cv2.resize(cropped, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)


def prepare_cell(tile, grayscale):
    return _render_cell(_cell_glyphs(tile), grayscale)


def read_cell_strip(cells, grayscale, recognize, *, glyphs=None, deadline=float("inf")):
    tiles, height = [], 12
    for row, (pixels, _) in cells.items():
        if monotonic() >= deadline:
            break
        tile = prepare_cell(pixels, grayscale) if glyphs is None else _render_cell(glyphs.get(row), grayscale)
        if tile is not None:
            tiles.append((row, height, tile))
            height += tile.shape[0] + 20
    if not tiles:
        return {}
    strip = np.full((height, max(tile.shape[1] for _, _, tile in tiles) + 24), 255, np.uint8)
    for _, y, tile in tiles:
        strip[y:y+tile.shape[0], 12:12+tile.shape[1]] = tile
    variant = ImageVariant(strip, "ruled_panel_cells", np.eye(3), 0, False)
    _, lines, _ = recognize(variant, 6)
    rows = {}
    for row, y, tile in tiles:
        local_lines = [
            line for line in lines if y - 2 <= line["processed_coordinates"]["y"]
            and line["processed_coordinates"]["y"] + line["processed_coordinates"]["height"] <= y + tile.shape[0] + 2
        ]
        if local_lines:
            rows[row] = (
                " / ".join(line["text"] for line in local_lines),
                min(line["ocr_confidence"] or 0 for line in local_lines),
            )
    return rows


def _field_label(readings):
    labels = defaultdict(list)
    for text, confidence in readings:
        text = text.strip(" |.,;:_?\"'")
        if re.search(r"\((?:g|mg|kcal|kj)$", text, re.I):
            text += ")"
        heading = _cell_heading(text)
        if heading and confidence >= 60:
            labels[heading.casefold()].append((heading, confidence))
    if len(labels) == 1:
        return max(next(iter(labels.values())), key=lambda item: item[1])
    return None


def _hybrid_label(readings):
    """Combine equivalent printed labels while preserving conflicts between units."""
    valid = defaultdict(list)
    for reading in readings:
        label = _field_label([reading])
        if label is None:
            continue
        text, confidence = label
        matches = [(key, match) for key, pattern in _NUTRIENT_PATTERNS.items() if (match := pattern.fullmatch(text))]
        valid[tuple(key for key, _ in matches)].append((text, confidence, _normalize_unit(matches[0][1]["label_unit"])))
    if len(valid) != 1:
        return None
    candidates = next(iter(valid.values()))
    if len({unit for _, _, unit in candidates if unit}) > 1:
        return None
    heading, confidence, _ = max(candidates, key=lambda entry: (bool(entry[2]), entry[1]))
    return heading, confidence


def _amount(readings, heading):
    options = defaultdict(list)
    for raw, confidence in readings:
        text = raw.strip(" |").rstrip(".,!")
        match = _CELL_NUMBER.fullmatch(text)
        if confidence >= 60 and (match or (heading.casefold() == "energy" and _paired_energy(text))):
            options[re.sub(r"\s+", "", text.replace(",", ".").casefold())].append((text, confidence, match))
    if len(options) != 1:
        return None
    items = next(iter(options.values()))
    text, confidence, match = max(items, key=lambda item: item[1])
    if match and not match["unit"]:
        if "(" not in heading or len(items) < 2:
            return None
        # These are new readings based on two views of one isolated cell.
        # A unit in the heading cannot corroborate a missing decimal point.
        if heading.casefold().endswith("(g)") and re.fullmatch(r"\d{2,}", match["value"]):
            return None
    elif len(items) < 2 and confidence < 82:
        return None
    return text, confidence


def _hybrid_amount(readings, heading):
    # A unitless read from a label without a printed unit cannot compete with
    # an intact amount. A conflicting printed amount always stays unresolved.
    has_label_unit = bool(re.search(r"\((?:g|mg|µg|kcal|kj)\)$", heading, re.I))
    valid = []
    for text, confidence in readings:
        text = text.strip(" |").rstrip(".,!")
        match = _CELL_NUMBER.fullmatch(text)
        if match and (match["unit"] or has_label_unit) or _paired_energy(text):
            valid.append((text, confidence))
    return _amount(valid, heading)


def _column_header(column, first):
    return [
        (row, text, score) for read in column for row, (text, score) in sorted(read.items())
        if row < first and score >= 52
    ]


def _quantity_header(headers):
    headers = [(text, score, _basis_matches(text)) for _, text, score in headers]
    bases = {matches[0][2] for _, _, matches in headers if len(matches) == 1}
    if len(bases) != 1 or any(len(matches) > 1 for _, _, matches in headers):
        return None
    text, score, _ = max((entry for entry in headers if entry[2]), key=lambda entry: entry[1])
    return next(iter(bases)), text, score


def _is_percent_column(readings, first):
    tokens = [(row, text) for read in readings for row, (text, _) in read.items()]
    if any(row < first and re.search(r"%\s*(?:rda|dv|ri)|\b(?:rda|daily value)\b", text, re.I) for row, text in tokens):
        return True
    percentages = {row for row, text in tokens if row >= first and re.fullmatch(r"\s*\d+(?:[.,]\d+)?\s*%\s*", text)}
    amounts = {row for row, text in tokens if row >= first and _CELL_NUMBER.fullmatch(text)}
    return len(percentages) >= 2 and len(percentages) > len(amounts)


def read_ruled_panel(source, panel, recognize, map_cell, anchor_lines=(), *, cell_reader=None, deadline=float("inf")):
    columns, transform = panel_cells(source, panel, tight=cell_reader is None)
    if not 2 <= len(columns) <= 6:
        return None
    if cell_reader is None:
        readings = [[read_cell_strip(column, contrast, recognize, deadline=deadline) for contrast in (True, False)]
                    for column in columns]
    else:
        readings = cell_reader(columns, recognize)
    choose_label = _field_label if cell_reader is None else _hybrid_label
    choose_amount = _amount if cell_reader is None else _hybrid_amount
    labels = {
        row: label for row in columns[0]
        if (label := choose_label([read[row] for read in readings[0] if row in read]))
    }
    if len(labels) < 3:
        return None
    first = min(labels)
    percents = [_is_percent_column(column, first) for column in readings]
    single_amount = sum(not flag for flag in percents[1:]) == 1
    left_header = _column_header(readings[0], first)
    tables = {}
    for index, column in enumerate(readings[1:], 1):
        if percents[index]:
            continue
        header = _quantity_header(_column_header(column, first))
        if header is None and index == 1 and all(percents[2:]):
            header = _quantity_header([*left_header, *anchor_lines])
        if header is None and not (cell_reader and single_amount):
            continue
        basis, caption, _ = header or (None, "", 0)
        if basis in tables:
            tables[basis] = None
            continue
        evidence, text_rows = [], [caption] if caption else []
        for row, (heading, label_confidence) in sorted(labels.items()):
            amount = choose_amount([read[row] for read in column if row in read], heading)
            if amount is None or row not in columns[index]:
                continue
            text, confidence = amount
            row_text = f"{heading} {text}"
            text_rows.append(row_text)
            x, y, w, h = columns[index][row][1]
            evidence.append({
                "text": row_text, "nutrition_basis": basis, "tokens": [],
                "ocr_confidence": min(label_confidence, confidence),
                "processing_method": "ruled_panel_cells" if cell_reader is None else "ppocr_ruled_panel_cells",
                "source_coordinates": map_cell(x, y, w, h, transform),
            })
        transcript = "\n".join(text_rows)
        parsed = parse_label_text(transcript)
        if parsed["basis"] == basis and sum(item["value"] is not None for item in parsed["nutrients"].values()) >= 3:
            tables[basis] = (parsed, transcript, evidence)
    recovered = [result for result in tables.values() if result is not None]
    if cell_reader and len(recovered) > 1:
        recovered.sort(key=lambda entry: nutrition_column_rank(
            entry[0]["basis"], entry[0]["nutrients"], entry[0]["serving_size_text"],
        ), reverse=True)
        return _combine_tables(recovered)
    if len(recovered) != 1:
        return None
    return recovered[0]

