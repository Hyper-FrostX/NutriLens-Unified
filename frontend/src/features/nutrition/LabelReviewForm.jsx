import { splitIngredientsText } from "../../utils/ingredients";
import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import { additionalNutrientFields, nutrientFields } from "./nutritionUtils";

export default function LabelReviewForm({
  review,
  isConfirmed,
  isAnalyzing,
  analysisError,
  onUpdateReview,
  onUpdateOtherField,
  onUpdateSymbolReview,
  onUpdateNutrient,
  onUpdateAdditionalNutrient,
  onConfirm,
  previewUrl,
}) {
  const ingredients = splitIngredientsText(review.ingredientsText);
  const confidenceFields = review.fields ?? [];
  const groupedFields = confidenceFields.reduce((groups, field) => {
    const type = field.field_type || "other";
    groups[type] = [...(groups[type] ?? []), field];
    return groups;
  }, {});
  const confidenceFor = (name) =>
    confidenceFields.find((field) => field.field_name === name);
  const formatOriginal = (value) =>
    value === null || value === undefined || value === "" ? "Not detected" : String(value);
  const confidenceLabel = (field) => {
    if (!field) return "Confidence unavailable";
    const labels = {
      HIGH_CONFIDENCE: "Higher OCR confidence",
      MEDIUM_CONFIDENCE: "Medium OCR confidence",
      LOW_CONFIDENCE: "Low OCR confidence",
      NEEDS_MANUAL_REVIEW: "Needs manual review",
      NOT_DETECTED: "Not detected",
    };
    const score =
      typeof field.ocr_confidence === "number"
        ? ` · Tesseract ${field.ocr_confidence.toFixed(0)} (uncalibrated)`
        : "";
    return `${labels[field.confidence_state] ?? "Needs manual review"}${score}`;
  };
  const fieldLabel = (value) =>
    value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());

  return (
    <section className="stack anim-rise" aria-labelledby="review-title">
      <div className="section__head">
        <div>
          <p className="eyebrow">Step 2 · Review</p>
          <h2 id="review-title">Review extracted details</h2>
          <p className="small muted">Correct anything that doesn’t match the package.</p>
        </div>
        <span className={`chip chip--dot ${isConfirmed ? "chip--brand" : "chip--warn"}`}>
          {isConfirmed ? "Confirmed" : "Needs review"}
        </span>
      </div>

      <form className="card card--pad-lg stack" onSubmit={onConfirm}>
        <div className={previewUrl ? "split" : "stack"}>
          {previewUrl && (
            <figure className="preview split__sticky">
              <img src={previewUrl} alt="Original uploaded food label" />
              <figcaption className="xsmall faint" style={{ padding: "0.5rem 0.75rem" }}>
                Original uploaded image · unchanged by OCR preprocessing
              </figcaption>
            </figure>
          )}

          <div className="stack">
            <div className="review-grid">
              <label className="field">
                <span className="field__label">Product name</span>
                <input
                  className="input"
                  type="text"
                  value={review.productName}
                  placeholder="Not found on label"
                  onChange={(event) => onUpdateReview("productName", event.target.value)}
                />
                <span className="field__hint">
                  Original OCR: {formatOriginal(review.originalValues.productName)} ·{" "}
                  {confidenceLabel(confidenceFor("product_name"))}.
                </span>
              </label>

              <label className="field">
                <span className="field__label">Serving size</span>
                <input
                  className="input"
                  type="text"
                  value={review.servingSize}
                  placeholder="Not found on label"
                  onChange={(event) => onUpdateReview("servingSize", event.target.value)}
                />
                <span className="field__hint">
                  Original OCR: {formatOriginal(review.originalValues.servingSize)} ·{" "}
                  {confidenceLabel(confidenceFor("serving_size_text"))}.
                </span>
              </label>

              <label className="field review-field-wide">
                <span className="field__label">Nutrition values are listed</span>
                <select
                  className="select"
                  value={review.basis}
                  onChange={(event) => onUpdateReview("basis", event.target.value)}
                >
                  <option value="">Not established — choose basis</option>
                  <option value="per_serving">Per serving</option>
                  <option value="per_100g">Per 100 g</option>
                  <option value="per_100ml">Per 100 ml</option>
                </select>
                <span className="field__hint">
                  {review.basis
                    ? `Original OCR: ${formatOriginal(review.originalValues.basis)} · verify the final selection`
                    : "The label basis could not be established"}
                </span>
              </label>

              {nutrientFields.map((field) => (
                <label className="field" key={field.name}>
                  <span className="field__label">{field.label}</span>
                  <span className="input-addon">
                    <input
                      type="number"
                      min="0"
                      step="any"
                      inputMode="decimal"
                      value={review.nutrients[field.name]}
                      placeholder="Not found"
                      onChange={(event) => onUpdateNutrient(field.name, event.target.value)}
                      aria-label={`${field.label} in ${field.unit}`}
                    />
                    <span className="input-addon__unit">{field.unit}</span>
                  </span>
                  <span className="field__hint">
                    Original OCR: {formatOriginal(review.originalValues.nutrients[field.name])}
                    {confidenceFor(`nutrients.${field.name}`) &&
                      ` · ${confidenceLabel(confidenceFor(`nutrients.${field.name}`))}`}
                  </span>
                </label>
              ))}

              {additionalNutrientFields
                .filter((field) => review.additionalNutrients[field.name]?.value !== "")
                .map((field) => (
                  <label className="field" key={field.name}>
                    <span className="field__label">{field.label}</span>
                    <span className="input-addon">
                      <input
                        type="number"
                        min="0"
                        step="any"
                        inputMode="decimal"
                        value={review.additionalNutrients[field.name].value}
                        onChange={(event) =>
                          onUpdateAdditionalNutrient(field.name, event.target.value)
                        }
                        aria-label={`${field.label} in ${review.additionalNutrients[field.name].unit}`}
                      />
                      <span className="input-addon__unit">
                        {review.additionalNutrients[field.name].unit}
                      </span>
                    </span>
                    <span className="field__hint">
                      Original OCR: {formatOriginal(review.originalValues.nutrients[field.name])} ·
                      not used in the existing health score.
                    </span>
                  </label>
                ))}

              <label className="field review-field-wide">
                <span className="field__label">Ingredients text</span>
                <textarea
                  className="textarea"
                  rows="4"
                  value={review.ingredientsText}
                  placeholder="Ingredients not found"
                  onChange={(event) => onUpdateReview("ingredientsText", event.target.value)}
                />
                <span className="field__hint">
                  Original OCR: {formatOriginal(review.originalValues.ingredientsText)} ·{" "}
                  {confidenceLabel(confidenceFor("ingredients_text"))}.
                </span>
              </label>

              <label className="field review-field-wide">
                <span className="field__label">Precautionary “may contain” text</span>
                <textarea
                  className="textarea"
                  rows="2"
                  value={review.mayContainText}
                  placeholder="Not found"
                  onChange={(event) => onUpdateReview("mayContainText", event.target.value)}
                />
                <span className="field__hint">
                  Enter only a separate precautionary declaration if present. Original OCR:{" "}
                  {formatOriginal(review.originalValues.mayContainText)}.
                </span>
              </label>

              <label className="field review-field-wide">
                <span className="field__label">Declared allergen text</span>
                <textarea
                  className="textarea"
                  rows="2"
                  value={review.declaredAllergenText}
                  placeholder="Not found"
                  onChange={(event) =>
                    onUpdateReview("declaredAllergenText", event.target.value)
                  }
                />
                <span className="field__hint">
                  Keep declared allergen text separate from precautionary “may contain” text.
                  Original OCR: {formatOriginal(review.originalValues.declaredAllergenText)}.
                </span>
              </label>
            </div>
          </div>
        </div>

        <div className="stack stack--xs">
          <span className="field__label">Recognized ingredient items</span>
          {ingredients.length > 0 ? (
            <div className="ingredient-chips">
              {ingredients.map((ingredient, index) => (
                <span className="chip chip--brand" key={`${ingredient}-${index}`}>
                  {ingredient}
                </span>
              ))}
            </div>
          ) : (
            <p className="small muted">No reliably separated items found.</p>
          )}
        </div>

        {review.visionCandidates && (
          <fieldset className="panel panel--info stack stack--xs">
            <legend className="strong small">
              Separate Gemini Vision candidates · review only
            </legend>
            <p className="small muted">
              These image-model suggestions do not replace OCR values or enter the analysis unless
              you manually confirm them in the fields above.
            </p>
            <dl className="kv">
              <div>
                <dt className="kv__k">Product name</dt>
                <dd className="kv__v">{formatOriginal(review.visionCandidates.product_name)}</dd>
              </div>
              <div>
                <dt className="kv__k">Nutrition basis &amp; serving size</dt>
                <dd className="kv__v">
                  {formatOriginal(review.visionCandidates.basis)} ·{" "}
                  {formatOriginal(review.visionCandidates.serving_size_text)}
                </dd>
              </div>
              {Object.entries(review.visionCandidates.nutrients ?? {}).map(([name, value]) => (
                <div key={name}>
                  <dt className="kv__k">{fieldLabel(name)}</dt>
                  <dd className="kv__v">{formatOriginal(value)}</dd>
                </div>
              ))}
              <div>
                <dt className="kv__k">Ingredients</dt>
                <dd className="kv__v">
                  {formatOriginal(
                    review.visionCandidates.ingredients_text ??
                      review.visionCandidates.ingredients?.join(", ")
                  )}
                </dd>
              </div>
              {review.visionCandidates.model_used && (
                <div>
                  <dt className="kv__k">Model</dt>
                  <dd className="kv__v">{review.visionCandidates.model_used}</dd>
                </div>
              )}
            </dl>
            <p className="xsmall faint" role="status">
              Gemini Vision candidate requires manual review.
            </p>
          </fieldset>
        )}

        {Object.keys(review.otherFields ?? {}).length > 0 && (
          <fieldset className="card stack stack--sm" style={{ background: "var(--surface-2)" }}>
            <legend className="strong small">Other detected label fields</legend>
            <p className="small muted">
              These are original OCR suggestions. Confirm or correct each value before submitting.
            </p>
            <div className="review-grid">
              {Object.entries(review.otherFields).map(([name, value]) => (
                <label className="field" key={name}>
                  <span className="field__label">{fieldLabel(name)}</span>
                  <input
                    className="input"
                    type="text"
                    value={value}
                    onChange={(event) => onUpdateOtherField(name, event.target.value)}
                  />
                  <span className="field__hint">
                    Original OCR: {formatOriginal(review.originalOtherFields?.[name])}.
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        )}

        <section
          className="card stack stack--xs"
          style={{ background: "var(--surface-2)" }}
          aria-labelledby="symbol-review-title"
        >
          <h3 id="symbol-review-title" className="card__title">
            Vegetarian / non-vegetarian symbol review
          </h3>
          <p className="small muted">
            Visual color-and-shape matches are heuristic suggestions, not symbol verification.
            Inspect the original image.
          </p>
          <div className="row">
            {["vegetarian", "non_vegetarian"].map((kind) => {
              const symbol = review.symbolDetection?.[kind];
              return (
                <span className="chip" key={kind}>
                  {fieldLabel(kind)}: {symbol?.status ?? "NOT_DETECTED"}
                  {symbol?.region &&
                    ` (${symbol.region.x}, ${symbol.region.y}, ${symbol.region.width}×${symbol.region.height})`}
                </span>
              );
            })}
          </div>
          <label className="field">
            <span className="field__label">My visual review</span>
            <select
              className="select"
              value={review.symbolReview}
              onChange={(event) => onUpdateSymbolReview(event.target.value)}
            >
              <option value="">Not reviewed</option>
              <option value="VEGETARIAN">Confirm vegetarian symbol</option>
              <option value="NON_VEGETARIAN">Confirm non-vegetarian symbol</option>
              <option value="REJECTED">Reject visual suggestion</option>
              <option value="NEEDS_MANUAL_REVIEW">Still uncertain</option>
            </select>
          </label>
        </section>

        <details className="disclosure">
          <summary>Structured OCR fields and confidence by label section</summary>
          <div className="stack stack--sm">
            {Object.entries(groupedFields).map(([type, fields]) => (
              <section key={type} className="stack stack--xs">
                <h4 className="eyebrow">{fieldLabel(type)}</h4>
                <ul className="stack stack--xs small muted">
                  {fields.map((field) => (
                    <li key={field.field_name}>
                      <strong style={{ color: "var(--text)" }}>
                        {fieldLabel(field.field_name)}:
                      </strong>{" "}
                      {field.extracted_value == null
                        ? "Not detected"
                        : typeof field.extracted_value === "string"
                          ? field.extracted_value
                          : JSON.stringify(field.extracted_value)}
                      {" — "}
                      {confidenceLabel(field)}
                      {field.processing_method && ` · ${field.processing_method}`}
                      {field.review_status && ` · ${field.review_status}`}
                    </li>
                  ))}
                </ul>
              </section>
            ))}
            {review.regions.length > 0 && (
              <section className="stack stack--xs">
                <h4 className="eyebrow">Detected source regions (EXIF-oriented original pixels)</h4>
                <ul className="stack stack--xs small">
                  {review.regions.map((region, index) => (
                    <li key={`${region.region_type}-${index}`}>
                      <strong>{fieldLabel(region.region_type)}</strong>
                      {region.source_coordinates && (
                        <>
                          {" "}
                          · {region.source_coordinates.x}, {region.source_coordinates.y},{" "}
                          {region.source_coordinates.width} × {region.source_coordinates.height}
                        </>
                      )}
                      <pre className="evidence-pre" style={{ marginTop: "0.35rem" }}>
                        {region.extracted_text || "No text extracted from this region."}
                      </pre>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        </details>

        <div className="panel panel--warn row row--between">
          <strong className="small">Fields requiring review</strong>
          <span className="small muted">
            {review.reviewRequiredFields.length
              ? review.reviewRequiredFields.join(", ")
              : "None reported"}
          </span>
        </div>

        <Button type="submit" variant="primary" size="lg" block disabled={isAnalyzing}>
          {isAnalyzing ? (
            <>
              <Spinner />
              <span>Analyzing label…</span>
            </>
          ) : (
            <>
              <Icon name="check" size={18} />
              <span>{analysisError ? "Retry analysis" : "Confirm reviewed values"}</span>
            </>
          )}
        </Button>

        {isConfirmed && (
          <div className="panel" role="status">
            <p className="small">
              {isAnalyzing
                ? "Review confirmed. Analyzing the reviewed values…"
                : analysisError
                  ? "Review confirmed. Analysis failed; use the button above to retry."
                  : "Review confirmed and analysis is complete."}
            </p>
          </div>
        )}

        {analysisError && (
          <div className="panel panel--danger" role="alert">
            <p className="small">{analysisError}</p>
          </div>
        )}
      </form>

      <details className="disclosure">
        <summary>Show original OCR text for verification</summary>
        <pre className="evidence-pre">{review.ocrText || "No OCR text was returned."}</pre>
      </details>
    </section>
  );
}
