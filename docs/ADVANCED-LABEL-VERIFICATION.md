# Advanced LabelLens verification

November 30, 2026. Windows with local English Tesseract and CPU inference.

The catalog, tests and measured timings on this page describe the November 30 run. [December Label Scanning verification](LABEL-SCANNING.md#verified-status)

The baseline was the working tree at the start of this upgrade, including the previous uncommitted fixes. Both revisions received identical image bytes. A nutrient matched only when the amount, unit, and measurement basis matched the package. Ingredient and allergen results use normalized item sets. The sample sets are small and do not estimate population accuracy.

## Measured results

| Metric | Baseline | Upgrade |
| --- | ---: | ---: |
| Local package-photo nutrient values | 22 / 36 (61.1%) | 23 / 36 (63.9%) |
| Separate public holdout nutrient values | 15 / 62 (24.2%) | 17 / 62 (27.4%) |
| Local product category | 1 / 7 | 4 / 7 |
| Local benchmark median latency | 4.25 s | 6.30 s |
| Public holdout median latency | 6.38 s | 8.18 s |

The extra correct local value was saturated fat on the low-contrast noodle crop. The held-out checks recovered additional readings on Parle and Amul packaging. The upgrade still falls short of a substantial real-photo accuracy increase. Curved packaging, low-contrast text, and extremely small embedded tables remain failure cases. The holdout timings are spot measurements with other verification processes active.

The annotated local allergen subset returned 8 correct terms with 0 false positives and 5 missed terms in each revision, for 100% precision and 61.5% recall on this sample alone. The local control ingredient list matched 6 of 6 items in both revisions. The public ingredient subset had 1 true positive, 1 false positive, and 23 missed items in each revision, so ingredient extraction remains a material gap.

The complete control score stayed at 51 out of 100 and changed to 63 after a browser correction. The photographed noodle panel has two assessed scoring categories. It previously displayed 88 as a point value and now displays 53–88. Recommendation relevance was checked in HTTP and Chrome tests against expected style, nutrient basis, lower sodium, provenance, known allergy conflicts, and private reviewed history.

RapidOCR 3.10.0 with ONNX Runtime 1.32.0 was run locally with network blocked. Its raw-box text with the shared parser matched 8 of 36 values. All exact matches were on images that the Tesseract baseline already read. A fallback limited to those exact matches would add zero correct fields. The RapidOCR process peaked at about 360 MiB working set and its isolated installation occupied 295.7 MiB, including dependencies. Median model-pass latency was 1.45 s. The production configuration continues to use Tesseract alone. [RapidOCR installation reference](https://github.com/RapidAI/RapidOCRDocs/blob/main/docs/install_usage/rapidocr/install.en.md)

## Reference catalog

The offline catalog contains 114 records across 15 categories. The 103 additions include seven India-market labels and 96 FoodData Central industry-provided label records. The October 2026 FoodData Central archive inspected here had no India-market rows. Its export labels include Indian brands such as Parle, Britannia, Deep Indian Kitchen, Gits, and Haldiram's. The records retain label-market provenance and verification dates. Missing nutrients and missing precautionary information remain unknown.

The snapshot generator accepts the public CSV archive, retains products with qualifying nutrients and serving information, and rejects conflicting duplicate amounts. Startup seeds the snapshot from local files into SQLite. The source records document package nutrition and ingredients as available. Availability and formulation can differ by market. [FoodData Central documentation](https://fdc.nal.usda.gov/GBFPD_Documentation/) · [Public downloads](https://fdc.nal.usda.gov/download-datasets/) · [Example India-market manufacturer label](https://www.maggi.in/en/product/maggi-masala-cuppa-noodles/)

## Behavior

- Tesseract now uses package-detail and region-specific passes, alternate grid geometries, and conservative reconstruction of inline and multilingual panels. The fallback can isolate uniform margins, enlarge small print, and adapt polarity and contrast. An enhanced image can locate the grid while numeric crops retain pixel evidence from the source image.
- Product identification accepts exact printed name and brand evidence from the catalog. Category inference also uses specific terms on front and back panels. The catalog does not fill missing nutrition readings. Manual correction is available when package identity remains uncertain.
- The existing fully covered Health Score formula remains in use. Partial results show the range of possible penalties from the missing categories. The interface and grounded Q&A present that range without a color classification. The report exposes nutrient deductions and experimental status.
- Recommendations prefer comparable styles and common measurement bases. They exclude known conflicts, explain nutrient improvements, and indicate when allergen evidence is incomplete. Scanned allergen evidence retains separate declaration, ingredient, and shared-equipment categories. [FDA label guidance](https://www.fda.gov/consumers/consumer-updates/have-food-allergies-read-label)

## Reproduction

Run tests/evaluate_packaged_labels.py with --backend, --manifest, --photos, and --output. Use tests/fixtures/label-ocr-photo-regressions.json for the local set, and tests/fixtures/label-ocr-holdout.json for the separate public-image set. The latter links the exact photo revisions. The local annotations correct a mislabeled Britannia package and match the Cadbury variant visible in the photo. Both revisions used the corrected annotations. [Previous OCR report and packaging image sources](LABEL-OCR-ACCURACY.md)

Run backend/app/scripts/build_branded_reference.py with the USDA branded CSV archive, output JSON path, and --verified-on 2026-11-30 to reproduce the snapshot.

## Automated and live verification

- LabelLens backend: 403 tests passed. Food Scan backend: 304 tests and 737 subtests passed.
- Frontend: 42 tests passed. Ruff, Oxlint, the production build, and 18 unified HTTP integration tests passed.
- Fresh SQLite state contained 114 records with verification dates. The normal application database was migrated and seeded in place.
- Chrome passed both scanners, simulated capture, grouped report layout, responsive widths from 360 to 1408 CSS pixels, both themes, corrections, personalization, grounded Q&A, and the real dairy label. The Chrome console reported zero errors. The offline gateway blocked non-loopback Python network connections and Chrome used a loopback proxy that rejected internet requests. Physical webcam capture was outside this run.
- The normal application was restarted at http://127.0.0.1:8000. The home page and both module health endpoints returned HTTP 200.

## Files changed in this upgrade

- OCR and scoring in backend/app/services/image_intelligence.py, label_ocr.py, label_parser.py, nutrition_table_ocr.py, and nutrition.py.
- Product identification, recommendations, and allergen aliases in backend/app/services/product_analysis.py, product_categories.py, and ingredient_allergen_aliases.py.
- Catalog in backend/app/data/reference_products.py and branded_reference_snapshot.json, with the generator in backend/app/scripts/build_branded_reference.py. Database changes are in backend/app/models/catalog.py, backend/app/schemas/catalog.py, the fcb731ac12f9 migration, and backend/app/services/product_import.py. backend/main.py keeps an incomplete score's upper bound out of the saved scalar score.
- Report and Q&A in frontend/src/features/nutrition/NutritionReport.jsx, NutritionWorkspace.jsx, ProductQuestionAnswer.jsx, and labelResults.js.
- Verification in backend/tests/test_label_parser.py, backend/tests/test_product_import.py, tests/test_unified_http.py, tests/browser_walkthrough.mjs, tests/evaluate_packaged_labels.py, and tests/fixtures/label-ocr-photo-regressions.json.
