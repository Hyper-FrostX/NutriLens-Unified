import assert from "node:assert/strict";
import test from "node:test";

import {
  getAllergenFindings, getExcessAssessment, getFlaggedIngredients, getHealthierAlternatives,
  getEmptyNutritionMessage, getHealthScore, getLabelAmount, getLabelSectionStatus, getNutritionBasis, getReviewAmounts,
  groupPersonalizedFindings,
} from "../src/features/nutrition/labelResults.js";
import { hydrateScopedQualifiers, prepareReviewData } from "../src/features/nutrition/nutritionUtils.js";
import { buildLabelCorrections, buildProductAnalysisPayload } from "../src/features/nutrition/productAnalysisUtils.js";

test("recovers only a matching qualifier from its own nutrient and basis excerpt", () => {
  const extraction = hydrateScopedQualifiers({
    basis: "per_100g",
    nutrients: { trans_fat_g: { value: 0.13, unit: "g" }, sodium_mg: { value: 650, unit: "mg" } },
    nutrition_columns: [{ basis: "per_100g", nutrients: {
      trans_fat_g: { value: 0.13, unit: "g", source_text: "Trans Fat (g) (not more than) 0.13" },
      sodium_mg: { value: 650, unit: "mg", source_text: "Sodium 650 mg" },
    } }],
  });
  assert.deepEqual(extraction.nutrition_columns[0].nutrients.trans_fat_g,
    { value: null, unit: "g", source_text: "Trans Fat (g) (not more than) 0.13", limit: 0.13,
      qualifier: "at_most", printed_amount: "not more than) 0.13", source: "printed_label_excerpt" });
  assert.equal(extraction.nutrients.trans_fat_g.value, null);
  assert.equal(extraction.nutrients.sodium_mg.value, 650);
});

test("does not recover a qualifier from another number or another nutrition basis", () => {
  const extraction = hydrateScopedQualifiers({
    basis: "per_100g", nutrients: { sugar_g: { value: 1, unit: "g" } },
    nutrition_columns: [
      { basis: "per_serving", nutrients: { sugar_g: { value: 1, source_text: "Sugar <1 g" } } },
      { basis: "per_100g", nutrients: { sugar_g: { value: 1, source_text: "Sugar <0.5 g" } } },
    ],
  });
  assert.equal(extraction.nutrients.sugar_g.value, 1);
  assert.equal(extraction.nutrition_columns[1].nutrients.sugar_g.qualifier, undefined);
});
import { previewCrop, rotateCrop } from "../src/features/nutrition/labelPhotos.js";

test("combines the same ingredient warning across preferences without merging a possible match", () => {
  const milk = { matched_text: "Milk powder" };
  const results = groupPersonalizedFindings([
    { factor: "allergen:Dairy", evidence_state: "confirmed_presence", evidence: [milk] },
    { factor: "dietary_preference:Vegan", evidence_state: "confirmed_presence", evidence: { matches: [milk] } },
    { factor: "dietary_preference:Dairy-free", evidence_state: "possible_presence", evidence: [milk] },
  ]);
  assert.equal(results.length, 2);
  assert.deepEqual(results[0].factors, ["allergen:Dairy", "dietary_preference:Vegan"]);
  assert.deepEqual(results[1].factors, ["dietary_preference:Dairy-free"]);
  assert.deepEqual(groupPersonalizedFindings([]), []);
});

test("keeps withheld values visible without treating them as accepted amounts", () => {
  const withheld = { value: null, detected_value: 0, unit: "g", issue: "unresolved_nutrition_basis" };
  assert.deepEqual(getReviewAmounts(withheld), ["0 g"]);
  assert.equal(getLabelAmount(withheld), null);
  assert.deepEqual(getReviewAmounts({ issue: "conflicting_ocr_passes",
    candidates: [{ value: 1.5, unit: "g" }, { value: 15, unit: "g" }] }), ["1.5 g", "15 g"]);
});

test("distinguishes packaging sections, extracted values, partial readings and unreadable text", () => {
  const field = { field_name: "nutrition_information", detected: true };
  assert.equal(getLabelSectionStatus(field), "Section detected · details unreadable");
  assert.equal(getLabelSectionStatus({ ...field, source_text: "Protein" }), "Unreadable · no usable values");
  assert.equal(getLabelSectionStatus(field, { validation: { nutrition_fields_detected: 4 } }), "Values extracted");
  assert.match(getLabelSectionStatus(field, {
    validation: { nutrition_fields_detected: 4, uncertain: ["sugar_g"] },
  }), /^Partially extracted/);
  assert.equal(getLabelSectionStatus({ field_name: "ingredient_list" }, { ingredients: ["Salt"] }), "List extracted");
});

