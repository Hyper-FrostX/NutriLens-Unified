# Packaged label OCR accuracy

The November results below describe historical development runs. Photos used to tune the OCR now serve as regression cases. The December verification uses a separate, pinned photo set in addition to paired development runs. [December results and evaluation protocol](LABEL-SCANNING.md#evaluation-method)

## December 18 current frozen-set re-evaluation

The current Offline Scan pipeline was rerun against the previously frozen three-product Indian-market holdout. The manifest and five photo hashes were unchanged. No implementation was tuned against this holdout.

| Set | Exact nutrition fields | Incorrect | Wrong basis | Missing | Median | p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen three-product holdout, first observations | 23 / 25 | 0 | 0 | 2 | 11.260 s | 21.604 s |

This is 92% exact field recall and 100% precision among accepted fields on five photographs from three products; it is not evidence of broad market accuracy. Strict ingredient matches were 6 / 15 (0 false positives, 9 false negatives), allergen matches were 5 / 9 (0 false positives, 4 false negatives), and exact product names were 0 / 3. Two nutrient readings on the Parle-G nutrition case were withheld. The run used an in-memory SQLite catalog and made no network or Gemini calls.

Reproduce the exact run with the pinned manifest and local photo bytes:

```powershell
.\.runtime\label\Scripts\python.exe tests\evaluate_packaged_labels.py --manifest .work\phase6-hybrid-20261213165818\unseen\frozen-manifest.json --photos .work\phase6-hybrid-20261213165818\unseen --output .work\comprehensive-upgrade\independent-offline-current.json
```

The manifest hash was `a900b55fcfb4d35e8d6bbf3911ac43b79d772345840cf14f5d835a335a213f83`. The detailed per-case output is in the ignored `.work/comprehensive-upgrade/independent-offline-current.json`.

The separate 24-product suite remains 81 / 181 exact, with 0 incorrect, 100 missing and 0 wrong-basis fields. Other archived regression suites measured 50 / 62 development, 10 / 21 Saffola/Amul, 34 / 62 on the seven-product suite, 32 / 52 over repeated four-product scans, and 71 / 72 on the synthetic control. These are different cohorts and must not be combined into one accuracy percentage.

## December 11 Tesseract benchmark (historical)

The current production Tesseract pipeline was evaluated with the existing
`tests/evaluate_label_ocr.py` and `tests/evaluate_packaged_labels.py`
evaluators. The independent run used two scans per case and a new output path.

| Set | Exact fields | Incorrect | Missing | Median | p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synthetic control suite | 71 / 72 | 0 | 1 | 2.370 s | 7.979 s |
| Development real-photo set | 20 / 62 | 0 | 42 | 9.649 s | 21.958 s |
| Independent four-product set, first observations | 13 / 26 | 0 | 13 | 10.282 s | 36.926 s |
| Independent four-product set, two repeated scans | 26 / 52 | 0 | 26 | 10.156 s | 36.926 s |

The independent set contains 4 unique products and 7 unique photographs.
All 4 cases repeated identically. The current independent run improved from the
pinned baseline of 18 / 52 exact fields with 2 incorrect and 32 missing fields,
but p95 latency increased. The 50% exact recall remains below the stated 80%
independent engineering target.

The current development set contains 8 unique products and 13 photographs.
It produced 5 allergen true positives, 0 false positives and 3 false negatives.
Ingredient extraction produced 0 true positives, 1 false positive and 24 false
negatives. These results are small and should not be generalized to a broad
market population.

## November 29 repair benchmark

The baseline was the fetched `3e91fb6` backend. All Tesseract comparisons used the same image bytes on Windows with Tesseract `5.5.3.20260724`, English language data, and the existing Python 3.14 environment. Timings are single-run wall-clock measurements on the same workstation. They include image preprocessing, OCR and extraction.

The local regression set contains a checked-in synthetic biscuit image, its EXIF, quarter-turn, blur and dim-light variants, ingredient and nutrition crops of the same label, the local two-panel cereal photograph, a rectified crop of its cereal panel, and a meal photograph used for rejection. The biscuit transcript and the cereal values were checked against the pixels. The cases derived from one source are repeated conditions rather than independent products.

The separate real-photo set has 13 images of biscuits, crisps, noodles, whey powder, milk, cola and chocolate spread. It includes multiple packages with separate ingredient, nutrition or front photos, ruled and multilingual tables, small print, wrinkles, shadow and reflections. Annotations were transcribed from the pictured packaging. Front photos contribute to product-name accuracy. Nutrition fields outside the documented field set and unreadable printed values were excluded. The exact photo revisions and annotations are recorded in the fixture manifest. The source photos are available from Open Food Facts contributors under the Creative Commons Attribution ShareAlike license. [Fixture annotations](../tests/fixtures/label-ocr-holdout.json) · [Source license](https://openfoodfacts.github.io/openfoodfacts-server/api/tutorials/license-be-on-the-legal-side/)

### Local regression set

| Metric | Baseline | Final repair |
| --- | ---: | ---: |
| Expected nutrient fields detected | 67 / 73 | 69 / 73 |
| Exact numeric amount | 67 / 73 | 69 / 73 |
| Correct unit among detected fields | 67 / 67 | 69 / 69 |
| Exact amount, unit and basis together | 67 / 73 | 69 / 73 |
| Correct nutrition basis | 8 / 8 | 8 / 8 |
| Exact product name on the annotated control views | 0 / 6 | 6 / 6 |
| Exact ingredient precision and recall | 41 / 42 each | 42 / 42 each |
| Mean normalized character and word error rate | 2.01% and 16.42% | 1.82% and 14.65% |
| All expected nutrients exact on one view | 5 / 8 | 6 / 8 |
| Successful, partial, review required, insufficient | 6, 4, 0, 1 | 5, 3, 2, 1 |
| Meal photograph rejected | 1 / 1 | 1 / 1 |
| Median processing time | 4.93 s | 2.61 s |

The real cereal crop recovered seven of ten printed quantities with the correct basis and units, up from six. The original two-panel cereal image now requires review. The more conservative scoring gate accounts for part of the change in outcome counts. Character and word errors use case-folded OCR and collapsed whitespace against the six complete control transcripts. Ingredient matches use case-folded, punctuation-normalized top-level entries, including the text inside compound ingredients.

### Real packaging photos

The first pass on this independent photo set exposed a regression from 10 to 5 exact nutrition fields. Review showed that borders broke up table rows and that low confidence from adjacent percent signs and label graphics suppressed readable quantities. The final revision adds a table-rule suppression candidate, checks the amount token's confidence when that token can be identified, and handles printed calories from fat separately. The final results are a recheck on the same photos after diagnosing the regression.

| Metric | Baseline | First pass | Final recheck |
| --- | ---: | ---: | ---: |
| Expected nutrient fields detected | 10 / 62 | 5 / 62 | 17 / 62 |
| Exact numeric amount | 10 / 62 | 5 / 62 | 17 / 62 |
| Correct unit among detected fields | 10 / 10 | 5 / 5 | 17 / 17 |
| Exact amount, unit and basis together | 10 / 62 | 5 / 62 | 17 / 62 |
| Correct basis on the seven nutrition views | 5 / 7 | 5 / 7 | 6 / 7 |
| Exact product name where annotated | 0 / 4 | 0 / 4 | 0 / 4 |
| Exact ingredient precision | 0 / 4 | 0 / 1 | 0 / 1 |
| Exact ingredient recall | 0 / 24 | 0 / 24 | 0 / 24 |
| All expected nutrients exact on one nutrition view | 0 / 7 | 0 / 7 | 1 / 7 |
| Successful, partial, review required, insufficient | 0, 4, 0, 9 | 0, 4, 3, 6 | 0, 5, 2, 6 |
| Median processing time | 15.04 s | 4.99 s | 8.66 s |

The final scanner read 9 of 9 quantities from the Thai Kitchen noodle panel, 7 of 8 from the reflective whey tub and 1 of 10 from the Amul Taaza carton. The Parle-G, Lay's, milk pouch and cola panels each yielded zero exact quantities. Line-by-line OCR transcription was available for the control only. Exact ingredient matching remains weak on these photos, particularly for compound entries. Standalone logos and product fronts still need manual review. Fruit juice, solid chocolate bars and macOS runtime remain outside the measured scope.

### Offline engine trial

An isolated EasyOCR 1.7.2 CPU prototype used the same 11 local input images, the same parser and annotations, two PyTorch CPU threads, the English recognition model, CRAFT detection, rotation candidates and detection-box row grouping. It recovered 21 of 73 exact amounts with unit and basis, versus 69 of 73 for the final Tesseract pipeline. Median processing was 15.14 s versus 2.61 s. The EasyOCR weights totaled 93.7 MiB, with about 182.8 MiB of additional evaluation packages beyond the existing PyTorch environment. Windows inference ran offline after model download. The Windows Python 3.14 binary-only PaddlePaddle installation check found no match on PyPI or the official CPU index. macOS runtime and memory were outside this comparison. [EasyOCR project](https://github.com/JaidedAI/EasyOCR) · [PaddleOCR installation](https://www.paddleocr.ai/latest/en/version3.x/paddlepaddle_installation.html)

### Reproduce locally

Use the existing LabelLens Python environment and a separate copy of the baseline backend, for example the result of archiving `backend` at `3e91fb6`. Pass the path to the original local cereal photo to include those two cases. Download the exact source revisions from the manifest to evaluate the real-photo set. Neither benchmark command makes network calls during extraction.

```powershell
.\.runtime\label\Scripts\python.exe tests/evaluate_label_ocr.py --backend .work/label-repair/baseline/backend --cereal "$env:USERPROFILE/Downloads/labeled goof.jpg" --output .work/label-repair/before.json
.\.runtime\label\Scripts\python.exe tests/evaluate_label_ocr.py --cereal "$env:USERPROFILE/Downloads/labeled goof.jpg" --output .work/label-repair/after-final.json
.\.runtime\label\Scripts\python.exe tests/evaluate_label_ocr.py --holdout .work/label-repair/holdout --output .work/label-repair/holdout-final.json
```

## Earlier integration comparison

Windows and local English Tesseract, November 29, 2026. Both runs used the same input bytes and local Tesseract installation. The baseline ran from the source snapshot in the previous integration export. Ground truth was transcribed from the printed values visible in each image. The earlier live upload and the offline snapshot reproduced the empty result on the full Maggi image.

A field counts as correct when the number and nutrition basis match. Incorrect includes a correct-looking number with the wrong or unresolved basis. A blank result counts as missing. Nutrients outside the visible test labels were excluded. Repeated crops and rotations are stress cases from the same image.

| Image | Nutrition basis printed | Before correct / incorrect / missing | After correct / incorrect / missing |
| --- | --- | ---: | ---: |
| Britannia Good Day, sideways US panel | `per_serving` | 0 / 0 / 10 | 2 / 0 / 8 |
| Lay’s Magic Masala | `per_100g` | 0 / 0 / 8 | 6 / 0 / 2 |
| Cadbury Dairy Milk, 714 px | `per_100g` | 0 / 0 / 9 | 0 / 0 / 9 |
| Cadbury Dairy Milk, 500 px | `per_100g` | 0 / 0 / 9 | 0 / 0 / 9 |
| Réal Mango drink, 1000 px | `per_100ml` | 0 / 0 / 7 | 0 / 0 / 7 |
| Réal Mango drink, 500 px | `per_100ml` | 0 / 0 / 7 | 0 / 0 / 7 |
| Amul Taaza milk panel | `per_100ml` | 0 / 1 / 8 | 9 / 0 / 0 |
| Maggi, unmodified two-panel photo | `per_100g` | 0 / 0 / 9 | 6 / 0 / 3 |
| Maggi India, single packaging panel | `per_100g` | 0 / 0 / 9 | 6 / 0 / 3 |
| Maggi India, cropped table | `per_100g` | 0 / 0 / 9 | 4 / 0 / 5 |
| Maggi India, cropped table rotated | `per_100g` | 0 / 0 / 9 | 5 / 0 / 4 |
| Maggi India, reduced size and contrast | `per_100g` | 0 / 0 / 9 | 0 / 0 / 9 |
| Existing synthetic control | `per_100g` | 9 / 0 / 0 | 9 / 0 / 0 |
| Control with EXIF orientation | `per_100g` | 9 / 0 / 0 | 9 / 0 / 0 |
| Control rotated 90° without EXIF | `per_100g` | 0 / 0 / 9 | 9 / 0 / 0 |
| Control rotated 180° without EXIF | `per_100g` | 0 / 0 / 9 | 9 / 0 / 0 |
| Control rotated 270° without EXIF | `per_100g` | 0 / 0 / 9 | 9 / 0 / 0 |

The original Britannia Vita Marie image was an additional small-print stress case. Both versions returned zero nutrient values. The unrelated meal image returned zero label fields and exercised the insufficient-information path.

## Field-level results

Cells show printed value, baseline output, and updated output in that order. An em dash indicates a missing value. † indicates a wrong or unresolved basis. Units are given in the header. Fields outside the printed or selected panel are blank.

| Image | Energy (kcal) | Protein (g) | Carbohydrate (g) | Total fat (g) | Saturated fat (g) | Trans fat (g) | Total sugar (g) | Added sugar (g) | Sodium (mg) | Fibre (g) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Britannia Good Day, sideways US panel | 170 / — / — | 2 / — / — | 23 / — / — | 7 / — / — | 3.5 / — / — | 0 / — / 0 | 7 / — / — | 7 / — / — | 90 / — / 90 | 0 / — / — |
| Lay’s Magic Masala | 555 / — / 555 | 7.2 / — / — | 51.2 / — / — | 35.7 / — / 35.7 | 14.1 / — / 14.1 | 0.1 / — / 0.1 | 1 / — / 1 |  | 815 / — / 815 |  |
| Cadbury Dairy Milk, 714 px | 532 / — / — | 7.8 / — / — | 60.4 / — / — | 29.2 / — / — | 19.6 / — / — | 0.1 / — / — | 57 / — / — | 47.4 / — / — | 129 / — / — |  |
| Cadbury Dairy Milk, 500 px | 531 / — / — | 7.9 / — / — | 60.4 / — / — | 29 / — / — | 19.6 / — / — | 0.1 / — / — | 57.1 / — / — | 47.4 / — / — | 129 / — / — |  |
| Réal Mango drink, 1000 px | 57 / — / — | 0 / — / — | 14.3 / — / — | 0 / — / — |  |  | 14.3 / — / — | 10.8 / — / — | 6 / — / — |  |
| Réal Mango drink, 500 px | 57 / — / — | 0 / — / — | 14.3 / — / — | 0 / — / — |  |  | 14.3 / — / — | 10.8 / — / — | 6 / — / — |  |
| Amul Taaza milk panel | 62 / — / 62 | 3 / 3 † / 3 | 4.7 / — / 4.7 | 3.5 / — / 3.5 | 2.1 / — / 2.1 | 0 / — / 0 | 4.7 / — / 4.7 | 0 / — / 0 | 40 / — / 40 |  |
| Maggi, unmodified two-panel photo | 384 / — / 384 | 8.2 / — / 8.2 | 59.6 / — / 59.6 | 12.5 / — / — | 8.2 / — / 8.2 | 0.13 / — / — | 1.8 / — / 1.8 | 1.1 / — / 1.1 | 1000 / — / — |  |
| Maggi India, single packaging panel | 384 / — / 384 | 8.2 / — / 8.2 | 59.6 / — / 59.6 | 12.5 / — / — | 8.2 / — / 8.2 | 0.13 / — / — | 1.8 / — / 1.8 | 1.1 / — / 1.1 | 1000 / — / — |  |
| Maggi India, cropped table | 384 / — / — | 8.2 / — / 8.2 | 59.6 / — / 59.6 | 12.5 / — / — | 8.2 / — / 8.2 | 0.13 / — / — | 1.8 / — / 1.8 | 1.1 / — / — | 1000 / — / — |  |
| Maggi India, cropped table rotated | 384 / — / — | 8.2 / — / 8.2 | 59.6 / — / 59.6 | 12.5 / — / — | 8.2 / — / 8.2 | 0.13 / — / — | 1.8 / — / 1.8 | 1.1 / — / 1.1 | 1000 / — / — |  |
| Maggi India, reduced size and contrast | 384 / — / — | 8.2 / — / — | 59.6 / — / — | 12.5 / — / — | 8.2 / — / — | 0.13 / — / — | 1.8 / — / — | 1.1 / — / — | 1000 / — / — |  |
| Existing synthetic control | 480 / 480 / 480 | 6 / 6 / 6 | 68 / 68 / 68 | 20 / 20 / 20 | 11 / 11 / 11 | 0 / 0 / 0 | 28 / 28 / 28 | 25 / 25 / 25 | 820 / 820 / 820 |  |
| Control with EXIF orientation | 480 / 480 / 480 | 6 / 6 / 6 | 68 / 68 / 68 | 20 / 20 / 20 | 11 / 11 / 11 | 0 / 0 / 0 | 28 / 28 / 28 | 25 / 25 / 25 | 820 / 820 / 820 |  |
| Control rotated 90° without EXIF | 480 / — / 480 | 6 / — / 6 | 68 / — / 68 | 20 / — / 20 | 11 / — / 11 | 0 / — / 0 | 28 / — / 28 | 25 / — / 25 | 820 / — / 820 |  |
| Control rotated 180° without EXIF | 480 / — / 480 | 6 / — / 6 | 68 / — / 68 | 20 / — / 20 | 11 / — / 11 | 0 / — / 0 | 28 / — / 28 | 25 / — / 25 | 820 / — / 820 |  |
| Control rotated 270° without EXIF | 480 / — / 480 | 6 / — / 6 | 68 / — / 68 | 20 / — / 20 | 11 / — / 11 | 0 / — / 0 | 28 / — / 28 | 25 / — / 25 | 820 / — / 820 |  |

## Other label evidence

| Sample field | Printed | Baseline | Updated |
| --- | --- | --- | --- |
| Serving size, Good Day | 4 cookies (34 g) | — | — |
| Serving size, Amul | 200 mL | — | 200 mL |
| FSSAI number, Amul | 10012021000071 | — | 10012021000071 |
| Serving size, Maggi India panel | 70 g | — | 70 g |
| Contains, Maggi India panel | Wheat and nut | — | Wheat & Nut |
| May contain, Maggi India panel | Milk, oats, and soy | Milk; Oats and Soy.; Milx; Oats and Soy | Milk; Oats and Soy. |
| Ingredients, existing control | Wheat flour, sugar, palm oil, milk solids, salt, emulsifier (INS 322) | Wheat flour, sugar, palm oil, milk solids, salt, emulsifier (INS 322). | Wheat flour, sugar, palm oil, milk solids, salt, emulsifier (INS 322). |

The two-panel photo was scored against the readable India table only. The UK panel is a different preparation basis. The output withholds surrounding ingredients and declarations when it cannot attribute them to the table. The isolated India panel did recover the declared and precautionary allergen text. The photo did not yield a reliable complete ingredient list or a legible full license number. The synthetic fixture continued to yield its ingredient list and declarations.

Standalone marketing names were not used as product names without a reliable labeled name. The Amul image shows a nutrition and license panel and no ingredient list. The report marks allergen assessment unavailable in that case. Chocolate and juice remained unreadable to the automatic parser at the tested sizes. Confirm values against the package or use manual corrections after retaking a closer photo.

## Image sources

- Local Maggi two-panel image and published release synthetic fixture. All test crops, turns, contrast adjustments, and EXIF variants were made from those source images.
- Britannia sideways biscuit photograph and small-print Vita Marie image. [Good Day photo](https://twobrothers.co/products/britannia-good-day-75g) · [Vita Marie photo](https://www.starquik.com/products/britannia-vita-marie-gold-biscuits-150-gm-sc-st17)
- Lay’s back-of-pack photograph. [SaveCo product photo](https://savecobradford.co.uk/products/lays-magic-masala)
- Cadbury Dairy Milk wrappers at two resolutions. [StarQuik product photo](https://www.starquik.com/products/cadbury-dairy-milk-chocolate-maha-pack-52-gm-sc-sm43) · [BigBasket product photo](https://www.bigbasket.com/pd/1200590/cadbury-dairy-milk-chocolate-3x50-g/)
- Réal mango back panels. [DMart product photo](https://www.dmart.in/product/real-fruit-power-mango-juice) · [BigBasket product photo](https://www.bigbasket.com/pd/229912/real-fruit-power-juice-mango-1-l/)
- Amul Taaza nutrition panel. [Instamart product photo](https://www.swiggy.com/instamart/p/amul-taaza-milk-1-ltr-DAMJXM4RHC)
