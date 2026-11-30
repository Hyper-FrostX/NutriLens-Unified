import { additionalNutrientFields, nutrientFields, nutrientLabels } from "./nutritionUtils.js";

const bases = { per_serving: "Per serving", per_100g: "Per 100 g", per_100ml: "Per 100 ml" };

export const nutritionMetrics = [
  { name: "energy_kcal", label: "Calories", unit: "kcal", color: "energy" },
  { name: "protein_g", label: "Protein", unit: "g", color: "protein" },
  { name: "carbohydrates_g", label: "Carbohydrates", unit: "g", color: "carbs" },
  { name: "total_fat_g", label: "Total fat", unit: "g", color: "fat" },
];

export const excessMetrics = [
  { name: "total_sugar", label: "Total sugar" },
  { name: "added_sugar", label: "Added sugar" },
  { name: "sodium", label: "Sodium" },
  { name: "saturated_fat", label: "Saturated fat" },
];

const comparisonLabels = Object.fromEntries(
  [...nutrientFields, ...additionalNutrientFields, ...nutritionMetrics].map(({ name, label }) => [name, label])
);
const assessment = {
  High: { label: "High", tone: "danger" },
  Moderate: { label: "Moderate", tone: "warn" },
  "Lower contribution": { label: "Lower contribution", tone: "ok" },
};

export function getNutritionBasis(basis, servingSize) {
  return {
    label: bases[basis] ?? "Basis not detected",
    serving: basis === "per_serving" ? servingSize?.trim() || "" : "",
  };
}

export function getHealthScore(healthScore) {
  const score = healthScore?.score;
  const coverage = healthScore?.data_completeness;
  return {
    score: healthScore?.status === "available" && Number.isFinite(score) && score >= 0 && score <= 100
      ? score : null,
    coverage: Number.isInteger(coverage?.assessed) && Number.isInteger(coverage?.total)
      ? coverage.assessed + " of " + coverage.total + " nutrient categories assessed."
      : null,
  };
}

export function getLabelAmount(entry) {
  if (!Number.isFinite(entry?.value) || entry.value < 0) return null;
  return { value: entry.value, unit: entry.unit || "" };
}

export function getExcessAssessment(row, basis) {
  if (row?.needs_review || !bases[row?.basis ?? basis] || !row?.unit || !getLabelAmount(row)) {
    return { label: "Unable to assess", tone: "neutral" };
  }
  return assessment[row.status] ?? { label: "Unable to assess", tone: "neutral" };
}

function uniqueText(values) {
  const normalized = (values ?? [])
    .filter((value) => typeof value === "string")
    .map((value) => value.replace(/\s*[.:-]+\s*$/, "").trim())
    .filter((value) => value && !/^[-.\s]+$/.test(value));
  const labels = new Map();
  for (const value of normalized) {
    const key = value.toLowerCase();
    if (!labels.has(key)) labels.set(key, value);
  }
  return [...labels.values()];
}

function declarationText(section) {
  const text = uniqueText(section?.label_text);
  return text.length ? text : uniqueText(section?.matches?.map((match) => match.allergen));
}

export function getAllergenFindings(allergens, missingFields = []) {
  const normalizeNames = (values) => uniqueText(values)
    .map((value) => value
      .replace(/\b(?:and|&)\b/gi, ", ")
      .replace(/\b(?:wheat and milk)\b/i, "Wheat, Milk")
      .replace(/\bmilk\s*\d+\s*\.$/i, "Milk"))
    .flatMap((value) => value.split(/\s*(?:[,;/]|\band\b)\s*/i))
    .map((value) => value.trim())
    .filter((value) => value && !/^\d/.test(value))
    .map((value) => ({
      wheat: "Wheat",
      milk: "Milk",
      dairy: "Dairy",
      gluten: "Gluten",
      soy: "Soy",
      eggs: "Eggs",
      peanut: "Peanuts",
      peanuts: "Peanuts",
      sesame: "Sesame",
    }[value.toLowerCase()] || value.replace(/\b\w/g, (char) => char.toUpperCase())));
  const declared = uniqueText(declarationText(allergens?.declared ?? allergens?.declared_allergens))
    .map((value) => value.replace(/\s*[.:-]+\s*$/, "").trim())
    .filter((value) => value && !/^\d/.test(value));
  const ingredient = normalizeNames((allergens?.ingredient_matches ?? [])
    .map(({ allergen, matched_text }) => allergen || matched_text));
  return {
    groups: [
      { title: "Declared", values: uniqueText(declared) },
      { title: "Found in ingredients", values: uniqueText(ingredient) },
      { title: "May contain", values: normalizeNames(declarationText(allergens?.may_contain)) },
      { title: "Cross-contamination warnings", values: normalizeNames(declarationText(allergens?.cross_contact)) },
    ],
    incomplete: !allergens || (allergens.status
      ? !allergens.ingredients_available
      : Boolean(missingFields?.some((field) => field === "ingredients" || field === "allergen_declarations"))),
  };
}

