import assert from "node:assert/strict";
import test from "node:test";
import {
  buildReportPresentation, displayPortionFindings, displayPortionWatch, formatAmount, formatPercent, printedAmount,
  groupPersonalFindings, selectNutritionPortion,
} from "../src/features/nutrition/reportPresentation.js";

const fullScore = { status: "available", coverage: "full", score: 82, comparison_basis: "per_100g", classification: "Higher" };
const read = (body, extra) => buildReportPresentation({
  product: { name: "Test label" }, nutrition: { basis: "per_100g", health_score: fullScore }, ...body,
}, extra);

test("formats consumer quantities without erasing a small positive reading", () => {
  for (const [number, unit, expected] of [
    [41.1765, "g", "41.2 g"], [14, "g", "14 g"], [0.0007, "g", "0.0007 g"],
    [0.00004, "g", "<0.0001 g"], [0, "mg", "0 mg"], [250, "ml", "250 mL"], [100, "kj", "100 kJ"],
  ]) assert.equal(formatAmount(number, unit), expected);
  assert.equal(formatPercent(9.090909), "9.1");
});

test("displays exact, upper-bound and lower-bound measurements distinctly", () => {
  assert.equal(printedAmount({ value: 0.1, unit: "g" }), "0.1 g");
  assert.equal(printedAmount({ qualifier: "less_than", limit: 0.1, unit: "g" }), "<0.1 g");
  assert.equal(printedAmount({ qualifier: "at_most", limit: 0.1, unit: "g" }), "≤0.1 g");
  assert.equal(printedAmount({ qualifier: "greater_than", limit: 0.1, unit: "g" }), ">0.1 g");
  assert.equal(printedAmount({ qualifier: "at_least", limit: 0.1, unit: "g" }), "≥0.1 g");
});

test("renders qualified nutrition restored from saved extraction metadata", () => {
  const report = read({
    nutrition: { basis: "per_100g", reported_nutrients: {}, health_score: fullScore },
  }, {
    extraction: {
      nutrition_columns: [{
        basis: "per_100g",
        nutrients: {
          saturated_fat_g: {
            value: null, limit: 0.1, unit: "g", qualifier: "less_than",
            source_text: "Saturated fat (not more than) 0.1 g",
          },
        },
      }],
    },
  });

  assert.equal(report.snapshot.groups[0].amounts.saturated_fat_g.qualifier, "less_than");
  assert.equal(report.snapshot.groups[0].rows[0].amount, "<0.1 g");
  assert.equal(report.snapshot.groups[0].rows[0].evidence, "Saturated fat (not more than) 0.1 g");
});

test("scales a qualified reading for a custom portion without losing its bound", () => {
  const portion = selectNutritionPortion({
    densityBasis: "per_100g",
    groups: [{ key: "per_100g", label: "Per 100 g", amounts: {
      trans_fat_g: { value: null, limit: 0.1, unit: "g", qualifier: "less_than" },
    }, rows: [] }],
  }, "custom", 50);
  assert.equal(portion.amounts.trans_fat_g.limit, 0.05);
  assert.equal(portion.rows[0].amount, "<0.05 g");
});

test("keeps a probable catalog identity distinct from the scanned product name", () => {
  const report = read({
    product: {
      name: "All-Bran Flakes Cereel",
      identity_status: "probable_catalog_match",
      catalog_match: {
        name: "All-Bran Flakes Cereal",
        brand: "Kellogg's",
        source_url: "https://example.test/verified",
      },
    },
  });

  assert.equal(report.product.name, "All-Bran Flakes Cereel");
  assert.deepEqual(report.product.catalogMatch, {
    name: "All-Bran Flakes Cereal",
    brand: "Kellogg's",
    sourceUrl: "https://example.test/verified",
  });
});

test("retains suggested category confidence for the alternatives disclosure", () => {
  const categoryIdentification = {
    category: "paneer",
    confidence: "suggested",
    evidence_source: "exact_catalog_barcode",
    verification_level: "community",
  };
  const report = read({
    alternatives: { category: "paneer", category_identification: categoryIdentification },
  });

  assert.deepEqual(report.categoryIdentification, categoryIdentification);
});