test("explains why the nutrition overview has no confirmed amounts", () => {
  assert.match(getEmptyNutritionMessage({}), /No nutrition values were found/);
  assert.match(getEmptyNutritionMessage({ regions: [{ region_type: "nutrition" }] }), /could not be read reliably/);
  assert.match(getEmptyNutritionMessage({ validation: { missing: ["basis"] } }), /Confirm whether/);
  assert.match(getEmptyNutritionMessage({ processing: { conflicting_nutrition_panels: true } }), /conflicting readings/);
});

test("uses the score and coverage from the backend, including an actual zero", () => {
  assert.deepEqual(getHealthScore({
    status: "available", score: 51, data_completeness: { assessed: 2, total: 3 },
  }), { score: 51, coverage: "2 of 3 nutrient categories assessed." });
  assert.equal(getHealthScore({ status: "available", score: 0 }).score, 0);
  assert.equal(getHealthScore({ status: "available", score: null }).score, null);
  assert.equal(getHealthScore({ status: "unavailable", score: 51 }).score, null);
});

test("leaves missing nutrient values unavailable and keeps units and measurement bases", () => {
  assert.equal(getLabelAmount(undefined), null);
  assert.equal(getLabelAmount({ value: null, unit: "g" }), null);
  assert.equal(getLabelAmount({ value: "", unit: "g" }), null);
  assert.deepEqual(getLabelAmount({ value: 0, unit: "g" }), { value: 0, unit: "g" });
  assert.deepEqual(getNutritionBasis("per_serving", "30 g"), { label: "Per serving", serving: "30 g" });
  assert.deepEqual(getNutritionBasis("per_serving", ""), { label: "Per serving", serving: "" });
  assert.deepEqual(getNutritionBasis("per_100ml", "30 g"), { label: "Per 100 mL", serving: "" });
  assert.equal(getNutritionBasis("per_100g").label, "Per 100 g");
  assert.equal(getNutritionBasis("").label, "Basis not detected");
});

test("shows backend nutrient statuses only when the assessment is usable", () => {
  const row = { value: 28, unit: "g", status: "High", needs_review: false, basis: "per_100g" };
  assert.deepEqual(getExcessAssessment(row), { label: "High", tone: "danger" });
  assert.equal(getExcessAssessment({ ...row, needs_review: true }).label, "Unable to assess");
  assert.equal(getExcessAssessment({ ...row, basis: "" }).label, "Unable to assess");
  assert.equal(getExcessAssessment({ ...row, value: null }).label, "Unable to assess");
  assert.equal(getExcessAssessment({ ...row, status: "Lower contribution" }).tone, "ok");
});

test("keeps declared, ingredient-derived and precautionary allergens separate", () => {
  const findings = getAllergenFindings({
    declared_allergens: { label_text: ["Contains milk"] },
    ingredient_matches: [{ allergen: "Wheat" }, { allergen: "Wheat" }],
    cross_contact: { label_text: ["Eggs"] },
    may_contain: { label_text: ["Peanuts"] },
  }, ["ingredients"]);
  assert.deepEqual(findings.groups.map((group) => group.values), [["Contains milk"], ["Wheat"], ["Peanuts"], ["Eggs"]]);
  assert.equal(findings.incomplete, true);
  assert.equal(getAllergenFindings(null).incomplete, true);
});

test("keeps specific ingredient findings and omits unsupported or informational additive claims", () => {
  const verified = { verified: true, source_url: "https://example.org/review" };
  const findings = getFlaggedIngredients({
    evidence_concerns: [{ matched_name: "Potassium bromate", evidence: [verified, { ...verified, verified: false }] }],
  }, {
    matched_additives: [
      { name: "Potassium bromate", concern_level: "high", verification_status: "VERIFIED" },
      { name: "Unconfirmed additive", concern_level: "high", verification_status: "REVIEW_REQUIRED" },
      { name: "Informational additive", concern_level: "informational", verification_status: "VERIFIED" },
    ],
  });
  assert.deepEqual(findings.map(({ name }) => name), ["Potassium bromate"]);
  assert.deepEqual(findings[0].evidence, [verified]);
  assert.deepEqual(getFlaggedIngredients(null, null), []);
});

test("keeps the first three comparable alternatives and handles the empty state", () => {
  const improvement = { nutrient: "sodium_mg", current_value: 820, alternative_value: 400, unit: "mg", basis: "per_100g" };
  const products = getHealthierAlternatives({ items: [
    { product: "Unsupported basis", improvements: [{ ...improvement, basis: "" }] },
    ...["First", "Second", "Third", "Fourth"].map((product) => ({ product, improvements: [improvement] })),
  ] });
  assert.deepEqual(products.map((item) => item.name), ["First", "Second", "Third"]);
  assert.deepEqual(products[0].advantages[0], { label: "Sodium", direction: "Less", values: "400 vs 820 mg", basis: "per 100 g" });
  assert.equal(products[0].image, "");
  assert.deepEqual(getHealthierAlternatives({ status: "NOT_AVAILABLE", items: [] }), []);
});

