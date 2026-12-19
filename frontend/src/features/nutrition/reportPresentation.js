import { SCAN_PREFERENCE_GROUPS } from "./healthPreferences.js";
import { additionalNutrientFields, nutrientFields, qualifierSymbol } from "./nutritionUtils.js";
import {
  excessMetrics, getAllergenFindings, getExcessAssessment, getFlaggedIngredients,
  getHealthScore, getLabelAmount, getNutritionBasis, getReviewAmounts, nutritionMetrics,
} from "./labelResults.js";

const fields = [...nutrientFields, ...additionalNutrientFields];
const fieldNames = Object.fromEntries(fields.map(({ name, label }) => [name, label]));
const bases = ["per_100g", "per_100ml", "per_serving", "per_package"];
const nutrientKeys = {
  energy: "energy_kcal", sugar: "sugar_g", total_sugar: "sugar_g", added_sugar: "added_sugar_g",
  sodium: "sodium_mg", saturated_fat: "saturated_fat_g", trans_fat: "trans_fat_g",
  total_fat: "total_fat_g", carbohydrates: "carbohydrates_g", protein: "protein_g",
  fiber: "fiber_g", salt: "salt_g", cholesterol: "cholesterol_mg",
  potassium: "potassium_mg", phosphorus: "phosphorus_mg", phenylalanine: "phenylalanine_mg",
};
const preferenceNames = new Map(SCAN_PREFERENCE_GROUPS.flatMap(({ options }) =>
  options.map(({ value, label }) => [value, label])));
const formatters = [1, 2, 4].map((maximumFractionDigits) => new Intl.NumberFormat("en", { maximumFractionDigits }));
const scoreBands = {
  Higher: ["Lower nutrient concerns", "ok"],
  Moderate: ["Moderate", "warn"],
  Lower: ["High nutrient concerns", "danger"],
};
const comparisonGoals = {
  lower_sugar: "sugar_g", lower_sodium: "sodium_mg", lower_saturated_fat: "saturated_fat_g",
  lower_calories: "energy_kcal", higher_protein: "protein_g", higher_fiber: "fiber_g", lower_carbohydrates: "carbohydrates_g",
  lower_trans_fat: "trans_fat_g",
};
const allergyNames = { Dairy: "Milk", Peanuts: "Peanut", "Tree nuts": "Tree nut", Eggs: "Egg" };
const decisionStyle = {
  conflict: [0, "danger", "alert"], concern: [1, "warn", "alert"], caution: [2, "warn", "shield"],
  consideration: [3, "neutral", "info"], positive: [4, "ok", "check"],
  incomplete: [5, "neutral", "info"], no_signal: [6, "neutral", "shield"],
};

export const basisLabel = (basis) => ({ per_package: "Entire package", custom: "Custom portion" }[basis] ?? getNutritionBasis(basis).label);
export function formatNumber(value) {
  if (!Number.isFinite(value)) return "—";
  return value > 0 && value < 0.0001 ? "<0.0001" : formatters[value >= 10 ? 0 : value >= 1 ? 1 : 2].format(value);
}
export const formatPercent = (value) => value > 0 && value < 0.1
  ? formatNumber(value) : formatters[0].format(value);
export const displayUnit = (unit) => ({ ml: "mL", kj: "kJ", l: "L" }[unit?.toLowerCase()] ?? unit);
export const formatAmount = (value, unit) => [formatNumber(value), displayUnit(unit)].filter(Boolean).join(" ");
const sentence = (text) => text?.trim().split(/(?<=[.!?])\s+/)[0];
export const inlineBasis = (basis) => basisLabel(basis).replace(/^./, (letter) => letter.toLowerCase());
const readableMeasure = (text) => text?.replace(/(\d)\s*(kcal|kj|kg|ml|mg|g|l)\b/gi,
  (_, digit, unit) => digit + " " + displayUnit(unit.toLowerCase()));

