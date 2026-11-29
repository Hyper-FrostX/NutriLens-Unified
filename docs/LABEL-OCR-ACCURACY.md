# Packaged label OCR accuracy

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
