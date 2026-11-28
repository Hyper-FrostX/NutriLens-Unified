"""Shared image I/O and colour-space helpers used by stages 1–4.

Kept in one small module so `detection.py`, `depth.py` and `classify.py` don't
have to import each other just to convert a colour space.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError

from config import settings

# Keep upload decoding independent of optional model libraries which patch PIL.
_open_image = Image.open

try:
    from pillow_heif import register_heif_opener
except ImportError:
    pass
else:
    register_heif_opener()


class InvalidImageError(ValueError):
    """Raised for corrupt files or non-image uploads (design.md §12.2)."""


@dataclass(frozen=True)
class PreparedImage:
    image: Image.Image
    rgb: np.ndarray  # float32 HxWx3 in [0, 1]
    lab: np.ndarray  # float32 HxWx3, L in [0, 100]
    original_size: tuple[int, int]

    @property
    def height(self) -> int:
        return int(self.rgb.shape[0])

    @property
    def width(self) -> int:
        return int(self.rgb.shape[1])


def read_image(payload: bytes) -> Image.Image:
    """Decode an upload, honouring EXIF rotation. Validates real image content."""
    if not payload:
        raise InvalidImageError("The uploaded file is empty.")
    try:
        image = _open_image(io.BytesIO(payload))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise InvalidImageError("That file isn't a readable image.") from exc
    image = ImageOps.exif_transpose(image)
    if image.mode != "RGB":
        image = image.convert("RGB")
    if min(image.size) < 48:
        raise InvalidImageError("That image is too small to analyse.")
    return image


def resize_max(image: Image.Image, max_dim: int | None = None) -> Image.Image:
    """Cap the longest edge so a huge photo can't stall the pipeline (§12.1)."""
    limit = max_dim or settings.max_image_dimension
    longest = max(image.size)
    if longest <= limit:
        return image
    scale = limit / float(longest)
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    return image.resize(size, Image.LANCZOS)


def autocorrect(image: Image.Image) -> Image.Image:
    """Light brightness/contrast normalisation (design.md §7.1)."""
    corrected = ImageOps.autocontrast(image, cutoff=1)
    return ImageEnhance.Color(corrected).enhance(1.04)


def to_array(image: Image.Image) -> np.ndarray:
    return np.asarray(image, dtype=np.float32) / 255.0


_SRGB_TO_XYZ = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ],
    dtype=np.float32,
)
_D65_WHITE = np.array([0.95047, 1.00000, 1.08883], dtype=np.float32)


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0–1) to CIE L*a*b*. Vectorised, no external CV dependency."""
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    xyz = linear @ _SRGB_TO_XYZ.T
    scaled = xyz / _D65_WHITE
    epsilon = 216.0 / 24389.0
    kappa = 24389.0 / 27.0
    f = np.where(scaled > epsilon, np.cbrt(scaled), (kappa * scaled + 16.0) / 116.0)
    lab = np.empty_like(f)
    lab[..., 0] = 116.0 * f[..., 1] - 16.0
    lab[..., 1] = 500.0 * (f[..., 0] - f[..., 1])
    lab[..., 2] = 200.0 * (f[..., 1] - f[..., 2])
    return lab.astype(np.float32)


def chroma(lab: np.ndarray) -> np.ndarray:
    return np.sqrt(lab[..., 1] ** 2 + lab[..., 2] ** 2).astype(np.float32)


def hue_degrees(lab: np.ndarray) -> np.ndarray:
    return (np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360.0).astype(np.float32)


def prepare(image: Image.Image, *, work_dim: int = 640) -> PreparedImage:
    original_size = image.size
    working = autocorrect(resize_max(image, work_dim))
    rgb = to_array(working)
    return PreparedImage(image=working, rgb=rgb, lab=rgb_to_lab(rgb), original_size=original_size)


def crop_box(image: Image.Image, box: tuple[int, int, int, int], pad: float = 0.06) -> Image.Image:
    """Crop `(x, y, w, h)` with a little context padding, clamped to bounds."""
    x, y, w, h = box
    px, py = int(w * pad), int(h * pad)
    left = max(0, x - px)
    top = max(0, y - py)
    right = min(image.width, x + w + px)
    bottom = min(image.height, y + h + py)
    if right <= left or bottom <= top:
        return image.copy()
    return image.crop((left, top, right, bottom))


def texture_energy(lab_l: np.ndarray) -> float:
    """Mean absolute Laplacian response — a cheap "how busy is this patch" score."""
    if lab_l.size < 9:
        return 0.0
    kernel_v = np.abs(np.diff(lab_l, axis=0)).mean() if lab_l.shape[0] > 1 else 0.0
    kernel_h = np.abs(np.diff(lab_l, axis=1)).mean() if lab_l.shape[1] > 1 else 0.0
    return float((kernel_v + kernel_h) / 2.0)


def assess_image_quality(image: Image.Image) -> dict[str, float | bool]:
    """Return deterministic upload quality signals without rejecting real food."""
    rgb = to_array(resize_max(image, 640))
    grayscale = (
        0.299 * rgb[..., 0]
        + 0.587 * rgb[..., 1]
        + 0.114 * rgb[..., 2]
    )
    laplacian = (
        np.abs(grayscale[1:-1, 2:] - 2.0 * grayscale[1:-1, 1:-1] + grayscale[1:-1, :-2]).mean()
        if grayscale.shape[0] > 2 and grayscale.shape[1] > 2
        else 0.0
    ) + (
        np.abs(grayscale[2:, 1:-1] - 2.0 * grayscale[1:-1, 1:-1] + grayscale[:-2, 1:-1]).mean()
        if grayscale.shape[0] > 2 and grayscale.shape[1] > 2
        else 0.0
    )
    luminance = float(grayscale.mean())
    chroma_std = float(np.std(rgb.std(axis=2)))
    hist = np.histogram((grayscale * 255.0).astype(np.uint8), bins=64, range=(0, 256))[0]
    probabilities = hist / max(1, hist.sum())
    entropy = float(-sum(float(p) * math.log2(float(p)) for p in probabilities if p > 0))
    uniform = entropy < 2.5 and float(np.std(grayscale)) < 0.025
    low_detail = laplacian < 0.008 or entropy < 3.0
    overexposed = float(np.mean(grayscale > 0.985)) > 0.75
    underexposed = float(np.mean(grayscale < 0.015)) > 0.75
    return {
        "width": float(image.width),
        "height": float(image.height),
        "luminance": round(luminance, 4),
        "luma_std": round(float(grayscale.std()), 4),
        "chroma_std": round(chroma_std, 4),
        "laplacian_energy": round(float(laplacian), 6),
        "entropy": round(entropy, 4),
        "uniform": bool(uniform),
        "low_detail": bool(low_detail),
        "overexposed": bool(overexposed),
        "underexposed": bool(underexposed),
    }


def encode_jpeg(image: Image.Image, quality: int = 86, max_dim: int | None = None) -> bytes:
    buffer = io.BytesIO()
    out = resize_max(image, max_dim) if max_dim else image
    out.save(buffer, format="JPEG", quality=quality, optimize=True)
    return buffer.getvalue()
