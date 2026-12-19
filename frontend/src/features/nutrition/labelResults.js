import { additionalNutrientFields, hasNutritionPanelConflict, nutrientFields, nutrientLabels } from "./nutritionUtils.js";

const bases = { per_serving: "Per serving", per_100g: "Per 100 g", per_100ml: "Per 100 mL", per_package: "Per package" };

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
  if (!Number.isFinite(entry?.value) || entry.value < 0 || entry.issue) return null;
  return { value: entry.value, unit: entry.unit || "" };
}

export function getReviewAmounts(entry) {
  if (!entry?.issue) return [];
  return [...new Set([
    { value: entry.detected_value, unit: entry.unit },
    ...(entry.candidates ?? []),
  ].filter(({ value }) => Number.isFinite(value) && value >= 0)
    .map(({ value, unit }) => [String(value), unit].filter(Boolean).join(" ")))];
}

export function getLabelSectionStatus(field, extraction) {
  const { field_name: name, detected, extracted_value: value, validation_status: status, source_text: text } = field;
  const region = { nutrition_information: "nutrition", ingredient_list: "ingredients" }[name];
  if (!region) return null;
  const validation = extraction?.validation;
  if (name === "nutrition_information" && validation) {
    if (validation.nutrition_fields_detected > 0) {
      return hasNutritionPanelConflict(extraction.processing) || validation.uncertain?.length
        || validation.missing?.some((item) => ["basis", "serving_size_text"].includes(item))
        ? "Partially extracted · review needed" : "Values extracted";
    }
    if (validation.uncertain?.some((key) => getReviewAmounts(extraction.nutrients?.[key]).length)) {
      return "Partially extracted · review needed";
    }
  } else if (name === "ingredient_list" && extraction?.ingredients?.length) {
    return extraction.extracted_fields?.ingredients?.issue ? "Partially extracted · review needed" : "List extracted";
  }
  if (value && (!validation || name === "ingredient_list")) {
    return status === "PASS" ? (name === "ingredient_list" ? "List extracted" : "Values extracted")
      : "Partially extracted · review needed";
  }
  if (text) return "Unreadable · no usable values";
  if (detected) return "Section detected · details unreadable";
  if (extraction?.regions?.some(({ region_type }) => region_type === region)) return "Possible section · details unreadable";
  return "Section not found";
}

export function getEmptyNutritionMessage(extraction) {
  const readings = Object.values(extraction?.nutrients ?? {});
  if (hasNutritionPanelConflict(extraction?.processing)
    || readings.some(({ issue }) => ["conflicting_ocr_passes", "conflicting_images", "ambiguous_reading", "ambiguous_decimal"].includes(issue))) {
    return "The scan found conflicting readings. Check the printed values or add a photo of one nutrition panel.";
  }
  if (readings.some(({ issue }) => issue === "unresolved_nutrition_basis")
    || extraction?.validation?.missing?.includes("basis")) {
    return "Some amounts were read. Confirm whether they are per serving, per 100 g, or another printed basis.";
  }
  if (readings.some(({ source_text, issue }) => source_text || issue)
    || extraction?.regions?.some(({ region_type }) => region_type === "nutrition")) {
    return "A nutrition panel was found, but the amounts could not be read reliably. Add a clearer photo or enter the printed values.";
  }
  return "No nutrition values were found in the photos. Add a photo of the nutrition panel or enter the printed values.";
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
  const matches = allergens?.ingredient_matches ?? [];
  const ingredient = normalizeNames(matches.filter(({ evidence_status }) => evidence_status !== "needs_verification")
    .map(({ allergen, matched_text, subgroup }) => subgroup || allergen || matched_text));
  const suspected = normalizeNames(matches.filter(({ evidence_status }) => evidence_status === "needs_verification")
    .map(({ allergen, matched_text, subgroup }) => subgroup || allergen || matched_text));
  return {
    groups: [
      { title: "Declared", values: uniqueText(declared) },
      { title: "Found in ingredients", values: uniqueText(ingredient) },
      { title: "May contain", values: normalizeNames(declarationText(allergens?.may_contain)) },
      { title: "Cross-contamination warnings", values: normalizeNames(declarationText(allergens?.cross_contact)) },
      ...(suspected.length ? [{ title: "Needs verification", values: uniqueText(suspected) }] : []),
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

export function groupPersonalizedFindings(findings) {
  const groups = new Map();
  for (const finding of findings) {
    const evidence = Array.isArray(finding.evidence) ? finding.evidence : finding.evidence?.matches ?? [];
    const labelText = [...new Set(evidence.flatMap((item) =>
      item?.matched_text ? [item.matched_text.trim().toLowerCase()] : []))].sort();
    const key = labelText.length ? JSON.stringify([finding.evidence_state, labelText]) : finding.factor;
    const existing = groups.get(key);
    if (existing) {
      existing.factors.push(finding.factor);
      continue;
    }
    groups.set(key, { ...finding, factors: [finding.factor] });
  }
  return [...groups.values()];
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
      lower_carbohydrates: "carbohydrates_g",
    };
    const order = [...(item.improved_goals ?? [item.recommendation_goal]).map((goal) => priorities[goal]),
      "sugar_g", "sodium_mg", "saturated_fat_g",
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
      precautionaryText: [...new Set((item.profile_warnings ?? [])
        .filter(({ type }) => type === "precautionary_warning")
        .flatMap(({ matched_label_text }) => matched_label_text ?? []))],
      dietaryEvidenceIncomplete: (item.profile_warnings ?? [])
        .some(({ type, factor }) => type === "needs_review" && factor.startsWith("dietary_preference:")),
    }];
  }).slice(0, 3);
}

