# LabelLens integration and verification

See the [November 30 advanced LabelLens benchmark and verification report](ADVANCED-LABEL-VERIFICATION.md) for the expanded catalog, OCR measurements, and score coverage checks.

## Packaging photo repair

Verified on Windows on November 29, 2026 against the fetched `3e91fb6` baseline. The standard gateway runs at `http://127.0.0.1:8000` with the normal application database and the existing CUDA inference configuration. A second gateway used CPU inference, a separate SQLite state directory, and blocked non-loopback Python DNS and socket connections. Chrome sent internet traffic to an unreachable proxy on both walkthroughs.

The baseline public homepage, label health endpoint, and control multipart upload returned HTTP 200. The baseline browser walkthrough completed with zero console errors. The failures reproduced on harder packaging were extraction failures. The two-panel cereal photograph returned a couple of values without an attributable basis, the older parser missed cholesterol and tabular values it could not safely associate, and the clear control label lost its prominent product name. Rescanning from the existing upload control replaced the previous image. Tesseract launched twice per full OCR pass, and deskew rotated tilted pixels further from horizontal. The HTTP suite also still expected the pre-PWA page title after the PWA change renamed it to NutriLens.

The label endpoint now accepts up to four repeated `file` parts, 15 MB each. It merges compatible readings by basis and retains conflicting readings with photo indices. Numeric checks preserve source evidence and leave unresolved amounts blank. Missing information, unreadable labels, and fields that require review have separate outcomes. The report uses the existing deterministic rules and requires usable sugars, sodium and saturated fat for an OCR-derived score. Ingredients, declared allergens, precautionary allergens and the user's profile feed the existing rule engine. Gemini image processing is restricted to explicit, configured single-photo API requests.

| Verification | Result |
| --- | --- |
| Label backend, OCR, parser, knowledge base, personalization, persistence and installer | 402 passed. The existing Starlette test-client deprecation warning appeared. |
| Food Scan backend | 304 passed, including 737 passing subtests. |
| Frontend | 42 passed. Oxlint and the Vite production build passed. |
| Python lint | Ruff passed for the label backend and the updated integration and evaluation scripts. |
| Unified HTTP | 8 passed on port 8000 and 8 passed on the offline CPU listener. The suite covered both health namespaces, CORS, invalid uploads, conflicting photos, duplicate photos, rotated nutrition panels, report corrections, history, comparable alternatives, PWA assets and concurrent meal inference. |
| Chrome 158 | Both gateways passed with zero browser console errors. The walkthrough tested 360, 390, 430, 768 and 1414 CSS px, both themes, camera simulation, multi-image upload, cropping, removing a photo, partial recovery, corrections, personalization, grounded Q&A and the six report sections in order. |
| Physical webcam | Chrome opened the integrated 1280 px camera and produced a capture preview in both scanners. The repeatable OCR and meal-inference tests used fixture-backed simulated captures. |

Food Scan identified Idli and displayed 132 kcal for two pieces. The mixed-plate review saved three of four proposals. The label control produced a score of 51 and recalculated to 63 after correction. The label walkthrough also verified ingredient evidence, a verified additive, allergen and health preferences, and an unavailable score when the nutrition basis was missing. The final port 8000 walkthrough added two consecutive simulated camera captures to a scan and read 310 kcal and 629 mg sodium per serving from the real noodle package. It displayed the missing ingredient list on that partial report. Both gateway logs were free of unexpected backend errors. Git verifies preservation of Food Scan sources, weights, and the PWA manifest and service worker. The inference ZIP SHA-256 is `600eb20d4ee0b7cbe41196f7f9710a886476a5be2a436ddbab28551ce1217bc`.

### Changed files