test("keeps older saved report values and verified zeros without extraction metadata", () => {
  const report = read({
    nutrition: {
      basis: "per_100g",
      reported_nutrients: { sugar_g: { value: 0, unit: "g" } },
      health_score: fullScore,
    },
  }, { extraction: {} });

  assert.equal(report.snapshot.groups[0].amounts.sugar_g.value, 0);
  assert.equal(report.snapshot.groups[0].rows[0].amount, "0 g");
});

test("uses the same custom volume in nutrition, nutrients to watch and selected preferences", () => {
  const report = read({
    nutrition: { basis: "per_100ml", health_score: { ...fullScore, comparison_basis: "per_100ml" },
      reported_nutrients: { sugar_g: { value: 12.4, unit: "g" } },
      excess_nutrients: [{ nutrient: "total_sugar", value: 12.4, unit: "g", basis: "per_100ml",
        status: "Moderate", project_reference_unit: "g", project_reference_value: 50 }] },
    food_intelligence: {
      nutrition: { normalized_basis: "per_100ml", nutrient_density_per_100: { sugar: { value: 12.4, unit: "g" } } },
      personal_suitability: { assessments: [{ factor: "nutrition_goal:lower_sugar", status: "potential_conflict",
        nutrients: [{ label: "Total sugar", nutrient: "sugar", value: 12.4, unit: "g", basis: "per_100ml" }] }] },
    },
  });
  const portion = selectNutritionPortion(report.snapshot, "custom", "250");
  assert.equal(portion.rows[0].amount, "31 g");
  assert.equal(displayPortionWatch(report.watch, portion)[0].amount, "31 g");
  assert.equal(displayPortionWatch(report.watch, portion)[0].percent, 62);
  assert.equal(displayPortionFindings(report.findings, portion)[0].portionText, "31 g total sugar · 250 mL.");
  assert.deepEqual(selectNutritionPortion(report.snapshot, "custom", "").amounts, {});
  assert.equal(report.score.value, 82);
  assert.equal(report.score.basis, "per_100ml");
});

test("withholds impossible sodium, uses the supported range, and preserves the printed evidence", () => {
  const report = read({ nutrition: {
    basis: "per_100g",
    health_score: { status: "available", score: 79, coverage: "partial",
      score_interval: { min: 44, max: 79 }, comparison_basis: "per_100g", missing_categories: ["sodium or salt"] },
    reported_nutrients: { saturated_fat_g: { value: 14.7, unit: "g" } },
    withheld_nutrients: { sodium_mg: { detected_value: 815, unit: "g", issue: "implausible_amount" } },
    excess_nutrients: [
      { nutrient: "saturated_fat", value: 14.7, unit: "g", basis: "per_100g", status: "High",
        contribution_basis: "per_100g", contribution_value: 14.7, percentage_of_project_reference: 66.82 },
      { nutrient: "sodium", value: null, unit: null, needs_review: true },
    ],
  } });
  assert.deepEqual(report.score.interval, { min: 44, max: 79 });
  assert.equal(report.score.state, "partial");
  assert.equal(report.score.reason, "High in saturated fat");
  assert.equal(report.score.correction.target, "sodium_mg");
  assert.equal(report.watch[1].disputed, true);
  assert.equal(report.watch[1].amount, "");
  assert.deepEqual(report.snapshot.uncertain[0].readings, ["815 g · Per 100 g"]);
});

test("shows an accepted amount alongside a separate unresolved reading", () => {
  const report = read({ nutrition: { basis: "per_100ml", reported_nutrients: {
    sugar_g: { value: 11, unit: "g" },
  } } }, { extraction: {
    other_nutrition_readings: [{ basis: null, nutrients: {
      sugar_g: { value: null, detected_value: 11, unit: "g", issue: "unresolved_nutrition_basis" },
    } }],
  } });
  assert.equal(report.watch[0].amount, "11 g");
  assert.equal(report.watch[0].disputed, false);
  assert.equal(report.snapshot.uncertain[0].name, "sugar_g");
});

