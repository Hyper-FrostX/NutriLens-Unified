function displayScore(score) {
  if (!score || score.score == null) return "Insufficient data";
  return `${score.score} / 100`;
}

function ScoreCard({ title, score, expertMode }) {
  if (!score) return null;
  const available = score.score != null;
  return (
    <article className="result-row stack stack--xs">
      <div className="result-row__head">
        <h4 className="card__title">{title}</h4>
        <div className="row row--tight">
          <strong className="num small" style={{ color: "var(--brand)" }}>
            {displayScore(score)}
          </strong>
          <span className={`chip ${available ? "chip--brand" : ""}`}>
            {score.status.replaceAll("_", " ")}
          </span>
        </div>
      </div>
      {available && (
        <div className="meter" aria-hidden="true">
          <div className="meter__fill" style={{ width: `${Math.min(100, Math.max(0, score.score))}%` }} />
        </div>
      )}
      <p className="small muted">{score.explanation}</p>
      {expertMode && (
        <details className="disclosure">
          <summary>Method and inputs ({score.version})</summary>
          <dl className="kv">
            <div>
              <dt className="kv__k">Formula</dt>
              <dd className="kv__v">{score.formula}</dd>
            </div>
            <div>
              <dt className="kv__k">Inputs</dt>
              <dd className="kv__v">
                <pre className="evidence-pre">{JSON.stringify(score.inputs, null, 2)}</pre>
              </dd>
            </div>
            {score.missing_inputs?.length > 0 && (
              <div>
                <dt className="kv__k">Missing inputs</dt>
                <dd className="kv__v">{score.missing_inputs.join(", ")}</dd>
              </div>
            )}
          </dl>
        </details>
      )}
    </article>
  );
}

export default function FoodIntelligenceSections({ intelligence, expertMode }) {
  if (!intelligence) return null;
  const scores = intelligence.scores?.scores ?? {};
  const nutrition = intelligence.nutrition;
  const suitability = intelligence.personal_suitability;
  const density = nutrition?.nutrient_density_per_100 ?? {};
  const perServing = nutrition?.per_serving ?? {};
  const observations = nutrition?.observations ?? [];

  return (
    <section className="card card--pad-lg stack" aria-labelledby="food-intelligence-title">
      <div className="card__head">
        <div>
          <p className="eyebrow">Food intelligence</p>
          <h3 id="food-intelligence-title">Multi-axis label indicators</h3>
        </div>
        <span className="chip">{intelligence.scores?.version ?? "Scores unavailable"}</span>
      </div>
      <p className="small muted">
        Project-defined indicators from the submitted label. They are not official grades, medical
        advice, or a product safety determination.
      </p>

      <div className="grid grid--auto">
        <ScoreCard title="Nutrition quality" score={scores.nutrition_quality} expertMode={expertMode} />
        <ScoreCard title="Protein quality index" score={scores.protein_quality} expertMode={expertMode} />
        <ScoreCard
          title="Ingredient transparency"
          score={scores.ingredient_transparency}
          expertMode={expertMode}
        />
        <ScoreCard
          title="Profile alignment"
          score={scores.personalized_suitability}
          expertMode={expertMode}
        />
      </div>

      <section className="result-row stack stack--xs" aria-labelledby="nutrition-density-title">
        <h4 id="nutrition-density-title" className="card__title">
          Nutrient density and observations
        </h4>
        {Object.keys(density).length ? (
          <dl className="kv">
            {Object.entries(density).map(([name, item]) => (
              <div key={name}>
                <dt className="kv__k">{name.replaceAll("_", " ")}</dt>
                <dd className="kv__v">
                  {item.value} {item.unit} {item.basis?.replaceAll("_", " ")}
                </dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="small muted">Comparable per-100 nutrient values were not available.</p>
        )}

        {Object.keys(perServing).length > 0 && (
          <>
            <h4 className="eyebrow" style={{ marginTop: "0.4rem" }}>
              Per serving
            </h4>
            <dl className="kv">
              {Object.entries(perServing).map(([name, item]) => (
                <div key={name}>
                  <dt className="kv__k">{name.replaceAll("_", " ")}</dt>
                  <dd className="kv__v">
                    {item.value} {item.unit}
                  </dd>
                </div>
              ))}
            </dl>
          </>
        )}

        {observations.length > 0 && (
          <ul className="stack stack--xs small muted">
            {observations.map((observation, index) => (
              <li key={`${observation.type}-${index}`}>• {observation.message}</li>
            ))}
          </ul>
        )}

        {nutrition?.ratios && Object.keys(nutrition.ratios).length > 0 && (
          <p className="small muted num">
            Derived ratios:{" "}
            {Object.entries(nutrition.ratios)
              .map(([name, value]) => `${name.replaceAll("_", " ")} ${value}`)
              .join("; ")}
            .
          </p>
        )}

        {expertMode && nutrition && (
          <details className="disclosure">
            <summary>Normalization and limitations ({nutrition.version})</summary>
            <div className="stack stack--xs small muted">
              <p>
                Reported basis: {nutrition.reported_basis ?? "not established"}; normalized basis:{" "}
                {nutrition.normalized_basis ?? "not established"}.
              </p>
              {Object.entries(nutrition.ratio_methods ?? {}).map(([name, method]) => (
                <p key={name}>
                  {name.replaceAll("_", " ")}: {method}.
                </p>
              ))}
              {nutrition.limitations?.map((limitation) => (
                <p key={limitation}>{limitation}</p>
              ))}
            </div>
          </details>
        )}
      </section>

      <section className="result-row stack stack--xs" aria-labelledby="profile-suitability-title">
        <div className="result-row__head">
          <h4 id="profile-suitability-title" className="card__title">
            Personalized suitability
          </h4>
          <span className="chip">{suitability?.status?.replaceAll("_", " ") ?? "Not evaluated"}</span>
        </div>
        <p className="small muted">{suitability?.explanation ?? "No profile assessment was returned."}</p>
        {suitability?.score_meaning && <p className="small muted">{suitability.score_meaning}</p>}
        {suitability?.assessments?.length > 0 ? (
          <ul className="stack stack--xs small muted">
            {suitability.assessments.map((item, index) => (
              <li key={`${item.factor}-${index}`}>
                <strong style={{ color: "var(--text)" }}>{item.factor.replaceAll("_", " ")}</strong>:{" "}
                {item.status.replaceAll("_", " ")} — {item.explanation}
              </li>
            ))}
          </ul>
        ) : (
          <p className="small faint">No profile preferences were available for evaluation.</p>
        )}
        {suitability?.goal_contributions &&
          Object.keys(suitability.goal_contributions).length > 0 && (
            <p className="small muted num">
              Per-serving contributions to configured daily goals:{" "}
              {Object.entries(suitability.goal_contributions)
                .map(([goal, item]) => `${goal.replaceAll("_", " ")} ${item.percent_of_user_target_per_serving}%`)
                .join("; ")}
              .
            </p>
          )}
      </section>
    </section>
  );
}
