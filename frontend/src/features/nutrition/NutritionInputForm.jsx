import { additionalNutrientFields, nutrientFields } from "./nutritionUtils";
import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";

export default function NutritionInputForm({
  isConfirmed,
  extraction,
  confirmedLabel,
  analysisBasis,
  recommendationGoal,
  analysisServingSize,
  analysisValues,
  analysisAdditionalNutrients,
  analysisProductName,
  analysisIngredientsText,
  analysisMayContainText,
  analysisDeclaredAllergenText,
  analysisError,
  isAnalyzing,
  onSubmit,
  onBasisChange,
  onRecommendationGoalChange,
  onServingSizeChange,
  onProductNameChange,
  onIngredientsTextChange,
  onMayContainTextChange,
  onDeclaredAllergenTextChange,
  onValueChange,
  onAdditionalNutrientChange,
}) {
  return (
    <section className="stack" aria-label="Nutrition analysis">
      <div className="section__head">
        <div>
          <p className="eyebrow">{isConfirmed ? "Step 3 · Analyze" : "Manual analysis"}</p>
          <h2>Nutrition snapshot</h2>
          <p className="small muted">
            {isConfirmed
              ? "Your confirmed label values and ingredients are being analyzed."
              : "Enter values manually, or upload, review, and confirm a label above."}
          </p>
        </div>
      </div>

      <form className="card card--pad-lg stack" onSubmit={onSubmit} noValidate>
        <fieldset className="stack stack--xs">
          <legend className="field__label">Values are listed</legend>
          <div className="row">
            {[
              ["per_serving", "Per serving"],
              ["per_100g", "Per 100 g"],
              ["per_100ml", "Per 100 ml"],
              ["", "Not established"],
            ].map(([value, label]) => {
              const selected = analysisBasis === value;
              return (
                <label
                  key={value || "unknown"}
                  className={`chip chip--select ${selected ? "selected" : ""}`}
                >
                  <input
                    type="radio"
                    name="analysisBasis"
                    className="visually-hidden"
                    value={value}
                    checked={selected}
                    disabled={Boolean(extraction)}
                    onChange={() => onBasisChange(value)}
                  />
                  <span>{label}</span>
                </label>
              );
            })}
          </div>
        </fieldset>

        <div className="review-grid">
          <label className="field">
            <span className="field__label">Alternative nutrient preference</span>
            <select
              className="select"
              value={recommendationGoal}
              onChange={(event) => onRecommendationGoalChange(event.target.value)}
            >
              <option value="balanced">Balanced / no single preference</option>
              <option value="lower_sugar">Lower sugar</option>
              <option value="lower_sodium">Lower sodium</option>
              <option value="lower_saturated_fat">Lower saturated fat</option>
              <option value="higher_protein">Higher protein</option>
              <option value="higher_fiber">Higher fiber</option>
              <option value="lower_calories">Lower calories</option>
            </select>
            <span className="field__hint">
              Alternatives use only comparable stored product data; otherwise they are withheld.
            </span>
          </label>

          <label className="field" htmlFor="analysis-serving-size">
            <span className="field__label">Serving size (needed for per-serving assessment)</span>
            <input
              id="analysis-serving-size"
              className="input"
              type="text"
              value={analysisServingSize}
              disabled={Boolean(extraction)}
              onChange={(event) => onServingSizeChange(event.target.value)}
              placeholder="For example, 30 g"
            />
          </label>
        </div>

        <div className="review-grid">
          <label className="field review-field-wide" htmlFor="analysis-product-name">
            <span className="field__label">Product name (optional)</span>
            <input
              id="analysis-product-name"
              className="input"
              type="text"
              value={analysisProductName}
              disabled={Boolean(extraction)}
              onChange={(event) => onProductNameChange(event.target.value)}
              placeholder="Not listed"
            />
          </label>

          <label className="field review-field-wide" htmlFor="analysis-ingredients-text">
            <span className="field__label">Ingredients text (optional)</span>
            <textarea
              id="analysis-ingredients-text"
              className="textarea"
              rows="3"
              value={analysisIngredientsText}
              disabled={Boolean(extraction)}
              onChange={(event) => onIngredientsTextChange(event.target.value)}
              placeholder="Paste ingredients as shown on the label"
            />
          </label>

          <label className="field" htmlFor="analysis-may-contain-text">
            <span className="field__label">Precautionary “may contain” text (optional)</span>
            <textarea
              id="analysis-may-contain-text"
              className="textarea"
              rows="2"
              value={analysisMayContainText}
              disabled={Boolean(extraction)}
              onChange={(event) => onMayContainTextChange(event.target.value)}
              placeholder="Enter a separate precautionary declaration"
            />
          </label>

          <label className="field" htmlFor="analysis-declared-allergens">
            <span className="field__label">Declared allergen text (optional)</span>
            <textarea
              id="analysis-declared-allergens"
              className="textarea"
              rows="2"
              value={analysisDeclaredAllergenText}
              disabled={Boolean(extraction)}
              onChange={(event) => onDeclaredAllergenTextChange(event.target.value)}
              placeholder="Enter separate declared allergen text"
            />
          </label>
        </div>

        <fieldset className="stack stack--xs">
          <legend className="field__label">Core nutrient values</legend>
          <div className="nutrient-inputs">
            {nutrientFields.map((field) => (
              <label className="field" htmlFor={`analysis-${field.name}`} key={field.name}>
                <span className="field__label">{field.label}</span>
                <span className="input-addon">
                  <input
                    id={`analysis-${field.name}`}
                    name={field.name}
                    type="number"
                    min="0"
                    step="any"
                    inputMode="decimal"
                    value={analysisValues[field.name]}
                    disabled={Boolean(extraction)}
                    onChange={onValueChange}
                    placeholder="Leave blank if unknown"
                  />
                  <span className="input-addon__unit">{field.unit}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>

        <details className="disclosure">
          <summary>Other label nutrients (optional; not included in the health score)</summary>
          <div className="nutrient-inputs">
            {additionalNutrientFields.map((field) => (
              <label className="field" htmlFor={`analysis-${field.name}`} key={field.name}>
                <span className="field__label">{field.label}</span>
                <span className="input-addon">
                  <input
                    id={`analysis-${field.name}`}
                    type="number"
                    min="0"
                    step="any"
                    inputMode="decimal"
                    value={analysisAdditionalNutrients[field.name]?.value ?? ""}
                    disabled={Boolean(extraction)}
                    onChange={(event) =>
                      onAdditionalNutrientChange(field.name, event.target.value)
                    }
                    placeholder="Leave blank if unknown"
                  />
                  <span className="input-addon__unit">{field.unit}</span>
                </span>
              </label>
            ))}
          </div>
        </details>

        {extraction && !confirmedLabel && (
          <div className="panel panel--info" role="status">
            <p className="small">
              Confirm the reviewed label details above to analyze those values automatically.
            </p>
          </div>
        )}

        {!extraction && (
          <p className="xsmall faint" role="status">
            Results include excess nutrient assessments and ingredient/additive insights.
          </p>
        )}

        {!extraction && analysisError && (
          <div className="panel panel--danger" role="alert">
            <p className="small">{analysisError}</p>
          </div>
        )}

        {!extraction && (
          <Button type="submit" variant="primary" size="lg" block disabled={isAnalyzing}>
            {isAnalyzing ? (
              <>
                <Spinner />
                <span>Analyzing label…</span>
              </>
            ) : (
              <>
                <Icon name="sparkles" size={18} />
                <span>Analyze label</span>
              </>
            )}
          </Button>
        )}
      </form>
    </section>
  );
}
