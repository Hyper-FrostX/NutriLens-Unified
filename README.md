# LabelLens

LabelLens combines meal-photo nutrition estimation and packaged-food label analysis in one local application. It opens directly to **Food Scan**. **Label Scanning** uses the same header and theme. Switching tabs retains the current image, review, or result in each workflow.

Use the header menu to open navigation for the current workspace. The drawer starts closed and overlays the workspace on smaller screens. The theme control in the header applies to both scanners.

| Module | Workflow |
| --- | --- |
| Food Scan | Take or upload a photo of a dish or mixed plate. Confirm the proposed foods, then edit grams or piece counts to estimate calories and macros. |
| Label Scanning | Take or upload up to four photos of the same package. Use separate photos for the front, ingredients and nutrition panel when needed. Rotate or crop each photo before scanning. Review source photos, conflicting readings, and nutrition panels in **Edit Detected Values**. Guests can reapply preferences to an existing report, and accounts can save preferences to their profile. [Label Scanning architecture and evaluation](docs/LABEL-SCANNING.md) |

## Install from Git

Install Git, Python 3.14, Node.js 24 LTS with npm, and Tesseract with English (`eng`) language data. Cloning the public repository and installing dependencies need internet access. Setup installs the Python and npm dependencies, builds the frontend, and installs all four model weights from the checkout.

### Windows 11

Install 64-bit Python 3.14, Node.js 24 LTS, and Tesseract with English language data. LabelLens detects Tesseract on PATH or at the standard Windows installation path. For a custom installation, set `TESSERACT_CMD` in the project’s `.env`.

```powershell
git clone https://github.com/Hyper-FrostX/NutriLens-Unified.git
cd NutriLens-Unified
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_windows.ps1 -Torch cpu
powershell -NoProfile -ExecutionPolicy Bypass -File .\start_windows.ps1 --normal-state
```

If you have a supported NVIDIA driver and want the CUDA wheel, use `-Torch cuda` during setup. Setup installs the selected PyTorch wheel in this project’s isolated Food Scan environment. Use `--device cpu` with the startup script to use CPU inference, including with the CUDA wheel installed.

The launcher requires an explicit state mode. Use `--normal-state` only to run the application with its configured data. For tests, start it with `--verification-state .work\verification-new`; that directory must not already exist and must be outside `.state`. Verification mode keeps Label and Food databases in that new directory. Normal Food Scan startup performs its existing six-hour stale-draft cleanup. Before a pending SQLite Label migration, normal mode creates a separate online backup beside the database and verifies its integrity and Alembic revision; protect these copies because they contain application data. A pending migration on an existing non-SQLite database requires a verified external backup and a matching revision token displayed by the launcher. Set `LABEL_MIGRATION_BACKUP_VERIFIED` for that startup only; the launcher clears it after the migration attempt. Never use normal state for tests.

