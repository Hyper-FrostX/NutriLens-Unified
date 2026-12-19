# Label Scanning

Label Scanning runs inside the unified gateway at `http://127.0.0.1:8000/label-scanning`. The React/Vite workspace handles camera capture, upload, local previews, rotation, crop, preference selection and correction. The gateway serves the PWA and mounts the FastAPI label service at `/api/label`. Pillow, OpenCV, Tesseract and ZXing-C++ handle image processing, text recognition and retail barcodes on the CPU. SQLAlchemy and Alembic handle persistence. [Install and launch](../README.md) · [Backend configuration](../backend/README.md)

## Photo to report

**AI Scan** is selected by default. When you submit a scan in this mode, LabelLens sends the selected photos to Google Gemini in a single request. The server validates and orients the photos, decodes barcodes locally, and attaches Gemini's printed readings and photo references to the existing report. Missing and conflicting amounts stay out of calculations. Choose **Offline Scan** to run the local OCR workflow below.

1. Add up to four photos of the same package. Optionally label each photo as the front, nutrition panel, ingredients and allergens, or barcode and packaging details. The selected role provides framing guidance. Each photo remains eligible for all supported readings. Capture uses the rear camera when available. The review editor shows the submitted photos alongside source readings. Cancel scan dismisses the pending browser request.
2. Pillow validates JPEG, PNG and WebP and applies EXIF orientation. The pipeline retains source coordinates in the EXIF-oriented pixels submitted to the backend, including any crop already applied in the browser. The UI surfaces estimated blur, low contrast, low resolution and possible glare.
3. Tesseract reads the original view first. Incomplete evidence can trigger deskew, perspective correction, contrast and threshold variants, alternate page segmentation, quarter turns, or panel crops. Spatial reconstruction joins aligned fragments under an explicit header. For ruled panels, the grid reader isolates physical cells and batches recognition by column. A second threshold checks unitless digits where the row supplies the unit. The OCR scheduler budgets 28 seconds per photo and can return partial evidence when passes time out.
4. The parser retains units, basis, explicit zeros, qualified amounts, and source OCR text. Multilingual rows use the printed heading and complete amount tokens, including compatible split energy lines. Readings with unresolved leading zeros, conflicting decimal punctuation, or incompatible columns require review. Validation excludes them from automatic calculations. Evidence includes source coordinates and recognition confidence when available.
5. The report opens with a plain-language verdict, any selected preference findings, and up to two comparable alternatives. **Learn More** contains the Health Score, printed nutrition values, nutrient calculations, allergens, ingredient analysis, comparison sources, and packaging checks. Saving corrections sends the edited evidence through the same analysis route. Preference changes reuse the report input.

### Focused numeric re-read

When an AI Scan photo is explicitly labeled **Nutrition panel**, local text-region detection tries to crop that panel and sends one additional Gemini request. The second pass reads the crop without seeing the primary result, using the same configured model. It can add roughly 4–8 seconds when the detector and provider are available. Same-basis disagreements are retained as candidates, withheld from downstream analysis, and shown for manual package review. Values only read in the second pass are also withheld until checked. If no panel is confidently located or the provider is unavailable, the primary scan continues and the report states that the second read did not run. Agreement between two reads is not proof of correctness.

The parser supports per 100 g, per 100 ml, per serving and per package, including explicitly identified columns in the same table. It reads kcal and kJ, macronutrients, total and added sugar, sodium and salt, fiber, cholesterol, serving size, servings per container and net quantity when readable. It preserves limits such as “less than” as qualified evidence. Related amounts and incompatible energy units can prompt manual verification. Package-only values remain visible even where the score has no supported conversion.