- Label API and schema in `backend/main.py` and `backend/app/schemas/product_analysis.py`.
- OCR and extraction in `backend/app/services/label_ocr.py`, `image_intelligence.py`, `label_parser.py`, `label_extraction.py` and `nutrition_table_ocr.py`.
- Label analysis and evidence in `backend/app/services/label_compliance.py`, `nutrition.py`, `nutrition_intelligence.py`, `personalized_suitability.py` and `product_analysis.py`.
- Label UI in `frontend/src/features/nutrition/LabelUploadForm.jsx`, `LabelReviewForm.jsx`, `NutritionWorkspace.jsx`, `NutritionReport.jsx`, `labelPhotos.js`, `nutritionUtils.js` and `productAnalysisUtils.js`. Supporting styles and component utilities are in `frontend/src/styles/label-results.css`, `frontend/src/components/imagePreviewUrls.js` and `frontend/src/components/imageProcessingDisclosureText.js`.
- Regression tests in `backend/tests/test_api.py`, `test_image_intelligence.py`, `test_label_ocr.py` and `test_label_parser.py`, `tests/browser_walkthrough.mjs`, `tests/test_unified_http.py`, and the local benchmark in `tests/evaluate_label_ocr.py` and `tests/fixtures/label-ocr-holdout.json`.
- Usage and evidence in `README.md`, `docs/VERIFICATION.md` and `docs/LABEL-OCR-ACCURACY.md`.

The launcher requires an explicit state mode. Use `--normal-state` for the application’s configured data; it is not a test mode. Use a new directory outside `.state` for each verification run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start_windows.ps1 --verification-state .work\verification-new
```

The Food Scan service performs its existing six-hour stale-draft cleanup when it starts. Verification mode directs both services to the new isolated state. Normal mode backs up an existing SQLite Label database before pending migrations and leaves a verified copy beside the database; secure it because it contains application data. For an existing non-SQLite database, first verify an external backup and acknowledge the migration-specific token displayed by the launcher. Supply `LABEL_MIGRATION_BACKUP_VERIFIED` for that startup only; the launcher clears it after the migration attempt.

The benchmark describes how the photos were annotated, which measurements improved, and where the scanner still needs review. [OCR accuracy results](LABEL-OCR-ACCURACY.md)

## Self-contained Git checkout

The Windows CPU check used a fresh snapshot of the staged Git files. It began with no Python environments, frontend dependencies, build output, databases, or extracted weights. The installer retrieved Python and npm dependencies and extracted the models from the checked-in ZIP. The four weight sizes and SHA-256 digests matched the embedded and repository manifests. Installer tests cover reuse, repair, missing and corrupt ZIPs, and a mismatched archive manifest.

The supported default loads the calibrated 36-class MobileNetV3-Large classifier and dedicated YOLOv8n food-region detector. The bundled 17-class classifier and generic YOLOv8n support the existing explicit rollback profiles. The archive contains release weights, manifest metadata, and license notices. The installed weights and developer state stay outside Git.

| Check | Clean checkout result |
| --- | --- |
| Windows startup | The gateway and both service health endpoints responded at `http://127.0.0.1:8000`. SQLite migrations and seeding ran from empty state. |
| Model bundle | Archive and weight checks passed. The default profile loaded the trained, calibrated 36-class classifier and dedicated detector. The explicit rollback profile loaded the trained 17-class classifier and generic detector. |
| Label Scanning and installer tests | 398 passed. Backend Ruff, model installer, and integration test lint passed. |
| Food Scan backend | 304 tests passed. |
| Frontend | 42 tests passed. Oxlint and the Vite production build passed. |
| Gateway integration | Six live HTTP tests passed on the standard listener, and the same six passed on the offline listener. |
| Offline Chromium walkthrough | Both scanners accepted simulated camera captures. Food Scan identified Idli and estimated 132 kcal for two pieces. Label OCR returned a 51/100 Health Score with personalized findings. Corrections, grounded Q&A, responsive navigation, and both themes passed with zero browser console errors. |

