# Label Scanning backend

The unified launcher starts the FastAPI label backend, applies the Alembic migrations, and seeds the offline ingredient and product catalogs. Follow the [root setup guide](../README.md) for Windows and macOS. The live gateway serves the application at `http://127.0.0.1:8000` and mounts this backend under `/api/label`.

[Label Scanning architecture, extraction and verification](../docs/LABEL-SCANNING.md)

## Configuration

The unified launcher stores Label Scanning state in its own SQLite database. Set `LABEL_DATABASE_URL` in the root environment to use PostgreSQL instead. For standalone backend development, use `DATABASE_URL` and a stable, locally generated `JWT_SECRET_KEY` of at least 32 bytes. The standalone examples are in [backend/.env.example](.env.example).

Tesseract and English language data are installed separately from the Python packages. Set `TESSERACT_CMD` if the executable is outside the normal search paths. Label OCR, barcode evidence, the bundled catalog, nutrient rules and deterministic Q&A run locally.

### Optional PP-OCRv5 detection and recognition

The English PP-OCRv5 recognizer reads ruled-table cells. On weak nutrition scans, the PP-OCRv5 detector proposes text regions that can be read at source resolution and associated by row and printed amount header. Tesseract supplies page text, ruled-table headings and independent reads of uncertain crops. Both ONNX sessions use the CPU provider.

Include `-LabelOcrModels` in Windows setup or `--label-ocr-models` in macOS setup. For an existing Windows installation, run these commands from the project root.

```powershell
.runtime/label/Scripts/python.exe -m pip install -r backend/requirements-ppocr.txt
.runtime/label/Scripts/python.exe runtime/install_label_ocr.py
.runtime/label/Scripts/python.exe runtime/install_label_ocr.py --verify-only
```

