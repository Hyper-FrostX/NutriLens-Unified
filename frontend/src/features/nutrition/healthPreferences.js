export const HEALTH_CONDITION_OPTIONS = [
  {
    value: "Hypertension",
    label: "High Blood Pressure",
    detail: "Highlights supported sodium label signals for review.",
    icon: "shield",
  },
  {
    value: "Diabetes",
    label: "Diabetes / High Blood Sugar",
    detail: "Highlights supported total and added sugar label signals.",
    icon: "flame",
  },
  {
    value: "High Cholesterol",
    label: "High Cholesterol",
    detail: "Saved as a preference; condition-specific rules are not available.",
    icon: "fat",
  },
  {
    value: "Heart Health Concerns",
    label: "Heart Health Concerns",
    detail: "Saved as a preference; no medical inference is made.",
    icon: "shield",
  },
  {
    value: "Kidney Health Concerns",
    label: "Kidney Health Concerns",
    detail: "Saved as a preference; kidney-specific rules are not available.",
    icon: "protein",
  },
  {
    value: "Obesity / Weight Management",
    label: "Obesity / Weight Management",
    detail: "Saved as a preference; no weight or medical conclusions are made.",
    icon: "carbs",
  },
  {
    value: "Thyroid-related Dietary Concerns",
    label: "Thyroid-related Dietary Concerns",
    detail: "Saved as a preference; condition-specific rules are not available.",
    icon: "ingredients",
  },
];

export const ALLERGEN_OPTIONS = [
  { value: "Dairy", label: "Milk / Dairy", icon: "alert" },
  { value: "Peanuts", label: "Peanuts", icon: "alert" },
  { value: "Tree nuts", label: "Tree Nuts", icon: "alert" },
  { value: "Soy", label: "Soy", icon: "alert" },
  { value: "Wheat", label: "Wheat", icon: "carbs" },
  { value: "Gluten", label: "Gluten", icon: "carbs" },
  { value: "Eggs", label: "Eggs", icon: "protein" },
  { value: "Fish", label: "Fish", icon: "protein" },
  { value: "Shellfish", label: "Shellfish", icon: "alert" },
  { value: "Sesame", label: "Sesame", icon: "ingredients" },
];

export function togglePreference(currentValues, value) {
  return currentValues.includes(value)
    ? currentValues.filter((item) => item !== value)
    : [...currentValues, value];
}

export const SCAN_PREFERENCE_GROUPS = [
  {
    key: "healthConditions", title: "Health conditions",
    options: [
      { value: "Diabetes", label: "Diabetes" },
      { value: "Hypertension", label: "High blood pressure" },
      { value: "Heart disease", label: "Heart disease" },
      { value: "Kidney disease", label: "Kidney disease" },
      { value: "Celiac disease", label: "Celiac disease" },
      { value: "PKU", label: "PKU" },
    ],
  },
  { key: "allergens", title: "Food allergies", options: ALLERGEN_OPTIONS },
  {
    key: "dietaryPreferences", title: "Dietary preferences",
    options: ["Vegetarian", "Vegan", "Gluten-free", "Dairy-free"].map((value) => ({ value, label: value })),
  },
  {
    key: "nutritionGoals", title: "Nutrition goals",
    options: [
      { value: "lower_sugar", label: "Lower sugar" },
      { value: "lower_sodium", label: "Lower sodium" },
      { value: "lower_saturated_fat", label: "Lower saturated fat" },
      { value: "lower_calories", label: "Lower calories" },
      { value: "higher_protein", label: "Higher protein" },
      { value: "higher_fiber", label: "Higher fibre" },
    ],
  },
];

export function buildHealthProfileUpdate(profile, healthConditions, allergens, scanPreferences) {
  const knownConditionValues = new Set(
    HEALTH_CONDITION_OPTIONS.map(({ value }) => value)
  );
  if (scanPreferences) {
    SCAN_PREFERENCE_GROUPS[0].options.forEach(({ value }) => knownConditionValues.add(value));
  }
  const preservedConditions = (profile.health_conditions ?? []).filter(
    (value) => !knownConditionValues.has(value)
  );

  return {
    name: profile.name,
    expertise_level: profile.expertise_level,
    health_conditions: [...new Set([...healthConditions, ...preservedConditions])],
    allergens,
    custom_allergens: profile.custom_allergens ?? [],
    dietary_preferences: scanPreferences?.dietaryPreferences ?? profile.dietary_preferences ?? [],
    ingredient_exclusions: profile.ingredient_exclusions ?? [],
    nutrition_goals: scanPreferences?.nutritionGoals ?? profile.nutrition_goals ?? [],
    calorie_goal_kcal: profile.calorie_goal_kcal ?? null,
    protein_goal_g: profile.protein_goal_g ?? null,
  };
}
