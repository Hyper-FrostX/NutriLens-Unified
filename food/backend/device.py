"""Shared PyTorch device selection and CUDA failure handling."""

from __future__ import annotations

import logging
import os
from typing import Any, Callable, TypeVar

log = logging.getLogger("nutriai.device")
T = TypeVar("T")


def preferred_device() -> str:
    """Choose the requested available accelerator, with a CPU escape hatch."""
    requested = os.getenv("NUTRIAI_DEVICE", "auto").strip().lower()
    if requested == "cpu":
        return "cpu"
    try:
        import torch
    except (ImportError, OSError):
        return "cpu"
    try:
        if requested in ("auto", "cuda") and torch.cuda.is_available():
            return "cuda"
        mps = getattr(torch.backends, "mps", None)
        if requested in ("auto", "mps") and mps is not None and mps.is_available():
            return "mps"
        return "cpu"
    except Exception as exc:
        log.warning("CUDA availability check failed (%s) — using CPU", exc)
        return "cpu"


def is_cuda_oom(error: BaseException) -> bool:
    """Recognize PyTorch CUDA OOMs without requiring CUDA to be installed."""
    message = str(error).lower()
    if "cuda" not in message or "out of memory" not in message:
        return False
    try:
        import torch

        return isinstance(error, torch.cuda.OutOfMemoryError) or "out of memory" in message
    except (ImportError, AttributeError):
        return True


def release_cuda_memory() -> None:
    """Release cached CUDA blocks after an OOM; never masks the original error."""
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except (ImportError, RuntimeError) as exc:
        log.debug("CUDA cache cleanup unavailable (%s)", exc)


def run_with_cpu_fallback(
    operation: Callable[[], T],
    *,
    device: str,
    move_to_cpu: Callable[[], None],
    model_name: str,
) -> T:
    """Retry one failed CUDA inference on CPU after an actual CUDA OOM."""
    try:
        return operation()
    except Exception as exc:
        message = str(exc).lower()
        mps_error = device == "mps" and isinstance(exc, (RuntimeError, NotImplementedError)) and (
            "mps" in message or "metal" in message
        )
        if not (mps_error or device == "cuda" and is_cuda_oom(exc)):
            raise
        log.warning("%s failed on %s (%s); retrying on CPU", model_name, device, exc)
        if device == "cuda":
            release_cuda_memory()
        move_to_cpu()
        return operation()


def runtime_status() -> dict[str, Any]:
    """Small, safe-to-expose summary of this process's torch/CUDA runtime."""
    try:
        import torch
    except (ImportError, OSError):
        return {"torch_available": False, "device": "cpu", "cuda_available": False}

    try:
        selected = preferred_device()
        available = selected == "cuda"
        status: dict[str, Any] = {
            "torch_available": True,
            "torch_version": torch.__version__,
            "device": "cuda:0" if available else selected,
            "cuda_available": available,
        }
        if available:
            properties = torch.cuda.get_device_properties(0)
            free_bytes, total_bytes = torch.cuda.mem_get_info(0)
            status.update(
                gpu=properties.name,
                cuda_version=torch.version.cuda,
                memory_total_bytes=int(total_bytes),
                memory_free_bytes=int(free_bytes),
                memory_allocated_bytes=int(torch.cuda.memory_allocated(0)),
            )
        return status
    except Exception as exc:
        log.warning("Could not inspect CUDA runtime (%s)", exc)
        return {
            "torch_available": True,
            "torch_version": torch.__version__,
            "device": "cpu",
            "cuda_available": False,
            "error": str(exc),
        }