The offline test blocked non-loopback Python DNS and socket connections and directed browser internet traffic to an unavailable proxy. The HTTP suite uses checked-in synthetic images. The extended browser walkthrough used the separate private benchmark fixtures for the known food cases. The Windows test used CPU inference and simulated camera inputs. Apple Silicon verification covered shell syntax and separate Python 3.14 wheel-resolution dry runs targeting arm64 macOS 15.

## Camera, OCR, and personalization update

Verified on Windows on November 29, 2026. The production listener runs at `http://127.0.0.1:8000`. A second gateway on loopback used an isolated state directory and blocked non-loopback Python sockets and DNS. The Chrome walkthrough sent internet traffic to an unavailable proxy while exercising both scanners through that gateway.

### Root causes

- The baseline applied EXIF orientation and small-angle deskew. Pixels stored sideways or upside down without orientation metadata were left as-is. The report reused the uploaded preview, so that orientation reached the thumbnail. On the available two-panel Maggi image, Tesseract returned mixed packaging text with a split table header and merged columns. The old OCR path concatenated contradictory passes, and the parser deliberately discarded ambiguous fields. The extraction endpoint returned HTTP 200 with missing values, which the frontend faithfully rendered in a full empty report. The same pipeline still read all nine nutrients on the clean fixture. The original browser upload could not be independently identified from the request attachment.
- Food Scan used a file input with the mobile `capture` hint. It never requested a webcam stream. Desktop browsers had no live camera interface or permission feedback from that action.
- The redesign retained the preference and profile components. The scanner received health and allergy props without using them in its request, and the backend ran its profile-based rules only with an authenticated profile. The new optional scan payload calls those same rules for guests and can override the visible settings for a signed-in scan. Signed-in users can also save through the existing profile endpoint.
- The workspace and available archives were source exports with no Git commit metadata. The comparison used the previous portable source archive, the previously extracted redesign source, the original downloaded source archive where overlapping files were available, and a live baseline extraction. [Field-level comparison](LABEL-OCR-ACCURACY.md)

The local OCR path ranks independent reads by label-field coverage and Tesseract confidence. It keeps the original image and uses separate copies for EXIF correction, quarter turns, scaling, deskew, perspective correction, contrast, denoising, and thresholding. Page segmentation modes 6, 11, and 3 cover block, sparse, and automatic layouts. A ruled-table pass uses the grid and printed header to associate each value with its column, and it corroborates ambiguous digits with independent reads. Raw candidates, field confidence, and source regions remain available for review. Weak scans take the recovery path and partial reports identify gaps in the available evidence.

### Verification coverage

| Check | Result |
| --- | --- |
| Frontend | 42 tests. Lint and Vite production build passed. |
| LabelLens backend | 395 tests, including quarter turns, table column and units, guest personalization, and local routing of personalized Q&A. |
| Food Scan backend | 304 tests and 737 subtests. The reported deprecations and short JWT fixture-key warnings come from the existing test suite. |
| Live gateway | 6 HTTP integration tests on the standard gateway and 6 on the loopback-only verification gateway. |
| Windows hardware | The ASUS webcam opened and captured a 1280-pixel-wide frame in each scanner. The physical frames were verified in preview. |
| Simulated media | Chrome used known full-resolution frames for Food Scan inference and Label OCR. It verified switch, permission denial and upload fallback, retake, preview rotation, and stopped tracks on capture and module change. |
| Responsive UI | Chrome exercised 360, 390, 430, 768, and 1408 CSS pixels, the desktop grid, both themes, drawer behavior, scan retention, and the mobile correction sheet. |

The captured Idli fixture went through the local model and produced a 132 kcal estimate at two pieces. The captured synthetic label returned a 51/100 general score, all six report sections in order, and matching dairy, diabetes, high blood pressure, and lower-sodium findings. Vegetarian assessment stayed unavailable when the label supplied no declaration. Editing the label recalculated the score to 63/100 and retained the personalized selections. The unreadable upload used the recovery panel. A separate browser import of the Amul package panel showed 62 kcal and 40 mg of sodium per 100 mL and an unavailable allergen assessment. The browser log recorded zero console errors.

