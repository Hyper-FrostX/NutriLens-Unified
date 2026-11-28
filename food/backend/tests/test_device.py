from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from device import preferred_device, run_with_cpu_fallback  # noqa: E402


class TestDeviceFallback(unittest.TestCase):
    def test_cuda_oom_retries_operation_on_cpu(self):
        state = {"device": "cuda"}
        attempts = []

        def operation():
            attempts.append(state["device"])
            if state["device"] == "cuda":
                raise RuntimeError("CUDA out of memory")
            return "ok"

        def move_to_cpu():
            state["device"] = "cpu"

        result = run_with_cpu_fallback(
            operation,
            device="cuda",
            move_to_cpu=move_to_cpu,
            model_name="test model",
        )

        self.assertEqual(result, "ok")
        self.assertEqual(attempts, ["cuda", "cpu"])

    def test_non_oom_errors_are_not_hidden_by_cpu_retry(self):
        moved = []

        with self.assertRaisesRegex(ValueError, "bad model"):
            run_with_cpu_fallback(
                lambda: (_ for _ in ()).throw(ValueError("bad model")),
                device="cuda",
                move_to_cpu=lambda: moved.append(True),
                model_name="test model",
            )

        self.assertEqual(moved, [])

    def test_explicit_cpu_device_stays_cpu(self):
        with patch.dict(sys.modules, {"torch": None}):
            self.assertEqual(preferred_device(), "cpu")


if __name__ == "__main__":
    unittest.main()
