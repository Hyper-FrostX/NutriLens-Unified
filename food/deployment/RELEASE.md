# NutriAI project review release

Unzip `nutriai-source.zip` into a writable directory. Keep `nutriai-inference-private.zip` alongside it. Run the commands below from the extracted source directory. Installation requires network access for Python packages. Startup, uploads, inference and nutrition lookup use local assets after setup. Node.js and a separate database server are optional for development and unnecessary for this release.

## Windows x64

Install 64-bit CPython 3.14 with the Windows `py` launcher and open PowerShell.

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1 -Device cpu
.\.venv-release\Scripts\python.exe backend/tools/verify_model_integrity.py --install ..\nutriai-inference-private.zip
powershell -ExecutionPolicy Bypass -File .\start_windows.ps1 --normal-state --device cpu
```

For a fresh installation with a compatible NVIDIA driver, use `-Device cuda` for setup and startup. Keep the original development environment by supplying it to the startup script with `-Python .\backend\venv\Scripts\python.exe` from the development workspace. The model installer checks bytes and SHA-256 for all four weights and installs under `backend/models/release`. An existing installation is verified in place.

## Apple Silicon macOS

Use macOS 14 or later and native arm64 CPython 3.14. The launcher selects Metal MPS when PyTorch exposes it and otherwise selects CPU. Use `--device cpu` if the Mac needs an explicit fallback. The pinned wheels and startup scripts were prepared for Apple Silicon. Run the walkthrough on the actual MacBook before the review. Intel Mac support remains open.

```bash
bash setup_macos.sh
.venv-release/bin/python backend/tools/verify_model_integrity.py --install ../nutriai-inference-private.zip
bash start_macos.sh --normal-state --device auto
```

## Startup and rollback

Open `http://127.0.0.1:8000`. The startup verifier checks the bundled weights and web assets before serving the application. `http://127.0.0.1:8000/api/health` identifies the loaded models and inference device. The app binds to loopback and stores its database, uploads and generated session key in `release-state/`.

| Profile | Classifier | Food-region detection |
| --- | --- | --- |
| `default` / `expanded` | 36-class MobileNetV3-Large, calibrated epoch 9 EMA | Dedicated single-class YOLOv8n and plate segmenter |
| `original` | 17-class MobileNetV3-Large | Dedicated single-class YOLOv8n and plate segmenter |
| `rollback` | 17-class MobileNetV3-Large | Generic YOLOv8n and plate segmenter |

If needed, stop the current application with Ctrl+C and append `-Profile original` or `-Profile rollback` on Windows, or `--profile original` or `--profile rollback` on macOS. You can switch also to the explicit CPU device without changing the weights. For a port collision use `-Port 8001` on Windows or `--port 8001` on macOS and open that loopback port.

The portable app uses the shape-based portion estimate and bundled nutrition references. The optional MiDaS, CalorieCLIP, OpenCLIP and segmentation checkpoints remain in development and require their original runtime configuration.

## Demonstration walkthrough

1. Privately extract `nutriai-benchmark-private.zip`. Upload `idli.jpg`, choose **Analyze one dish**, and verify the review shows one Idli row. Enter the visible piece count or accept the reference portion, then open the nutrition results. This mode identifies the dish from the whole photo and uses no localized overlay.
2. Upload `jalebi.jpg` in one-dish mode. In its results, edit the portion to 30 g. The bundled reference yields 99 kcal, 0.8 g protein, 15.0 g carbohydrates and 4.1 g fat. Image-derived portion uncertainty is removed when you supply grams.
3. Upload `mixed-26.jpg` using **Analyze a mixed plate**. Explain that the boxes and labels are suggestions. Remove a row that is absent, rename a misclassified row, and add a missed dish as needed. Enter the known plate diameter when available. Show the updated totals.
4. Upload `pasta.jpg` or `checkerboard.jpg` in one-dish mode. The benchmark returned no supported single dish. Use **Enter meal manually** for a food the system could not identify. Mixed mode can still propose regions for unsupported food and structured non-food images.

Calorie and macro estimates vary with recipes and portions. A reference serving is one documented recipe or product, and a photo-based portion range is a heuristic. Nutrition remains estimated after a weight or count is supplied.

The [model manifest](models.json) records architectures, class order and hashes. The [asset notices](LICENSE-NOTICES.md) list the remaining public distribution checks. The Git working tree can be used to rebuild the private archives with `python deployment/build_release.py`. Measurements are recorded separately from the source and training state.

## Continue training after the review

Use the original development workspace and its existing CUDA environment. Keep `epoch-10.resume.pt` and `epoch-10.resume.rng.pt` together, and use a separate output directory and new checkpoint path. The exact command, frozen class order and split paths are in [Training log](../TRAINING_LOG.md#review-run-capped-at-epoch-10). Evaluate any later checkpoint before switching the release profile.