function readableIngredient(text) {
  if (text !== text.toUpperCase()) return text;
  return text.replace(/\p{L}+/gu, (word, offset) => {
    if (/^(?:INS|FSSAI|GMO|HVP|TBHQ|BHA|BHT|MSG|DNA|[IVX]+)$/.test(word) || /^\d/.test(text[offset + word.length] ?? "")) return word;
    return offset === 0 ? word[0] + word.slice(1).toLowerCase() : word.toLowerCase();
  });
}

export function printedAmount(entry) {
  if (!entry || entry.issue) return "";
  if (entry.qualifier === "trace") return "Trace";
  if (entry.qualifier && Number.isFinite(entry.limit)) {
    const symbol = qualifierSymbol(entry.qualifier);
    return symbol ? symbol + formatAmount(entry.limit, entry.unit) : "";
  }
  const amount = getLabelAmount(entry);
  return amount ? formatAmount(amount.value, amount.unit) : "";
}

function packageMeasure(text) {
  // Only a single explicit mass or volume can scale a matching density.
  const match = /^(?:net (?:wt\.?|weight|quantity|volume|contents?)\s*[:.]?\s*)?(\d+(?:\.\d+|,\d{1,2})?)\s*(kg|g(?:ms?)?|grams?|ml|millilit(?:er|re)s?|l|lit(?:er|re)s?)$/i.exec(text?.trim() ?? "");
  if (!match) return null;
  const value = Number(match[1].replace(",", "."));
  const unit = { g: "g", k: "kg", m: "ml", l: "l" }[match[2][0].toLowerCase()];
  if (!Number.isFinite(value) || value <= 0) return null;
  return { label: formatAmount(value, unit === "ml" ? "mL" : unit === "l" ? "L" : unit),
    basis: unit.endsWith("g") ? "per_100g" : "per_100ml",
    scale: value * (["kg", "l"].includes(unit) ? 10 : 0.01) };
}

function normalizeRows(entries) {
  return Object.fromEntries(Object.entries(entries ?? {}).flatMap(([key, value]) =>
    nutrientKeys[key] && getLabelAmount(value) && value.unit ? [[nutrientKeys[key], value]] : []));
}

function buildNutrition(nutrition, intelligence, extraction, serving, quantity) {
  const basis = nutrition.basis;
  const printed = new Map();
  const usable = (entries) => Object.fromEntries(Object.entries(entries ?? {}).filter(([name, entry]) =>
    !nutrition.withheld_nutrients?.[name] && (printedAmount(entry) || entry?.daily_value_percent != null)));
  for (const column of extraction?.nutrition_columns ?? []) {
    printed.set(column.basis, { ...printed.get(column.basis), ...usable(column.nutrients) });
  }
  const legacyAmounts = Object.fromEntries((nutrition.excess_nutrients ?? []).flatMap((row) =>
    nutrientKeys[row.nutrient] && getExcessAssessment(row, basis).tone !== "neutral"
      ? [[nutrientKeys[row.nutrient], { value: row.value, unit: row.unit }]] : []));
  const chosen = {
    ...(printed.get(basis) ?? {}),
    ...(extraction && extraction.basis === basis ? usable(extraction.nutrients) : {}),
    ...usable({ ...nutrition.additional_nutrients, ...(nutrition.reported_nutrients ?? legacyAmounts) }),
  };
  if (Object.keys(chosen).length) printed.set(basis, chosen);
  const densityBasis = intelligence?.normalized_basis;
  const density = normalizeRows(intelligence?.nutrient_density_per_100);
  const perServing = normalizeRows(intelligence?.per_serving);
  const conflicts = new Set((intelligence?.observations ?? []).filter(({ type }) => type === "LABEL_VALUE_INCONSISTENCY")
    .map(({ nutrient }) => nutrientKeys[nutrient]));
  const calculations = new Map([[densityBasis, density], ["per_serving", perServing],
    ["per_package", normalizeRows(intelligence?.per_package)]]);
  if (!intelligence?.per_package && quantity && quantity.basis === densityBasis) {
    calculations.set("per_package", Object.fromEntries(Object.entries(density).flatMap(([key, amount]) => {
      const value = amount.value * quantity.scale;
      return Number.isFinite(value) ? [[key, { ...amount, value, source: "calculated_for_package" }]] : [];
    })));
  }
  const groups = [...new Set([basis, ...bases])].flatMap((key) => {
    const original = printed.get(key) ?? {};
    const amountMap = { ...Object.fromEntries(Object.entries(calculations.get(key) ?? {}).filter(([name, entry]) =>
      !nutrition.withheld_nutrients?.[name] && !conflicts.has(name) && !entry.derived_from_salt)), ...original };
    // Show a converted kcal amount when the label supplies only kJ.
    const rows = fields.flatMap(({ name, label }) => {
      const entry = amountMap[name];
      const amount = printedAmount(entry);
      if (!amount && entry?.daily_value_percent == null) return [];
      return [{ name, label, amount, daily: entry.daily_value_percent,
        evidence: entry.source_text,
        calculated: !original[name] }];
    });
    return rows.length ? [{ key, label: basisLabel(key), amounts: amountMap, rows,
      calculated: rows.some(({ calculated }) => calculated) }] : [];
  });
  const reviewColumns = [
    { basis: extraction?.basis, nutrients: extraction?.nutrients },
    ...(extraction?.nutrition_columns ?? []), ...(extraction?.other_nutrition_readings ?? []),
    { basis, nutrients: nutrition.withheld_nutrients },
  ];
  const uncertain = fields.map(({ name, label }) => ({
    name, label, readings: [...new Set(reviewColumns.flatMap((column) =>
      getReviewAmounts(column.nutrients?.[name]).map((amount) => amount + " · " + basisLabel(column.basis))))],
  })).filter(({ readings }) => readings.length);
  return { groups, serving: readableMeasure(serving), uncertain, basis, densityBasis,
    observations: (intelligence?.observations ?? []).filter(({ type }) => type === "LABEL_VALUE_INCONSISTENCY") };
}

