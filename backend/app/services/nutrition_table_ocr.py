"""Read ruled nutrition tables by column using their printed grid."""

import re

import cv2
import numpy as np

from app.services.label_parser import (
    _BASIS_PATTERNS,
    _NUTRIENT_PATTERNS,
    parse_label_text,
)


def _line_centers(mask, minimum):
    positions = np.flatnonzero(mask > minimum)
    groups = np.split(positions, np.flatnonzero(np.diff(positions) > 1) + 1)
    return [int(np.median(group)) for group in groups if len(group)]


def table_regions(image):
    """Find bounded grids with multiple rows and at least two columns."""
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY) if image.ndim == 3 else image
    height, width = gray.shape
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 12)
    horizontal = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((1, max(30, width // 16)), np.uint8))
    vertical = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((max(30, height // 34), 1), np.uint8))
    borders = cv2.dilate(horizontal | vertical, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(borders, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    grids = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if w < width * .13 or h < height * .08:
            continue
        region = np.s_[y:y+h, x:x+w]
        xs = _line_centers((vertical[region] > 0).sum(axis=0), h * .23)
        ys = _line_centers((horizontal[region] > 0).sum(axis=1), w * .33)
        if not (3 <= len(xs) <= 8 and len(ys) >= 5):
            continue
        if xs[0] > w * .10 or xs[-1] < w * .90:
            continue
        cleaned = cv2.inpaint(gray[region], cv2.dilate((horizontal | vertical)[region], np.ones((2, 2), np.uint8)), 2, cv2.INPAINT_TELEA)
        grids.append((cleaned, xs, (x, y), len(ys), gray[region]))
    def surrounds(container, child):
        outer, _, (ox, oy), _, _ = container
        inner, _, (ix, iy), _, _ = child
        return (
            outer.size > inner.size * 2 and ox <= ix and oy <= iy
            and ox + outer.shape[1] >= ix + inner.shape[1]
            and oy + outer.shape[0] >= iy + inner.shape[0]
        )

    grids = [grid for grid in grids if not any(surrounds(grid, entry) for entry in grids)]
    return sorted(grids, key=lambda entry: entry[3], reverse=True)[:3]


_CELL_NUMBER = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*(?:g|mg|kcal|kj))?", re.I)
_HEADING = re.compile(r"^[-–•_\s]*(?:of which\s*:?\s*)?", re.I)


def _center(line):
    box = line["processed_coordinates"]
    return box["y"] + box["height"] / 2


def read_table(image, edges, origin, original, read_column):
    """Return basis and numeric rows from one physical column of one table."""
    x0, y0 = origin
    bounds = [(left, right) for left, right in zip(edges, edges[1:], strict=False) if right - left > 9]
    columns = [read_column(image[:, left+2:right-2], (x0 + left + 2, y0)) for left, right in bounds]
    if len(columns) < 2:
        return None
    labels = []
    for line in columns[0]:
        heading = _HEADING.sub("", line["text"]).strip()
        # The left column can print several translations for the same row.
        # Preserve the English nutrient and the independently read amount cell.
        if "/" in heading:
            head = heading.split("/", 1)[0].strip()
            if any((match := pattern.fullmatch(head)) and not match["rest"].strip()
                   for pattern in _NUTRIENT_PATTERNS.values()):
                heading = head
        heading = re.sub(r"^saturates\b", "Saturated Fat", heading, flags=re.I)
        heading = re.sub(r"^Eneray$", "Energy", heading, flags=re.I)
        heading = re.sub(r"^Prote$", "Protein", heading, flags=re.I)
        heading = re.sub(r"\(([q9])\)", "(g)", heading, flags=re.I)
        heading = re.sub(r"\(m[q9]\)", "(mg)", heading, flags=re.I)
        heading = re.sub(r"\(not\s+more\s+than[])]$", "(not more than)", heading, flags=re.I)
        for pattern in _NUTRIENT_PATTERNS.values():
            match = pattern.match(heading)
            if not match:
                continue
            remainder = match["rest"].strip()
            if not remainder:
                labels.append((heading, line))
                break
            if match["label_unit"] and re.fullmatch(r"[-\s_|.]+(?:o{1,2})?", remainder, re.I):
                labels.append((f"{match['label']} ({match['label_unit']})", line))
                break
    if len(labels) < 3:
        return None
    first_row = min(_center(line) for _, line in labels)
    candidates = {}
    headers = [[line for line in column if _center(line) < first_row - 5] for column in columns]
    header_texts = [" ".join(line["text"] for line in header) for header in headers]
    for index, (bounds_pair, column) in enumerate(zip(bounds[1:], columns[1:], strict=True), 1):
        header_lines = headers[index]
        header = header_texts[index]
        if "%" in header or re.search(r"\b(?:rda|daily value)\b", header, re.I):
            continue
        normalized_header = re.sub(r"\bper\s*\|?\s+100[9q]\b", "Per 100 g", header, flags=re.I)
        bases = [basis for basis, pattern in _BASIS_PATTERNS.items() if pattern.search(normalized_header)]
        if len(bases) == 1:
            candidates.setdefault(bases[0], []).append((normalized_header, header_lines, column, bounds_pair, index))
    if not candidates and (
        len(columns) == 2
        or re.search(r"\bamount\s+per\b", header_texts[0], re.I)
        or all(re.search(r"%|\brda\b", header, re.I) for header in header_texts[2:])
    ):
        # Some tables print a single "Amount per 100 ml" header across the
        # nutrient-name and amount cells, followed by percentage columns.
        header = header_texts[0] + " " + header_texts[1]
        bases = [basis for basis, pattern in _BASIS_PATTERNS.items() if pattern.search(header)]
        if len(bases) == 1:
            candidates[bases[0]] = [(header, headers[0] + headers[1], columns[1], bounds[1], 1)]
    recovered = []
    for basis in ("per_100g", "per_100ml", "per_serving"):
        if len(candidates.get(basis, [])) != 1:
            continue
        header, header_lines, column, (left, right), index = candidates[basis][0]
        text_rows = [header]
        evidence = [dict(header_lines[0], text=header)]
        start = max(0, int(first_row - y0 - labels[0][1]["processed_coordinates"]["height"] * .65))
        end = min(image.shape[0], int(max(_center(line) for _, line in labels) - y0 + 23))
        # Each strategy sees the same physical cells. Accept only values
        # corroborated by two readings, including their decimal punctuation.
        has_printed_units = any(
            _CELL_NUMBER.fullmatch(line["text"].strip()) and re.search(r"[a-z]", line["text"], re.I)
            for line in column
        )
        if has_printed_units:
            # A whitelist would erase printed units, including contradictory ones.
            numeric_reads = [column]
        else:
            numeric_reads = [column, *[
                read_column(original[start:end, left+1:right+2], (x0 + left + 1, y0 + start), method)
                for method in ("gray", "adaptive", "otsu")
            ], read_column(image[start:end, left+1:right+2], (x0 + left + 1, y0 + start), "clean")]
        for heading, label in labels:
            lh = label["processed_coordinates"]["height"]
            votes = {}
            for reading in numeric_reads:
                matches = [
                    line for line in reading
                    if abs(_center(line) - _center(label)) <= max(4, lh * .65)
                    and (line["ocr_confidence"] or 0) >= (75 if has_printed_units else 0)
                    and _CELL_NUMBER.fullmatch(line["text"].strip())
                ]
                if len(matches) == 1:
                    item = matches[0]
                    votes.setdefault(item["text"].strip(), []).append(item)
            verified = [
                items for items in votes.values()
                if len(items) >= (1 if has_printed_units else 2)
                and max(item["ocr_confidence"] or 0 for item in items) >= 60
            ]
            if len(verified) != 1:
                continue
            cell = max(verified[0], key=lambda line: line["ocr_confidence"])
            if "(" not in heading and index == 2 and not re.search(r"[a-z]", cell["text"], re.I):
                units = [
                    line["text"].strip() for line in columns[1]
                    if abs(_center(line) - _center(label)) <= max(4, lh * .65)
                    and (line["ocr_confidence"] or 0) >= 20
                    and re.fullmatch(r"g|mg|kcal|kJ", line["text"].strip(), re.I)
                ]
                if len(units) == 1:
                    # The parser has specific units for each known nutrient.
                    heading += f" ({units[0]})"
            row = f"{heading} {cell['text']}"
            text_rows.append(row)
            evidence.append(dict(label, text=row, ocr_confidence=min(label["ocr_confidence"] or 0, cell["ocr_confidence"])))
        text = "\n".join(text_rows)
        parsed = parse_label_text(text)
        if sum(field["value"] is not None for field in parsed["nutrients"].values()) >= 2:
            recovered.append((parsed, text, evidence))
    if recovered:
        primary, text, evidence = recovered[0]
        primary["nutrition_columns"] = [column for parsed, _, _ in recovered for column in parsed["nutrition_columns"]]
        return primary, text, evidence
    return None
