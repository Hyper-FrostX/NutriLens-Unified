import Icon from "../../components/ui/Icon";
import { formatAmount, formatNumber, formatPercent, inlineBasis } from "./reportPresentation.js";

import { getLabelSectionStatus } from "./labelResults.js";
import { packagingDetailLabels } from "./nutritionUtils.js";
import { getComplianceStatusLabel } from "./productAnalysisUtils.js";

const packagingLabels = {
  name_of_food: "Product name",
  ingredient_list: "Ingredients",
  nutrition_information: "Nutrition information",
  allergen_declaration: "Allergen declaration",
  vegetarian_declaration: "Vegetarian symbol",
  net_quantity: "Net quantity",
  ...packagingDetailLabels,
};

function PackagingChecks({ report, extraction }) {
  const fields = (report?.mandatory_declarations ?? []).filter((field) => packagingLabels[field.field_name]);
  if (!fields.length) return null;
  return (
    <details className="label-more">
      <summary>Packaging checks</summary>
      <dl className="label-result-rows">
        {fields.filter((field) => field.detected || ["nutrition_information", "ingredient_list"].includes(field.field_name)).map((field) => {
          const value = field.extracted_value;
          const displayValue = packagingDetailLabels[field.field_name] || ["net_quantity", "vegetarian_declaration"].includes(field.field_name)
            ? (Array.isArray(value) ? value.join(" · ") : typeof value === "string" ? value : "") : "";
          const license = report.fssai_license_information;
          const sectionStatus = getLabelSectionStatus(field, extraction);
          const status = sectionStatus ?? (field.field_name === "fssai_license_number" && license?.official_verification_status === "NOT_VERIFIED"
            ? "Format recognized · license unverified" : getComplianceStatusLabel(field.validation_status ?? field.status));
          return <div key={field.field_name} className="small label-check label-packaging-row">
            <dt><strong>{packagingLabels[field.field_name]}</strong></dt>
            <dd>{displayValue && <span className="label-evidence-text">{displayValue}</span>}
              <span className="muted">{status}</span>
            </dd>
          </div>;
        })}
      </dl>
      {fields.some((field) => !field.detected) && <p className="small muted">
        Some packaging details were unreadable or outside the photos. Add a photo or enter the printed details to check them.
      </p>}
    </details>
  );
}

const allergenTitles = {
  Declared: "Contains",
  "Found in ingredients": "Ingredient matches",
  "Cross-contamination warnings": "Shared equipment or facility",
  "Needs verification": "Unverified",
};

export function IngredientOverview({ report, allergens, onPhotos, busy }) {
  const { ingredients, ingredientText, flagged } = report;
  const groups = report.allergens.groups.filter(({ values }) => values.length);
  const visibleIngredients = ingredients.length ? ingredients.slice(0, 4).join(", ") : ingredientText?.slice(0, 180);
  const more = ingredients.length > 4 || (!ingredients.length && ingredientText?.length > 180);
  const matches = [...new Set((allergens?.ingredient_matches ?? []).map(({ matched_text }) => matched_text).filter(Boolean))];
  return (
    <section className="lr-panel lr-ingredients" aria-labelledby="lr-inside-title">
      <h2 className="lr-section-title" id="lr-inside-title"><Icon name="ingredients" size={20} />What’s inside</h2>
      <div className="lr-inside-section">
        <h3><Icon name="shield" size={17} />Allergens</h3>
        {groups.length > 0 && <dl className="lr-allergen-groups">{groups.map(({ title, values }) => <div key={title}>
          <dt>{allergenTitles[title] ?? title}</dt>
          <dd>{values.map((item) => <span key={item}>{item}</span>)}</dd>
        </div>)}</dl>}
        {report.allergens.incomplete ? <>
          <p className="lr-muted">Allergen information is incomplete.</p>
          {onPhotos && <button className="lr-button lr-text-button" type="button" disabled={busy} onClick={onPhotos}>
            Add a clearer photo<Icon name="camera" size={15} />
          </button>}
        </> : !groups.length && <p className="lr-muted">No matches in the available text. Check the package for allergy statements.</p>}
        {matches.length > 0 && <details className="lr-disclosure">
          <summary>Matched ingredient text</summary>
          <ul className="lr-evidence-list">{matches.map((item) => <li key={item}>{item}</li>)}</ul>
        </details>}
      </div>
      <div className="lr-inside-section">
        <h3>Ingredients</h3>
        <p className="lr-ingredient-list">{visibleIngredients ? visibleIngredients + (more ? "…" : "") : "The ingredient list is unreadable or missing."}</p>
        {more && <details className="lr-disclosure"><summary>Full ingredient declaration</summary>
          <div>{ingredients.length ? <ol className="lr-evidence-list">{ingredients.map((item, index) => <li key={index}>{item}</li>)}</ol>
            : <p>{ingredientText}</p>}</div>
        </details>}
      </div>
      {flagged.length > 0 && <div className="lr-inside-section">
        <h3 id="flagged-ingredients-title">Ingredient notes</h3>
        <ul className="lr-flags">{flagged.slice(0, 2).map((item) => <IngredientNote item={item} key={item.name} />)}</ul>
        {flagged.length > 2 && <details className="lr-disclosure">
          <summary>{flagged.length - 2} more ingredient notes</summary>
          <ul className="lr-flags">{flagged.slice(2).map((item) => <IngredientNote item={item} key={item.name} />)}</ul>
        </details>}
      </div>}
    </section>
  );
}

