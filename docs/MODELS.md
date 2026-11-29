# Food Scan models

The private inference ZIP and `food/deployment/models.json` are the matching NutriAI release. The manifest pins the file digest, size, architecture and ordered classes for each model. The expanded classifier holds the original preprocessing and calibration metadata in its checkpoint, including the fitted temperature and unknown-food threshold. The verified release measures 92.49% held-out top-1, 98.31% top-3, and 90.45% macro-F1 on its own 2,662-image split. See [upstream measured results](../food/deployment/UPSTREAM-VERIFICATION.md).

| Profile | Classifier | Detector |
| --- | --- | --- |
| `default` or `expanded` | 36-class MobileNetV3-Large, epoch 9 EMA | Dedicated YOLOv8n food-region detector |
| `original` | Original 17-class MobileNetV3-Large | Dedicated YOLOv8n food-region detector |
| `rollback` | Original 17-class MobileNetV3-Large | Generic YOLOv8n |

Every launch verifies all four SHA-256 digests before importing the model runtime. Switch profiles with `--profile rollback` or `FOOD_MODEL_PROFILE=rollback`. The endpoint `/api/food/health` reports the active architecture, version, class order, calibration state and device.

## Install or verify

The checkout includes `release/nutriai-inference-private.zip` as one ordinary Git asset. The setup scripts verify its SHA-256, check the embedded manifest against `food/deployment/models.json`, and verify each weight before installing into `food/backend/models/release/`. A valid installation is reused. A missing or corrupted installation is repaired from the verified bundle. To run this model-only step explicitly:

```powershell
py -3.14 food/backend/tools/verify_model_integrity.py --install-bundled
```

On macOS use `python3.14` in place of `py -3.14`. Omit `--install-bundled` to check files already on disk. To use another local copy of the matching archive, use `--install PATH`. That path validates the embedded manifest and per-model hashes.

## Replace a future model

1. Train and evaluate in the original NutriAI development project following its training log. Preserve the existing epoch-10 checkpoint and adjacent RNG sidecar. Export the inference checkpoint with its architecture, class order, resolution, normalization, calibration, and version metadata using the existing development export.
2. In a new directory, stage the exported inference-only file alongside the retained rollback files. Prepare a manifest with the same four role keys and the replacement file’s measured byte count, SHA-256, and metadata. Update the food composition mappings if the label set changes.
3. Verify that directory against the new manifest with `verify_model_integrity.py --model-dir PATH --manifest PATH`. Set `FOOD_MODEL_DIR` and `FOOD_MODEL_MANIFEST` in the root `.env` to switch atomically at the next launch. File paths can be relative to the application root.
4. Check `/api/food/health` and run the offline benchmark on the selected device. Keep the previous manifest and asset directory for rollback. Revert the two environment variables to restore the shipped bundle.

Training data and resume weights live in the development project. The review bundle contains inference weights only. [Training provenance](../food/TRAINING_LOG.md)