export function selectNutritionPortion(snapshot, basis, portion) {
  if (basis !== "custom") return snapshot.groups.find(({ key }) => key === basis) ?? snapshot.groups[0];
  const density = snapshot.groups.find(({ key }) => key === snapshot.densityBasis);
  if (!density) return snapshot.groups[0];
  const scale = Number(portion) / 100;
  const amounts = Object.fromEntries(Object.entries(density.amounts).flatMap(([key, entry]) => {
    if (!entry.unit || !(scale > 0)) return [];
    if (entry.qualifier && Number.isFinite(entry.limit) && entry.limit >= 0) {
      return [[key, { ...entry, limit: entry.limit * scale, value: null }]];
    }
    if (!getLabelAmount(entry)) return [];
    const value = entry.value * scale;
    return Number.isFinite(value) ? [[key, { value, unit: entry.unit }]] : [];
  }));
  const rows = fields.flatMap(({ name, label }) => amounts[name]
    ? [{ name, label, amount: printedAmount(amounts[name]), calculated: true }] : []);
  return { key: "custom", label: "Custom portion", amounts, rows, calculated: true,
    measure: scale > 0 ? formatAmount(Number(portion), snapshot.densityBasis === "per_100g" ? "g" : "mL") : "" };
}

export function displayPortionWatch(watch, portion) {
  if (!portion) return watch;
  return watch.map((item) => {
    if (item.disputed) return item;
    const entry = portion.amounts[nutrientKeys[item.name]];
    const amount = printedAmount(entry);
    if (!amount) return null;
    if (item.basis === portion.key) return { ...item, amount };
    const reference = item.row?.project_reference_value;
    const percent = getLabelAmount(entry) && entry.unit === item.row?.project_reference_unit && reference > 0
      ? entry.value * 100 / reference : null;
    return { ...item, amount, basis: portion.key, percent, status: "", tone: "neutral",
      portion: portion.measure };
  }).filter(Boolean);
}

