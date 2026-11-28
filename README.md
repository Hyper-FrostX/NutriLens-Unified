# LabelLens

LabelLens combines meal-photo nutrition estimation and packaged-food label analysis in one local application. It opens directly to **Food Scan**. **Label Scanning** uses the same header and theme. Switching tabs retains the current image, review, or result in each workflow.

| Module | Workflow |
| --- | --- |
| Food Scan | Upload a dish or mixed plate. Confirm the proposed foods, then edit grams or piece counts to estimate calories and macros. |
| Label Scanning | Upload a packaged-food label, review local OCR, then inspect nutrition flags, ingredients, additives, allergen declarations, FSSAI checks, and the rule-based report. Sign in to save label history and preferences. |

## Windows 11

Install 64-bit Python 3.14, Node.js 24 LTS, and Tesseract with English language data. LabelLens detects Tesseract on PATH or at the standard Windows installation path. For a custom installation, set `TESSERACT_CMD` in the project’s `.env`.

Place `nutriai-inference-private.zip` in `release/` beside the extracted source. In PowerShell at the project root, run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_windows.ps1 -Torch cpu
powershell -NoProfile -ExecutionPolicy Bypass -File .\start_windows.ps1
```

If you have a supported NVIDIA driver and want the CUDA wheel, use `-Torch cuda` during setup. Setup installs the selected PyTorch wheel in this project’s isolated Food Scan environment. Use `--device cpu` with the startup script to use CPU inference, including with the CUDA wheel installed.

## Apple Silicon macOS

Install native arm64 Python 3.14, Node.js 24 LTS, and Tesseract with English language data. On a machine with Homebrew, `brew install python@3.14 node@24 tesseract` supplies the prerequisites. Ensure `python3.14`, `node`, `npm`, and `tesseract` are on PATH before setup. Place the inference archive in `release/`.

```bash
bash setup_macos.sh
bash start_macos.sh
```

The Food Scan runtime selects an available CUDA or MPS device where supported and falls back to CPU. Use `bash start_macos.sh --device cpu` to force CPU. The Windows verification report records the hardware actually tested.

## Run the review

Open `http://127.0.0.1:8000` when the terminal prints `LabelLens is ready at http://127.0.0.1:8000`. The launcher checks the homepage before printing this line. Press Ctrl+C in the startup terminal to stop both services. [Review walkthrough](docs/REVIEW.md)

The scripts create two project-local Python environments under `.runtime/`, install Vite dependencies under `frontend/node_modules/`, build the frontend, and verify all four model files. Download caches and temporary files stay under the project. After setup, Food Scan uses the packaged models and nutrition references offline. OCR and deterministic label reports also work locally with Tesseract installed.

## Model installation

Use the matching private inference archive obtained through authorized project access. The setup scripts install it into `food/backend/models/release/` and verify the four file hashes against the model manifest. The same verification runs on startup. [Model manifest](food/deployment/models.json) · [Manual verification and rollback](docs/MODELS.md)

## Configuration and databases

Optional settings belong in a root `.env` based on `.env.example`. CLI flags such as `--device`, `--profile`, and `--port` override their environment defaults. `LABELLENS_STATE_DIR` defaults to `.state/`.

- **Food Scan** uses its own SQLite database and upload directory. The Food Scan meal journal and accounts retain their upstream behavior.
- **Label Scanning** uses its own SQLite database for the portable default. The application applies the existing five Alembic migrations and idempotently seeds the ingredient knowledge base on startup. To use PostgreSQL, create an empty database and role with schema permissions, then set `LABEL_DATABASE_URL` to a `postgresql+psycopg://` connection URL. Percent-encode password characters when needed. Backup and use your own dedicated database if connecting an existing installation.
- **Grounded Q&A** can answer from the current rule-based report. To enable the optional hosted Gemini path, set `AI_PROVIDER=gemini`, `AI_API_KEY`, and an enabled `AI_MODEL`. Image extraction may send the uploaded label to Gemini when enabled, as disclosed in the UI. Set `DISABLE_GEMINI_VISION=true` if you want the provider for Q&A while keeping OCR local.

## Project layout

| Location | Responsibility |
| --- | --- |
| `frontend/` | Vite build and the React label workspace |
| `food/frontend/` | NutriAI shell, food views, styles, and demo images |
| `backend/` | Original LabelLens FastAPI app, rules, evidence, models, and migrations |
| `food/backend/` | NutriAI FastAPI app and pinned release inference dependencies |
| `runtime/` | Application setup, launch, and API gateway |
| `food/deployment/models.json` | Versioned checkpoint integrity and class mapping |
| `tests/` | Unified HTTP and Chrome regression tests |

The gateway serves the built frontend at `/`, mounts LabelLens at `/api/label`, and forwards `/api/food` and food media to one loopback-only Food Scan process. Label Scanning and the gateway share the lighter Python environment. Food Scan loads a single classifier and detector pair in its separate environment.

The browser stack is Vite, React and JavaScript from the NutriAI food workspace. The server stack is FastAPI, Uvicorn and HTTPX with SQLAlchemy for persistence. Food inference uses PyTorch and TorchVision with a 36-class MobileNetV3-Large classifier and a YOLOv8n food-region detector. Label extraction uses OpenCV, Pillow and Tesseract.

## Evaluation and limitations

| Evaluation | Measured result |
| --- | --- |
| Expanded classifier on NutriAI’s 2,662 held-out food images | 92.49% top-1 accuracy, 98.31% top-3 accuracy, 90.45% macro-F1 |
| Unified Windows food benchmark | 17 fixtures exercised on CPU and GTX 1650 CUDA, with nine of eleven supported single-dish labels matched and two declined on each device |
| Unified browser verification | Food and label workflows completed in Chrome. The single-dish correction to two idli returned a 100 g, 132 kcal estimate. |

Nutrition totals are reference estimates. Mixed plates can produce suggestions on unsupported photos, so confirm the foods and portions before using the totals. OCR needs a legible label and human review. Stored alternatives depend on comparable product data. Local grounded Q&A was verified. Live Gemini requests still require credentials and verification. Apple Silicon dependency resolution passed, and physical macOS runtime and MPS testing remain pending. [Evaluation methods and results](docs/VERIFICATION.md)

## License and attribution

The local integration includes NutriAI source and synthetic demo imagery from a private academic release. Public redistribution clearance for this integration remains pending, including the NutriAI source grant, the Ultralytics licensing path, and applicable image and model-weight rights. The model weights, training datasets and private benchmark assets are kept outside Git. [License and attribution notices](docs/LICENSE-NOTICES.md)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Missing or mismatched model | Put the matching private inference ZIP in `release/` or pass its path with `-Models` on Windows or `--models` on macOS. The verifier reports which file failed. |
| Port already in use | Stop the other application or pass `--port 8001` to startup. |
| OCR unavailable | Run `tesseract --version` and check that `eng` appears in `tesseract --list-langs`. Set `TESSERACT_CMD` if Tesseract is installed outside the standard search paths. |
| CUDA initialization fails | Check the NVIDIA driver and install with `-Torch cuda`, or start with `--device cpu`. |
| MPS operator fails | Start with `--device cpu` on the same macOS installation. |
| PostgreSQL migration fails | Check the database URL, login, database existence, and the role’s schema permissions. SQLite is available with `LABEL_DATABASE_URL` blank. |

[Model verification and replacement](docs/MODELS.md) · [Verification and integration report](docs/VERIFICATION.md) · [Private distribution and attribution](docs/LICENSE-NOTICES.md)