Label Scanning offers **Offline Scan** with local OCR and **AI Scan** with Gemini Vision. AI Scan sends up to four photos of one package to Google after you select the mode and submit the scan. Both modes decode common EAN and UPC formats locally with ZXing-C++. The API accepts repeated `file` parts at `/api/label/extract/label`, with a limit of four images, 15 MiB and 25 megapixels per image. Use `?scan_mode=ai` for Gemini. Photo roles are optional. [Gemini setup](docs/LABEL-SCANNING.md#gemini-configuration)

### Apple Silicon macOS

Use native arm64 Python. On a machine with Homebrew, `brew install git python@3.14 node@24 tesseract` supplies the prerequisites. Put `$(brew --prefix node@24)/bin` on PATH if Homebrew keeps Node.js 24 keg-only. Check that `python3.14`, `node`, `npm`, and `tesseract` are available before setup.

```bash
git clone https://github.com/Hyper-FrostX/NutriLens-Unified.git
cd NutriLens-Unified
bash setup_macos.sh
bash start_macos.sh --normal-state
```

The Food Scan runtime selects an available CUDA or MPS device where supported and falls back to CPU. Use `bash start_macos.sh --normal-state --device cpu` to force CPU. For verification, use `bash start_macos.sh --verification-state .work/verification-new`.

## Run the review

Open `http://127.0.0.1:8000` when the terminal prints `LabelLens is ready at http://127.0.0.1:8000`. The launcher checks the homepage before printing this line. Press Ctrl+C in the startup terminal to stop both services. [Review walkthrough](docs/REVIEW.md)

After setup, Food Scan uses the packaged models and nutrition references offline. Label OCR, barcode reading, personalized analysis, and grounded Q&A also work locally. A cached PWA still needs a connection to the running local gateway for a new scan. Optional Gemini features require internet access. Project-local dependencies and caches live in `.runtime/`, `frontend/node_modules/`, and `.work/`.

**Take a Photo** opens a live camera on the loopback address or on an HTTPS deployment. Allow camera access in the browser, capture a frame, and select **Use Photo**. Label Scanning also offers rotation and a framing guide. If camera access is unavailable, choose **Upload Image**. Photograph one label panel at a time so its nutrient values, serving basis, and declarations stay together.

## Model installation

For Label Scanning's optional CPU text detector and recognizer, use `-LabelOcrModels` on Windows or `--label-ocr-models` on macOS. The models run locally after setup. [Label OCR installation and verification](backend/README.md#optional-pp-ocrv5-detection-and-recognition)

Git retrieves `release/nutriai-inference-private.zip` with the source. Setup checks the archive’s SHA-256 and manifest, then verifies all four weights before installing them into `food/backend/models/release/`. Setup reuses a valid installation and startup verifies the installed weights before loading them. The default profile runs the calibrated 36-class classifier and dedicated food-region detector. The other two weights support explicit rollback profiles. [Model manifest](food/deployment/models.json) · [Manual verification and rollback](docs/MODELS.md)

## Configuration and databases

Optional settings belong in a root `.env` based on `.env.example`. CLI flags such as `--device`, `--profile`, and `--port` override their environment defaults. `LABELLENS_STATE_DIR` defaults to `.state/`.

- **Food Scan** uses its own SQLite database and upload directory. The Food Scan meal journal and accounts retain their upstream behavior.
- **Label Scanning** uses its own SQLite database for the portable default. Startup applies the Alembic migration chain and idempotently seeds the ingredient knowledge base, reference catalog and provenance-labeled Open Food Facts community snapshot. Community product data is not manufacturer-verified; see its [attribution and license notice](backend/app/data/OPEN-FOOD-FACTS-ATTRIBUTION.md). To use PostgreSQL, create an empty database and role with schema permissions, then set `LABEL_DATABASE_URL` to a `postgresql+psycopg://` connection URL. Percent-encode password characters when needed. Back up an existing installation before migrating it.
- **Grounded Q&A** answers from the current rule-based report locally by default. A per-question opt-in enables configured hosted Q&A for eligible reports. Personalized reports run locally. Set `DISABLE_GEMINI_VISION=true` to disable explicit hosted photo analysis.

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

See the [Label Scanning verification results](docs/LABEL-SCANNING.md#verified-status) for real-photo extraction, the independent holdout, test isolation and internet-independent analysis.

Nutrition totals are reference estimates. Mixed plates can produce suggestions on unsupported photos, so confirm the foods and portions before using the totals. OCR needs a legible label and human review. Stored alternatives depend on comparable product data. Local grounded Q&A was verified. Live Gemini requests still require credentials and verification. Apple Silicon dependency resolution passed, and physical macOS runtime and MPS testing remain pending. [Evaluation methods and results](docs/VERIFICATION.md)

## License and attribution

The project owner confirmed permission to publish the included NutriAI-derived source, inference weights, demo assets, and optional PortionNet materials. Applicable upstream license notices and attribution accompany the release. [License and attribution notices](docs/LICENSE-NOTICES.md)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Missing or mismatched model | Rerun setup to repair the installed files from the bundled archive. Restore `release/nutriai-inference-private.zip` from the same Git revision if the verifier reports an archive error. |
| Port already in use | Stop the other application or pass `--port 8001` to startup. |
| OCR unavailable | Run `tesseract --version` and check that `eng` appears in `tesseract --list-langs`. Set `TESSERACT_CMD` if Tesseract is installed outside the standard search paths. |
| Camera unavailable | Use HTTPS or the local launch URL, check the browser’s site permission and OS camera access, close any other app using the webcam, or upload an image. |
| CUDA initialization fails | Check the NVIDIA driver and install with `-Torch cuda`, or start with `--device cpu`. |
| MPS operator fails | Start with `--device cpu` on the same macOS installation. |
| PostgreSQL migration fails | Check the database URL, login, database existence, and the role’s schema permissions. SQLite is available with `LABEL_DATABASE_URL` blank. |

[Model verification and replacement](docs/MODELS.md) · [Verification and integration report](docs/VERIFICATION.md) · [Distribution and attribution](docs/LICENSE-NOTICES.md)