Screenshots and the machine-readable walkthrough output are under `release/screenshots/camera-and-ocr/`. Camera captures shown in the screenshots use simulated media. Physical browser testing covered Chrome on Windows. Physical macOS, Android, and iOS Safari testing was unavailable. Small or low-contrast print, curved packs, inline chocolate nutrition, and two label panels in one image can still leave gaps. The app uses existing local English Tesseract data and exposes editable results. [Tesseract image and layout guidance](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html) · [Browser camera permissions and secure contexts](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia)

### Files modified

- Shared capture and navigation in `food/frontend/src/camera.js`, `food/frontend/src/pages/home.js`, `food/frontend/src/router.js`, and `food/frontend/src/styles/components.css`.
- Label workflow and profile controls in `frontend/src/App.jsx`, `frontend/src/modules/labelScanning/LabelScanningModule.jsx`, `frontend/src/features/nutrition/` (`LabelUploadForm.jsx`, `NutritionWorkspace.jsx`, `NutritionReport.jsx`, `ScanPreferences.jsx`, `healthPreferences.js`, `productAnalysisUtils.js`, and `ProductQuestionAnswer.jsx`), and `frontend/src/styles/label-results.css`.
- OCR and analysis in `backend/main.py`, `backend/app/schemas/product_analysis.py`, and `backend/app/services/` (`label_ocr.py`, `label_parser.py`, `nutrition_table_ocr.py`, `personalized_analysis.py`, `personalized_suitability.py`, `product_analysis.py`, and `product_assistant.py`).
- Regressions in `backend/tests/` (`test_label_ocr.py`, `test_label_parser.py`, `test_product_analysis.py`, and `test_product_assistant.py`) and `tests/browser_walkthrough.mjs`. Release packaging in `runtime/package_release.py`, documentation in `README.md` and `docs/`, and regenerated artifacts in `release/`.

## Shared drawer and Label Scanning redesign

Verified on Windows on November 29, 2026. The Windows startup script launched the production build at `http://127.0.0.1:8000` with the default application state directory. The browser and HTTP suites used separate verification state. Both workflows also ran with Chrome internet traffic sent to an unavailable proxy and non-loopback Python DNS and socket connections blocked on the verification instance.

| Check | Result |
| --- | --- |
| Frontend tests, lint, production build | 42 passed. Lint and Vite build passed. |
| LabelLens backend | 388 passed. |
| Food Scan backend | 304 passed, with 737 subtests passed. |
| Live unified gateway | 6 passed on the standard listener and 6 passed on the offline verification listener. |
| Chrome walkthrough | 360, 390, 430, 768, and 1408 CSS px. No tested horizontal overflow, header overlap, or console errors. |

Chrome verified the initially closed drawer, desktop content resizing, close-button focus restoration, mobile backdrop and Escape dismissal, and Label Scanning navigation without a dedicated Additives entry. The Food Scan hero, upload area, and primary button matched the previous source build for the computed colors, font, radius, and shadow checked by the walkthrough. Idli measured 132 kcal at two pieces. The mixed-plate flow retained three of four proposed foods after removing one. Both workflows retained their results across tab switches.

The synthetic label returned 51/100 with the six report sections in order. The correction dialog cancelled without saving, then recalculated the score to 63/100 with sodium at 120 mg, a 30 g serving, and an unavailable protein value. The report displayed ingredient and allergen evidence, including a verified additive in the expanded details. Grounded Q&A returned the milk declaration, and manual entry without a known basis displayed an unavailable score. The live gateway suite verified comparable alternative selection and exclusion of an incompatible basis.

The new captures and `browser-result.json` are under `release/screenshots/professional-redesign/`. The portable source ZIP was regenerated using the previous release archive's source inventory because this workspace was supplied as a source export. The private inference and benchmark ZIPs retain their original SHA-256 hashes.

