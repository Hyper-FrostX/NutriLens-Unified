export const nutrientFields = [
  { name: "sugar_g", label: "Total sugar", unit: "g" },
  { name: "added_sugar_g", label: "Added sugar", unit: "g" },
  { name: "sodium_mg", label: "Sodium", unit: "mg" },
  { name: "saturated_fat_g", label: "Saturated fat", unit: "g" },
];

export const nutrientUnitFields = {
  sugar_g: "sugar_unit",
  added_sugar_g: "added_sugar_unit",
  sodium_mg: "sodium_unit",
  saturated_fat_g: "saturated_fat_unit",
};

export const additionalNutrientFields = [
  { name: "energy_kcal", label: "Energy (kcal)", unit: "kcal" },
  { name: "energy_kj", label: "Energy (kJ)", unit: "kJ" },
  { name: "total_fat_g", label: "Total fat", unit: "g" },
  { name: "trans_fat_g", label: "Trans fat", unit: "g" },
  { name: "carbohydrates_g", label: "Carbohydrates", unit: "g" },
  { name: "protein_g", label: "Protein", unit: "g" },
  { name: "fiber_g", label: "Fiber", unit: "g" },
  { name: "salt_g", label: "Salt", unit: "g" },
  { name: "cholesterol_mg", label: "Cholesterol", unit: "mg" },
  { name: "potassium_mg", label: "Potassium", unit: "mg" },
  { name: "phosphorus_mg", label: "Phosphorus", unit: "mg" },
  { name: "phenylalanine_mg", label: "Phenylalanine", unit: "mg" },
];

export const nutrientLabels = {
  total_sugar: "Total sugar",
  added_sugar: "Added sugar",
  sodium: "Sodium",
  saturated_fat: "Saturated fat",
};

export function qualifierSymbol(qualifier) {
  return {
    less_than: "<",
    at_most: "≤",
    greater_than: ">",
    at_least: "≥",
  }[qualifier] ?? null;
}

export function retainUncertainNutrition(columns) {
  if (!Array.isArray(columns)) return [];
  return columns.flatMap((column) => {
    const nutrients = Object.fromEntries(Object.entries(column.nutrients ?? {}).flatMap(([name, item]) => {
      if (!item?.qualifier && (!item?.issue || item.issue === "missing")) return [];
      return [[name, Object.fromEntries(
        ["value", "detected_value", "unit", "limit", "qualifier", "issue", "source_text"]
          .filter((key) => item[key] !== undefined)
          .map((key) => [key, key === "source_text" ? item[key]?.slice(0, 500) : item[key]]),
      )]];
    }));
    return Object.keys(nutrients).length ? [{ basis: column.basis, nutrients }] : [];
  });
}

const qualifierEvidence = /(?<operator><=|>=|≤|≥|<|>|less\s+than|not\s+more\s+than|more\s+than|at\s+most|at\s+least)\s*\)?\s*(?<amount>\d+(?:[.,]\d+)?|[.,]\d+)/i;
const qualifierNames = { "<": "less_than", "less than": "less_than", "<=": "at_most", "≤": "at_most",
  "not more than": "at_most", "at most": "at_most", ">": "greater_than", "more than": "greater_than",
  ">=": "at_least", "≥": "at_least", "at least": "at_least" };

export function hydrateScopedQualifiers(extraction) {
  if (!extraction || typeof extraction !== "object") return extraction;
  const columns = (extraction.nutrition_columns ?? []).map((column) => {
    const nutrients = Object.fromEntries(Object.entries(column.nutrients ?? {}).map(([name, item]) => {
      if (item?.qualifier || !item?.source_text) return [name, item];
      const match = qualifierEvidence.exec(item.source_text);
      if (!match) return [name, item];
      const normalized = (match.groups.amount ?? "").replace(",", ".");
      const observed = item.value ?? item.limit;
      if (!Number.isFinite(Number(observed)) || Number(normalized) !== Number(observed)) return [name, item];
      const qualifier = qualifierNames[match.groups.operator.toLowerCase().replace(/\s+/g, " ")];
      if (!qualifier) return [name, item];
      return [name, { ...item, value: null, limit: Number(normalized), qualifier,
        printed_amount: match[0], source: item.source ?? "printed_label_excerpt" }];
    }));
    return { ...column, nutrients };
  });
  const selected = columns.find(({ basis }) => basis === extraction.basis);
  const nutrients = { ...(extraction.nutrients ?? {}) };
  if (selected) for (const [name, reading] of Object.entries(selected.nutrients)) {
    if (reading.qualifier && Object.hasOwn(nutrients, name)) nutrients[name] = { ...nutrients[name], ...reading };
  }
  return { ...extraction, nutrition_columns: columns, nutrients };
}

export const packagingDetailLabels = {
  manufacturer_details: "Manufacturer or packer",
  batch_or_lot: "Batch or lot number",
  manufacturing_date: "Manufacturing date",
  packing_date: "Packing date",
  best_before_date: "Best before",
  expiry_use_by_date: "Expiry or use by",
  storage_instructions: "Storage instructions",
  fssai_license_number: "FSSAI license number",
};

export function getApiErrorMessage(payload, status, action = "Label extraction") {
  if (Array.isArray(payload?.detail)) {
    return payload.detail
      .map((issue) => {
        const field = issue.loc?.at(-1);
        return field ? `${field}: ${issue.msg}` : issue.msg;
      })
      .join(" ");
  }

  if (typeof payload?.detail === "string") {
    return payload.detail.slice(0, 500);
  }
  return `${action} failed (HTTP ${status}).`;
}