export function displayPortionFindings(findings, portion) {
  return findings.map((finding) => {
    const evidence = finding.displayNutrient;
    const entry = evidence && portion?.amounts[nutrientKeys[evidence.nutrient]];
    if (finding.decision) {
      if (!evidence) return finding;
      const selected = entry && printedAmount(entry);
      const reading = selected || printedAmount(evidence);
      const measure = selected && portion.measure ? portion.measure : inlineBasis(selected ? portion.key : evidence.basis);
      const nutrient = evidence.nutrient === "energy" ? "" : ` ${evidence.label.toLowerCase()}`;
      return { ...finding, amountText: reading ? `${reading}${nutrient} · ${measure}` : "" };
    }
    if (!portion) return finding;
    if (!entry || evidence.basis === portion.key || !printedAmount(entry)) return finding;
    return { ...finding, portionText: `${printedAmount(entry)} ${evidence.label.toLowerCase()} · ${
      portion.measure || portion.label.toLowerCase()}.` };
  });
}

export function groupPersonalFindings(findings) {
  const groups = new Map();
  for (const finding of findings) {
    const { decision, factor, label, evidence_state: state, title, text } = finding;
    const allergen = factor.startsWith("allergen:");
    const legacyKey = allergen && ["insufficient_information", "no_detected_evidence"].includes(state) ? `legacy:${state}` : factor;
    const key = decision?.key || legacyKey;
    const group = groups.get(key) ?? { ...finding, key, labels: [], findings: [], critical: false };
    group.labels.push(label);
    group.findings.push(finding);
    if (allergen && state === "confirmed_presence") {
      group.critical = true;
      group.title = title;
      group.text = text;
    }
    groups.set(key, group);
  }
  const ordered = [...groups.values()].sort((a, b) => Number(b.critical) - Number(a.critical) || a.rank - b.rank);
  const critical = ordered.filter((item) => item.critical);
  const prominent = ordered.filter((item) => !item.critical && ["conflict", "concern", "caution"].includes(item.decision?.kind));
  const top = ordered[0];
  const featured = [...critical, ...prominent.slice(0, critical.length ? 1 : 2)];
  if (!featured.length && top) featured.push(top);
  const summary = !top ? null : top.critical ? { title: "Avoid this product",
    text: critical.length > 1 ? "The label identifies several of your selected allergens." : "The label identifies a selected allergen." }
    : ["conflict", "concern", "caution"].includes(top.decision?.kind) ? { title: "Worth choosing an alternative" }
      : top.decision?.kind === "consideration" ? { title: "Consider your portion" }
        : top.decision?.kind === "positive" ? { title: "Some preferences are supported" }
          : { title: "Check the label" };
  return { summary, featured, secondary: ordered.filter((item) => !featured.includes(item)) };
}

function watchRows(nutrition, extraction, snapshot) {
  const rows = new Map((nutrition.excess_nutrients ?? []).map((row) => [row.nutrient, row]));
  const original = snapshot.groups.find(({ key }) => key === snapshot.basis)?.amounts ?? {};
  return [...excessMetrics, { name: "trans_fat", label: "Trans fat" }].map(({ name, label }) => {
    const field = nutrientKeys[name];
    const row = rows.get(name);
    const primaryAmount = printedAmount(original[field]);
    const disputed = Boolean((Number.isFinite(original[field]?.value) && !original[field].unit) ||
      nutrition.withheld_nutrients?.[field] || extraction?.nutrients?.[field]?.issue ||
      (!primaryAmount && snapshot.uncertain.some(({ name }) => name === field)));
    const assessment = getExcessAssessment(row, nutrition.basis);
    const assessed = !disputed && assessment.tone !== "neutral";
    const amount = assessed && Number.isFinite(row.contribution_value)
      ? formatAmount(row.contribution_value, row.unit) : primaryAmount;
    return { name, label, disputed, row, amount: disputed ? "" : amount,
      tone: disputed ? "warn" : assessed ? assessment.tone : "neutral",
      rank: disputed ? 1 : { danger: 0, warn: 2, ok: 3, neutral: 4 }[assessment.tone],
      status: disputed ? "" : assessed ? (assessment.tone === "ok" ? "Lower contribution" : assessment.label) : "",
      basis: assessed ? row.contribution_basis ?? row.basis ?? nutrition.basis : nutrition.basis,
      percent: assessed && Number.isFinite(row.percentage_of_project_reference) ? row.percentage_of_project_reference : null,
    };
  }).filter(({ amount, disputed }) => amount || disputed)
    .sort((a, b) => a.rank - b.rank || (b.percent ?? -1) - (a.percent ?? -1));
}