function verifiedReferences(entries) {
  return (entries ?? []).filter((entry) => entry?.verified && /^https:\/\//.test(entry.source_url));
}

export function getFlaggedIngredients(ingredients, additives) {
  const ingredientFlags = (ingredients?.evidence_concerns ?? []).map((item) => ({
    name: item.matched_name ?? item.ingredient,
    level: item.concern_level,
    explanation: item.explanation,
    evidence: verifiedReferences(item.evidence),
  }));
  const additiveFlags = (additives?.matched_additives ?? [])
    .filter((item) => item.verification_status === "VERIFIED" && ["high", "moderate"].includes(item.concern_level))
    .map((item) => ({
      name: item.name,
      level: item.concern_level === "high" ? "High concern" : "Moderate concern",
      explanation: item.concern_summary,
      evidence: verifiedReferences(item.evidence),
    }));
  const seen = new Set();
  return [...ingredientFlags, ...additiveFlags].filter(({ name }) => {
    const key = name?.trim().toLowerCase();
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function comparison(item) {
  const label = comparisonLabels[item?.nutrient] ?? nutrientLabels[item?.nutrient];
  if (!label || !Number.isFinite(item?.current_value) || !Number.isFinite(item.alternative_value) || !bases[item.basis] || !item.unit) return null;
  return {
    label,
    direction: item.alternative_value > item.current_value ? "More" : "Less",
    values: item.alternative_value + " vs " + item.current_value + " " + item.unit,
    basis: bases[item.basis].toLowerCase(),
  };
}

export function getHealthierAlternatives(alternatives) {
  return (alternatives?.items ?? []).flatMap((item) => {
    const priorities = {
      lower_sugar: "sugar_g", lower_sodium: "sodium_mg", lower_saturated_fat: "saturated_fat_g",
      lower_calories: "energy_kcal", higher_fiber: "fiber_g", higher_protein: "protein_g",
    };
    const order = [priorities[item.recommendation_goal], "sugar_g", "sodium_mg", "saturated_fat_g",
      "added_sugar_g", "fiber_g", "protein_g", "energy_kcal"];
    const rank = (nutrient) => order.includes(nutrient) ? order.indexOf(nutrient) : order.length;
    const advantages = [...(item.improvements ?? [])]
      .sort((a, b) => rank(a.nutrient) - rank(b.nutrient)).map(comparison).filter(Boolean);
    if (typeof item.product !== "string" || !item.product.trim() || !advantages.length) return [];
    return [{
      name: item.product,
      brand: item.brand,
      image: typeof item.image_url === "string" && /^https?:\/\//.test(item.image_url) ? item.image_url : "",
      advantages,
      tradeoffs: item.tradeoffs?.map(comparison).filter(Boolean) ?? [],
      source: /^https:\/\//.test(item.source_provenance?.source_url ?? "") ? item.source_provenance : null,
      fromHistory: item.source_provenance === "user_saved_analysis",
      allergenEvidenceIncomplete: item.ingredient_transparency?.ingredient_list !== "provided"
        || item.ingredient_transparency?.may_contain !== "provided",
      needsReview: item.profile_compatibility === "NEEDS_REVIEW",
    }];
  }).slice(0, 3);
}