export function formatValue(value) {
  if (value === null || value === undefined || value === "") return "Not found";
  return String(value);
}

export function getConcernClass(item) {
  if (item.needs_review) return "concern-review";
  if (String(item.concern_level ?? "").startsWith("Established hazard")) {
    return "concern-established";
  }
  if (item.concern_level === "Context-dependent") return "concern-context";
  return "concern-neutral";
}

export function formatBasis(basis) {
  return (
    {
      per_serving: "per serving",
      per_100g: "per 100 g",
      per_100ml: "per 100 ml",
      per_package: "per package",
    }[basis] ?? "basis needs review"
  );
}

export function isAcceptedImage(file) {
  const acceptedTypes = ["image/jpeg", "image/png", "image/webp"];
  const acceptedExtensions = [".jpg", ".jpeg", ".png", ".webp"];
  const extension = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
  return (
    acceptedTypes.includes(file.type.toLowerCase()) ||
    (!file.type && acceptedExtensions.includes(extension))
  );
}

export function hasNutritionPanelConflict(processing) {
  return Boolean(processing?.multiple_table_regions || processing?.conflicting_nutrition_panels);
}

function prepareDeclarationText(value) {
  const declared = value?.value ?? value;
  if (Array.isArray(declared)) return declared.join(", ");
  return typeof declared === "string" ? declared : "";
}

export function prepareReviewData(data) {
  const imageFields = Array.isArray(data.fields) ? data.fields : [];
  const complianceFields = data.compliance_report?.mandatory_declarations ?? [];
  const editableFieldNames = new Set([
    "product_name",
    "basis",
    "serving_size_text",
    "ingredients_text",
    "allergens",
    "may_contain",
    "cross_contact",
    ...nutrientFields.map(({ name }) => `nutrients.${name}`),
    ...additionalNutrientFields.map(({ name }) => `nutrients.${name}`),
    "name_of_food",
    "ingredient_list",
    "nutrition_information",
    "allergen_declaration",
    "vegetarian_declaration",
    "date_markings",
  ]);
  const otherFields = Object.fromEntries(
    complianceFields
      .filter((field) => field?.field_name && !editableFieldNames.has(field.field_name))
      .map((field) => {
        const value = field.corrected_value ?? field.extracted_value;
        return [
          field.field_name,
          Array.isArray(value)
            ? value.join(", ")
            : typeof value === "object" && value !== null
              ? JSON.stringify(value)
              : value == null
                ? ""
                : String(value),
        ];
      })
  );
  const accepted = (name) => {
    if (hasNutritionPanelConflict(data.processing) || data.validation?.identity_conflict) return null;
    const reading = data.nutrients?.[name];
    return reading?.issue ? null : reading;
  };
  const identity = data.validation?.identity_conflict ? {} : data;
  return {
    productName: identity.product_name?.value ?? "",
    productCategory: identity.printed_category?.value ?? identity.product_category ?? "",
    brand: identity.brand?.value ?? "",
    dietaryDeclaration: identity.dietary_declaration?.value ?? "",
    netQuantity: identity.net_quantity?.value ?? "",
    servingsPerPackage: identity.servings_per_package?.value ?? "",
    barcode: identity.barcode?.value ?? "",
    basis: identity.basis ?? "",
    servingSize: identity.serving_size_text ?? "",
    nutrients: Object.fromEntries(
      nutrientFields.map(({ name }) => [
        name,
        accepted(name)?.value == null ? "" : String(accepted(name).value),
      ])
    ),
    nutrientUnits: Object.fromEntries(nutrientFields.map(({ name, unit }) => {
      const extracted = accepted(name);
      return [name, extracted?.value == null ? unit : extracted.unit ?? null];
    })),
    additionalNutrients: Object.fromEntries(
      additionalNutrientFields.map(({ name, unit }) => {
        const extracted = accepted(name);
        return [
          name,
          {
            value:
              extracted?.value == null ? "" : String(extracted.value),
            unit: extracted?.value == null ? unit : extracted.unit ?? null,
          },
        ];
      })
    ),
    ingredientsText: identity.ingredients_text ?? "",
    declaredAllergenText: prepareDeclarationText(identity.allergens),
    mayContainText: prepareDeclarationText(identity.may_contain),
    crossContactText: prepareDeclarationText(identity.cross_contact),
    reviewRequiredFields: Array.isArray(data.review_required_fields)
      ? data.review_required_fields
      : [],
    ocrText: typeof data.ocr_text === "string" ? data.ocr_text : "",
    originalValues: {
      productName: data.product_name?.value ?? "",
      basis: data.basis ?? "",
      servingSize: data.serving_size_text ?? "",
      ingredientsText: data.ingredients_text ?? "",
      declaredAllergenText: prepareDeclarationText(data.allergens),
      mayContainText: prepareDeclarationText(data.may_contain),
      crossContactText: prepareDeclarationText(data.cross_contact),
      nutrients: Object.fromEntries(
        [...nutrientFields, ...additionalNutrientFields].map(({ name }) => [
          name,
          data.nutrients?.[name]?.value == null
            ? ""
            : String(data.nutrients[name].value),
        ])
      ),
    },
    fields: imageFields,
    regions: Array.isArray(data.regions) ? data.regions : [],
    otherFields: data.validation?.identity_conflict ? {} : otherFields,
    originalOtherFields: { ...otherFields },
    symbolDetection: data.symbol_detection ?? null,
    symbolReview: "",
  };
}