function buildScore(score, snapshot, watch, conflicted) {
  const { score: value } = getHealthScore(score);
  const interval = score?.coverage === "partial" ? score.score_interval : null;
  const validRange = Number.isFinite(interval?.min) && Number.isFinite(interval?.max)
    && interval.min >= 0 && interval.max <= 100 && interval.min <= interval.max;
  const state = validRange ? "partial" : value !== null && score?.coverage !== "partial" ? "full" : "unavailable";
  const [verdict, tone] = state === "full" ? scoreBands[score.classification] ?? ["Health Score", "neutral"]
    : state === "partial" ? ["Partial score", "warn"] : ["Review needed", "neutral"];
  const factor = [...(score?.factors ?? [])].sort((a, b) => b.penalty - a.penalty).find(({ penalty }) => penalty > 0);
  const high = watch.find(({ tone }) => tone === "danger");
  const key = factor?.nutrient?.toLowerCase();
  const missing = (score?.missing_categories ?? []).map((name) => ({
    sugars: "sugar", "total or added sugar": "sugar", "sodium or salt": "sodium",
    "total sugar (added sugar provides a lower bound)": "total sugar", sodium: "sodium", saturated_fat: "saturated fat",
  }[name] ?? name));
  const missingField = { sodium: "sodium_mg", sugar: "sugar_g", "total sugar": "sugar_g", "saturated fat": "saturated_fat_g" }[missing[0]];
  const servingMissing = snapshot.basis === "per_serving" && !snapshot.serving;
  const reason = state === "unavailable"
    ? conflicted ? "Confirm which nutrition panel applies." : servingMissing ? "Confirm the serving size to calculate a score."
      : !bases.includes(snapshot.basis) && snapshot.groups.length ? "Confirm how the label lists the amounts."
        : snapshot.basis === "per_package" ? "Add a per-serving or per-100 value from the label."
          : snapshot.groups.length ? "More nutrition values are needed to calculate a score." : "Add a readable nutrition panel to calculate a score."
    : high ? `High in ${high.name === "total_sugar" ? "sugar" : high.label.toLowerCase()}` : key ? `${factor.nutrient} has the largest effect on this score.`
      : "The available amounts contribute little to the score deductions.";
  const action = state === "unavailable" ? ""
    : high ? `Try a smaller portion or compare options with less ${high.label.toLowerCase()}.`
      : key ? `Compare ${key} on the same basis when choosing similar products.`
        : "Use the same basis when comparing similar products.";
  return { state, value, interval: validRange ? interval : null, verdict, tone, reason, action, missing,
    correction: state === "partial" ? { target: missingField, label: missing.length === 1 ? `Check ${missing[0]}` : "Check missing values" }
      : state === "unavailable" ? { target: servingMissing ? "servingSize" : missingField,
        label: servingMissing ? "Confirm serving size" : snapshot.groups.length || conflicted ? "Review nutrition values" : "Add a nutrition photo",
        photo: !snapshot.groups.length && !conflicted && !servingMissing } : null,
    basis: score?.comparison_basis, details: score, shoppingNutrient: high?.label.toLowerCase() ?? key };
}

