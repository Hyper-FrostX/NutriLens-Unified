import { getComplianceStatusLabel } from "./productAnalysisUtils";

function statusChipVariant(status) {
  const s = (status || "NOT_EVALUATED").toUpperCase();
  if (s.includes("VALID") || s.includes("DETECTED") || s.includes("PASS") || s.includes("PRESENT")) {
    if (!s.includes("NOT_") && !s.includes("INVALID")) return "chip chip--brand";
  }
  if (s.includes("CONFLICT") || s.includes("MISSING") || s.includes("INVALID")) {
    return "chip chip--danger";
  }
  if (s.includes("REVIEW") || s.includes("UNCERTAIN") || s.includes("PARTIAL")) {
    return "chip chip--warn";
  }
  return "chip";
}

function Status({ value }) {
  const status = value || "NOT_EVALUATED";
  return (
    <span className={statusChipVariant(status)} role="status">
      {getComplianceStatusLabel(status)}
    </span>
  );
}

function Evidence({ text }) {
  if (!text) return null;
  return (
    <details className="disclosure">
      <summary>View original OCR evidence</summary>
      <pre className="evidence-pre">{text}</pre>
    </details>
  );
}

function Finding({
  title,
  status,
  value,
  explanation,
  sourceText,
  originalValue,
  corrected = false,
}) {
  return (
    <li className="result-row stack stack--xs">
      <div className="result-row__head">
        <strong className="small">{title}</strong>
        <Status value={status} />
      </div>
      {value != null && value !== "" && (
        <p className="small" style={{ color: "var(--text)" }}>
          {typeof value === "string" ? value : JSON.stringify(value)}
        </p>
      )}
      {corrected && (
        <p className="xsmall faint">
          User-confirmed final value. Original extracted value:{" "}
          {originalValue == null || originalValue === ""
            ? "Not detected"
            : typeof originalValue === "string"
              ? originalValue
              : JSON.stringify(originalValue)}
        </p>
      )}
      {explanation && <p className="small muted">{explanation}</p>}
      <Evidence text={sourceText} />
    </li>
  );
}

function FindingsList({
  items,
  getTitle,
  getStatus,
  getValue,
  getExplanation,
  getSource,
  getOriginalValue,
  isCorrected,
}) {
  if (!items?.length) return <p className="small muted">No findings were returned.</p>;
  return (
    <ul className="result-list">
      {items.map((item, index) => (
        <Finding
          key={`${getTitle(item)}-${index}`}
          title={getTitle(item)}
          status={getStatus(item)}
          value={getValue(item)}
          explanation={getExplanation(item)}
          sourceText={getSource(item)}
          originalValue={getOriginalValue?.(item)}
          corrected={isCorrected?.(item)}
        />
      ))}
    </ul>
  );
}

