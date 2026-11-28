import Icon from "../../components/ui/Icon";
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

function HealthScore({ score, needsBasis, needsServing }) {
  const { score: value, coverage } = getHealthScore(score);
  const color = value >= 75 ? "var(--ok)" : value >= 45 ? "var(--warn)" : "var(--danger)";
  return (
    <section className="card card--pad-lg label-score" aria-labelledby="health-score-title">
      {value !== null && (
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
        {value === null && (
          <p className="small muted">
            {needsBasis ? "Confirm the nutrition basis in Edit Detected Values."
              : needsServing ? "Add the serving size shown on the label."
                : "Check the sugar, sodium and saturated fat values on the label."}
          </p>
        )}
        <p className="small muted">Prototype nutrient-based score, not an official health rating.</p>
      </div>
    </section>
  );
}

function NutritionOverview({ nutrition, basis }) {
  return (
    <ResultCard id="nutrition-overview-title" title="Nutrition Overview" icon="overview"
      note={[basis.label, basis.serving].filter(Boolean).join(" · ")}>
      <dl className="label-metrics">
        {nutritionMetrics.map((metric) => {
          const amount = getLabelAmount(nutrition.additional_nutrients?.[metric.name]);
          return (
            <div className={"label-metric label-metric--" + metric.color} key={metric.name}>
              <dt>{metric.label}</dt>
              <dd className="num">
                {amount ? amount.value : <span aria-label="Not detected">—</span>}
                <span className="label-metric__unit">{amount?.unit || metric.unit}</span>
              </dd>
            </div>
          );
        })}
      </dl>
    </ResultCard>
  );
}

function ExcessNutrients({ nutrition, basis }) {
  const rows = new Map((nutrition.excess_nutrients ?? []).map((row) => [row.nutrient, row]));
  return (
    <ResultCard id="excess-nutrients-title" title="Excess Nutrient Detection" icon="alert" note={basis.label}>
      <ul className="label-result-rows">
        {excessMetrics.map((metric) => {
          const row = rows.get(metric.name);
          const amount = getLabelAmount(row);
          const status = getExcessAssessment(row, nutrition.basis);
          return (
            <li className="label-nutrient-row" key={metric.name}>
              <span className="strong">{metric.label}</span>
              <span className="small muted num">{amount ? [amount.value, amount.unit].filter(Boolean).join(" ") : "—"}</span>
              <span className={"label-status label-status--" + status.tone}>{status.label}</span>
            </li>
          );
        })}
      </ul>
    </ResultCard>
  );
}

function Allergens({ allergens, missingFields }) {
  const { groups, incomplete } = getAllergenFindings(allergens, missingFields);
  const visible = groups.filter((group) => group.values.length);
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
      ) : (
        <p className="small muted">No allergens detected in the available label information.</p>
      )}
      {incomplete && <p className="small muted">Some label information is missing, so these findings may be incomplete.</p>}
    </ResultCard>
  );
}

function FlaggedIngredients({ ingredients, additives }) {
  const findings = getFlaggedIngredients(ingredients, additives);
  return (
    <ResultCard id="flagged-ingredients-title" title="Flagged Ingredients" icon="ingredients">
      {findings.length ? (
        <ul className="label-result-rows">
          {findings.map(({ name, level, explanation, evidence }) => (
            <li className="label-finding stack stack--xs" key={name}>
              <div className="row row--between">
                <h3 className="small">{name}</h3>
                {level && <span className="label-status label-status--warn">{level}</span>}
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
    </ResultCard>
  );
}

function HealthierAlternatives({ alternatives }) {
  const products = getHealthierAlternatives(alternatives);
  return (
    <ResultCard id="healthier-alternatives-title" title="Healthier Alternatives" icon="sparkle">
      {products.length ? (
        <ul className="label-alternatives">
          {products.map(({ name, brand, image, advantages, tradeoffs }, index) => {
            const best = advantages[0];
            return (
              <li className="label-finding stack stack--xs" key={name + index}>
                {image && <img className="label-alternative-image" src={image} alt="" loading="lazy" />}
                <h3 className="small">{name}</h3>
                {brand && <p className="small muted">{brand}</p>}
                <p className="strong small label-advantage">{best.direction} {best.label.toLowerCase()}</p>
                <p className="small muted num">{best.values} {best.basis}</p>
                {tradeoffs.length > 0 && (
                  <p className="small muted">Trade-off: {tradeoffs[0].direction.toLowerCase()} {tradeoffs[0].label.toLowerCase()} ({tradeoffs[0].values} {tradeoffs[0].basis}).</p>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="small muted">No comparable alternatives are available for this label yet.</p>
      )}
    </ResultCard>
  );
}

export default function NutritionReport({ analysisResult, servingSize, resultSectionRef }) {
  const nutrition = analysisResult.nutrition_analysis ?? {};
  const basis = getNutritionBasis(nutrition.basis, servingSize);
  return (
    <div className="stack label-report" ref={resultSectionRef} tabIndex={-1} aria-label="Label analysis results">
      <HealthScore score={nutrition.health_score} needsBasis={!nutrition.basis} needsServing={nutrition.basis === "per_serving" && !basis.serving} />
      <NutritionOverview nutrition={nutrition} basis={basis} />
      <ExcessNutrients nutrition={nutrition} basis={basis} />
      <Allergens allergens={analysisResult.allergen_analysis} missingFields={analysisResult.limitations?.missing_fields} />
      <FlaggedIngredients ingredients={analysisResult.ingredient_analysis} additives={analysisResult.additive_analysis} />
      <HealthierAlternatives alternatives={analysisResult.alternatives} />
    </div>
  );
}
