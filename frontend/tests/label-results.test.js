import assert from "node:assert/strict";
import test from "node:test";

import {
  getAllergenFindings, getExcessAssessment, getFlaggedIngredients, getHealthierAlternatives,
  getHealthScore, getLabelAmount, getNutritionBasis,
} from "../src/features/nutrition/labelResults.js";
import { prepareReviewData } from "../src/features/nutrition/nutritionUtils.js";
import { buildLabelCorrections, buildProductAnalysisPayload } from "../src/features/nutrition/productAnalysisUtils.js";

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
  assert.deepEqual(getNutritionBasis("per_100ml", "30 g"), { label: "Per 100 ml", serving: "" });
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