export default function LabelComplianceReport({ report }) {
  if (!report) return null;

  const license = report.fssai_license_information ?? {};
  const nutrition = report.nutrition_inspection ?? {};
  const dates = report.date_inspection?.dates ?? [];
  const allergens = report.allergen_inspection ?? {};
  const vegetarian = report.vegetarian_declaration ?? {};
  const imageExtraction = report.image_extraction ?? {};

  return (
    <section className="card card--pad-lg stack" aria-labelledby="label-compliance-title">
      <header className="card__head">
        <div>
          <p className="eyebrow">Label inspection</p>
          <h2 id="label-compliance-title">Indian food label inspection</h2>
        </div>
        <Status value={report.overall_status} />
      </header>

      <div className="panel panel--info">
        <p className="small muted">
          OCR-based information inspection only. This report does not determine legal compliance,
          certify a product, verify a license, or establish product safety.
        </p>
      </div>

      <div className="result-row stack stack--xs">
        <h3 className="card__title">FSSAI license information</h3>
        <dl className="kv">
          <div>
            <dt className="kv__k">
              {license.correction_applied ? "User-confirmed number" : "OCR-extracted number"}
            </dt>
            <dd className="kv__v mono">{license.extracted_number ?? "Not detected"}</dd>
          </div>
          <div>
            <dt className="kv__k">Normalized number</dt>
            <dd className="kv__v mono">{license.normalized_number ?? "Not available"}</dd>
          </div>
          <div>
            <dt className="kv__k">14-digit format</dt>
            <dd className="kv__v">
              {license.format_valid == null
                ? "Not evaluated"
                : license.format_valid
                  ? "Valid-looking format"
                  : "Format not valid"}
            </dd>
          </div>
          <div>
            <dt className="kv__k">Official status</dt>
            <dd className="kv__v">{license.official_verification_status ?? "NOT_VERIFIED"}</dd>
          </div>
        </dl>
        {license.explanation && <p className="small muted">{license.explanation}</p>}
        {license.correction_applied && (
          <p className="xsmall faint">
            Original OCR number: {license.original_ocr_number ?? "Not detected"}
          </p>
        )}
        <Evidence text={license.original_source_text ?? license.source_text} />
      </div>

      <div className="grid grid--auto-lg">
        <section className="result-row stack stack--xs">
          <h3 className="card__title">Label information detected</h3>
          <FindingsList
            items={report.mandatory_declarations}
            getTitle={(item) => item.field_name?.replaceAll("_", " ") ?? "Label field"}
            getStatus={(item) => item.validation_status}
            getValue={(item) => item.extracted_value}
            getExplanation={(item) => item.explanation}
            getSource={(item) => item.source_text}
            getOriginalValue={(item) => item.original_extracted_value}
            isCorrected={(item) => item.correction_applied}
          />
        </section>

        <section className="result-row stack stack--xs">
          <h3 className="card__title">Ingredient declaration</h3>
          <p className="small muted">{report.ingredient_inspection?.explanation}</p>
          <p className="small">
            <strong>Readable:</strong>{" "}
            {report.ingredient_inspection?.readable ? "Yes" : "No / not established"}
          </p>
          <p className="small muted">
            <strong style={{ color: "var(--text)" }}>Normalized items:</strong>{" "}
            {report.ingredient_inspection?.normalized_ingredients?.join(", ") || "Not available"}
          </p>
          <p className="small muted">
            <strong style={{ color: "var(--text)" }}>Additive identifiers:</strong>{" "}
            {report.ingredient_inspection?.additive_identifiers?.join(", ") || "None detected"}
          </p>
          <Evidence text={report.ingredient_inspection?.original_text} />
        </section>

        <section className="result-row stack stack--xs">
          <h3 className="card__title">Allergen declarations</h3>
          <p className="small muted">{allergens.explanation}</p>
          <p className="small muted">
            <strong style={{ color: "var(--text)" }}>Explicit declarations:</strong>{" "}
            {allergens.explicit_allergen_declarations?.map((item) => item.value).join(", ") ||
              "None detected"}
          </p>
          <p className="small muted">
            <strong style={{ color: "var(--text)" }}>Original OCR allergen declarations:</strong>{" "}
            {allergens.original_ocr_explicit_allergen_declarations?.join(", ") || "None detected"}
          </p>
          <p className="small muted">
            <strong style={{ color: "var(--text)" }}>May contain:</strong>{" "}
            {allergens.may_contain_declarations?.map((item) => item.value).join(", ") ||
              "None detected"}
          </p>
          <p className="small muted">
            <strong style={{ color: "var(--text)" }}>Original OCR precautionary:</strong>{" "}
            {allergens.original_ocr_may_contain_declarations?.join(", ") || "None detected"}
          </p>
          <FindingsList
            items={allergens.ingredient_text_matches}
            getTitle={(item) => `${item.allergen} ingredient-text match`}
            getStatus={() => "NEEDS_MANUAL_REVIEW"}
            getValue={(item) => item.matched_text}
            getExplanation={() =>
              "Possible OCR-derived text match; not confirmed physical presence."
            }
            getSource={(item) => item.source_text}
          />
          {allergens.potential_conflicts?.map((item, index) => (
            <Finding
              key={`allergen-conflict-${index}`}
              title={item.allergen}
              status={item.classification}
              explanation={item.explanation}
              sourceText={item.ingredient_source_text}
            />
          ))}
        </section>

        <section className="result-row stack stack--xs">
          <h3 className="card__title">Nutrition panel</h3>
          <p className="small muted">{nutrition.explanation}</p>
          <p className="small">
            <strong>Basis:</strong> {nutrition.basis ?? "Not detected"}
          </p>
          <FindingsList
            items={nutrition.nutrients}
            getTitle={(item) => item.nutrient?.replaceAll("_", " ") ?? "Nutrient"}
            getStatus={(item) => item.classification}
            getValue={(item) =>
              item.value == null
                ? null
                : `${item.value} ${item.unit ?? ""} ${item.basis ? `(${item.basis})` : ""}`
            }
            getExplanation={(item) => item.explanation}
            getSource={(item) => item.source_text}
            getOriginalValue={(item) => item.original_ocr_value}
            isCorrected={(item) => item.correction_applied}
          />
        </section>

        <section className="result-row stack stack--xs">
          <h3 className="card__title">Date and shelf-life markings</h3>
          <p className="small muted">{report.date_inspection?.explanation}</p>
          <p className="xsmall faint">Shelf life inferred: No</p>
          <FindingsList
            items={dates}
            getTitle={(item) => item.date_type?.replaceAll("_", " ") ?? "Date"}
            getStatus={(item) => item.classification}
            getValue={(item) => item.normalized_date ?? item.raw_value}
            getExplanation={(item) => item.explanation}
            getSource={(item) => item.source_text}
          />
        </section>

        <section className="result-row stack stack--xs">
          <div className="result-row__head">
            <h3 className="card__title">Vegetarian / non-vegetarian</h3>
            <Status value={vegetarian.status} />
          </div>
          <p className="small muted">
            <strong style={{ color: "var(--text)" }}>Textual declaration:</strong>{" "}
            {vegetarian.declaration ?? "Not detected"}
          </p>
          <p className="small muted">
            <strong style={{ color: "var(--text)" }}>Symbol image inspected:</strong>{" "}
            {vegetarian.symbol_image_inspected ? "Yes — heuristic only" : "No"}
          </p>
          <p className="small muted">
            <strong style={{ color: "var(--text)" }}>Visual review status:</strong>{" "}
            {vegetarian.symbol_verification_status ?? "NOT_EVALUATED"}
          </p>
          {["vegetarian", "non_vegetarian"].map((kind) => {
            const symbol = vegetarian.image_symbol_detection?.[kind];
            return symbol ? (
              <p className="xsmall faint" key={kind}>
                {kind.replaceAll("_", " ")} symbol: {symbol.status}
                {symbol.confidence_state && ` · ${symbol.confidence_state}`}
                {symbol.explanation && ` · ${symbol.explanation}`}
              </p>
            ) : null;
          })}
          {vegetarian.user_symbol_review && (
            <p className="small">User visual review: {vegetarian.user_symbol_review}</p>
          )}
          <p className="small muted">{vegetarian.explanation}</p>
          <Evidence text={vegetarian.source_text} />
        </section>

        <section className="result-row stack stack--xs">
          <h3 className="card__title">Potential inconsistencies</h3>
          <FindingsList
            items={report.potential_inconsistencies}
            getTitle={(item) => item.finding ?? item.allergen ?? "Potential inconsistency"}
            getStatus={(item) => item.classification}
            getValue={() => null}
            getExplanation={(item) => item.explanation}
            getSource={(item) => item.source_text}
          />
        </section>

        <section className="result-row stack stack--xs">
          <h3 className="card__title">Manual review</h3>
          <FindingsList
            items={report.manual_review_requirements}
            getTitle={(item) => item.field?.replaceAll("_", " ") ?? "Review item"}
            getStatus={(item) => item.classification}
            getValue={() => null}
            getExplanation={(item) => item.reason}
            getSource={(item) => item.source_text}
          />
        </section>
      </div>

      <details className="disclosure">
        <summary>Image extraction confidence and regions</summary>
        <div className="stack stack--sm">
          {imageExtraction.processing && (
            <p className="small muted">
              Selected processing: {imageExtraction.processing.selected_variant ?? "Not provided"}.
              OCR passes: {imageExtraction.processing.ocr_strategies_run ?? "Not provided"}. Skew
              correction: {imageExtraction.processing.skew_correction_degrees ?? "Not estimated"}°.
            </p>
          )}
          {imageExtraction.ocr_quality?.confidence_basis && (
            <p className="small muted">{imageExtraction.ocr_quality.confidence_basis}</p>
          )}
          <ul className="result-list">
            {(imageExtraction.fields ?? []).map((field, index) => (
              <li className="result-row stack stack--xs" key={`${field.field_name}-${index}`}>
                <strong className="small">
                  {field.field_name?.replaceAll("_", " ") ?? "Field"}
                </strong>
                <p className="xsmall muted">
                  Value:{" "}
                  {Object.prototype.hasOwnProperty.call(field, "extracted_value")
                    ? field.extracted_value == null
                      ? "Not detected"
                      : String(field.extracted_value)
                    : "Available in the original OCR review"}
                  {" · "}
                  {field.confidence_state ?? "NEEDS_MANUAL_REVIEW"}
                  {typeof field.ocr_confidence === "number" &&
                    ` · Tesseract ${field.ocr_confidence.toFixed(0)} (uncalibrated)`}
                </p>
              </li>
            ))}
          </ul>
          <ul className="result-list">
            {(imageExtraction.regions ?? []).map((region, index) => (
              <li className="result-row stack stack--xs" key={`${region.region_type}-${index}`}>
                <strong className="small">
                  {region.region_type?.replaceAll("_", " ") ?? "Label region"}
                </strong>
                <p className="xsmall faint">
                  Source coordinates: {JSON.stringify(region.source_coordinates)}
                </p>
                <Evidence text={region.extracted_text} />
              </li>
            ))}
          </ul>
        </div>
      </details>

      {report.corrections_applied && (
        <details className="disclosure">
          <summary>User-confirmed values used for analysis</summary>
          <p className="small muted">
            Original OCR text and extraction evidence remain unchanged and are shown separately.
          </p>
          <pre className="evidence-pre">
            {JSON.stringify(report.user_corrections?.values ?? {}, null, 2)}
          </pre>
        </details>
      )}

      <details className="disclosure">
        <summary>Regulatory rules and source references</summary>
        <div className="stack stack--sm">
          <ul className="result-list">
            {(report.regulatory_rules ?? []).map((rule) => (
              <li className="result-row stack stack--xs" key={rule.rule_id}>
                <div className="result-row__head">
                  <strong className="small">{rule.rule_name}</strong>
                  <Status value={rule.result_classification} />
                </div>
                <p className="small muted">{rule.explanation}</p>
                <p className="xsmall faint">
                  Applicability: {rule.applicability_status} — {rule.applicability_condition}
                </p>
                <Evidence text={rule.evidence} />
              </li>
            ))}
          </ul>
          <ul className="stack stack--xs small">
            {(report.regulatory_sources ?? []).map((source) => (
              <li key={source.id}>
                <a href={source.source_url} target="_blank" rel="noreferrer">
                  {source.title}
                </a>{" "}
                <span className="xsmall faint">
                  · {source.issuing_authority} · {source.source_version} ·{" "}
                  {source.verification_status} · Reviewed{" "}
                  {source.last_reviewed_date ?? "date not recorded"}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </details>

      <details className="disclosure">
        <summary>OCR limitations</summary>
        <ul className="stack stack--xs small muted">
          {(report.ocr_limitations ?? []).map((limitation) => (
            <li key={limitation}>• {limitation}</li>
          ))}
        </ul>
      </details>
    </section>
  );
}
