"""CPU text-line recognition for the pinned English PP-OCRv5 mobile export."""

import logging
import os
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import monotonic

import cv2
import numpy as np

from app.services.ppocr_assets import RECOGNIZER, RUNTIME, verify_asset

_, MODEL_REVISION, _MODEL_DIR, MODEL_FILES = RECOGNIZER
HEIGHT = 48
MAX_WIDTH = 3200
BATCH_SIZE = 12
_DEFAULT_DIRECTORY = RUNTIME / _MODEL_DIR
_SESSION_LOCK = Lock()
_LOG = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _load_model(directory):
    if not (directory / "inference.onnx").is_file():
        return None
    try:
        return PPOCRRecognizer(directory)
    except Exception as exc:  # noqa: BLE001 - keep the local Tesseract pipeline available.
        _LOG.warning("PP-OCRv5 local session could not initialize: %s", exc)
        return None


def local_recognizer():
    directory = Path(os.environ.get("LABELLENS_PPOCR_MODEL_DIR") or _DEFAULT_DIRECTORY).resolve()
    with _SESSION_LOCK:
        return _load_model(directory)


def decode_ctc(scores, alphabet):
    """Collapse repeated CTC IDs before removing blanks."""
    labels = scores.argmax(axis=1)
    kept = np.r_[True, labels[1:] != labels[:-1]] & (labels != 0)
    if not np.any(kept):
        return "", 0.
    return "".join(alphabet[index] for index in labels[kept]).strip(), float(scores.max(axis=1)[kept].mean() * 100)


class PPOCRRecognizer:
    def __init__(self, directory):
        import onnxruntime as ort
        import yaml

        directory = Path(directory)
        for filename, expected in MODEL_FILES.items():
            verify_asset(directory / filename, expected)
        config = yaml.safe_load((directory / "inference.yml").read_text(encoding="utf-8"))
        self.alphabet = ("", *config["PostProcess"]["character_dict"], " ")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        self.session = ort.InferenceSession(
            str(directory / "inference.onnx"), options, providers=["CPUExecutionProvider"],
        )
        self.input_name = self.session.get_inputs()[0].name
        if self.session.get_inputs()[0].shape[1:3] != [3, HEIGHT] or self.session.get_outputs()[0].shape[-1] != len(self.alphabet):
            raise ValueError("PP-OCRv5 model and character dictionary do not agree")

    def read(self, crops, *, deadline=float("inf")):
        """Recognize grayscale source crops, grouped by padded width."""
        groups = defaultdict(list)
        for key, crop in crops.items():
            if crop is None or crop.ndim != 2 or min(crop.shape) < 3:
                continue
            width = max(1, int(np.ceil(HEIGHT * crop.shape[1] / crop.shape[0])))
            if width <= MAX_WIDTH:
                padded = max(160, ((width + 63) // 64) * 64)
                groups[padded].append((key, crop, width))
        result = {}
        for padded, group in groups.items():
            batch_size = min(BATCH_SIZE, max(1, 4800 // padded))
            for start in range(0, len(group), batch_size):
                if monotonic() >= deadline:
                    return result
                entries = group[start:start+batch_size]
                batch = np.zeros((len(entries), 3, HEIGHT, padded), dtype=np.float32)
                for index, (_, pixels, width) in enumerate(entries):
                    scaled = cv2.resize(pixels, (width, HEIGHT), interpolation=cv2.INTER_LINEAR)
                    batch[index, :, :, :width] = scaled.astype(np.float32) / 127.5 - 1
                scores = self.session.run(None, {self.input_name: batch})[0]
                for (key, _, _), sample in zip(entries, scores, strict=True):
                    text, confidence = decode_ctc(sample, self.alphabet)
                    if text:
                        result[key] = text, confidence
        return result
