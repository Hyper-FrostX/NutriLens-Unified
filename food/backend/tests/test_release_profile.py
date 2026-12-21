"""Explicit, hash-checked selection of the experimental detector profile."""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import start_release  # noqa: E402


class TestExperimentalReleaseProfile(unittest.TestCase):
    def _models(self, root: Path):
        paths = {}
        for role in ("original-classifier", "expanded-classifier", "generic-detector", "food-region-detector"):
            path = root / f"{role}.pt"
            path.write_bytes(b"test checkpoint placeholder")
            paths[role] = path
        return paths

    def test_pilot_profile_requires_matching_checkpoint_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pilot = root / "pilot.pt"
            pilot.write_bytes(b"experimental detector")
            expected = hashlib.sha256(pilot.read_bytes()).hexdigest()
            models = self._models(root)
            with patch.object(start_release, "verify", return_value=models), patch.dict(os.environ, {}, clear=True):
                start_release.configure(
                    "pilot-experimental", "cpu", root / "state",
                    detector_weights=pilot, detector_sha256=expected,
                )
                self.assertEqual(__import__("os").environ["YOLO_WEIGHTS"], str(pilot.resolve()))
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    start_release.configure(
                        "pilot-experimental", "cpu", root / "state-bad",
                        detector_weights=pilot, detector_sha256="0" * 64,
                    )

    def test_pilot_profile_requires_explicit_hash_and_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            models = self._models(root)
            with patch.object(start_release, "verify", return_value=models), patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(ValueError, "requires detector weights"):
                    start_release.configure("pilot-experimental", "cpu", root / "state")


if __name__ == "__main__":
    unittest.main()