### Source changes

- Shared navigation and theme controls in `food/frontend/src/main.js`, `food/frontend/src/components/shell.js`, `food/frontend/src/dom.js`, and `frontend/src/styles/unified.css`.
- Label navigation in `frontend/src/App.jsx`, `frontend/src/components/layout/LabelNavigation.jsx`, and `frontend/src/modules/labelScanning/LabelScanningModule.jsx`.
- Label presentation in `frontend/src/components/ui/Icon.jsx`, `frontend/src/features/nutrition/LabelUploadForm.jsx`, `NutritionWorkspace.jsx`, `NutritionReport.jsx`, `ProductQuestionAnswer.jsx`, `labelResults.js`, and `frontend/src/styles/label-results.css`.
- Browser coverage in `tests/browser_walkthrough.mjs`. Documentation in `README.md`, `docs/REVIEW.md`, and this report.

## Previous integration verification

Verified on Windows 11 on November 28, 2026. The application starts at `http://127.0.0.1:8000` and opens in Food Scan.

## Label Scanning results redesign

The historical verification command omitted an explicit mode, so its state isolation cannot be established from that command alone. On 2026-12-13, a normal-state gateway startup was associated with migration `d4cb8e2a6172` and a cleanup of four stale Food Scan drafts. See the incident investigation in `.work/DEVELOPMENT-CHECKPOINT.md` and `.work/LABELLENS-FINAL-DEVELOPMENT-REPORT.md`; the exact draft IDs and ownership are unknown, and no pre-incident backup was found. The test results below are historical and are not evidence that the affected normal databases were isolated.

Chrome scanned the synthetic biscuit label and verified the six result sections in order, the absence of the default OCR review and inputs, the backend score of 51, the nutrition basis and the allergen findings. The correction dialog restored the original result on Escape and reran the analysis on save. The edited fixture showed a score of 63, 120 mg sodium, a 30 g serving, a dash for cleared protein, and the peanut finding with its supporting evidence. Manual entry without a nutrition basis showed an unavailable score and assessment. The grounded product question returned the label's allergen declarations. The live API test verified that a comparable saved product was returned and that a product with a different basis was excluded. The guest walkthrough verified the empty alternatives state.

Chrome also verified that Food Scan's tested styles match the extracted upstream frontend, that Idli and mixed-plate inference work, and that both reports survive switching tabs. The 390 px mobile layout and shared light/dark theme passed with zero browser console errors. The desktop and mobile captures and browser results are in `release/screenshots/label-redesign/`.

## Windows startup follow-up

Before the fix, the active LabelLens gateway returned HTTP 200 for `/` on port 8000. Both reported 404s were reproduced on the private Food Scan listener. Its Uvicorn startup message exposed a second browser URL even though the child runs in API-only mode. The gateway also lacked a route for the legacy `/favicon.ico` request. Previous Chrome runs navigated directly to the configured gateway URL and did not exercise the private URL printed in the terminal. The original browser request could not be replayed from its access-log lines alone.

The public gateway now serves the homepage explicitly and redirects `/favicon.ico` to the packaged SVG. The private Food Scan listener sends browser requests for the homepage or favicon to the public gateway. The launcher checks the public homepage before printing the ready URL. A second launch on an occupied port exits with a port diagnostic before loading models.

The historical command used the default state and did not request verification mode. The functionality checks recorded here do not establish that the normal databases were isolated. A later startup log on 2026-12-13 recorded the normal-state Food draft cleanup and Label migration described above. Current verification must use the explicit fresh `--verification-state` command at the top of this document; the HTTP harness rejects a gateway whose health response does not say `runtime_mode: verification`.

## Architecture and imported source

The single Vite build mounts the NutriAI document shell and food routes, then mounts the React Label Scanning workspace on demand. The two modules share the top bar, theme and responsive layout. Both keep their current forms and results when the user switches modules. Food retains its existing tokens, layouts, upload control, previews, review, animations and results. In Chrome, the computed background, typography, radius, shadows and text colors of the tested Food Scan hero, upload control and primary button matched the extracted upstream build.

