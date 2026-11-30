import Icon from "../../components/ui/Icon";
import { SCAN_PREFERENCE_GROUPS } from "./healthPreferences.js";
import { additionalNutrientFields, nutrientFields } from "./nutritionUtils.js";
import {
  excessMetrics,
  getAllergenFindings,
  getExcessAssessment,
  getFlaggedIngredients,
  getHealthierAlternatives,
  getHealthScore,
  getLabelAmount,
  getNutritionBasis,
  nutritionMetrics,
} from "./labelResults.js";

function ResultCard({ id, title, icon, note, children }) {
  return (
    <section className="card card--pad-lg stack label-result-card" aria-labelledby={id}>
      <header className="label-result-card__heading">
        <span className="label-result-icon"><Icon name={icon} size={18} /></span>
        <div>
          <h2 id={id}>{title}</h2>
          {note && <p className="small muted">{note}</p>}
        </div>
      </header>
      {children}
    </section>
  );
}

function HealthScore({ score }) {
  const { score: value, coverage } = getHealthScore(score);
  const partial = value !== null && score?.coverage === "partial" && score.score_interval;
  const color = value >= 75 ? "var(--ok)" : value >= 45 ? "var(--warn)" : "var(--danger)";
  return (
    <section className="card card--pad-lg label-score" aria-labelledby="health-score-title">
      {value !== null && !partial && (
        <div className="health-score-ring" role="img" aria-label={value + " out of 100"}>
          <svg viewBox="0 0 120 120" aria-hidden="true">
            <circle cx="60" cy="60" r="50" fill="none" stroke="var(--line-strong)" strokeWidth="9" />
            <circle cx="60" cy="60" r="50" fill="none" stroke={color} strokeWidth="9"
              strokeLinecap="round" pathLength="100" strokeDasharray={value + " 100"} opacity={value === 0 ? 0 : 1} />
          </svg>
          <span className="health-score-ring__center" aria-hidden="true">
            <strong className="health-score-ring__val">{value}</strong>
            <span className="health-score-ring__max">/ 100</span>
          </span>
        </div>
      )}
      <div className="stack stack--xs">
        <h2 id="health-score-title">Health Score</h2>
        {value === null && <p className="strong">Score unavailable</p>}
        {coverage && <p className="small muted">{coverage}</p>}
        {value === null ? (
          <p className="small muted">{score?.explanation ?? "Readings are missing. Rescan the nutrition panel or use Edit Detected Values."}</p>
        ) : (
          <>
            {partial
              ? <p className="strong">Partial estimate · {partial.min}–{partial.max} / 100</p>
              : <p className="strong small" style={{ color }}>{score.classification ?? "Label score"}</p>}
            {partial && <p className="small muted">The range shows how much missing nutrient values could change the score.</p>}
            <p className="small">Higher scores reflect lower amounts of the assessed nutrients on the {getNutritionBasis(score.factors?.[0]?.basis).label.toLowerCase()} basis.</p>
            {score.missing_categories?.length > 0 && (
              <p className="small muted">Missing usable values for {score.missing_categories.join(", ")}.</p>
            )}
            {score.factors?.length > 0 && (
              <details className="label-more small">
                <summary>Nutrient contributions</summary>
                <ul className="label-result-rows">
                  {score.factors.map(({ category, nutrient, penalty }) => (
                    <li key={category}>{nutrient} · {penalty} point deduction</li>
                  ))}
                </ul>
              </details>
            )}
            {score.factors?.some((factor) => factor.source === "derived_from_declared_salt") && (
              <p className="small muted">Sodium was calculated from the declared salt amount.</p>
            )}
          </>
        )}
        <p className="small muted">Experimental nutritional assessment.</p>
        {score?.input_quality?.source === "user_reviewed" && <p className="small muted">Uses your reviewed values.</p>}
        {score?.input_quality?.source === "ocr" && (
          <p className="small muted">{Number.isFinite(score.input_quality.lowest_scoring_field_confidence)
            ? "Lowest OCR confidence among scored readings " + Math.round(score.input_quality.lowest_scoring_field_confidence) + "%. Check the amounts against the package."
            : Number.isFinite(score.input_quality.ocr_word_confidence) ? `OCR word confidence ${Math.round(score.input_quality.ocr_word_confidence)}%. Check the amounts against the package.`
            : "OCR confidence unavailable. Check the amounts against the package."}</p>
        )}
      </div>
    </section>
  );
}

const printedFields = [...nutrientFields, ...additionalNutrientFields];