ZXing-C++ decodes EAN-13, EAN-8, UPC-A and UPC-E. Codes use validated GTIN-14 comparison keys. UPC-E evidence retains the printed compact code alongside the decoded equivalent. A verified catalog match requires a unique GTIN, barcode-specific source evidence and agreement with available product identity. Decoded codes without a match stay visible. The scanned report uses package evidence for nutrition. [ZXing-C++](https://github.com/zxing-cpp/zxing-cpp) · [GS1 General Specifications](https://ref.gs1.org/standards/genspecs/)

## Nutritional and ingredient analysis

The experimental Health Score starts at 100. The penalties for sugars, sodium and saturated fat are capped at 35, 35 and 30 points respectively. Each penalty is the category weight multiplied by the assessed amount divided by its reference, up to the weight. The project references are 50 g total sugar, 2,000 mg sodium and 22 g saturated fat. The previous score used the entered basis directly. Version 2 converts explicit metric servings to per 100 g or per 100 ml for the comparison. A recognized household serving without a metric equivalent is marked as serving-only. With two assessed categories, a range accounts for the possible deduction of the missing category. With only added sugar, the known amount provides a lower bound on the sugars deduction. [Formula, serving policy and example calculations](../backend/README.md)

Excess Nutrient Detection displays contributions per declared serving when it can establish that amount. A per-100 result without compatible serving evidence stays labeled per 100. FSSAI’s adult labeling references are 50 g **added** sugar, 2,000 mg sodium and 22 g saturated fat. LabelLens uses its own comparator for total sugar and its own contribution bands. The score is an experimental project assessment. [FSSAI Labelling and Display, Regulation 5(3)](https://www.fssai.gov.in/docs/food-law/regulations/Comp_Labelling_Display_Version_IX_04_12_2026.pdf#page=9)

Ingredient interpretation keeps compound entries, matches names and aliases and checks printed INS and E numbers. Records carry source, jurisdiction, review state and date where available. Use-specific evidence needs the relevant food category and conditions before supporting a regulatory conclusion. Allergen findings distinguish declared, ingredient-derived, may-contain, shared equipment, facility cross-contact and uncertain matches. Missing ingredient or precautionary text remains unknown. Guest preferences are held in the app session, and signed-in users may save them to their local account. Dietary and condition-related findings describe the detected evidence and gaps. [Ingredient evidence and source scope](../backend/docs/ingredient-evidence-sources.md)

Alternative suggestions use the offline catalog and compare like categories and compatible nutrient bases. The report shows shared-nutrient improvements, trade-offs and evidence gaps, applies selected dietary preferences and filters known allergen conflicts. A category can show shopping guidance when no comparable candidate qualifies. Market and label-source information matter because brands can sell different formulations under similar names.

### Personalization criteria

The Health Score uses the same nutrient inputs for every report. Personal suitability checks the label against selected preferences and puts confirmed ingredient and declaration conflicts first. A possible match, precautionary statement, or shared equipment declaration is presented with the original evidence. A readable label with no matching text and an unreadable or disputed declaration produce separate findings. [FDA food allergy labeling](https://www.fda.gov/food/nutrition-food-labeling-and-critical-foods/food-allergies)

- Diabetes considers total carbohydrates, total and added sugars, serving size, beverage category and listed sweeteners. A sweetened soft drink or juice above 2.5 g sugars per 100 mL prompts a lower-sugar or unsweetened drink comparison. Solid foods above 22.5 g total sugars per 100 g receive a high-sugar finding. These are label comparison points. Available total carbs guide other food comparisons, including products labelled zero sugar. [CDC diabetes meal planning](https://www.cdc.gov/diabetes/healthy-eating/diabetes-meal-planning.html) · [FSSAI nutrient comparisons](https://www.fssai.gov.in/docs/food-law/regulations/Compendium_Advertising_Claims_Regulations_14_12_2022.pdf#page=9) · [UK front-of-pack guide](https://assets.publishing.service.gov.uk/media/5a80cd03ed915d74e33fc7c5/FoP_Nutrition_labelling_UK_guidance.pdf)
- Blood pressure findings use sodium, including sodium equivalents from declared salt. Heart findings consider saturated fat, trans fat and sodium. For serving amounts, the app highlights sodium or saturated fat at 20% or more of the FSSAI adult labelling reference, using the FDA's label interpretation convention. When serving amounts are unavailable it uses the UK density bands of more than 600 mg sodium or 5 g saturated fat per 100 g, and more than 300 mg sodium or 2.5 g saturated fat per 100 mL. These comparisons describe the label. Individual targets come from the user's care plan. [FSSAI adult label references](https://stg-old.fssai.gov.in/upload/uploadfiles/files/Comp_Labelling%20Display_Version%20VIII_09_09_2025.pdf#page=10) · [FDA daily reference interpretation](https://www.fda.gov/food/nutrition-facts-label/how-understand-and-use-nutrition-facts-label) · [UK front-of-pack guide](https://assets.publishing.service.gov.uk/media/5a80cd03ed915d74e33fc7c5/FoP_Nutrition_labelling_UK_guidance.pdf)
- Kidney disease findings surface available sodium, protein, potassium and phosphorus quantities. Phosphate ingredients and potassium chloride are flagged separately from mineral amounts. PKU findings distinguish an aspartame or phenylalanine declaration, a printed quantity and missing information. Total protein remains a separate label quantity. These optional nutrients can be entered from the printed panel during review. [NIDDK chronic kidney disease nutrition](https://www.niddk.nih.gov/health-information/kidney-disease/chronic-kidney-disease-ckd/healthy-eating-adults-chronic-kidney-disease) · [FDA aspartame and PKU](https://www.fda.gov/food/food-additives-petitions/aspartame-and-other-sweeteners-food)
- Celiac, gluten-free, dairy-free, vegetarian and vegan findings check scoped ingredient and declaration evidence. Confirmed conflicts and precautionary warnings take priority. Supported declarations use explicit product-level wording or a confirmed vegetarian symbol. [NIDDK celiac disease nutrition](https://www.niddk.nih.gov/health-information/digestive-diseases/celiac-disease/eating-diet-nutrition) · [FDA guide to allergen labels](https://www.fda.gov/consumers/consumer-updates/have-food-allergies-read-label)
- The lower-sugar, lower-sodium, lower-fat, lower-calorie and fibre goals use the FSSAI label comparison values for solids and liquids. The app uses 5 g protein per serving as a comparison guide, equivalent to 10% of the FDA label reference. Goals describe the individual nutrient. The catalog ranks improvements relevant to the strongest supported concerns and compares selected goals on equivalent bases. Known ingredient conflicts are excluded. Precautions, missing evidence and nutritional trade-offs remain visible. [FSSAI nutrient comparisons](https://www.fssai.gov.in/docs/food-law/regulations/Compendium_Advertising_Claims_Regulations_14_12_2022.pdf#page=9) · [FDA nutrient reference values](https://www.fda.gov/food/nutrition-facts-label/daily-value-nutrition-and-supplement-facts-labels)

Preference changes rebuild analysis on the LabelLens server from the same verified or extracted values. Clear All restores the general report. Label Q&A uses the current local report and its evidence.

The **For you** summary gives priority to confirmed selected allergies. Findings that share evidence and an action identify all affected preferences in one card. Secondary findings and evidence expand on demand. Printed amounts and compatible calculated portions follow the nutrition selector, while the general Health Score keeps its calculation basis. Alternative cards prioritize comparable products with an Indian-market source when preference and trade-off evidence is comparable.

## Local storage and API

The gateway uses its own Label Scanning database, SQLite by default. The Alembic chain and startup seed are shared by SQLite and supported PostgreSQL installations. Product records hold source identity, GTIN, category, serving information, ingredients and evidence. Child nutrient rows hold labeled quantities, units and bases. Ingredient aliases, identifiers, rules and supporting sources have their own records. Accounts and profiles use dedicated tables. An authenticated save records the reviewed input and report in an atomic scan transaction. Guest OCR images are temporary request files. The installed PWA caches the shell and build assets and skips API responses and media.

| Route under `/api/label` | Contract |
| --- | --- |
| `POST /extract/label` | Repeat the multipart `file` part for one to four photos. Set `scan_mode=ai` for Gemini or use the default `offline` mode. Optional `role` parts follow photo order and accept `auto`, `front`, `nutrition`, `ingredients` or `barcode`. Each photo allows 15 MiB and 25 megapixels. The response includes primary readings, separate columns, conflicts, per-photo evidence, barcodes and validation. |
| `POST /analyze/product` | Analyze selected basis and nutrient measurements, package identity, ingredients, declarations and optional preferences. `corrections_confirmed` identifies manual review. `save_to_history` requires authentication. |
| `POST /analyze/label-compliance` | Inspect label text, date and license structure, dietary marks and correction evidence. A structurally valid license still requires official lookup to confirm status. |
| `POST /analyze/product/question` | Answer from the report deterministically. |
| `POST /analyze/product/ask` | Answer deterministically by default. An explicit `allow_external: true` can route an eligible question to a configured provider. Personalized reports use the deterministic path. |
| `GET /scans` and `GET /scans/{scan_id}` | Return only the authenticated user’s saved history. |

The scan endpoint enforces a per-client limit, a streamed multipart byte limit and a two-photo CPU concurrency bound. The PWA can open the cached app shell without a connection. New analysis needs the running gateway and can run without internet access. The phone uses the gateway for inference. Browser cameras require localhost or a secure HTTPS origin. The gateway binds to loopback and keeps provider credentials server-side. [Mounted OpenAPI schema](http://127.0.0.1:8000/api/label/openapi.json)

## Gemini configuration

Create a Gemini API key in Google AI Studio. Add these settings to the ignored `.env` at the repository root, then restart the gateway and select **AI Scan**. `GEMINI_MODEL` overrides the shared `AI_MODEL` for photo scans. [Google AI Studio API keys](https://aistudio.google.com/api-keys)

```dotenv
GEMINI_API_KEY=your-key-here
GEMINI_MODEL=gemini-3.5-flash-lite
DISABLE_GEMINI_VISION=false
```

For isolated verification with real Gemini, start the gateway with both `--verification-state .work/your-new-state` and `--allow-gemini-scan`. The upload sends image data and numbered photo references. Analysis, user preferences, and package comparisons stay on the LabelLens server.

## Isolated verification

Start each verification instance in a new ignored directory and use its explicit loopback URL. Verification mode forces isolated SQLite state and an instance-specific signing key. HTTP and browser suites check the gateway's verification marker before submitting test data. Unit tests clear inherited database settings. Benchmarks seed an in-memory catalog and use a new output path per run.

```powershell
$env:EXTRACT_LABEL_RATE_LIMIT_REQUESTS = "100"
$env:PRODUCT_ASK_RATE_LIMIT_REQUESTS = "100"
./start_windows.ps1 --port 18761 --device cpu --verification-state .work/verification-new
```

Run the clients in a second terminal.

```powershell
$env:LABELLENS_TEST_URL = "http://127.0.0.1:18761"
./.runtime/label/Scripts/python.exe -m pytest -q tests/test_unified_http.py
node tests/browser_walkthrough.mjs
```

Use the default 10 scans and 20 Q&A requests per 60 seconds in a fresh instance when verifying rate limits. Set `LABELLENS_TEST_PWA_OFFLINE=1` for the browser's separate cached-shell check.

## Evaluation method

The synthetic control, earlier development photographs and the prior four-product set are regression data. The December holdout records source URLs, image hashes, license information and manual transcriptions from the pictured packaging. The evaluator requires agreement on amount, unit and basis for an exact field and includes scan failures in the denominator. The holdout is a small check across different packages and photo qualities. [Development manifest](../tests/fixtures/label-ocr-holdout.json) · [Prior four-product manifest](../tests/fixtures/label-ocr-independent.json) · [December holdout manifest](../tests/fixtures/label-ocr-release-holdout.json) · [Open Food Facts licensing](https://openfoodfacts.github.io/openfoodfacts-server/api/tutorials/license-be-on-the-legal-side/)

Download the specific photo revisions in a manifest to one local directory. To reproduce a real-photo run after setup, point the evaluator there and choose an output path inside `.work`.

```powershell
$run = New-Guid
./.runtime/label/Scripts/python.exe tests/evaluate_packaged_labels.py --manifest tests/fixtures/label-ocr-release-holdout.json --photos .work/label-photos --output ".work/label-holdout-$run.json"
```

English recognition can miss small, curved, reflective and compressed print. The parser recognizes selected multilingual headings and aliases. Calendar dates with unresolved day/month order stay in review. Catalog matches, product-category results and allergen findings depend on readable evidence and the scope of the local catalog. A physical mobile camera and an externally hosted HTTPS tunnel require environment-specific verification.

Production retains Tesseract. The earlier local EasyOCR and RapidOCR trials did not improve exact field extraction on their comparison sets. A fresh binary-only PaddlePaddle resolver check for Windows, CPython 3.14 found no compatible distribution on PyPI or the official CPU index. No alternate recognition engine was added. ZXing-C++ 3.2.2 added a 1.2 MB Windows download for barcode decoding. [Earlier EasyOCR comparison](LABEL-OCR-ACCURACY.md) · [Earlier RapidOCR comparison](ADVANCED-LABEL-VERIFICATION.md) · [PaddlePaddle installation](https://www.paddlepaddle.org.cn/documentation/docs/en/install/pip/windows-pip_en.html) · [ZXing-C++ distributions](https://pypi.org/project/zxing-cpp/)

## Verified status

The following verification was rerun on December 18, 2026, against the preserved `integration/food-scan` worktree:

- Backend: 648 tests passed. Frontend: 73 tests passed.
- Unified HTTP acceptance: 18 tests passed against a local gateway that reported `verification: true`.
- Chrome: the standard scan/report/camera/correction walkthrough, report comparison and keyboard walkthrough, 26-preference replay, and offline PWA/private-cache walkthrough all passed. The preference replay made no additional extraction request. No browser console errors were recorded.
- Ruff, Oxlint, production frontend build, and `git diff --check` passed.
- Current replay of the pinned, three-product Offline OCR holdout: 23 / 25 exact nutrition fields, 0 incorrect, 0 wrong basis and 2 missing. Median was 11.260 seconds and p95 was 21.604 seconds. This is a small sample, not a broad-market accuracy claim. Strict ingredients were 6 / 15 and allergens 5 / 9; exact product names were 0 / 3.
- The separate archived 24-product OCR suite remains 81 / 181 exact, with 0 incorrect, 100 missing and 0 wrong-basis fields. Other historical cohorts are documented separately in [the OCR accuracy report](LABEL-OCR-ACCURACY.md).
- Historical AI photo results are 113 / 117 development and 39 / 43 holdout. Those results predate the final qualifier fix and were not rescored in this verification. Retail identity remains limited: 4 / 10 development and 1 / 4 holdout in the AI audit; the current independent Offline OCR run identified 0 / 3 exact retail names. The probable-match behavior is covered by synthetic tests only.
- Saved-evidence tests cover repeated history persistence, qualifier restoration, legacy reports and deterministic local Q&A. All 26 supported preferences were exercised by tests and cached browser replays. No live Gemini or external product-data calls were made.
- The clean-seeded reference catalog has 132 products across 17 categories, including 25 India-associated source records. Two products have a barcode plus a separate barcode source URL. The 300-product target remains unmet.
- Ingredient knowledge has 40 records (13 verified, 2 provisional, 6 review-required, 19 unverified), 104 ingredient aliases, 27 additive-tagged records, 14 allergen groups and 146 allergen aliases. Coverage and evidence quality remain incomplete.

The three-product holdout's 92% exact field result does not erase the broader 24-product suite's limited coverage or establish general accuracy. Curved, reflective, compressed and ingredient-only photos remain difficult; identity and comparable-alternative coverage remain low. The OCR holdout output is in the ignored `.work/comprehensive-upgrade/independent-offline-current.json`. Browser evidence is in `.work/comprehensive-upgrade/`.
# Optional Open Food Facts barcode lookup

Set `OPEN_FOOD_FACTS_ENABLED=true` to enable the supplementary endpoint
`GET /api/label/catalog/barcode/{gtin}`. Configure `OPEN_FOOD_FACTS_USER_AGENT` with
an app name/version and contact, and optionally set the request timeout. The
provider is queried only by barcode; requests contain no photos or health
preferences. Results carry explicit source and license metadata and remain
suggestions: they are not merged into photographed nutrition calculations.
The lookup is disabled by default and fails open on provider errors.

Open Food Facts currently recommends API v3.6 for reads. Its documented read
limit is 15 product requests/minute/IP. Database data uses ODbL and Database
Contents License terms; product images are CC BY-SA. Review attribution,
share-alike and database obligations before redistributing records or images.
See the [official API guide](https://openfoodfacts.github.io/openfoodfacts-server/api/)
and [license guidance](https://openfoodfacts.github.io/openfoodfacts-server/api/tutorials/license-be-on-the-legal-side/).