The gateway serves static assets and mounts the original LabelLens FastAPI app under `/api/label`. It streams `/api/food` and food media to the isolated NutriAI process on loopback. Each Python environment has its own dependency manifest. Food uses its own SQLite database and upload storage. The service serializes requests that write to SQLite and commits each transaction before returning success. The label module defaults to a separate SQLite database, with PostgreSQL available through `LABEL_DATABASE_URL`. The same five Alembic migrations and curated seed logic run in either database. Food and label account sessions retain their respective upstream authentication and data models.

| Source | Imported into the unified project |
| --- | --- |
| LabelLens at `50c8f5936381890937532186bc959c106c24f382` | FastAPI entry, routes, OCR and intelligence services, curated catalog, migrations, evidence docs, React components and tests. Includes the uncommitted Antigravity layout, onboarding, label module and scan-history UI. |
| Verified NutriAI source ZIP | FastAPI inference, image processing, nutrition and meal persistence, model and platform manifests, shell and food workflow, sample images, backend tests, benchmark tooling and provenance. |
| Verified NutriAI inference and benchmark ZIPs | Four inference-only weights and the separately packaged private benchmark fixtures. |

The file-by-file inventory maps each upstream source path to its location at import. [Source import inventory](source-imports.json)

## Food workflow

The runtime retains the calibrated 36-class MobileNetV3-Large epoch 9 EMA, dedicated YOLOv8n food-region detector, and offline nutrition references. It also retains the 17-class classifier and generic YOLOv8n rollback assets. All three upstream ZIP checksums and all four extracted model SHA-256 hashes matched. The expanded checkpoint stores temperature **0.597437** and the calibrated recognition threshold **0.179210**. The release’s preprocessing, class order, temperature scaling, uncertainty handling, thresholds and composition lookups were retained.

Single-dish and mixed-plate scanning, HEIC, food edits, portion adjustments, adding and removing suggestions, and total recalculation use the existing inference and review flow. Single-dish Idli at two pieces returned **100 g and 132 kcal**. Correcting a food to **30 g Jalebi** returned **99 kcal**, 0.8 g protein, 15 g carbohydrates and 4.1 g fat. These are estimates based on reference composition and portions. The mixed-plate workflow asks users to review proposed regions before calculating totals.

The upstream held-out classifier measurements were 92.49% top-1, 98.31% top-3 and 90.45% macro-F1. The unified benchmark used 17 review fixtures and did not remeasure held-out accuracy. [Model manifest](../food/deployment/models.json) · [Replacement and rollback](MODELS.md) · [Upstream measurements](../food/deployment/UPSTREAM-VERIFICATION.md)

## Label workflow

The existing OCR endpoint preprocesses label photos with local Tesseract. The user reviews the extracted text, ingredients, allergens and nutrition before requesting analysis. The original services calculate rule-based nutrition flags, ingredient and additive evidence, FSSAI declaration checks, an experimental health score, suitability, and grounded product answers. Stored alternatives compare available nutrient values from eligible products. The release preserves sign-in, health preferences and scan history. Gemini is optional and requires a configured provider credential.

The synthetic biscuit fixture correctly exposed wheat and milk, 28 g total sugar, 25 g added sugar, 820 mg sodium and 11 g saturated fat per 100 g. The browser report displayed an experimental score of **51/100** and high flags for those four nutrient values against the configured project references.

## Executed verification

