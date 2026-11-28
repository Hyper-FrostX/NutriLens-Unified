# Project review walkthrough

Launch LabelLens and open `http://127.0.0.1:8000`. The private benchmark ZIP contains real food fixtures used to verify the release. The source ZIP includes `tests/fixtures/packaged-label.png`, a synthetic biscuit label designed for repeatable OCR testing.

## Food Scan

1. Upload `idli.jpg` from the benchmark package and choose **Analyze one dish**. The review should show a single Idli suggestion.
2. Increase the portion to two pieces and choose **Measure and cost 1 item**. The reference estimate is 100 g and 132 kcal, with about 4.2 g protein, 26.4 g carbohydrates, and 0.6 g fat.
3. Start a new scan with `mixed-26.jpg` and choose **Analyze a mixed plate**. Review the proposed regions, remove one, then measure the remaining items.
4. Use the result editor to change a dish or use the gram adjustment. The estimate and totals recalculate. Estimates depend on the photo, portion assumptions, and offline food-composition references.

## Label Scanning

1. Choose **Label Scanning** in the top bar and skip the one-time profile setup for a guest demonstration.
2. Upload `tests/fixtures/packaged-label.png` and choose **Analyze Food Label**. The report opens directly with the Health Score. Check the per-100-g nutrition overview, 820 mg of sodium, and the extracted wheat and milk declarations.
3. Choose **Edit Detected Values** to correct the nutrition basis, serving size, nutrients, ingredients, or allergen declarations. Change sodium and choose **Save and update results** to rerun the analysis. You can enter values without a photo through **Enter label values**.
4. Expand **Ask about this label** and ask **Does this contain milk?** for an answer grounded in the current label. **Packaging checks** shows available declaration checks, and **History** shows saved reports for signed-in users.
5. Switch between the two modules and check that the active result remains in each workflow. Toggle the theme to see it apply to both modules.

Stored-product comparisons depend on suitable catalog rows or the signed-in user’s saved reports. With no comparable products, the report shows an empty state. Use a legible photo and check important values against the package.