On macOS, use `.runtime/label/bin/python`. The installer reuses files that already match the pinned SHA-256 checksums and verifies each download before installing it. The runtime verifies the same files before it opens an ONNX session. It reads from `.runtime/label-ppocr` and `.runtime/label-ppocr-det`, with optional overrides `LABELLENS_PPOCR_MODEL_DIR` and `LABELLENS_PPOCR_DET_MODEL_DIR`. Scans use local models after installation. Missing or unusable detection assets leave the ruled-table and Tesseract paths available. Missing recognition assets leave Tesseract available. PaddlePaddle publishes both exports under Apache 2.0. [Pinned recognizer](https://huggingface.co/PaddlePaddle/en_PP-OCRv5_mobile_rec_onnx/tree/3fafbc3b5dcf93dd72add9f48368be8a3a2cd33b) · [Pinned detector](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det_onnx/tree/e6f4fa85f00e168c862bc462aebca69eef9b3d3d)

The Q&A route answers locally by default. For eligible questions, `allow_external: true` enables a configured Gemini or OpenAI provider. Configure `AI_PROVIDER`, `AI_API_KEY` and an available `AI_MODEL` on the server. Provider errors fall back to a deterministic response. Personalized requests use the local path. AI Scan explicitly sends up to four packaging photos to Gemini for structured extraction. `DISABLE_GEMINI_VISION=true` disables AI Scan. [Gemini setup](../docs/LABEL-SCANNING.md#gemini-configuration)

Image extraction and hosted Q&A have separate per-client rate limits. The defaults are 10 extractions and 20 questions in 60 seconds. Tune them using the rate-limit settings in [.env.example](../.env.example). The counters live in each backend process. Configure an exact `CORS_ALLOWED_ORIGINS` allowlist when accessing the backend from a separate frontend origin.

## API

The routes below are relative to the Label Scanning backend. Add the `/api/label` prefix at the unified gateway.

| Endpoint | Behavior |
| --- | --- |
| `GET /health` | Backend and local capabilities status |
| `POST /extract/label` | One to four same-package images as repeated multipart `file` parts, each up to 15 MiB. Optional `role` parts follow photo order. Returns extracted fields, evidence and review requirements. |
| `POST /analyze/product` | Analyzes the submitted values and declarations. Accepts guest `scan_preferences`, signed-in profile settings, manually reviewed fields and an optional checksum-validated `barcode`. |
| `POST /analyze/label` and `POST /analyze/nutrition` | Existing label and basic nutrition contracts |
| `POST /analyze/ingredients` and `GET /additives/knowledge-base` | Ingredient and additive evidence, including source scope and verification status |
| `POST /analyze/label-compliance` | Packaging observations and fields that require verification |
| `POST /analyze/product/question` and `POST /analyze/product/ask` | Deterministic and optionally hosted Q&A from supplied report context |
| `POST /analyze/personalized` | Signed-in personalized analysis using the reviewed-label contract |
| `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `GET /profile`, `PUT /profile` | Account access and saved preferences |
| `GET /scans` and `GET /scans/{scan_id}` | Authenticated saved scan history |

Guests can change preferences and rerun product analysis from the reviewed report fields. Saved history requires authentication and a request to save. Scan images are handled in the extraction request. User profiles and saved reports use the local database. Browser access tokens live in memory and expire on the server.

## Health Score and daily contributions

The experimental LabelLens Health Score models three nutrient penalties. The weights are 35 points for sugars, 35 for sodium and 30 for saturated fat. The denominators are 50 g, 2,000 mg and 22 g respectively. Each penalty is `weight × min(comparison_amount / denominator, 1)`. The score is `round(100 − sum(penalties))`, bounded to 0–100. Two usable nutrient categories are required.

Version 1 used the printed amount directly, including amounts per serving. Version 2 converts a metric serving to a comparable per-100 g or per-100 ml amount and preserves the reported value and basis in each factor. A declared nonmetric serving can yield a serving-only score. A package-only declaration requires a supported comparison basis before scoring. Grams and millilitres retain separate bases.

For example, a 25 g serving containing 5 g total sugar, 250 mg sodium and 2 g saturated fat scored 89 under version 1. Version 2 uses 20 g total sugar, 1,000 mg sodium and 8 g saturated fat per 100 g, scoring 58. A label printing those same per-100 g amounts now yields the same score.

A partial score interval covers the possible penalties for missing categories. A valid total sugar reading provides the sugar penalty. When only added sugar is available, it sets the minimum sugar penalty and the interval accounts for the unknown total. A printed zero is usable evidence. A sodium reading takes precedence over the sodium equivalent of declared salt. The conversion is 400 mg sodium per 1 g salt.

Daily contribution is a separate calculation. When the label states a matching metric serving size, the report uses that quantity and retains the printed density beside it. Otherwise the contribution is explicitly scoped to the available basis. FSSAI adult labeling references are 50 g added sugar, 2,000 mg sodium and 22 g saturated fat per day. The 50 g comparator for total sugar and contribution bands below 15%, 15–30%, and above 30% are LabelLens conventions. The Health Score is an experimental nutritional assessment. [FSSAI Labelling and Display Regulations, §5(3)(b)](https://stg-old.fssai.gov.in/upload/uploadfiles/files/Comp_Labelling%20Display_Version%20VIII_09_09_2025.pdf#page=10)

LabelLens retains the version 2 calculation for existing and new reports. A broader profiling model such as Nutri-Score uses additional components such as fruit and vegetable content, fibre and protein, along with category-specific rules. Many scanned panels omit those inputs. The LabelLens comparison describes three nutrient readings and reports uncertainty when the readings are incomplete. [Santé publique France Nutri-Score methodology](https://www.santepubliquefrance.fr/en/Nutri-Score)

## Ingredient, allergen and catalog evidence

The December 2026 clean seed contains 40 ingredient records, 104 ingredient aliases, 14 allergen groups and 146 allergen aliases. The persisted ingredient records include 13 verified, two provisional, six review-required and 19 unverified entries. The additive scanner has 39 entries. Codex records identify additive names and functions with dated sources. Regulatory use depends on food category, jurisdiction and applicable conditions. Ingredient matches and cross-contact warnings retain their source wording. Generic terms such as “nuts” can require verification. [Codex GSFA](https://codex.fao.org/codex-texts/codex-online-databases/gsfa) · [FDA food allergen labeling](https://www.fda.gov/consumers/consumer-updates/have-food-allergies-read-label)

The clean catalog has 132 products across 17 categories, including 25 India-associated records. Two products have barcode-specific source links. Nutrition is available for all 132, including comparable sugar, sodium or salt, and saturated fat for 128. Eleven products have explicit declared-allergen or precautionary evidence. The catalog stores public label facts with source details. The FoodData Central snapshot retains CC0 provenance. [USDA data policy](https://fdc.nal.usda.gov/data-documentation.html) · [All-Bran Flakes SmartLabel](https://smartlabel.kelloggs.com/en_CA/Product/Index/00064100219038) · [Parle-G family pack GTIN](https://order.asiaexpressfood.nl/en/6630-1-parle-g-koekjes-familiepak)

Alternative ranking compares shared nutrients within a category on compatible mass or volume bases. Product style, dietary restrictions and selected goals affect ranking, and known conflicts exclude candidates. A result shows improvements, trade-offs, missing values and evidence from the stored record. Check the current packaging when ingredients or allergen warnings are incomplete.

### Community product catalog

Startup seeds `app/data/open_food_facts_community.jsonl` idempotently after the reference catalog. The bundled snapshot contains 127 India-tagged Open Food Facts records fetched from the official staging category-search API; records remain marked `community`, have no manufacturer verification date, and expose their source URL, market, category, completeness and source metadata to recommendation results. Empty allergen fields remain unknown. Product images are not bundled or displayed. See the snapshot-specific [attribution and license terms](app/data/OPEN-FOOD-FACTS-ATTRIBUTION.md).

To refresh a bounded, reviewable snapshot, use `scripts/sync_open_food_facts.py` with a contactable User-Agent. It filters for a valid GTIN, India market tag, at least 70% community completeness, four distinct nutrients and plausible amounts. Search calls are spaced to the documented Open Food Facts limit. Category results from staging remain staging data. The apply path requires an explicit database URL; use a disposable verification database for imports and never point it at normal state during review.

```powershell
./.runtime/label/Scripts/python.exe backend/scripts/sync_open_food_facts.py `
  --api-base https://world.openfoodfacts.net --staging-auth `
  --category yogurt --category paneer --category juice `
  --output .work/off-review.jsonl `
  --user-agent "LabelLens/1.0 (catalog-contact@example.org)"
```

Official documentation and terms: [Open Food Facts API](https://openfoodfacts.github.io/openfoodfacts-server/api/) and [license guidance](https://openfoodfacts.github.io/openfoodfacts-server/api/tutorials/license-be-on-the-legal-side/).

Personalized vegetarian findings follow the Indian packaged-food declaration convention, which treats egg ingredients as non-vegetarian. Vegan checks also look for dairy, honey and other named animal-derived ingredients. Both rules report the matched ingredient or explicit declaration. [FSSAI Labelling and Display Regulations, §5(4)](https://stg-old.fssai.gov.in/upload/uploadfiles/files/Comp_Labelling%20Display_Version%20VIII_09_09_2025.pdf#page=13)

IBS and gout remain recorded preferences with an unavailable condition assessment. Kidney-related reports can surface sodium evidence and indicate missing kidney-specific evidence, including potassium and phosphorus. The findings describe label evidence and its gaps.

## Persistence and verification

SQLAlchemy models in `app/models` represent accounts, preferences, products, nutrients by basis, ingredient evidence, scans and analysis reports. Pydantic validates API inputs. Repositories use request-scoped sessions. Alembic defines the schema history. Catalog seeds are idempotent and preserve existing independently imported records when source identities conflict. Barcode-specific source URLs are optional and independent of a record's general verification date. Equivalent GTINs with different zero padding are checked during imports. [Test and benchmark isolation](../docs/LABEL-SCANNING.md#isolated-verification)

From the repository root on Windows, use the project environment to run backend checks.

```powershell
.runtime/label/Scripts/python.exe -m pytest -q backend/tests
.runtime/label/Scripts/ruff.exe check backend
```