| Check | Result |
| --- | --- |
| LabelLens backend suite | **388 passed, 0 failed**. One Starlette TestClient deprecation warning. |
| NutriAI backend suite | **304 passed, 0 failed**. The upstream suite emits test-secret and SQLite resource warnings. |
| LabelLens frontend tests | **35 passed, 0 failed**. Production Vite build and frontend lint passed. |
| Food frontend JavaScript | **21 modules passed** syntax validation. |
| Unified live HTTP tests | **4 passed, 0 failed per configuration** for the independently installed CPU environment with SQLite, CUDA with SQLite, and the PostgreSQL 18 label database. |
| Windows CPU food benchmark | **17 fixtures exercised** with the expected cutoff behavior. All 36 dish-specific reference lookups and HEIC passed. |
| Windows GTX 1650 CUDA food benchmark | **17 fixtures exercised** with PyTorch 2.14.1+cu130 and driver 581.80. All 36 dish-specific reference lookups and HEIC passed. |
| Windows rollback | CPU health reported 17 classes and generic YOLOv8n. Idli was correctly recognized. |
| Chrome 158 walkthrough | Both workflows, module switching and retained state, upload/review, food portion and mixed-plate removal, 390 px mobile layout, shared theme, upstream style comparison and **0 console errors**. |
| Startup, setup and shutdown | Windows CPU installation, independent startup, SQLite and PostgreSQL migrations, and Ctrl+C shutdown of both processes. Both PowerShell and both Bash scripts passed syntax checks. |
| Portable extraction | Verified ZIP integrity, installed matching model weights and built the frontend in a clean directory containing a space. Started the extracted source and the mounted services using the unified workspace’s isolated Python installations. |
| Apple Silicon | Binary dependency resolution succeeded for macOS 14 arm64 and CPython 3.14, with 59 Food Scan and 49 Label Scanning packages. Physical macOS runtime and MPS execution remain unverified. |

The unified HTTP tests cover routing and assets, empty and malformed uploads, the upstream 10 MB and 15 MB upload limits, overlapping food scans, OCR, ingredient and nutrient analysis, warnings, grounded Q&A, registration, sign-in, profile and authenticated history. The CUDA benchmark reused the original CUDA runtime and added HEIC support in a separate unified-workspace directory. It did not require a CUDA reinstall. Benchmark services ran with non-loopback Python sockets blocked.

Both devices matched nine of eleven supported single-dish fixture labels, with two declines. In one-dish mode, pasta, a uniform image and a checkerboard were declined. Mixed mode proposed regions for the pasta and checkerboard. Mixed results still require review, and the three mixed fixture photos lack independent per-dish ground truth.

## Local branch, sizes and preservation

The working branch is `integration/food-scan`, based on the original LabelLens Git history. The integration remains in the working tree. No commits, pushes, publishing or uploads were performed. The release packages, model weights, local data and virtual environments are Git-ignored.

| Material | Size |
| --- | --- |
| Unified source ZIP | About **1.8 MB** compressed |
| Private inference ZIP | **43.53 MB** compressed and **47.31 MB** of installed weights |
| Private benchmark ZIP | **1.99 MB** compressed |
| Installed Windows CPU dependencies | About **1.74 GB** across both Python environments and the Node installation |
| Original NutriAI development workspace | **15.91 GB** in the upstream audit |

The original LabelLens branch, HEAD, working-tree status and 180 source snapshot files were compared before and after integration. The NutriAI status and five release or training artifacts also matched their initial snapshot, including the epoch-10 resume checkpoint and RNG sidecar. The task read both original projects in place and kept integration writes under the unified project. Production weights retained their verified hashes. The upstream tests exercised training code on miniature synthetic fixtures in temporary directories.

[Installation and commands](../README.md) · [Review walkthrough](REVIEW.md) · [Private distribution and clearance](LICENSE-NOTICES.md)

## Remaining limitations

Physical Apple Silicon execution and live Gemini requests were outside the verified hardware and credentials. Gemini-free grounded Q&A was verified. Alternatives require comparable stored product data. The existing label implementation compares eligible alternatives against the scanned product. A standalone side-by-side scanner for any two products was outside the existing workflow. The original verification recorded open distribution questions. The project owner later confirmed public release permission for the included materials. [Distribution and attribution](LICENSE-NOTICES.md)
