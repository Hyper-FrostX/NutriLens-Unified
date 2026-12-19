"""Recognize physical table cells with English PP-OCRv5."""

from collections import defaultdict
from time import monotonic

import numpy as np

from app.services.label_parser import _basis_matches
from app.services.nutrition_table_ocr import _CELL_NUMBER, _paired_energy
from app.services.ruled_panel_ocr import (
    _cell_glyphs,
    _hybrid_label,
    _render_cell,
    prepare_cell,
    read_cell_strip,
)


def _text_lines(pixels):
    if pixels is None:
        return []
    ink = np.count_nonzero(pixels < 175, axis=1)
    occupied = np.flatnonzero(ink >= max(2, pixels.shape[1] * .02))
    bands = np.split(occupied, np.flatnonzero(np.diff(occupied) > 4) + 1)
    tall = [band for band in bands if len(band) >= 7]
    if len(tall) < 2 or len(tall) != len([band for band in bands if len(band) >= 3]):
        return [pixels]
    return [pixels[max(0, band[0]-3):min(len(pixels), band[-1]+4)] for band in tall]


def read_model_cells(columns, model, wants_cell, *, deadline=float("inf"), heading_glyphs=None):
    """Return independent raw and illumination-normalized reads per cell."""
    crops = {}
    for column_id, column in enumerate(columns):
        if monotonic() >= deadline:
            break
        for row, (pixels, _) in column.items():
            if monotonic() >= deadline:
                break
            if not wants_cell(column_id, row):
                continue
            crops[column_id, row, 0, 0] = pixels
            prepared = (_render_cell(heading_glyphs.get(row), True)
                        if column_id == 0 and heading_glyphs is not None else prepare_cell(pixels, True))
            for index, line in enumerate(_text_lines(prepared)):
                crops[column_id, row, 1, index] = line
    recognized = model.read(crops, deadline=deadline)
    by_cell = defaultdict(list)
    for (column_id, row, variant, _), (text, confidence) in sorted(recognized.items()):
        by_cell[column_id, row, variant].append((text, confidence))
    result = [[{}, {}] for _ in columns]
    for (column_id, row, variant), lines in by_cell.items():
        texts = [text for text, _ in lines]
        as_energy = " / ".join(texts)
        text = as_energy if _paired_energy(as_energy) else " ".join(texts)
        if not _basis_matches(text) and len(lines) > 1:
            quantities = [text for text in texts if _CELL_NUMBER.fullmatch(text)]
            if quantities and not _paired_energy(text):
                # A different physical line in the same cell is not part of
                # the amount, unless both are complementary energy units.
                continue
        result[column_id][variant][row] = text, min(confidence for _, confidence in lines)
    return result


def read_hybrid_columns(columns, recognize, model, *, deadline=float("inf")):
    """Read amounts with PP-OCRv5 and corroborate headings with Tesseract."""
    reads = read_model_cells(columns, model, lambda column, row: column > 0, deadline=deadline)
    heading_glyphs = {}
    for row, (pixels, _) in columns[0].items():
        if monotonic() >= deadline:
            break
        heading_glyphs[row] = _cell_glyphs(pixels)
    reads[0] = [read_cell_strip(columns[0], contrast, recognize, glyphs=heading_glyphs, deadline=deadline)
                for contrast in (True, False)]

    def needs_second_read(column, row):
        return column == 0 and not any(row in view and _hybrid_label([view[row]]) for view in reads[0])

    supplemental = read_model_cells(columns, model, needs_second_read, deadline=deadline, heading_glyphs=heading_glyphs)
    return [first + second for first, second in zip(reads, supplemental, strict=True)]

