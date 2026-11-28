import {
  formatBasis,
  formatValue,
  nutrientLabels,
} from "./nutritionUtils";
import { getSectionStatus } from "./productAnalysisUtils";

function scoreColor(score) {
  if (score >= 75) return "var(--ok)";
  if (score >= 45) return "var(--warn)";
  return "var(--danger)";
}

function statusChipClass(nutrient) {
  if (nutrient.needs_review || typeof nutrient.status !== "string") return "chip";
  const normalized = nutrient.status.toLowerCase();
  if (normalized.includes("high") || normalized.includes("excess")) return "chip chip--danger";
  if (normalized.includes("moderate") || normalized.includes("caution")) return "chip chip--warn";
  if (normalized.includes("low") || normalized.includes("good") || normalized.includes("within")) {
    return "chip chip--brand";
  }
  return "chip";
}

export default function NutritionReport({
  analysisResult,
  resultSectionRef,
  expertMode,
}) {
  const nutrition = analysisResult.nutrition_analysis ?? analysisResult;
  const hasExcessNutrients = Array.isArray(nutrition.excess_nutrients);
  const scoreAvailable = nutrition.health_score?.status === "available";
  const scoreVal = scoreAvailable ? Number(nutrition.health_score.score) || 0 : 0;
  const radius = 46;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference - (Math.min(100, Math.max(0, scoreVal)) / 100) * circumference;

  return (
    <div
      ref={resultSectionRef}
      className="stack anim-rise"
      aria-live="polite"
      tabIndex="-1"
    >
      <section className="card card--pad-lg health-score-card stack" aria-labelledby="health-score-title">
        <div className="card__head">
          <div>
            <p className="eyebrow">Nutrient summary</p>
            <h3 id="health-score-title">Experimental LabelLens Health Score</h3>
          </div>
          <span className="chip chip--dot chip--brand" role="status">
            {scoreAvailable ? "Available" : getSectionStatus(nutrition.health_score)}
          </span>
        </div>

        <div className="health-score-ring-wrap">
          {scoreAvailable ? (
            <div
              className="health-score-ring"
              role="progressbar"
              aria-label="Experimental LabelLens Health Score"
              aria-valuemin="0"
              aria-valuemax="100"
              aria-valuenow={scoreVal}
              aria-valuetext={`${scoreVal} out of 100`}
            >
              <svg viewBox="0 0 112 112" aria-hidden="true">
                <circle
                  cx="56"
                  cy="56"
                  r={radius}
                  fill="none"
                  stroke="var(--surface-3)"
                  strokeWidth="9"
                />
                <circle
                  cx="56"
                  cy="56"
                  r={radius}
                  fill="none"
                  stroke={scoreColor(scoreVal)}
                  strokeWidth="9"
                  strokeLinecap="round"
                  strokeDasharray={circumference}
                  strokeDashoffset={dashOffset}
                  style={{ transition: "stroke-dashoffset var(--dur-lazy) var(--ease-out)" }}
                />
              </svg>
              <div className="health-score-ring__center">
                <span className="health-score-ring__val num">{scoreVal}</span>
                <span className="health-score-ring__max">/ 100</span>
              </div>
            </div>
          ) : (
            <div className="chip chip--warn">Score unavailable</div>
          )}

          <div className="grow stack stack--xs">
            <p className="small strong">
              {nutrition.health_score?.data_completeness?.text ??
                "Nutrient completeness unavailable"}
            </p>
            {scoreAvailable ? (
              <p className="small muted">{nutrition.health_score.explanation}</p>
            ) : (
              <p className="small muted" role="status">
                {nutrition.health_score?.explanation ??
                  "The backend did not return a health-score assessment."}
              </p>
            )}
            {scoreAvailable && (
              <div className="meter meter--thick" aria-hidden="true">
                <div
                  className="meter__fill"
                  style={{
                    width: `${scoreVal}%`,
                    background: scoreColor(scoreVal),
                  }}
                />
              </div>
            )}
          </div>
        </div>

        {expertMode && nutrition.health_score?.factors?.length > 0 && (
          <ul className="stack stack--xs small muted">
            {nutrition.health_score.factors.map((factor) => (
              <li key={factor.category}>• {factor.explanation}</li>
            ))}
          </ul>
        )}

        <p className="xsmall faint">
          Experimental LabelLens Health Score — not an official health grade or medical assessment.
          This prototype formula is not a validated measure of overall health. Ingredient flags are
          separate and do not affect this score.
        </p>
      </section>

      <section className="card card--pad-lg stack">
        <div className="card__head">
          <div>
            <h3>Excess Nutrient Detection</h3>
            <p className="small muted">
              Statuses compare label values with configurable LabelLens project references, not
              official health grades.
            </p>
          </div>
        </div>

        <div className="result-list">
          {hasExcessNutrients ? (
            nutrition.excess_nutrients.map((nutrient) => (
              <article className="result-row stack stack--xs" key={nutrient.nutrient}>
                <div className="result-row__head">
                  <div>
                    <span className="strong small">
                      {nutrientLabels[nutrient.nutrient] ?? nutrient.nutrient}
                    </span>
                    <span className="small muted num" style={{ marginLeft: "0.5rem" }}>
                      {formatValue(nutrient.value)}
                      {nutrient.value == null || !nutrient.unit ? "" : ` ${nutrient.unit}`}
                      {nutrient.basis ? ` · ${formatBasis(nutrient.basis)}` : ""}
                    </span>
                  </div>
                  <span className={statusChipClass(nutrient)}>
                    {nutrient.status ?? "Status not provided"}
                  </span>
                </div>

                {nutrient.equivalent_value != null && (
                  <p className="xsmall faint num">
                    Serving-size equivalent: {nutrient.equivalent_value} {nutrient.unit}{" "}
                    {formatBasis(nutrient.equivalent_basis)} · calculated, not separately listed on
                    the label
                  </p>
                )}

                <p className="small muted">{nutrient.explanation}</p>

                {expertMode && nutrient.threshold_explanation && (
                  <p className="xsmall faint">
                    <strong style={{ color: "var(--text)" }}>Project threshold:</strong>{" "}
                    {nutrient.threshold_explanation}
                  </p>
                )}

                {nutrient.needs_review && (
                  <p className="xsmall" style={{ color: "var(--warn)" }}>
                    Review the label value, unit, serving size, or basis.
                  </p>
                )}
              </article>
            ))
          ) : (
            <p className="small muted">
              Nutrient assessment details were not returned by the backend.
            </p>
          )}
        </div>

        {nutrition.note && <p className="xsmall faint">{nutrition.note}</p>}
      </section>
    </div>
  );
}