function printedAmount(entry) {
  if (!entry || entry.issue) return null;
  if (entry.qualifier === "trace") return "Trace";
  if (entry.qualifier) return `${entry.qualifier === "at_most" ? "≤" : "<"}${entry.limit} ${entry.unit ?? ""}`.trim();
  const amount = getLabelAmount(entry);
  return amount ? `${amount.value} ${amount.unit}`.trim() : null;
}

function NutritionOverview({ nutrition, basis, extraction, product }) {
  const primary = { ...nutrition.additional_nutrients, ...nutrition.reported_nutrients };
  const columns = extraction?.nutrition_columns?.length ? extraction.nutrition_columns
    : [{ basis: nutrition.basis, nutrients: extraction?.nutrients ?? {} }];
  const shown = columns.map((column) => ({
    basis: column.basis,
    nutrients: column.basis === nutrition.basis ? { ...column.nutrients, ...primary } : column.nutrients,
  }));
  const hasPrinted = shown.some((column) => Object.values(column.nutrients).some((entry) =>
    printedAmount(entry) !== null || entry.daily_value_percent != null));
  return (
    <ResultCard id="nutrition-overview-title" title="Nutrition Overview" icon="overview"
      note={[basis.label, basis.serving].filter(Boolean).join(" · ")}>
      <dl className="label-metrics">
        {nutritionMetrics.map((metric) => {
          const amount = printedAmount(primary[metric.name] ?? extraction?.nutrients?.[metric.name])
            ?? (metric.name === "energy_kcal" ? printedAmount(primary.energy_kj) : null);
          const icon = metric.color === "energy" ? "flame" : metric.color;
          return (
            <div className={"label-metric label-metric--" + metric.color} key={metric.name}>
              <dt><Icon className="label-metric__icon" name={icon} size={20} />{metric.label}</dt>
              <dd className="num">
                {amount ?? <span aria-label="Not detected">—</span>}
              </dd>
            </div>
          );
        })}
      </dl>
      {(product?.servings_per_package || product?.net_quantity || product?.dietary_declaration) && <p className="small muted">
        {[product.servings_per_package && `${product.servings_per_package} servings per package`,
          product.net_quantity && `Net quantity ${product.net_quantity}`, product.dietary_declaration].filter(Boolean).join(" · ")}
      </p>}
      {hasPrinted && <details className="label-more">
        <summary>Printed nutrition values</summary>
        {shown.map((column) => <div className="stack stack--xs" key={column.basis ?? "unknown"}>
          <h3 className="small">{getNutritionBasis(column.basis).label}</h3>
          <dl className="label-result-rows">
            {printedFields.map(({ name, label }) => {
              const entry = column.nutrients[name];
              const amount = printedAmount(entry);
              const daily = entry?.daily_value_percent;
              if (!amount && daily == null) return null;
              return <div className="row row--between small" key={name}>
                <dt>{label}</dt>
                <dd>{[amount, daily != null && `${daily}% daily value / RDA`].filter(Boolean).join(" · ")}</dd>
              </div>;
            })}
          </dl>
        </div>)}
      </details>}
    </ResultCard>
  );
}

const profileLabels = new Map(SCAN_PREFERENCE_GROUPS.flatMap(({ options }) =>
  options.map(({ value, label }) => [value, label])));

function formatFinding(finding) {
  const evidence = finding.evidence;
  if (!Number.isFinite(evidence?.percentage_of_project_reference)) return finding.description;
  return `${finding.title} ${evidence.value} ${evidence.unit} · ${evidence.percentage_of_project_reference}% of the project reference`;
}

