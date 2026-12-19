import assert from "node:assert/strict";
import test from "node:test";

import { buildProductQuestionContext } from "../src/features/nutrition/productQuestionContext.js";

test("retains quantities and all active findings for deterministic label questions", () => {
  const assessments = Array.from({ length: 10 }, (_, index) => ({
    factor: "allergen:" + index, concern_level: "high",
    recommendation: "Check the label.", evidence: [{ matched_text: "Milk solids" }],
    nutrients: [{ label: "Protein", value: 8, unit: "g", basis: "per_serving" }],
  }));
  const report = { food_intelligence: { personal_suitability: { profile_configured: true, assessments } } };
  const context = buildProductQuestionContext({}, report);
  assert.equal(context.personalized_findings.length, 10);
  assert.equal(context.personalized_findings[9].nutrients[0].basis, "per_serving");
  assert.equal(context.personalized_findings[9].evidence[0].matched_text, "Milk solids");
  assert.equal(buildProductQuestionContext({}, {}).personalized_findings, undefined);
});

test("preserves qualified label readings for local questions unless corrections were confirmed", () => {
  const nutrition_columns = [{
    basis: "per_100g",
    nutrients: {
      sugar_g: { value: null, limit: 0.1, unit: "g", qualifier: "less_than", source_text: "Sugar <0.1 g" },
    },
  }];
  const input = { extraction_metadata: { nutrition_columns } };
  assert.deepEqual(
    buildProductQuestionContext(input, {}).extraction_metadata.nutrition_columns,
    nutrition_columns,
  );
  assert.deepEqual(
    buildProductQuestionContext({ ...input, corrections_confirmed: true }, {}).extraction_metadata.nutrition_columns,
    [],
  );
  const confirmed = buildProductQuestionContext({
    ...input, corrections_confirmed: true, sugar_g: 5, sugar_unit: "g",
  }, {
    nutrition: {
      basis: "per_100g",
      reported_nutrients: { sugar_g: { value: 5, unit: "g" } },
    },
  });
  assert.equal(confirmed.sugar_g, 5);
  assert.equal(confirmed.nutrition.reported_nutrients.sugar_g.value, 5);
});

test("keeps older saved report values usable when extraction metadata is absent", () => {
  const context = buildProductQuestionContext({
    basis: "per_100g",
    sugar_g: 0,
    sugar_unit: "g",
  }, {
    nutrition: {
      basis: "per_100g",
      reported_nutrients: { sugar_g: { value: 0, unit: "g" } },
    },
  });

  assert.equal(context.sugar_g, 0);
  assert.equal(context.nutrition.reported_nutrients.sugar_g.value, 0);
  assert.equal(context.extraction_metadata.nutrition_columns, undefined);
});

test("keeps report evidence while bounding large OCR and analysis context", () => {
  const context = buildProductQuestionContext(
    {
      product_name: "Oat snack",
      basis: "per_100g",
      sugar_g: 8,
      ingredients_text: "oats, salt",
      label_text: "label text ".repeat(2_000),
      extraction_metadata: {
        fields: Array.from({ length: 150 }, (_, index) => ({
          field_name: `field-${index}`,
          confidence_state: "HIGH",
          raw_text: "x".repeat(10_000),
        })),
      },
    },
    {
      product: { name: "Oat snack" },
      nutrition: { health_score: { score: 82, details: "x".repeat(100_000) } },
      ingredients: {
        text: "oats, salt",
        analysis: {
          ingredients: Array.from({ length: 200 }, () => ({
            canonical_name: "Oats",
            explanation: "x".repeat(5_000),
          })),
        },
      },
      food_intelligence: {
        nutrition: {
          normalized_basis: "per_100g",
          nutrient_density_per_100: {
            sugar: { value: 8, unit: "g", basis: "per_100g" },
          },
        },
      },
    }
  );

  assert.ok(JSON.stringify(context).length < 50_000);
  assert.equal(context.product_name, "Oat snack");
  assert.equal(context.product.name, "Oat snack");
  assert.equal(context.sugar_g, 8);
  assert.equal(
    context.food_intelligence.nutrition.nutrient_density_per_100.sugar.value,
    8
  );
  assert.ok(context.extraction_metadata.fields.length <= 20);
});

test("retains the local-only preference signal even when report details are truncated", () => {
  const dietary = Object.fromEntries(Array.from({ length: 40 }, (_, index) => [`field-${index}`, "x".repeat(10_000)]));
  const report = {
    nutrition: { details: Array.from({ length: 30 }, () => dietary) },
    food_intelligence: {
      personal_suitability: { ...dietary, profile_configured: true },
    },
  };
  const context = buildProductQuestionContext({ serving_size_text: "30 g" }, report);
  assert.ok(JSON.stringify(context).length < 50_000);
  assert.equal(context.food_intelligence.personal_suitability.profile_configured, true);
  assert.equal(context.serving_size_text, "30 g");
});
