import { useEffect, useRef, useState } from "react";
import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import LabelPhotoPreview from "./LabelPhotoPreview";
import { additionalNutrientFields, hasNutritionPanelConflict, nutrientFields, packagingDetailLabels, prepareReviewData, qualifierSymbol } from "./nutritionUtils.js";

const basisOptions = [
  ["", "Not detected"],
  ["per_serving", "Per serving"],
  ["per_100g", "Per 100 g"],
  ["per_100ml", "Per 100 ml"],
  ["per_package", "Per package"],
];
const fields = [
  { name: "productName", label: "Product name", maxLength: 200 },
  { name: "productCategory", label: "Product category", placeholder: "For example, biscuits", maxLength: 120 },
  { name: "servingSize", label: "Serving size", placeholder: "For example, 30 g", maxLength: 100 },
  { name: "brand", label: "Brand", maxLength: 120 },
  { name: "servingsPerPackage", label: "Servings per package", maxLength: 60 },
  { name: "netQuantity", label: "Net quantity", maxLength: 60 },
  { name: "dietaryDeclaration", label: "Dietary statement", maxLength: 100 },
  { name: "barcode", label: "Barcode digits", inputMode: "numeric", maxLength: 14, pattern: "[0-9]{8,14}" },
];
const declarations = [
  ["ingredientsText", "Ingredients", 3],
  ["declaredAllergenText", "Declared allergens", 2],
  ["mayContainText", "May contain", 2],
  ["crossContactText", "Shared facility or equipment warning", 2],
];
const allNutrients = [...nutrientFields, ...additionalNutrientFields];
const packageCorrections = {
  product_name: "productName",
  serving_size_text: "servingSize",
  ingredients_text: "ingredientsText",
  allergens: "declaredAllergenText",
  may_contain: "mayContainText",
  cross_contact: "crossContactText",
  brand: "brand",
  servings_per_package: "servingsPerPackage",
  net_quantity: "netQuantity",
  dietary_declaration: "dietaryDeclaration",
};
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
  if (item.qualifier) {
    const symbol = qualifierSymbol(item.qualifier);
    return symbol ? `${symbol}${item.limit} ${item.unit ?? ""}` : "Review qualifier";
  }
  return [item.value ?? item.detected_value, item.unit].filter((part) => part != null).join(" ");
}

function NutrientField({ field, value, unit, onChange, onUnitChange }) {
  const units = ["g", "mg", "µg"];
  if (unit && !units.includes(unit)) units.push(unit);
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
            <option value="">Unknown</option>
            {units.map((option) =>
              <option key={option} value={option}>{option}</option>
            )}
          </select>
        ) : <span className="small muted">{field.unit}</span>}
      </div>
    </div>
  );
}

