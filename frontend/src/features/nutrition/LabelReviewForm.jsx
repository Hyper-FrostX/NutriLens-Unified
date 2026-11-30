import { useEffect, useRef, useState } from "react";
import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import { additionalNutrientFields, nutrientFields, prepareReviewData } from "./nutritionUtils.js";

const basisOptions = [
  ["", "Not detected"],
  ["per_serving", "Per serving"],
  ["per_100g", "Per 100 g"],
  ["per_100ml", "Per 100 ml"],
];
const fields = [
  { name: "productName", label: "Product name", maxLength: 200 },
  { name: "productCategory", label: "Product category", placeholder: "For example, biscuits", maxLength: 120 },
  { name: "servingSize", label: "Serving size", placeholder: "For example, 30 g", maxLength: 100 },
  { name: "brand", label: "Brand", maxLength: 120 },
  { name: "servingsPerPackage", label: "Servings per package", maxLength: 60 },
  { name: "netQuantity", label: "Net quantity", maxLength: 60 },
  { name: "dietaryDeclaration", label: "Dietary statement", maxLength: 100 },
];
const declarations = [
  ["ingredientsText", "Ingredients", 3],
  ["declaredAllergenText", "Declared allergens", 2],
  ["mayContainText", "May contain", 2],
  ["crossContactText", "Shared facility or equipment warning", 2],
];
const declarationLabels = {
  fssai_license_number: "FSSAI license number",
  batch_lot_number: "Batch or lot number",
  net_quantity: "Net quantity",
  manufacturer_details: "Manufacturer details",
  consumer_care_details: "Consumer care details",
  country_of_origin: "Country of origin",
};
const allNutrients = [...nutrientFields, ...additionalNutrientFields];
const fieldLabels = Object.fromEntries([
  ...allNutrients.map(({ name, label }) => ["nutrients." + name, label]),
  ["product_name", "Product name"], ["serving_size_text", "Serving size"],
  ["ingredients_text", "Ingredients"], ["allergens", "Declared allergens"], ["may_contain", "May contain"],
  ["cross_contact", "Shared facility or equipment warning"],
  ["brand", "Brand"], ["servings_per_package", "Servings per package"], ["net_quantity", "Net quantity"],
  ["dietary_declaration", "Dietary statement"], ["fssai_license_number", "FSSAI license number"],
]);

function reading(item) {
  if (Array.isArray(item.value)) return item.value.join(", ");
  if (item.qualifier === "trace") return "Trace";
  if (item.qualifier) return `${item.qualifier === "at_most" ? "≤" : "<"}${item.limit} ${item.unit ?? ""}`;
  return [item.value ?? item.detected_value, item.unit].filter((part) => part != null).join(" ");
}

function NutrientField({ field, value, unit, onChange, onUnitChange, allowUnknown = true }) {
  return (
    <div className="field">
      <label className="field__label" htmlFor={"label-edit-" + field.name}>{field.label}</label>
      <div className="label-quantity-field">
        <input
          className="input" id={"label-edit-" + field.name} type="number" inputMode="decimal"
          min="0" step="any" value={value} placeholder="—" onChange={(event) => onChange(event.target.value)}
        />
        {onUnitChange ? (
          <select className="select" aria-label={field.label + " unit"} value={unit ?? ""}
            onChange={(event) => onUnitChange(event.target.value || null)}>
            {allowUnknown && <option value="">Unknown</option>}
            {["g", "mg", "µg", ...(!["g", "mg", "µg", "", null, undefined].includes(unit) ? [unit] : [])].map((option) =>
              <option key={option} value={option}>{option}</option>
            )}
          </select>
        ) : <span className="small muted">{unit}</span>}
      </div>
    </div>
  );
}