function PersonalizedFindings({ findings = [] }) {
  if (!findings.length) return null;
  return (
    <div className="label-personal-findings">
      <h3 className="small">For your preferences</h3>
      <ul className="label-result-rows">
        {findings.map(({ factor, status, explanation, evidence }) => {
          const name = factor.slice(factor.indexOf(":") + 1);
          const details = Array.isArray(evidence)
            ? evidence.map((item) => typeof item === "string" ? item :
              `${item.detection_source === "may_contain_statement" ? "May contain" :
                item.detection_source === "ingredient" ? "Ingredient" : "Declared"} — ${item.matched_text}`)
            : evidence?.findings?.length ? evidence.findings.map(formatFinding)
            : evidence?.reported ? [`${evidence.reported.value} ${evidence.reported.unit} · ${getNutritionBasis(evidence.reported.basis).label}`] : [];
          return (
            <li className="small label-check" key={factor}>
              <strong>{profileLabels.get(name) ?? name} · {status === "potential_conflict" ? "Review label" :
                status === "matches" ? "Label signal found" : "Assessment unavailable"}</strong>
              {!evidence?.findings?.length && <p className="muted">{explanation}</p>}
              {!!details.length && <ul className="label-answer-evidence muted">
                {[...new Set(details)].map((detail) => <li key={detail}>{detail}</li>)}
              </ul>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function ExcessNutrients({ nutrition, basis, personalized }) {
  const rows = new Map((nutrition.excess_nutrients ?? []).map((row) => [row.nutrient, row]));
  const keys = { total_sugar: "sugar_g", added_sugar: "added_sugar_g", sodium: "sodium_mg", saturated_fat: "saturated_fat_g" };
  return (
    <ResultCard id="excess-nutrients-title" title="Excess Nutrient Detection" icon="alert" note={basis.label}>
      <ul className="label-result-rows">
        {excessMetrics.map((metric) => {
          const row = rows.get(metric.name);
          const amount = getLabelAmount(nutrition.reported_nutrients?.[keys[metric.name]] ?? row);
          const status = getExcessAssessment(row, nutrition.basis);
          return (
            <li className="label-nutrient-row" key={metric.name}>
              <span className="strong">{metric.label}</span>
              <span className="small muted num">{amount ? `${amount.value} ${amount.unit}`.trim() : "—"}</span>
              <span className={"label-status label-status--" + status.tone}>{status.label}</span>
            </li>
          );
        })}
      </ul>
      <PersonalizedFindings findings={personalized} />
    </ResultCard>
  );
}

function Allergens({ allergens, missingFields, personalized }) {
  const { groups, incomplete } = getAllergenFindings(allergens, missingFields);
  const visible = groups.filter((group) => group.values.length);
  const ingredientEvidence = [...new Set((allergens?.ingredient_matches ?? [])
    .map(({ matched_text }) => matched_text).filter(Boolean))];
  return (
    <ResultCard id="allergens-title" title="Allergens" icon="shield">
      {visible.length ? (
        <div className="label-allergens">
          {visible.map(({ title, values }) => (
            <div className="stack stack--xs" key={title}>
              <h3 className="small">{title}</h3>
              <ul className="ingredient-chips">
                {values.map((value) => <li className="chip chip--warn" key={value}>{value}</li>)}
              </ul>
            </div>
          ))}
        </div>
      ) : !incomplete && (
        <p className="small muted">No allergens detected in the available label information. Check the full package for allergy warnings.</p>
      )}
      {ingredientEvidence.length > 0 && (
        <details className="label-more">
          <summary>Matched ingredient text</summary>
          <ul className="label-answer-evidence small muted">
            {ingredientEvidence.map((text) => <li key={text}>{text}</li>)}
          </ul>
        </details>
      )}
      {incomplete && <p className="small muted">{visible.length ? "The ingredient list is incomplete or unreadable."
        : "There is too little readable ingredient or allergen information to assess this product."} Add a clear photo or use Edit Detected Values.</p>}
      <PersonalizedFindings findings={personalized} />
    </ResultCard>
  );
}

function FlaggedIngredients({ ingredients, additives, personalized }) {
  const findings = getFlaggedIngredients(ingredients, additives);
  const verifiedAdditives = (additives?.matched_additives ?? [])
    .filter((item) => item.verification_status === "VERIFIED" && item.name &&
      !findings.some(({ name }) => name.toLowerCase() === item.name.toLowerCase()));
  return (
    <ResultCard id="flagged-ingredients-title" title="Flagged Ingredients" icon="ingredients">
      <PersonalizedFindings findings={personalized} />
      {findings.length ? (
        <ul className="label-result-rows">
          {findings.map(({ name, level, explanation, evidence }) => (
            <li className="label-finding stack stack--xs" key={name}>
              <div className="row row--between">
                <h3 className="small label-ingredient-name">{name}</h3>
                {level && <span className={"label-status label-status--" + (/high/i.test(level) ? "danger" : "warn")}>{level}</span>}
              </div>
              {explanation && <p className="small muted">{explanation.split(/(?<=[.!?])\s+/)[0]}</p>}
              {evidence.length > 0 && (
                <details>
                  <summary className="small">Evidence and context</summary>
                  <div className="stack stack--xs small muted">
                    {explanation && <p>{explanation}</p>}
                    {evidence.map((entry, index) => (
                      <a href={entry.source_url} key={entry.source_url + index} target="_blank" rel="noreferrer">
                        {entry.source_name || "View source"}
                      </a>
                    ))}
                  </div>
                </details>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="small muted">
          {ingredients?.status === "Available" ? "No ingredients were flagged in the available label information."
            : "An ingredient list is needed to check for concerns."}
        </p>
      )}
      {verifiedAdditives.length > 0 && (
        <details className="label-more">
          <summary>Other detected additives</summary>
          <ul className="label-result-rows">
            {verifiedAdditives.map((item) => (
              <li className="label-finding stack stack--xs" key={item.name}>
                <h3 className="small label-ingredient-name">{item.name}</h3>
                {item.concern_summary && <p className="small muted">{item.concern_summary}</p>}
                {item.evidence_url?.startsWith("https://") && (
                  <a className="small" href={item.evidence_url} target="_blank" rel="noreferrer">
                    {item.evidence_source || "View source"}
                  </a>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </ResultCard>
  );
}

function HealthierAlternatives({ alternatives }) {
  const products = getHealthierAlternatives(alternatives);
  return (
    <ResultCard id="healthier-alternatives-title" title="Healthier Alternatives" icon="sparkle"
      note={alternatives?.category ? alternatives.category.charAt(0).toUpperCase() + alternatives.category.slice(1) : null}>
      {products.length ? (
        <ul className="label-alternatives">
          {products.map(({ name, brand, image, advantages, tradeoffs, source, fromHistory, needsReview, allergenEvidenceIncomplete }, index) => (
            <li className="label-finding stack stack--xs" key={name + index}>
              {image && <img className="label-alternative-image" src={image} alt="" loading="lazy" />}
              <h3 className="small">{name}</h3>
              {brand && <p className="small muted">{brand}</p>}
              <ul className="label-result-rows">
                {advantages.slice(0, 3).map(({ label, direction, values, basis }) => (
                  <li key={label} className="small">
                    <strong className="label-advantage">{direction} {label.toLowerCase()}</strong>
                    <span className="muted num"> · {values} {basis}</span>
                  </li>
                ))}
              </ul>
              {tradeoffs.length > 0 && (
                <details className="label-more small">
                  <summary>Nutritional trade-offs</summary>
                  <ul className="label-result-rows">
                    {tradeoffs.map(({ label, direction, values, basis }) => (
                      <li key={label}>{direction} {label.toLowerCase()} · {values} {basis}</li>
                    ))}
                  </ul>
                </details>
              )}
              {needsReview && <p className="small muted">Review the package against your allergy and dietary preferences.</p>}
              {allergenEvidenceIncomplete && <p className="small muted">Allergen information for this reference label is incomplete.</p>}
              {fromHistory && <p className="small muted">From your reviewed scan history</p>}
              {source && <a className="small" href={source.source_url} target="_blank" rel="noreferrer">
                Label source · {source.source_name}
              </a>}
            </li>
          ))}
        </ul>
      ) : (
        <div className="stack stack--xs">
          <p className="small muted">{alternatives?.reason ?? "No comparable product labels are available."}</p>
          {alternatives?.general_guidance && <>
            <h3 className="small">General healthier choices</h3>
            <p className="small muted">{alternatives.general_guidance}</p>
          </>}
        </div>
      )}
    </ResultCard>
  );
}

export default function NutritionReport({ analysisResult, servingSize, extraction, resultSectionRef }) {
  const nutrition = analysisResult.nutrition_analysis ?? {};
  const basis = getNutritionBasis(nutrition.basis, servingSize);
  const personalized = analysisResult.food_intelligence?.personal_suitability?.assessments ?? [];
  const allergenChecks = personalized.filter(({ factor }) => /^(allergen:|condition:Celiac disease$)/.test(factor));
  const nutrientChecks = personalized.filter(({ factor }) => /^(condition:|nutrition_goal:)/.test(factor) &&
    factor !== "condition:PKU" && !allergenChecks.some((check) => check.factor === factor));
  const ingredientChecks = personalized.filter(({ factor }) => !allergenChecks.concat(nutrientChecks)
    .some((check) => check.factor === factor));
  return (
    <div className="stack label-report" ref={resultSectionRef} tabIndex={-1} aria-label="Label analysis results">
      <HealthScore score={nutrition.health_score} />
      <NutritionOverview nutrition={nutrition} basis={basis} extraction={extraction} product={analysisResult.product_overview} />
      <ExcessNutrients nutrition={nutrition} basis={basis} personalized={nutrientChecks} />
      <Allergens allergens={analysisResult.allergen_analysis} missingFields={analysisResult.limitations?.missing_fields}
        personalized={allergenChecks} />
      <FlaggedIngredients ingredients={analysisResult.ingredient_analysis} additives={analysisResult.additive_analysis}
        personalized={ingredientChecks} />
      <HealthierAlternatives alternatives={analysisResult.alternatives} />
    </div>
  );
}