function personalFinding(finding, watch) {
  const [type, preference] = finding.factor.split(":");
  const { status, evidence_state: state, nutrients = [] } = finding;
  const allergen = type === "allergen";
  const label = allergen ? `${allergyNames[preference] ?? preferenceNames.get(preference) ?? preference} allergy`
    : preferenceNames.get(preference) ?? preference;
  const evidence = Array.isArray(finding.evidence) ? finding.evidence : finding.evidence?.matches ?? [];
  const relevant = evidence.filter((item) => state === "confirmed_presence" ? item?.severity !== "warning"
    : state === "cross_contact" ? item?.detection_source === "cross_contact" : true)
    .filter((item) => item?.matched_text?.trim());
  const matches = [...new Set(relevant.map((item) => item.matched_text.trim()))];
  const bestMatch = relevant.filter(({ detection_source }) => detection_source === "ingredient")
    .sort((a, b) => a.matched_text.length - b.matched_text.length)[0]?.matched_text ?? matches[0];
  const amount = (entry) => entry ? `${formatAmount(entry.value, entry.unit)} ${entry.label.toLowerCase()} ${inlineBasis(entry.basis)}.` : "";
  const entry = (name) => nutrients.find(({ nutrient }) => nutrient === name);
  const result = { ...finding, label, icon: allergen ? "shield" : type === "condition" ? "info" : type === "nutrition_goal" ? "overview" : "ingredients",
    tone: "neutral", rank: 4, title: "Check the label", text: "" };
  if (finding.decision && decisionStyle[finding.decision.kind]) {
    const [rank, tone, icon] = decisionStyle[finding.decision.kind];
    return { ...result, rank, tone, icon, title: finding.decision.title,
      displayNutrient: entry(finding.decision.focus_nutrient),
      text: state === "confirmed_presence" && bestMatch ? bestMatch : sentence(finding.explanation) };
  }
  if (state === "confirmed_presence") return { ...result, tone: "danger", rank: allergen ? 0 : 2,
    title: allergen ? "Avoid this product" : "Conflicts with your preference",
    text: matches.length ? matches.join(" · ") : sentence(finding.explanation) };
  if (["possible_presence", "cross_contact"].includes(state)) return { ...result, rank: 1, tone: "warn",
    title: state === "cross_contact" ? "Shared equipment warning" : "Possible presence",
    text: matches.join(" · ") || "Check the package’s allergy statement." };
  if (state === "printed_claim") return { ...result, rank: 6, tone: "ok", title: "Claim on package", text: sentence(finding.explanation) };
  if (type === "nutrition_goal") {
    return { ...result, rank: status === "matches" ? 6 : 5, tone: status === "matches" ? "ok" : status === "potential_conflict" ? "warn" : "neutral",
      title: status === "matches" ? "Meets your goal guide" : status === "potential_conflict"
        ? preference.startsWith("higher_") ? "Below your goal" : "Above your goal" : "More information needed",
      displayNutrient: status !== "unknown" ? nutrients[0] : null,
      text: status === "unknown" ? sentence(finding.explanation) : amount(nutrients[0]) };
  }
  if (preference === "Diabetes") return { ...result, rank: 3, tone: "warn", title: "Check carbs for your portion",
    displayNutrient: entry("carbohydrates"),
    text: amount(entry("carbohydrates")) || "Total carbohydrates need checking on the package." };
  if (preference === "Hypertension" || preference === "Heart disease") {
    const reading = watch.find(({ name, disputed, tone }) =>
      (name === "sodium" || (preference === "Heart disease" && name === "saturated_fat")) && (disputed || tone === "danger"));
    const observed = entry(reading?.name) ?? nutrients[0];
    return { ...result, rank: reading?.disputed || !observed ? 1 : 3, tone: "warn",
      title: reading?.disputed || !observed ? "Check sodium" : `Compare ${observed.label.toLowerCase()}`,
      displayNutrient: reading?.disputed ? null : observed,
      text: reading?.disputed ? "The printed sodium amount needs confirmation."
        : amount(observed) || "Check the amount and unit on the package." };
  }
  if (preference === "Kidney disease" || preference === "PKU") return { ...result, rank: 3,
    title: preference === "PKU" ? "Check the phenylalanine statement" : "Review the label with your care plan",
    text: matches.join(" · ") || amount(nutrients[0]) || sentence(finding.explanation) };
  return { ...result, rank: allergen ? 1 : 4, title: allergen ? "Allergen status unverified" : "Needs verification",
    text: "Check the full ingredient list and allergy statements." };
}

function alternativeRows(entries) {
  return (entries ?? []).flatMap(({ nutrient, current_value: current, alternative_value: alternative, unit, basis }) =>
    fieldNames[nutrient] && Number.isFinite(current) && Number.isFinite(alternative) && current >= 0 && alternative >= 0 && unit && bases.includes(basis)
      ? [{ nutrient, label: fieldNames[nutrient], current, alternative, unit, basis }] : []);
}