test("corrections send the edited basis, serving, nutrient units and separate declarations", () => {
  const extracted = prepareReviewData({
    basis: "per_100g", nutrients: { sodium_mg: { value: 0.82, unit: "g" }, sugar_g: { value: 8 } },
    ocr_text: "Original label text",
  });
  const edited = {
    ...extracted, basis: "per_serving", servingSize: "30 g", declaredAllergenText: "Milk",
    mayContainText: "Peanuts", nutrients: { ...extracted.nutrients, sodium_mg: "120" },
    nutrientUnits: { ...extracted.nutrientUnits, sodium_mg: "mg" },
  };
  assert.equal(extracted.nutrientUnits.sodium_mg, "g");
  const payload = buildProductAnalysisPayload({
    ...edited, labelText: extracted.ocrText, labelCorrections: buildLabelCorrections(edited), correctionsConfirmed: true,
  });
  assert.equal(payload.sodium_mg, 120);
  assert.equal(payload.sodium_unit, "mg");
  assert.equal(payload.sugar_unit, null);
  assert.equal(payload.serving_size_text, "30 g");
  assert.equal(payload.basis, "per_serving");
  assert.equal(payload.recommendation_goal, "balanced");
  assert.equal(payload.label_text, "Original label text");
  assert.deepEqual(payload.allergens, ["Milk"]);
  assert.deepEqual(payload.may_contain, ["Peanuts"]);
});

test("keeps crop edges tied to image pixels after automatic and manual turns", () => {
  const crop = { top: 10, right: 5, bottom: 20, left: 15 };
  const clockwise = rotateCrop(crop, 90);
  assert.deepEqual(clockwise, { top: 15, right: 10, bottom: 5, left: 20 });
  assert.equal(previewCrop(clockwise, 90), previewCrop(crop, 0));
  assert.deepEqual(rotateCrop(clockwise, 270), crop);
});

test("does not prefill merged evidence for conflicting packages or reassign a unit", () => {
  const conflicting = prepareReviewData({
    basis: "per_100g",
    nutrients: { sodium_mg: { value: 500, unit: "mg" } },
    ingredients_text: "wheat",
    allergens: { value: ["milk"] },
    barcode: { value: "8901234567890" },
    validation: { identity_conflict: true },
  });
  assert.equal(conflicting.basis, "");
  assert.equal(conflicting.nutrients.sodium_mg, "");
  assert.equal(conflicting.declaredAllergenText, "");
  assert.equal(conflicting.ingredientsText, "");
  assert.equal(conflicting.barcode, "");
  const evidence = prepareReviewData({
    basis: "per_package",
    nutrients: { protein_g: { value: 3 }, added_sugar_g: { value: 0, unit: "g" } },
  });
  const payload = buildProductAnalysisPayload(evidence);
  assert.equal(payload.basis, "per_package");
  assert.equal(payload.added_sugar_g, 0);
  assert.equal(evidence.additionalNutrients.protein_g.unit, null);
  assert.equal(payload.additional_nutrients.protein_g, undefined);
  assert.throws(() => buildProductAnalysisPayload({ ...evidence, correctionsConfirmed: true }), /Choose the printed unit for protein/);
});

test("keeps conflicting panel data out of the automatic nutrition draft", () => {
  const evidence = {
    basis: "per_100g",
    nutrients: { sodium_mg: { value: 500, unit: "mg" } },
    processing: { conflicting_nutrition_panels: true },
  };
  assert.equal(prepareReviewData(evidence).nutrients.sodium_mg, "");
  assert.equal(prepareReviewData({ ...evidence, processing: {} }).nutrients.sodium_mg, "500");
});

test("separates suspected allergens from specific shellfish matches", () => {
  const { groups } = getAllergenFindings({
    ingredient_matches: [
      { allergen: "Shellfish", subgroup: "Crustaceans", evidence_status: "label_text_match" },
      { allergen: "Tree nuts", evidence_status: "needs_verification" },
    ],
  });
  assert.deepEqual(groups.find(({ title }) => title === "Found in ingredients").values, ["Crustaceans"]);
  assert.deepEqual(groups.find(({ title }) => title === "Needs verification").values, ["Tree Nuts"]);
});

test("prioritizes confirmed selected allergies and avoids a positive verdict with missing evidence", async () => {
  const { getConsumerVerdict, personalizedSummary } = await import("../src/features/nutrition/labelResults.js");
  const nutrition = { excess_nutrients: [{ nutrient: "total_sugar", status: "High" }] };
  const allergy = { factor: "allergen:Peanuts", evidence_state: "confirmed_presence" };
  assert.equal(getConsumerVerdict(nutrition, [allergy]).title, "Avoid — contains your selected allergen");
  assert.equal(getConsumerVerdict(nutrition).title, "Limit consumption");
  assert.equal(getConsumerVerdict({}).tone, "neutral");
  assert.equal(personalizedSummary({ ...allergy, evidence_state: "cross_contact" }, nutrition).tone, "warn");
});