test("distinguishes no score, verified zeros and a missing serving size", () => {
  assert.equal(read({ nutrition: null }).score.state, "unavailable");
  const report = read({ nutrition: { basis: "per_serving", serving_size_confirmed: false,
    serving_size_text: "1 serving", health_score: { status: "unavailable" },
    additional_nutrients: { protein_g: { value: 0, unit: "g" } } } });
  assert.equal(report.score.correction.target, "servingSize");
  assert.equal(report.snapshot.groups[0].amounts.protein_g.value, 0);
  assert.equal(report.snapshot.groups[0].amounts.energy_kcal, undefined);
  assert.equal(report.allergens.incomplete, true);
  assert.equal(read({ nutrition: { basis: "per_100g", health_score: { ...fullScore, score: 0, classification: "Lower" } } }).score.value, 0);
});

test("uses compatible portions from the backend and scales only a matching net quantity", () => {
  const nutrition = { normalized_basis: "per_100g",
    nutrient_density_per_100: { protein: { value: 8, unit: "g" } },
    per_serving: { protein: { value: 2, unit: "g" } } };
  const report = read({ product: { name: "Example", net_quantity: "52 g" }, food_intelligence: { nutrition } });
  assert.deepEqual(report.snapshot.groups.map(({ key }) => key), ["per_100g", "per_serving", "per_package"]);
  assert.equal(report.snapshot.groups.at(-1).rows[0].amount, "4.16 g");
  assert.equal(report.score.basis, "per_100g");
  const abbreviated = read({ product: { name: "Example", net_quantity: "52gm" }, food_intelligence: { nutrition } });
  assert.equal(abbreviated.snapshot.groups.at(-1).rows[0].amount, "4.16 g");
  assert.equal(abbreviated.product.quantity, "52 g");
  for (const quantity of ["52 mL", "2 × 52 g", "about one packet", "1,000 g"]) {
    assert.equal(read({ product: { net_quantity: quantity }, food_intelligence: { nutrition } })
      .snapshot.groups.some(({ key }) => key === "per_package"), false);
  }
});

test("keeps multiple confirmed allergies first, uses carbs for diabetes, and preserves the nutrition score", () => {
  const assessments = [
    { factor: "condition:Diabetes", evidence_state: "label_values", status: "potential_conflict",
      nutrients: [{ label: "Total carbohydrates", nutrient: "carbohydrates", value: 51.2, unit: "g", basis: "per_100g" }] },
    { factor: "nutrition_goal:lower_sugar", status: "matches",
      nutrients: [{ label: "Total sugar", nutrient: "sugar", value: 1, unit: "g", basis: "per_100g" }] },
    { factor: "allergen:Dairy", evidence_state: "confirmed_presence", evidence: [{ matched_text: "milk powder" }] },
    { factor: "allergen:Wheat", evidence_state: "confirmed_presence", evidence: [{ matched_text: "wheat flour" }] },
    { factor: "allergen:Peanuts", evidence_state: "cross_contact", evidence: [{ matched_text: "shared equipment with peanuts" }] },
    { factor: "dietary_preference:Vegan", evidence_state: "confirmed_presence", evidence: [{ matched_text: "milk powder" }] },
  ];
  const report = read({ food_intelligence: { personal_suitability: { assessments } } });
  assert.deepEqual(report.findings.map(({ rank }) => rank), [0, 0, 1, 2, 3, 6]);
  assert.match(report.findings[0].text, /milk powder/);
  assert.match(report.findings[4].text, /51.2 g total carbohydrates per 100 g/);
  assert.equal(report.findings.at(-1).title, "Meets your goal guide");
  assert.equal(report.score.value, read({}).score.value);
});

test("groups shared evidence while keeping selected allergy conflicts visible", () => {
  const entries = [
    ["condition:Diabetes", "sugary_drink", "concern"], ["nutrition_goal:lower_sugar", "sugary_drink", "concern"],
    ["allergen:Dairy", "contains:dairy", "conflict"], ["dietary_preference:Vegan", "contains:dairy", "conflict"],
    ["dietary_preference:Dairy-free", "contains:dairy", "conflict"],
    ...["Peanuts", "Tree nuts", "Soy", "Wheat", "Gluten", "Eggs", "Fish", "Shellfish", "Sesame"]
      .map((allergen) => [`allergen:${allergen}`, "allergens:missing", "incomplete"]),
  ].map(([factor, key, kind]) => ({ factor, evidence_state: kind === "conflict" ? "confirmed_presence" : "label_values",
    decision: { key, kind, title: key }, explanation: "Label evidence.", recommendation: "Check the package." }));
  const report = read({ food_intelligence: { personal_suitability: { assessments: entries } } });
  const result = groupPersonalFindings(report.findings);
  assert.equal(result.summary.title, "Avoid this product");
  assert.deepEqual(result.featured.map(({ key, labels }) => [key, labels]), [
    ["contains:dairy", ["Milk allergy", "Vegan", "Dairy-free"]], ["sugary_drink", ["Diabetes", "Lower sugar"]],
  ]);
  assert.equal(result.secondary[0].labels.length, 9);
  assert.ok(result.secondary[0].labels.includes("Egg allergy"));
  assert.ok(result.secondary[0].labels.includes("Tree nut allergy"));
});