function IngredientNote({ item }) {
  return <li className="label-finding">
    <strong>{item.name}</strong>{item.code && <span className="lr-code">{item.code}</span>}
    {(item.purpose || item.explanation) && <p className="lr-muted">{item.purpose || item.explanation.split(/(?<=[.!?])\s+/)[0]}</p>}
    {(item.purpose && item.explanation || item.evidence?.length > 0 || /^https:\/\//.test(item.evidence_url ?? "")) &&
      <details className="lr-disclosure">
        <summary>Evidence for {item.name}</summary>
        <div className="lr-evidence-list">
          {item.explanation && <p>{item.explanation}</p>}
          {item.evidence?.map((source) => <a key={source.source_url} href={source.source_url}
            target="_blank" rel="noreferrer">{source.source_name || "View source"}</a>)}
          {!item.evidence?.length && /^https:\/\//.test(item.evidence_url ?? "") &&
            <a href={item.evidence_url} target="_blank" rel="noreferrer">{item.evidence_source || "View source"}</a>}
        </div>
      </details>}
  </li>;
}

export function ScoreDetails({ score, method }) {
  const details = score.details;
  return <details className="lr-disclosure" ref={method}>
    <summary>How the Health Score is calculated</summary>
    <div className="lr-evidence-list">
      <p>LabelLens uses sugar, sodium and saturated fat. Compare scores on the same basis.</p>
      {details?.data_completeness && <p>{details.data_completeness.assessed} of {details.data_completeness.total} nutrient categories used.</p>}
      {score.state === "partial" && <p>The range shows how much the missing values could change the score.</p>}
      {details?.factors?.length > 0 && <ul>
        {details.factors.map((factor) => <li key={factor.category}>{factor.nutrient} · {formatAmount(factor.comparison_value, factor.unit)}
          {" "}{inlineBasis(factor.comparison_basis ?? score.basis)} · {formatNumber(factor.penalty)} points deducted
          {factor.source === "derived_from_declared_salt" && " · calculated from salt"}</li>)}
      </ul>}
      {details?.formula && <p>{details.formula}</p>}
      {details?.input_quality?.source === "user_reviewed" && <p>Uses your reviewed label values.</p>}
      {["ocr", "gemini"].includes(details?.input_quality?.source) && <p>Uses values read from the photo.</p>}
      <p>This is a LabelLens estimate for comparing labels. Personal preferences are assessed separately.</p>
    </div>
  </details>;
}

export function LabelDetails({ report, analysis, source, extraction, fullNutrition, references, currentPortion, children }) {
  const product = analysis.product_overview ?? analysis.product ?? {};
  const provenance = product.catalog_match;
  const barcodes = [...new Set([report.product.barcode, ...(source?.barcodes ?? []).map(({ value }) => value)].filter(Boolean))];
  const uncertain = report.snapshot.uncertain;
  const referenceRows = report.watch.filter(({ row, percent }) => row && percent != null);
  const referenceUrl = referenceRows.find(({ row }) => /^https:\/\//.test(row.reference_source_url ?? ""))?.row.reference_source_url;
  const limits = analysis.limitations?.limitations ?? analysis.completeness?.limitations ?? [];
  return (
    <section className="lr-panel lr-label-details" aria-labelledby="lr-details-title">
      <h2 className="lr-section-title" id="lr-details-title"><Icon name="book" size={20} />Label details</h2>
      <details className="lr-disclosure" ref={fullNutrition}>
        <summary>Full nutrition facts</summary>
        <div className="lr-evidence-list">
          {[currentPortion, ...report.snapshot.groups.filter(({ key }) => key !== currentPortion?.key)].filter((group) =>
            group?.rows.length).map(({ key, label, measure, rows }) => <table className="lr-table" key={key ?? "unknown"}>
            <caption>{label}{measure && " · " + measure}{key === "per_serving" && report.snapshot.serving && " · " + report.snapshot.serving}</caption>
            <thead><tr><th scope="col">Nutrient</th><th scope="col">Amount</th><th scope="col">Label evidence</th></tr></thead>
            <tbody>{rows.map(({ name, label, amount, daily, calculated, evidence }) => <tr key={name}>
              <th scope="row">{label}</th><td>{amount || <span aria-label="Amount unavailable">—</span>}</td>
              <td>{[daily != null && `${formatPercent(daily)}% daily value / RDA`, calculated && "Calculated", !calculated && evidence].filter(Boolean).join(" · ") || "—"}</td>
            </tr>)}</tbody>
          </table>)}
          {!report.snapshot.groups.length && <p>No readable nutrition amounts were found.</p>}
          {product.servings_per_package && <p>Servings per package · {product.servings_per_package}</p>}
          {product.dietary_declaration && <p>Packaging statement · {product.dietary_declaration}</p>}
        </div>
      </details>
      {children}
      <PackagingChecks report={analysis.compliance_report} extraction={extraction} />
      {referenceRows.length > 0 && <details className="lr-disclosure" ref={references}>
        <summary>Nutrition references</summary>
        <div className="lr-evidence-list">
          <p>Each bar compares the amount shown with a daily reference. LabelLens sets the contribution bands and the total sugar guide.</p>
          <ul>{referenceRows.map(({ name, label, row }) => <li key={name}>{label} · {formatAmount(row.project_reference_value, row.project_reference_unit)}
            {row.reference_kind === "fssai_adult_label_reference" ? " daily reference" : " LabelLens guide"}</li>)}</ul>
          {referenceUrl && <a href={referenceUrl} target="_blank" rel="noreferrer">FSSAI adult label references</a>}
        </div>
      </details>}
      {(uncertain.length > 0 || report.snapshot.observations.length > 0 || source?.processing?.conflicting_nutrition_panels ||
        source?.processing?.multiple_table_regions || source?.conflicts?.length > 0) &&
        <details className="lr-disclosure"><summary>Readings to verify</summary>
          <div className="lr-evidence-list">
            <p>Compare these readings with the printed label.</p>
            {(source?.processing?.conflicting_nutrition_panels || source?.processing?.multiple_table_regions) && <p>More than one nutrition panel was found.</p>}
            {uncertain.length > 0 && <dl>{uncertain.map(({ name, label, readings }) => <div key={name}>
              <dt><strong>{label}</strong></dt><dd>{readings.join(" / ")}</dd>
            </div>)}</dl>}
            {report.snapshot.observations.map(({ nutrient, message }) => <p key={nutrient}>{message}</p>)}
            {source?.conflicts?.map(({ field }, index) => <p key={field + index}>Conflicting readings for {field?.replace(/^nutrients\./, "").replaceAll("_", " ")}.</p>)}
          </div>
        </details>}
      <details className="lr-disclosure">
        <summary>Sources and scan evidence</summary>
        <div className="lr-evidence-list">
          {barcodes.length > 0 && <p>{barcodes.length === 1 ? "Barcode" : "Barcodes to review"} · {barcodes.join(", ")}</p>}
          {provenance && <p>{product.barcode_status === "verified_match" ? "Verified catalog match" : "Catalog match"}
            {provenance.verified_on && " · " + provenance.verified_on}
            {/^https:\/\//.test(provenance.source_url ?? "") && <> · <a href={provenance.source_url} target="_blank" rel="noreferrer">Catalog label</a></>}
            {/^https:\/\//.test(provenance.barcode_source_url ?? "") && <> · <a href={provenance.barcode_source_url} target="_blank" rel="noreferrer">Barcode source</a></>}
          </p>}
          {source?.photos?.some((photo) => photo.error) && <p>A packaging photo could not be processed.</p>}
          {report.ingredientText && <p>Ingredient declaration from the label · {report.ingredientText}</p>}
          {source?.ocr_text && <details className="lr-disclosure"><summary>Text read from photos</summary><pre>{source.ocr_text}</pre></details>}
          {source?.fields?.some(({ source_text }) => source_text) && <details className="lr-disclosure">
            <summary>Readings from the original photos</summary>
            <ul>{source.fields.filter(({ source_text }) => source_text).map(({ source_text, source_image }, index) =>
              <li key={index}>{Number.isInteger(source_image) && `Photo ${source_image + 1} · `}{source_text}</li>)}</ul>
          </details>}
          {/^(https:\/\/)/.test(analysis.allergen_analysis?.reference_url ?? "") &&
            <a href={analysis.allergen_analysis.reference_url} target="_blank" rel="noreferrer">Allergen labeling reference</a>}
          {limits.length > 0 && <ul>{limits.map((limit) => <li key={limit}>{limit}</li>)}</ul>}
        </div>
      </details>
    </section>
  );
}