function buildAlternatives(alternatives, findings) {
  const hasRestrictions = findings.some(({ factor }) => /^(allergen|dietary_preference):/.test(factor)
    || ["condition:Celiac disease", "condition:PKU"].includes(factor));
  return (alternatives?.items ?? []).flatMap((item) => {
    if (!item.product?.trim() || (item.profile_warnings ?? []).some(({ type }) => ["confirmed_conflict", "potential_conflict"].includes(type))
      || ["UNSUITABLE", "CONFLICT", "CONFIRMED_CONFLICT"].includes(item.profile_compatibility)) return [];
    const improves = alternativeRows(item.improvements).filter(({ current, alternative }) => current !== alternative);
    const priority = [...(item.improved_goals ?? []).map((goal) => comparisonGoals[goal]),
      "sugar_g", "sodium_mg", "saturated_fat_g", "added_sugar_g"];
    const primary = priority.map((key) => improves.find(({ nutrient }) => nutrient === key)).find(Boolean) ?? improves[0];
    if (!primary) return [];
    const brand = item.brand?.trim();
    const productName = brand && item.product.toLowerCase().startsWith(brand.toLowerCase())
      && /^[\s,–-]/.test(item.product[brand.length] ?? "")
      ? item.product.slice(brand.length).replace(/^[\s,–-]+/, "") : item.product;
    const name = productName.split(/,\s*/).filter((part, index, parts) =>
      part && parts.findIndex((entry) => entry.toLowerCase() === part.toLowerCase()) === index).join(", ");
    const ratio = primary.current > 0 ? Math.abs(primary.alternative - primary.current) / primary.current * 100 : 0;
    const percent = Number.isFinite(ratio) && ratio >= 1 ? `${Math.round(ratio)}% ` : "";
    const direction = primary.alternative > primary.current ? "more" : "less";
    const allergenGap = item.ingredient_transparency?.ingredient_list !== "provided"
      || item.ingredient_transparency?.may_contain !== "provided"
      || item.ingredient_transparency?.declared_allergens !== "provided";
    return [{ name, officialName: item.product, brand, primary, improves, tradeoffs: alternativeRows(item.tradeoffs),
      headline: `${percent}${direction} ${primary.label.toLowerCase()}`,
      image: /^https?:\/\//i.test(item.image_url ?? "") ? item.image_url : "",
      source: item.source_provenance, declarations: item.allergen_declarations,
      notice: item.profile_compatibility === "NEEDS_REVIEW" ? "Check the package for your restrictions."
        : hasRestrictions && allergenGap ? "Allergy information is incomplete." : "",
      allergenGap }];
  }).slice(0, 2);
}

