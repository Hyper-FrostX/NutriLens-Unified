# Open Food Facts community snapshot

`open_food_facts_community.jsonl` contains 127 India-market product records
fetched from the official Open Food Facts staging category-search API on
2026-12-19. The staging endpoint was used because production category search
returned HTTP 503 during the bounded acquisition. Each imported row retains its
staging environment, source URL, barcode, market tags, category tags, package
quantity, serving size, completeness score, ingredients/allergen declarations,
nutrition basis, source update time, and retrieval date where available.

These are community-reported records, not manufacturer-verified labels. A
completeness threshold and nutrient plausibility checks filtered the candidate
set, but do not establish label accuracy. Empty allergen data stays unknown.
The catalog does not bundle product images; image URLs are retained as
provenance only and are not rendered in the application. Printed package
evidence remains authoritative.

Open Food Facts database data is distributed under the Open Database License
(ODbL); individual database contents use the Database Contents License
(DbCL). The community snapshot is made available under ODbL share-alike terms.
Images on Open Food Facts are separately licensed, commonly CC BY-SA, and are
not included here. See the [Open Food Facts API documentation](https://openfoodfacts.github.io/openfoodfacts-server/api/)
and [licensing guidance](https://openfoodfacts.github.io/openfoodfacts-server/api/tutorials/license-be-on-the-legal-side/).

The source market/category tags and completeness scores are provider metadata,
not independent verification. Recheck the current package before relying on a
comparison or allergy declaration.