export default function LabelReviewForm({ values, extraction, isSaving, error, onSave, onClose }) {
  const [draft, setDraft] = useState(values);
  const dialogRef = useRef(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);

  function update(field, value) {
    setDraft((previous) => ({ ...previous, [field]: value }));
  }

  function updateEntry(group, field, value) {
    setDraft((previous) => ({
      ...previous,
      [group]: { ...previous[group], [field]: value },
    }));
  }

  function submit(event) {
    event.preventDefault();
    if (!isSaving) void onSave(draft);
  }

  const otherFields = Object.entries(draft.otherFields ?? {})
    .filter(([name, value]) => declarationLabels[name] && value);
  const columns = extraction?.nutrition_columns ?? [];
  const conflicts = extraction?.conflicts ?? [];
  const activeColumn = columns.find((column) => column.basis === draft.basis);
  const uncertain = Object.entries(activeColumn?.nutrients ?? extraction?.nutrients ?? {})
    .filter(([, item]) => item.issue && item.issue !== "conflicting_images");

  function loadColumn(basis) {
    const column = columns.find((item) => item.basis === basis);
    if (!column) return update("basis", basis);
    const next = prepareReviewData({ basis, nutrients: column.nutrients });
    setDraft((previous) => ({
      ...previous, basis, nutrients: next.nutrients, nutrientUnits: next.nutrientUnits,
      additionalNutrients: next.additionalNutrients,
    }));
  }

  return (
    <dialog ref={dialogRef} className="label-edit-dialog" aria-labelledby="label-edit-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!isSaving) onClose();
      }}>
      <form className="label-edit-form" onSubmit={submit}>
        <header className="label-edit-header">
          <h2 id="label-edit-title">Edit Detected Values</h2>
          <Button type="button" variant="ghost" className="btn--icon" aria-label="Close editor"
            onClick={onClose} disabled={isSaving}>
            <Icon name="close" size={19} />
          </Button>
        </header>
        <div className="label-edit-body stack">
          <p className="small muted">Match the package and leave unreadable values blank.</p>
          <fieldset disabled={isSaving} className="label-edit-fields stack">
            {!!(conflicts.length || uncertain.length) && <section className="panel panel--warn stack stack--xs" aria-label="Readings to review">
              <h3 className="small strong">Readings to review</h3>
              <ul className="label-result-rows">
                {conflicts.map(({ field, basis, alternatives }) => <li key={field + basis} className="small">
                  <strong>{fieldLabels[field] ?? field}</strong>
                  {basis && <span> · {basisOptions.find(([key]) => key === basis)?.[1]}</span>}
                  <ul>
                    {alternatives.map((item, index) => <li key={index}>Photo {item.source_image}: {reading(item)}</li>)}
                  </ul>
                </li>)}
                {uncertain.map(([name, item]) => <li key={name} className="small">
                  <strong>{fieldLabels["nutrients." + name]}</strong>
                  {item.source_text && <p>{item.source_text}</p>}
                </li>)}
              </ul>
            </section>}
            <div className="label-edit-grid">
              {fields.map(({ name, label, ...inputProps }) => (
                <label className="field" key={name}>
                  <span className="field__label">{label}</span>
                  <input className="input" {...inputProps} value={draft[name] ?? ""}
                    onChange={(event) => update(name, event.target.value)} />
                </label>
              ))}
              <label className="field">
                <span className="field__label">Values are listed</span>
                <select className="select" value={draft.basis} onChange={(event) => loadColumn(event.target.value)}>
                  {basisOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
            </div>
            <fieldset className="label-edit-fields">
              <legend className="strong">Nutrition</legend>
              <div className="label-edit-grid">
                {additionalNutrientFields.map((field) => (
                  <NutrientField key={field.name} field={field}
                    allowUnknown={false}
                    value={draft.additionalNutrients[field.name]?.value ?? ""}
                    unit={draft.additionalNutrients[field.name]?.unit || field.unit}
                    onChange={(value) => updateEntry("additionalNutrients", field.name, {
                      unit: draft.additionalNutrients[field.name]?.unit || field.unit, value,
                    })}
                    onUnitChange={["g", "mg", "µg"].includes(field.unit) ? (unit) => updateEntry("additionalNutrients", field.name, {
                      ...draft.additionalNutrients[field.name], unit,
                    }) : undefined}
                  />
                ))}
                {nutrientFields.map((field) => (
                  <NutrientField key={field.name} field={field} value={draft.nutrients[field.name] ?? ""}
                    unit={draft.nutrientUnits[field.name]}
                    onChange={(value) => updateEntry("nutrients", field.name, value)}
                    onUnitChange={(value) => updateEntry("nutrientUnits", field.name, value)} />
                ))}
              </div>
            </fieldset>
            {declarations.map(([name, label, rows]) => (
              <label className="field" key={name}>
                <span className="field__label">{label}</span>
                <textarea className="textarea" rows={rows} maxLength={name === "ingredientsText" ? 20000 : 4000}
                  value={draft[name] ?? ""} onChange={(event) => update(name, event.target.value)} />
              </label>
            ))}
            {(draft.symbolDetection || otherFields.length > 0) && (
              <details className="disclosure">
                <summary>Packaging details</summary>
                <div className="stack">
                  <label className="field">
                    <span className="field__label">Vegetarian symbol on the package</span>
                    <select className="select" value={draft.symbolReview} onChange={(event) => update("symbolReview", event.target.value)}>
                      <option value="">Not confirmed</option>
                      <option value="VEGETARIAN">Vegetarian symbol</option>
                      <option value="NON_VEGETARIAN">Non-vegetarian symbol</option>
                      <option value="REJECTED">No symbol visible</option>
                      <option value="NEEDS_MANUAL_REVIEW">Unclear</option>
                    </select>
                  </label>
                  {otherFields.map(([name, value]) => (
                    <label className="field" key={name}>
                      <span className="field__label">{declarationLabels[name]}</span>
                      <input className="input" value={value}
                        onChange={(event) => updateEntry("otherFields", name, event.target.value)} />
                    </label>
                  ))}
                </div>
              </details>
            )}
          </fieldset>
        </div>
        <footer className="label-edit-footer stack stack--xs">
          {error && <p className="small label-edit-error" role="alert">{error}</p>}
          <div className="row">
            <Button type="button" variant="outline" onClick={onClose} disabled={isSaving}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={isSaving}>
              {isSaving && <Spinner />}
              {isSaving ? "Updating results…" : "Save and update results"}
            </Button>
          </div>
        </footer>
      </form>
    </dialog>
  );
}
