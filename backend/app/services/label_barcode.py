"""Offline retail barcode evidence from an EXIF-oriented package photo."""

import zxingcpp
from PIL import Image

from app.schemas.catalog import canonical_gtin

_RETAIL_FORMATS = (zxingcpp.EAN13, zxingcpp.EAN8, zxingcpp.UPCA, zxingcpp.UPCE)


def read_retail_barcodes(image: Image.Image) -> list[dict]:
    sample = image.copy()
    sample.thumbnail((3200, 3200), Image.Resampling.LANCZOS)
    decoded = zxingcpp.read_barcodes(sample, formats=_RETAIL_FORMATS)
    if not decoded and max(sample.size) <= 1600:
        # Narrow barcode modules can occupy barely one pixel in small label
        # photos. Give the decoder a second, bounded sampling grid.
        sample = sample.convert("L").resize((sample.width * 2, sample.height * 2), Image.Resampling.LANCZOS)
        decoded = zxingcpp.read_barcodes(sample, formats=_RETAIL_FORMATS)
    scale_x, scale_y = image.width / sample.width, image.height / sample.height
    found = []
    for result in decoded:
        text = result.text
        gtin = canonical_gtin(text)
        if not result.valid or not gtin:
            continue
        position = result.position
        corners = (position.top_left, position.top_right, position.bottom_left, position.bottom_right)
        xs = [round(point.x * scale_x) for point in corners]
        ys = [round(point.y * scale_y) for point in corners]
        found.append({
            "value": text,
            "gtin": gtin,
            "printed_value": (result.extra or {}).get("UPCE", text),
            "format": str(result.format),
            "source_coordinates": {
                "x": min(xs), "y": min(ys), "width": max(xs) - min(xs), "height": max(ys) - min(ys),
                "coordinate_space": "exif_oriented_original_pixels",
            },
        })
    return found
