"""CalorieCLIP integration — direct calorie prediction from food images.

This module wraps the CalorieCLIP model (CLIP ViT-B/32 + regression head)
to provide direct calorie estimates without the depth → volume → weight chain.

The model is trained on Nutrition5k + Food-101 (13K images) and achieves:
- MAE: 51.4 calories
- 67.6% within ±50 cal
- 90.5% within ±100 cal

These are reported training results, not a local validation. Predictions are
disabled unless a compatible CalorieCLIP checkpoint is present and loads.

At inference: Image → CLIP encoder → regression head → calories (single float).
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from config import MODEL_DIR, settings
from device import preferred_device, run_with_cpu_fallback

log = logging.getLogger("nutriai.calorieclip")


class CalorieCLIPModel:
    """Singleton wrapper around CalorieCLIP for the pipeline."""

    def __init__(self) -> None:
        self._model = None
        self._device = "cpu"
        self.backend = "unloaded"
        self.version = "n/a"
        self._text_features = None

    @property
    def device(self) -> str | None:
        return self._device if self._model is not None else None

    def load(self) -> bool:
        """Load CalorieCLIP model. Returns True if loaded successfully."""
        if self._model is not None:
            return True

        checkpoint_path = Path(settings.calorieclip_checkpoint)
        if not checkpoint_path.is_file():
            log.info("No CalorieCLIP checkpoint at %s — calorie estimation disabled", checkpoint_path)
            return False

        try:
            import torch
            import open_clip

            self._device = preferred_device()

            # Load CLIP
            clip_model, _, preprocess = open_clip.create_model_and_transforms(
                "ViT-B-32", pretrained=None
            )

            # Load regression head
            from models.calorie_clip import RegressionHead

            head = RegressionHead(input_dim=512)

            # Load weights
            checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)

            if not isinstance(checkpoint, dict) or not {
                "clip_state",
                "regressor_state",
            } <= checkpoint.keys():
                raise ValueError("CalorieCLIP checkpoint is missing required model state")
            incompatibility = clip_model.load_state_dict(checkpoint["clip_state"], strict=False)
            if incompatibility.missing_keys or incompatibility.unexpected_keys:
                raise ValueError(
                    "CalorieCLIP encoder state is incompatible "
                    f"(missing={len(incompatibility.missing_keys)}, "
                    f"unexpected={len(incompatibility.unexpected_keys)})"
                )
            head.load_state_dict(checkpoint["regressor_state"], strict=True)

            clip_model.eval()
            head.eval()

            def move_to_cpu() -> None:
                clip_model.to("cpu")
                head.to("cpu")
                self._device = "cpu"

            def move_to_selected_device() -> None:
                clip_model.to(self._device)
                head.to(self._device)

            run_with_cpu_fallback(
                move_to_selected_device,
                device=self._device,
                move_to_cpu=move_to_cpu,
                model_name="CalorieCLIP",
            )

            self._model = {
                "clip": clip_model,
                "head": head,
                "preprocess": preprocess,
            }

            epoch = checkpoint.get("epoch", "?")
            mae = checkpoint.get("mae", "?")
            self.version = f"calorieclip-epoch{epoch}-mae{mae}"
            self.backend = "calorieclip"
            log.info(
                "CalorieCLIP loaded from %s (epoch=%s, mae=%s)",
                checkpoint_path,
                epoch,
                mae,
            )
            return True

        except Exception as exc:
            log.warning("CalorieCLIP failed to load (%s)", exc)
            self.backend = "unloaded"
            return False

    def predict(self, image: Image.Image) -> dict[str, Any]:
        """Predict calories from a food image.

        Returns dict with 'calories', 'latency_ms', and 'engine' keys.
        """
        if self._model is None:
            return {"calories": 0.0, "latency_ms": 0.0, "engine": "none"}

        import torch

        clip_model = self._model["clip"]
        head = self._model["head"]
        preprocess = self._model["preprocess"]

        t0 = time.perf_counter()
        def infer() -> float:
            tensor = preprocess(image.convert("RGB")).unsqueeze(0).to(self._device)
            with torch.inference_mode():
                features = clip_model.encode_image(tensor).float()
                return float(head(features).item())

        def move_to_cpu() -> None:
            clip_model.to("cpu")
            head.to("cpu")
            self._device = "cpu"

        calories = run_with_cpu_fallback(
            infer,
            device=self._device,
            move_to_cpu=move_to_cpu,
            model_name="CalorieCLIP",
        )
        latency_ms = (time.perf_counter() - t0) * 1000

        return {
            "calories": round(max(0.0, calories), 1),
            "latency_ms": round(latency_ms, 1),
            "engine": self.backend,
        }

    def verify_food(self, image: Image.Image) -> dict[str, Any]:
        """Semantic food/non-food verification using the already-loaded CLIP encoder."""
        if self._model is None:
            return {
                "ready": False,
                "is_food": None,
                "food_score": None,
                "margin": None,
            }

        import torch
        import open_clip

        clip_model = self._model["clip"]
        preprocess = self._model["preprocess"]

        prompts = (
            "a close-up photograph of edible prepared food on a plate",
            "a photograph of a person, animal, object, landscape, document, screen, or random noise",
        )
        try:
            def infer() -> tuple[float, float]:
                with torch.inference_mode():
                    image_features = clip_model.encode_image(
                        preprocess(image.convert("RGB")).unsqueeze(0).to(self._device)
                    )
                    image_features = image_features / image_features.norm(dim=-1, keepdim=True)
                    if self._text_features is None:
                        tokens = open_clip.tokenize(prompts).to(self._device)
                        text_features = clip_model.encode_text(tokens)
                        text_features = text_features / text_features.norm(dim=-1, keepdim=True)
                        self._text_features = text_features
                    similarities = (100.0 * image_features @ self._text_features.T).softmax(dim=-1)[0]
                    food_score = float(similarities[0].item())
                    margin = float((similarities[0] - similarities[1]).item())
                    return food_score, margin

            def move_to_cpu() -> None:
                clip_model.to("cpu")
                self._device = "cpu"

            food_score, margin = run_with_cpu_fallback(
                infer,
                device=self._device,
                move_to_cpu=move_to_cpu,
                model_name="CalorieCLIP semantic verification",
            )
            # Conservative: semantic agreement alone must be clearly food-like.
            is_food = food_score >= 0.50 and margin >= 0.05
            return {
                "ready": True,
                "is_food": bool(is_food),
                "food_score": round(food_score, 4),
                "margin": round(margin, 4),
            }
        except Exception as exc:
            log.warning("Food/non-food semantic verification failed (%s)", exc)
            return {
                "ready": False,
                "is_food": None,
                "food_score": None,
                "margin": None,
            }

    def predict_batch(self, images: list[Image.Image]) -> list[dict[str, Any]]:
        """Predict calories for a batch of images."""
        if self._model is None or not images:
            return [{"calories": 0.0, "latency_ms": 0.0, "engine": "none"} for _ in images]

        import torch

        clip_model = self._model["clip"]
        head = self._model["head"]
        preprocess = self._model["preprocess"]

        t0 = time.perf_counter()
        def infer() -> list[float]:
            tensors = torch.stack([preprocess(img.convert("RGB")) for img in images]).to(self._device)
            with torch.inference_mode():
                features = clip_model.encode_image(tensors).float()
                return head(features).squeeze(-1).cpu().tolist()

        def move_to_cpu() -> None:
            clip_model.to("cpu")
            head.to("cpu")
            self._device = "cpu"

        calories = run_with_cpu_fallback(
            infer,
            device=self._device,
            move_to_cpu=move_to_cpu,
            model_name="CalorieCLIP",
        )
        latency_ms = (time.perf_counter() - t0) * 1000

        per_image_ms = latency_ms / len(images)
        return [
            {
                "calories": round(max(0.0, cal), 1),
                "latency_ms": round(per_image_ms, 1),
                "engine": self.backend,
            }
            for cal in calories
        ]


# Module-level singleton
calorieclip = CalorieCLIPModel()
