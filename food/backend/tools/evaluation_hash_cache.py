"""Cache image hashes for the two audited classifier corpora."""

import hashlib
import inspect
import json
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
import classify

CACHE = BACKEND / "data/training/indian_food_expanded/evaluation-hashes.json"


def algorithm():
    return hashlib.sha256(inspect.getsource(classify._difference_hash).encode()).hexdigest()


def metadata(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def cached_hash_function():
    if not CACHE.exists():
        return classify._difference_hash
    payload = json.loads(CACHE.read_text(encoding="utf-8"))
    if payload["algorithm"] != algorithm():
        return classify._difference_hash
    rows = payload["images"]

    def image_hash(path):
        entry = rows.get(str(path.absolute()))
        if entry and tuple(entry[:2]) == metadata(path):
            return entry[2]
        return classify._difference_hash(path)

    return image_hash


def build():
    import psutil

    if sys.platform == "win32":
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    images = {}
    for name in ("huggingface", "huggingface_expanded"):
        samples, _ = classify._discover_dataset(BACKEND / "data/raw" / name)
        for path, _ in samples:
            try:
                initial = metadata(path)
                value = classify._difference_hash(path)
                if initial == metadata(path):
                    images[str(path)] = (*initial, value)
            except (OSError, ValueError):
                continue
    temporary = CACHE.with_suffix(".tmp")
    temporary.write_text(json.dumps({"algorithm": algorithm(), "images": images}), encoding="utf-8")
    temporary.replace(CACHE)
    print(f"Cached {len(images)} image hashes.")


if __name__ == "__main__":
    build()