const consumerNutrientNames = {
  total_sugar: "sugar", added_sugar: "added sugar", sodium: "sodium", saturated_fat: "saturated fat",
};

export function getConsumerVerdict(nutrition = {}, findings = []) {
  if (findings.some(({ factor, evidence_state }) =>
    factor.startsWith("allergen:") && evidence_state === "confirmed_presence")) {
    return { tone: "danger", status: "Confirmed allergen", title: "Avoid — contains your selected allergen" };
  }
  if (findings.some(({ evidence_state }) => evidence_state === "confirmed_presence")) {
    return { tone: "danger", status: "Confirmed conflict", title: "Conflicts with your selected preferences" };
  }
  if (findings.some(({ evidence_state }) => ["possible_presence", "cross_contact"].includes(evidence_state))) {
    return { tone: "warn", status: "Possible exposure", title: "Check the allergy and ingredient labels" };
  }
  const rows = nutrition.excess_nutrients ?? [];
  const high = rows.filter(({ status }) => status === "High");
  if (high.length) {
    const names = high.map(({ nutrient }) => consumerNutrientNames[nutrient]).filter(Boolean);
    const bases = [...new Set(high.map(({ contribution_basis }) => contribution_basis))];
    const basis = bases.length === 1 && bases[0] ? getNutritionBasis(bases[0]).label.toLowerCase() : "on the reported basis";
    return { tone: "danger", status: "High on the reported basis", title: "Limit consumption",
      message: `High ${names.join(" and ")} ${basis}.` };
  }
  if (rows.some(({ status }) => status === "Moderate")) {
    return { tone: "warn", status: "Moderate contribution", title: "Eat in moderation",
      message: "Check the label serving size against the amount you plan to eat." };
  }
  const assessed = new Set(rows.filter(({ status }) => status === "Lower contribution").map(({ nutrient }) => nutrient));
  if (assessed.has("total_sugar") && assessed.has("sodium") && assessed.has("saturated_fat")) {
    return { tone: "ok", status: "Lower contribution", title: "No major nutritional concerns identified",
      message: "Sugar, sodium and saturated fat were in the lower range on the reported basis." };
  }
  return { tone: "neutral", status: "Label incomplete", title: "Insufficient information",
    message: "Some nutrition values or their measurement basis need checking." };
}

