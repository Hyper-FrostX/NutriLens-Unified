# Project review walkthrough

Launch LabelLens and open `http://127.0.0.1:8000`. The checkout includes synthetic example plates in `food/frontend/samples/` and a synthetic biscuit label in `tests/fixtures/packaged-label.png` for repeatable OCR testing. The separate private benchmark supplies the exact Idli and mixed-plate fixtures used for the extended browser walkthrough.

Use the hamburger button in the header to open navigation for the current scanner. Close the drawer with the close button, Escape, or a click outside it. On desktop the workspace reclaims that space. On phones and tablets the drawer opens over a backdrop.

## Food Scan

Use **Take photo** to open the webcam. **Capture Photo** stops the live stream and opens a preview. **Use Photo** sends the frame through the same review and inference flow as an uploaded photo.

1. Upload `food/frontend/samples/dosa.jpg` and choose **Analyze one dish**. Review the proposed name and correct it if needed. With the private `idli.jpg` fixture, the expected suggestion is Idli.
2. Change the portion and choose **Measure and cost 1 item**. For the Idli fixture, two pieces give an estimate of 100 g and 132 kcal, with about 4.2 g protein, 26.4 g carbohydrates, and 0.6 g fat.
3. Start a new scan with `food/frontend/samples/thali.jpg` or the private `mixed-26.jpg` fixture and choose **Analyze a mixed plate**. Review the proposed regions, remove one, then measure the remaining items.
4. Use the result editor to change a dish or use the gram adjustment. The estimate and totals recalculate. Estimates depend on the photo, portion assumptions, and offline food-composition references.

## Label Scanning

1. Choose **Label Scanning** in the top bar. Expand **Personalize your analysis** and select any applicable chips. Try diabetes, high blood pressure, milk, vegetarian, and lower sodium to see how each rule uses the available label evidence. **Clear all** resets the visible selections.
2. Upload `tests/fixtures/packaged-label.png` or open **Take a Photo**. Choose **Analyze Food Label**. Check the per-100-g overview, 820 mg of sodium, and the extracted wheat and milk declarations. Personalized findings appear in the relevant report cards. The general Health Score uses the same formula for every profile.
3. Choose **Edit Detected Values** to correct the nutrition basis, serving size, nutrients, ingredients, or allergen declarations. The editor opens as a dialog on desktop and a bottom sheet on phones. Change sodium and choose **Save and update results** to rerun the analysis. You can enter values without a photo through **Enter label values**.
4. Expand **Ask about this label** and ask **Does this contain milk?** for an answer grounded in the current label. **Packaging checks** shows available declaration checks, and the navigation drawer has **History** for signed-in users. **Flagged Ingredients** shows supported findings and can include **Other detected additives** when verified matches are available.
5. Switch between the two modules and check that the active result remains in each workflow. Toggle the theme to see it apply to both modules.
6. Upload a blank or unrelated image. Check for the compact recovery panel, then use the rotation, retake, upload, or manual-edit action. A partial report identifies unavailable allergen evidence.

Stored-product comparisons depend on suitable catalog rows or the signed-in user’s saved reports. With no comparable products, the report shows an empty state. Use a legible photo and check important values against the package.