export function buildReportPresentation(analysis, { extraction, scanEvidence, servingSize, preferencesPending } = {}) {
  const nutrition = analysis.nutrition_analysis ?? analysis.nutrition ?? {};
  const product = analysis.product_overview ?? analysis.product ?? {};
  const quantity = packageMeasure(product.net_quantity);
  const serving = nutrition.serving_size_confirmed === false ? "" : (nutrition.serving_size_text ?? servingSize);
  const snapshot = buildNutrition(nutrition, analysis.food_intelligence?.nutrition, extraction, serving, quantity);
  const watch = watchRows(nutrition, scanEvidence ?? extraction, snapshot);
  const conflicted = Boolean(scanEvidence?.processing?.conflicting_nutrition_panels || scanEvidence?.processing?.multiple_table_regions);
  const score = buildScore(nutrition.health_score, snapshot, watch, conflicted);
  const findings = (analysis.food_intelligence?.personal_suitability?.assessments ?? [])
    .filter(({ factor }) => typeof factor === "string").map((finding) => personalFinding(finding, watch))
    .sort((a, b) => a.rank - b.rank);
  const alternatives = preferencesPending ? [] : buildAlternatives(analysis.alternatives, findings);
  const ingredientText = analysis.ingredients?.text ?? extraction?.ingredients_text;
  const ingredients = (analysis.ingredients?.items?.length ? analysis.ingredients.items : extraction?.ingredients ?? [])
    .filter((item) => typeof item === "string" && /\p{L}/u.test(item)).map(readableIngredient);
  const missingFields = (analysis.limitations ?? analysis.completeness)?.missing_fields ?? [];
  const sets = getAllergenFindings(analysis.allergen_analysis, missingFields);
  sets.incomplete ||= missingFields.includes("allergen_declarations");
  sets.groups = sets.groups.map(({ title, values }) => ({ title, values: title === "Declared"
    ? [...new Set(values.flatMap((value) => value.split(/\s*(?:,|;|\band\b|&)\s*/i))
      .filter(Boolean).map((value) => value === value.toUpperCase()
        ? value.charAt(0) + value.slice(1).toLowerCase() : value))]
    : values }));
  const declared = new Set((analysis.allergen_analysis?.declared_allergens?.matches ?? [])
    .map(({ allergen, subgroup, matched_alias }) => /^(?:nut|nuts)$/i.test(matched_alias ?? "") ? "" : subgroup || allergen));
  const ingredientGroup = sets.groups.find(({ title }) => title === "Found in ingredients");
  if (ingredientGroup) ingredientGroup.values = ingredientGroup.values.filter((value) => !declared.has(value));
  const additives = analysis.additive_analysis ?? analysis.ingredients?.additive_analysis;
  const flags = getFlaggedIngredients(analysis.ingredient_analysis ?? analysis.ingredients?.analysis, additives);
  const additiveItems = (additives?.matched_additives ?? []).filter(({ name, verification_status }) => name && verification_status === "VERIFIED");
  const flagged = [...flags, ...additiveItems.filter((item) => !flags.some(({ name }) => name.toLowerCase() === item.name.toLowerCase()))]
    .map((item) => {
      const additive = additiveItems.find(({ name }) => item.name.toLowerCase() === name.toLowerCase());
      const ins = additive?.ins ?? additive?.ins_code;
      return { ...item, code: ins ? "INS " + ins : additive?.e_number,
        purpose: sentence(additive?.purpose), explanation: item.explanation ?? additive?.concern_summary };
    });
  const category = scanEvidence?.printed_category?.value ||
    (product.category && product.category !== "unknown" ? product.category.replaceAll("_", " ") : "");
  const barcode = product.barcode || scanEvidence?.barcode?.value;
  const name = product.name || product.catalog_match?.name || (category ? category[0].toUpperCase() + category.slice(1) : barcode ? "Product " + barcode : "Unidentified product");
  const displayCategory = category.toLowerCase() === name.toLowerCase() ? "" : category;
  const questions = [
    snapshot.groups.some(({ amounts }) => amounts.sugar_g) ? "How much sugar is on the label?" : "",
    findings.some(({ factor }) => factor === "condition:Diabetes") ? "What should I check for diabetes?" : "",
    sets.groups.some(({ values }) => values.length) ? "Which allergens are listed?" : "",
    score.state !== "unavailable" ? "How was the Health Score calculated?" : "",
    flagged.length ? `What does ${flagged[0].name} do?` : "",
  ].filter(Boolean).slice(0, 3);
  const catalogMatch = product.identity_status === "probable_catalog_match" && product.catalog_match?.name
    ? {
        name: product.catalog_match.name,
        brand: product.catalog_match.brand,
        sourceUrl: product.catalog_match.source_url,
      }
    : null;
  return { product: { name, brand: product.brand || product.catalog_match?.brand, category: displayCategory,
    quantity: quantity?.label, barcode, catalogMatch },
    categoryIdentification: analysis.alternatives?.category_identification ?? null,
    shoppingGuidance: analysis.alternatives?.category ? analysis.alternatives.general_guidance : null,
    recommendationReason: !preferencesPending && !(analysis.alternatives?.items?.length)
      ? analysis.alternatives?.reason : null,
    score, snapshot, watch, findings, alternatives, ingredientText, ingredients, allergens: sets, flagged, questions, metrics: nutritionMetrics };
}