test("shows the selected personalized amount once and keeps the Health Score basis", () => {
  const sugar = { value: 11.7, unit: "g", basis: "per_100ml", label: "Total sugar", nutrient: "sugar" };
  const report = read({ nutrition: { basis: "per_100ml", health_score: { ...fullScore, comparison_basis: "per_100ml" },
    reported_nutrients: { sugar_g: sugar } }, food_intelligence: { nutrition: {
    normalized_basis: "per_100ml", nutrient_density_per_100: { sugar }, per_serving: { sugar: { value: 23.4, unit: "g" } },
  }, personal_suitability: { assessments: [{ factor: "condition:Diabetes", nutrients: [sugar],
    decision: { key: "sugary_drink", kind: "concern", title: "Choose a lower-sugar drink", focus_nutrient: "sugar" } }] } } });
  const portion = selectNutritionPortion(report.snapshot, "per_serving");
  const [finding] = displayPortionFindings(report.findings, portion);
  assert.equal(finding.amountText, "23.4 g total sugar · per serving");
  assert.equal(finding.portionText, undefined);
  assert.equal(report.score.basis, "per_100ml");
});

test("keeps realistic alternatives and full evidence for comparison", () => {
  const item = (product, warnings = []) => ({ product, brand: "Sample Brand", profile_warnings: warnings,
    improvements: [{ nutrient: "saturated_fat_g", current_value: 14.7, alternative_value: 2.5, unit: "g", basis: "per_100g" }],
    tradeoffs: [{ nutrient: "sodium_mg", current_value: 300, alternative_value: 700, unit: "mg", basis: "per_100g" }],
    source_provenance: { source_url: "https://example.com/label" } });
  const alternatives = { items: [
    item("Conflict", [{ type: "confirmed_conflict" }]),
    item("Sample Brand Lightly Salted"), item("Second Product"), item("Third Product"),
  ] };
  const report = read({ alternatives });
  assert.equal(report.alternatives.length, 2);
  assert.equal(report.alternatives[0].headline, "83% less saturated fat");
  assert.equal(report.alternatives[0].name, "Lightly Salted");
  assert.equal(report.alternatives[0].officialName, "Sample Brand Lightly Salted");
  assert.equal(report.alternatives[0].tradeoffs[0].alternative, 700);
  assert.deepEqual(read({ alternatives }, { preferencesPending: true }).alternatives, []);
  assert.deepEqual(read({}).alternatives, []);
});

test("keeps nested ingredients and verified additive details on long unidentified packages", () => {
  const ingredients = ["Flour", "Seasoning (salt, sugar, spice 2%)", "Oil", "Acidity regulator (INS 330)"];
  const report = read({
    product: { name: "Long product label ".repeat(10).trim() },
    ingredients: { items: ingredients, text: ingredients.join(", ") },
    additive_analysis: { matched_additives: [
      { name: "Citric acid", verification_status: "VERIFIED", ins_code: "330", purpose: "Acidity regulator." },
      { name: "Lecithin", verification_status: "VERIFIED", e_number: "E322", purpose: "Emulsifier." },
      { name: "Unsupported", verification_status: "UNVERIFIED", purpose: "Unknown." },
    ] },
  });
  assert.deepEqual(report.ingredients, ingredients);
  assert.deepEqual(report.flagged.map(({ code }) => code), ["INS 330", "E322"]);
  assert.ok(report.product.name.length > 160);
  assert.equal(read({ product: { category: "potato chips" } }).product.name, "Potato chips");
});