export default function LabelReviewForm({ values, extraction, photos, isSaving, error, onSave, onClose, focusField }) {
  const [draft, setDraft] = useState(values);
  const [showOriginal, setShowOriginal] = useState(false);
  const [selectedPanel, setSelectedPanel] = useState(null);
  const [reviewPhotoIndex, setReviewPhotoIndex] = useState(0);
  const [showPhotos, setShowPhotos] = useState(false);
  const draftsByBasis = useRef(new Map());
  const dialogRef = useRef(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    dialog.showModal();
    if (focusField) dialog.querySelector("[id='label-edit-" + focusField + "']")?.focus();
    return () => dialog.close();
  }, [focusField]);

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

  const columns = extraction?.nutrition_columns ?? [];
  const conflicts = extraction?.conflicts ?? [];
  const panelConflict = hasNutritionPanelConflict(extraction?.processing);
  const separatePanels = [
    ...(panelConflict ? columns.map((column) => ({ ...column, main: true })) : []),
    ...(extraction?.other_nutrition_readings ?? []),
  ].filter(({ nutrients }) => Object.values(nutrients ?? {}).some((item) => reading(item)));
  const activeColumn = columns.find((column) => column.basis === draft.basis);
  const uncertain = Object.entries(activeColumn?.nutrients ?? (draft.basis === extraction?.basis ? extraction?.nutrients : {}) ?? {})
    .filter(([name, item]) => item.issue && !conflicts.some((conflict) =>
      conflict.field === "nutrients." + name && (conflict.basis ?? "") === draft.basis));
  const rawText = extraction?.raw_ocr_text ?? extraction?.ocr_text;
  const reviewPhoto = photos[reviewPhotoIndex];

  function loadColumn(basis) {
    const column = columns.find((item) => item.basis === basis);
    const { nutrients, nutrientUnits, additionalNutrients } = draft;
    draftsByBasis.current.set(draft.basis, { nutrients, nutrientUnits, additionalNutrients });
    setSelectedPanel(null);
    const next = draftsByBasis.current.get(basis) ?? prepareReviewData({
      basis,
      nutrients: column?.nutrients,
      processing: extraction?.processing,
      validation: extraction?.validation,
    });
    setDraft((previous) => ({
      ...previous, basis, nutrients: next.nutrients, nutrientUnits: next.nutrientUnits,
      additionalNutrients: next.additionalNutrients,
    }));
  }

  function loadPanel(panel, index) {
    const supportedReadings = Object.fromEntries(Object.entries(panel.nutrients).filter(([, item]) => item.unit));
    const next = prepareReviewData({ basis: panel.basis, nutrients: supportedReadings });
    draftsByBasis.current.clear();
    setDraft((previous) => ({
      ...previous,
      basis: next.basis,
      servingSize: panel.serving_size_text ?? "",
      nutrients: next.nutrients,
      nutrientUnits: next.nutrientUnits,
      additionalNutrients: next.additionalNutrients,
    }));
    setSelectedPanel(index);
  }

  function getCandidateAction(field, basis, item) {
    if (extraction?.validation?.identity_conflict) return null;
    const nutrient = allNutrients.find(({ name }) => "nutrients." + name === field);
    if (nutrient) {
      if (panelConflict) return null;
      if ((basis ?? "") !== draft.basis || item.issue || item.qualifier || !Number.isFinite(item.value) || !item.unit) return null;
      if (!["g", "mg", "µg"].includes(nutrient.unit) && nutrient.unit !== item.unit) return null;
      const value = String(item.value);
      if (nutrientFields.includes(nutrient)) {
        return {
          selected: draft.nutrients[nutrient.name] === value && draft.nutrientUnits[nutrient.name] === item.unit,
          apply: () => setDraft((previous) => ({
            ...previous,
            nutrients: { ...previous.nutrients, [nutrient.name]: value },
            nutrientUnits: { ...previous.nutrientUnits, [nutrient.name]: item.unit },
          })),
        };
      }
      const entry = draft.additionalNutrients[nutrient.name];
      return {
        selected: entry?.value === value && entry?.unit === item.unit,
        apply: () => updateEntry("additionalNutrients", nutrient.name, { value, unit: item.unit }),
      };
    }
    if (item.issue || item.value == null) return null;
    const value = Array.isArray(item.value) ? item.value.join(", ") : String(item.value);
    const fieldName = packageCorrections[field] ?? (field === "barcode" ? "barcode" : null);
    if (fieldName) return { selected: draft[fieldName] === value, apply: () => update(fieldName, value) };
    if (packagingDetailLabels[field]) return {
      selected: draft.otherFields[field] === value,
      apply: () => updateEntry("otherFields", field, value),
    };
    return null;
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
          {extraction?.validation?.identity_conflict && <p className="panel panel--warn small">
            These photos may show different products. Enter values from one package, or go back and remove any unrelated photos.
          </p>}
          {reviewPhoto && <details className="disclosure" onToggle={(event) => setShowPhotos(event.currentTarget.open)}>
            <summary>View packaging photos</summary>
            {showPhotos && <div className="stack stack--xs">
              {photos.length > 1 && <div className="label-photo-tabs" aria-label="Packaging photos">
                {photos.map((photo, index) => <Button type="button" variant="outline" size="sm" key={photo.url}
                  aria-pressed={index === reviewPhotoIndex} onClick={() => setReviewPhotoIndex(index)}>Photo {photo.number}</Button>)}
              </div>}
              <LabelPhotoPreview photo={reviewPhoto} alt={`Packaging photo ${reviewPhoto.number}`} cropped={false} />
              <a className="small" href={reviewPhoto.url} target="_blank" rel="noreferrer">Open full-size photo in a new tab</a>
            </div>}
          </details>}
          <fieldset disabled={isSaving} className="label-edit-fields stack">
            {!!columns.length && <label className="field">
              <span className="field__label">Values are listed</span>
              <select className="select" value={draft.basis} onChange={(event) => loadColumn(event.target.value)}>
                {basisOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
              <span className="small muted">
                {columns.length > 1 && "Review one printed nutrition column at a time. "}
                Values entered under another basis are saved separately and will not be copied or converted.
              </span>
            </label>}
            {!!(conflicts.length || uncertain.length) && <section className="panel panel--warn stack stack--xs" aria-label="Readings to review">
              <h3 className="small strong">Readings to review</h3>
              <ul className="label-result-rows">
                {conflicts.map(({ field, basis, alternatives }, conflictIndex) => <li key={field + basis + conflictIndex} className="small">
                  <strong>{fieldLabels[field] ?? packagingDetailLabels[field] ?? (field === "barcode" ? "Barcode" : "Label reading")}</strong>
                  {basis && <span> · {basisOptions.find(([key]) => key === basis)?.[1]}</span>}
                  <ul className="label-candidate-list">
                    {alternatives.map((item, index) => {
                      const useReading = getCandidateAction(field, basis, item);
                      const citation = [
                        item.source_image && `Photo ${item.source_image}`,
                        Number.isFinite(item.ocr_confidence) && `${Math.round(item.ocr_confidence)}% OCR confidence`,
                      ].filter(Boolean).join(" · ");
                      return <li key={index} className="stack stack--xs">
                        <p><strong>{reading(item) || "Unreadable"}</strong>{citation && <span className="muted"> · {citation}</span>}</p>
                        {item.source_text && <p className="muted label-evidence-text">{item.source_text}</p>}
                        {useReading && <Button type="button" variant="outline" size="sm"
                          onClick={useReading.apply} aria-pressed={useReading.selected}
                          aria-label={`Use ${reading(item)} for ${fieldLabels[field] ?? packagingDetailLabels[field] ?? field}`}>
                          {useReading.selected ? "Reading selected" : "Use this reading"}
                        </Button>}
                      </li>;
                    })}
                  </ul>
                </li>)}
                {uncertain.map(([name, item]) => <li key={name} className="small">
                  <strong>{fieldLabels["nutrients." + name] ?? "Nutrition reading"}</strong>
                  {["ambiguous_reading", "ambiguous_decimal"].includes(item.issue) &&
                    <p className="muted">Check the amount and decimal point in the source photo before entering a value.</p>}
                  {item.source_text && <p className="label-evidence-text">{item.source_text}</p>}
                  {item.raw_tokens?.length > 1 && <p className="muted">OCR readings {item.raw_tokens.join(" / ")}</p>}
                </li>)}
              </ul>
            </section>}
            {separatePanels.length > 0 && <details className="disclosure" open={panelConflict}>
              <summary>{panelConflict ? "Choose a nutrition panel to review" : "Other nutrition panel readings"}</summary>
              <div className="stack stack--xs">
                <p className="small muted">Use a single panel for your product. Check the readings and enter the serving size printed with that panel.</p>
                {separatePanels.map((panel, index) => <article className="small label-finding stack stack--xs" key={index}>
                  <h3 className="small">{[
                    panel.main ? "Main reading" : panel.source_image && `Photo ${panel.source_image}`,
                    basisOptions.find(([key]) => key === panel.basis)?.[1],
                  ].filter(Boolean).join(" · ") || "Nutrition panel"}</h3>
                  <dl className="label-result-rows">
                    {Object.entries(panel.nutrients ?? {}).map(([name, item]) => {
                      const value = reading(item);
                      return value && <div className="row row--between" key={name}>
                        <dt>{fieldLabels["nutrients." + name] ?? "Reading"}</dt>
                        <dd>{value}</dd>
                      </div>;
                    })}
                  </dl>
                  {panelConflict && !extraction?.validation?.identity_conflict && panel.basis &&
                    Object.values(panel.nutrients).some((item) => !item.issue && Number.isFinite(item.value) && item.unit) &&
                    <Button type="button" variant="outline" size="sm" aria-pressed={selectedPanel === index}
                      onClick={() => loadPanel(panel, index)}>
                      {selectedPanel === index ? "Panel selected" : "Use this panel"}
                    </Button>}
                </article>)}
              </div>
            </details>}
            <div className="label-edit-grid">
              {fields.map(({ name, label, ...inputProps }) => (
                <label className="field" key={name}>
                  <span className="field__label">{label}</span>
                  <input className="input" id={"label-edit-" + name} {...inputProps} value={draft[name] ?? ""}
                    onChange={(event) => update(name, event.target.value)} />
                </label>
              ))}
              {!columns.length && <label className="field">
                <span className="field__label">Values are listed</span>
                <select className="select" value={draft.basis} onChange={(event) => loadColumn(event.target.value)}>
                  {basisOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>}
            </div>
            <fieldset className="label-edit-fields">
              <legend className="strong">Nutrition</legend>
              <div className="label-edit-grid">
                {additionalNutrientFields.map((field) => (
                  <NutrientField key={field.name} field={field}
                    value={draft.additionalNutrients[field.name]?.value ?? ""}
                    unit={draft.additionalNutrients[field.name]?.unit}
                    onChange={(value) => updateEntry("additionalNutrients", field.name, {
                      unit: ["kcal", "kJ"].includes(field.unit) ? field.unit : draft.additionalNutrients[field.name]?.unit, value,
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
                  {Object.entries(packagingDetailLabels).map(([name, label]) => (
                    <label className="field" key={name}>
                      <span className="field__label">{label}</span>
                      <input className="input" value={draft.otherFields[name] ?? ""} maxLength={250}
                        onChange={(event) => updateEntry("otherFields", name, event.target.value)} />
                    </label>
                  ))}
                </div>
              </details>
            {rawText && <details className="disclosure" onToggle={(event) => setShowOriginal(event.currentTarget.open)}>
              <summary>Original OCR text</summary>
              {showOriginal && <pre className="small muted label-original-text">{rawText}</pre>}
            </details>}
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