export function personalizedSummary(finding, nutrition = {}) {
  const [type, preference] = finding.factor.split(":");
  const { evidence_state: state, status, nutrients = [] } = finding;
  const items = Array.isArray(finding.evidence) ? finding.evidence : finding.evidence?.matches ?? [];
  const first = items[0];
  const matched = first?.matched_alias || first?.matched_text?.slice(0, 65);
  const name = ["Dairy", "Peanuts", "Tree nuts", "Soy", "Wheat", "Gluten", "Eggs", "Fish", "Shellfish", "Sesame"]
    .includes(preference) ? (preference === "Dairy" ? "milk or dairy" : preference.toLowerCase()) : matched;
  if (state === "confirmed_presence") {
    if (type === "allergen") return { tone: "danger", status: "Confirmed", message: `Label evidence identifies ${name}. Avoid this product.` };
    if (preference === "Vegan" || preference === "Vegetarian") {
      return { tone: "danger", status: "Conflict", message: matched
        ? `Label evidence: ${matched.replace(/[.!?]+$/, "")}. Conflicts with your ${preference.toLowerCase()} preference.`
        : `The label conflicts with your ${preference.toLowerCase()} preference.` };
    }
    return { tone: "danger", status: "Conflict", message: "The label identifies a conflict with this preference. Check the package before choosing." };
  }
  if (state === "possible_presence" || state === "cross_contact") {
    return { tone: "warn", status: state === "cross_contact" ? "Cross-contact" : "Possible presence",
      message: `${state === "cross_contact" ? "The label lists a cross-contact warning" : "The label suggests possible presence"}${name ? " for " + name : ""}. Check the package.` };
  }
  if (state === "printed_claim") return { tone: "ok", status: "Label claim", message: `The package says ${preference.toLowerCase()}.` };
  const rows = nutrition.excess_nutrients ?? [];
  const high = (...names) => rows.find((row) => names.includes(row.nutrient) && row.status === "High");
  if (preference === "Diabetes") {
    const carbs = nutrients.find(({ nutrient }) => nutrient === "carbohydrates");
    const sugar = high("total_sugar", "added_sugar");
    if (sugar) return { tone: "danger", status: "High sugar",
      message: `Sugar is high on the reported basis. ${carbs ? "Check total carbs for your portion." : "Check the package for total carbs."}` };
    if (carbs) return { tone: "warn", status: "Check portion",
      message: `${carbs.value} ${carbs.unit} of carbs ${getNutritionBasis(carbs.basis).label.toLowerCase()}. ${carbs.basis === "per_serving" ? "Use the amount you plan to eat." : "Check the serving size to estimate your portion."}` };
  }
  if (preference === "Hypertension" || preference === "Heart disease") {
    const row = preference === "Heart disease" ? high("saturated_fat", "sodium") : high("sodium");
    if (row) return { tone: "danger", status: "High on label",
      message: `High ${consumerNutrientNames[row.nutrient]} on the reported basis. Compare lower-${consumerNutrientNames[row.nutrient]} options.` };
  }
  if (preference === "Celiac disease" || preference === "Gluten-free") {
    return { tone: "neutral", status: "Unverified", message: "Gluten content could not be verified. Check the ingredients and gluten-free labeling." };
  }
  if (type === "nutrition_goal" && (status === "matches" || status === "potential_conflict")) {
    const amount = nutrients[0];
    return { tone: status === "matches" ? "ok" : "warn", status: status === "matches" ? "Meets goal guide" : "Outside goal guide",
      message: amount ? `${amount.value} ${amount.unit} ${amount.label.toLowerCase()} ${getNutritionBasis(amount.basis).label.toLowerCase()}.` : "Compare labels on the same basis." };
  }
  if (nutrients.length && type === "condition") {
    const amount = nutrients[0];
    return { tone: "warn", status: "Compare amounts", message: `${amount.label} · ${amount.value} ${amount.unit} ${getNutritionBasis(amount.basis).label.toLowerCase()}. Check this amount against your eating plan.` };
  }
  return { tone: "neutral", status: "Unverified", message: state === "no_detected_evidence"
    ? "No match in the available label text. Check the full package."
    : "The available label does not establish this preference." };
}
