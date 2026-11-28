# LabelLens integration and verification

Verified on Windows 11 on November 28, 2026. The application starts at `http://127.0.0.1:8000` and opens in Food Scan.

## Label Scanning results redesign

The documented `powershell -NoProfile -ExecutionPolicy Bypass -File .\start_windows.ps1` command started the public gateway on port 8000 with isolated verification data. The production frontend build and lint passed. The frontend tests passed **42 of 42**, the LabelLens backend tests passed **388 of 388**, and the live gateway tests passed **6 of 6**. The backend suite emitted one existing Starlette test client deprecation warning.

Chrome scanned the synthetic biscuit label and verified the six result sections in order, the absence of the default OCR review and inputs, the backend score of 51, the nutrition basis and the allergen findings. The correction dialog restored the original result on Escape and reran the analysis on save. The edited fixture showed a score of 63, 120 mg sodium, a 30 g serving, a dash for cleared protein, and the peanut finding with its supporting evidence. Manual entry without a nutrition basis showed an unavailable score and assessment. The grounded product question returned the label's allergen declarations. The live API test verified that a comparable saved product was returned and that a product with a different basis was excluded. The guest walkthrough verified the empty alternatives state.

Chrome also verified that Food Scan's tested styles match the extracted upstream frontend, that Idli and mixed-plate inference work, and that both reports survive switching tabs. The 390 px mobile layout and shared light/dark theme passed with zero browser console errors. The desktop and mobile captures and browser results are in `release/screenshots/label-redesign/`.

## Windows startup follow-up

Before the fix, the active LabelLens gateway returned HTTP 200 for `/` on port 8000. Both reported 404s were reproduced on the private Food Scan listener. Its Uvicorn startup message exposed a second browser URL even though the child runs in API-only mode. The gateway also lacked a route for the legacy `/favicon.ico` request. Previous Chrome runs navigated directly to the configured gateway URL and did not exercise the private URL printed in the terminal. The original browser request could not be replayed from its access-log lines alone.

The public gateway now serves the homepage explicitly and redirects `/favicon.ico` to the packaged SVG. The private Food Scan listener sends browser requests for the homepage or favicon to the public gateway. The launcher checks the public homepage before printing the ready URL. A second launch on an occupied port exits with a port diagnostic before loading models.

The documented command was run in a fresh PowerShell process with the default state and port. The homepage, direct SPA routes, generated JS and CSS, favicon and both health endpoints passed. The six live integration tests and the Chrome workflow ran through the same public port with isolated test state.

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

Physical Apple Silicon execution and live Gemini requests were outside the verified hardware and credentials. Gemini-free grounded Q&A was verified. Alternatives require comparable stored product data. The existing label implementation compares eligible alternatives against the scanned product. A standalone side-by-side scanner for any two products was outside the existing workflow. Public redistribution remains pending project-owner, Ultralytics, dataset and trained-weight clearance.
