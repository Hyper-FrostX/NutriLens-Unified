# Project review walkthrough

Launch LabelLens and open `http://127.0.0.1:8000`. The private benchmark ZIP contains real food fixtures used to verify the release. The source ZIP includes `tests/fixtures/packaged-label.png`, a synthetic biscuit label designed for repeatable OCR testing.

## Food Scan

1. Upload `idli.jpg` from the benchmark package and choose **Analyze one dish**. The review should show a single Idli suggestion.
2. Increase the portion to two pieces and choose **Measure and cost 1 item**. The reference estimate is 100 g and 132 kcal, with about 4.2 g protein, 26.4 g carbohydrates, and 0.6 g fat.
3. Start a new scan with `mixed-26.jpg` and choose **Analyze a mixed plate**. Review the proposed regions, remove one, then measure the remaining items.
4. Use the result editor to change a dish or use the gram adjustment. The estimate and totals recalculate. Estimates depend on the photo, portion assumptions, and offline food-composition references.

## Label Scanning

1. Choose **Label Scanning** in the top bar and skip the one-time profile setup for a guest demonstration.
2. Upload `tests/fixtures/packaged-label.png` and choose **Analyze Food Label**. Review the extracted wheat and milk declarations, total sugar at 28 g, added sugars at 25 g, saturated fat at 11 g, and sodium at 820 mg per 100 g.
3. Confirm the reviewed values to see the rule-based report. Inspect nutrition warnings, ingredient evidence, allergens, and the FSSAI declaration section.
4. Ask **Does this contain milk?** in the product report to demonstrate an answer grounded in the current label. For account history, sign in and select the history option before saving an analysis.
5. Switch between the two modules and check that the active result remains in each workflow. Toggle the theme to see it apply to both modules.

Stored-product comparisons depend on suitable catalog rows or the signed-in user’s saved reports. An empty catalog can legitimately produce no comparable alternative. OCR requires a legible photo and human confirmation before analysis.
