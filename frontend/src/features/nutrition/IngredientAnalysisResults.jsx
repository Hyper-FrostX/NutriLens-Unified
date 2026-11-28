export default function IngredientAnalysisResults({ evidenceConcerns }) {
  return (
    <section className="card card--pad-lg stack" aria-labelledby="ingredient-analysis-title">
      <div className="card__head">
        <h3 id="ingredient-analysis-title">Ingredient / additive analysis</h3>
        <span className="chip">
          {evidenceConcerns.length} evidence-based{" "}
          {evidenceConcerns.length === 1 ? "concern" : "concerns"}
        </span>
      </div>

      {evidenceConcerns.length > 0 ? (
        <ul className="result-list">
          {evidenceConcerns.map((item, index) => (
            <li className="result-row stack stack--xs" key={`${item.ingredient}-${index}`}>
              <div className="result-row__head">
                <strong>{item.matched_name ?? item.ingredient}</strong>
                <span
                  className={`chip ${
                    String(item.concern_level || "").toLowerCase().includes("high")
                      ? "chip--danger"
                      : String(item.concern_level || "").toLowerCase().includes("moderate")
                        ? "chip--warn"
                        : "chip--brand"
                  }`}
                >
                  {item.concern_level}
                </span>
              </div>
              {item.matched_name && item.matched_name !== item.ingredient && (
                <p className="xsmall faint">Label text: {item.ingredient}</p>
              )}
              <p className="small muted">{item.explanation}</p>
              {item.evidence_source && (
                <p className="xsmall faint">
                  Source:{" "}
                  {item.source_url ? (
                    <a href={item.source_url} target="_blank" rel="noreferrer">
                      {item.evidence_source}
                    </a>
                  ) : (
                    item.evidence_source
                  )}
                </p>
              )}
              {item.evidence_context && (
                <p className="xsmall faint">Evidence context: {item.evidence_context}</p>
              )}
              {item.needs_review && (
                <p className="xsmall" style={{ color: "var(--warn)" }}>
                  Review this ingredient text; the match is uncertain.
                </p>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <div className="stack stack--xs">
          <p className="small muted">
            No evidence-based ingredient concerns identified from the ingredients we could assess.
          </p>
          <p className="xsmall faint">
            This does not guarantee that the product is risk-free. Some ingredients may be
            unassessed or have insufficient evidence in the current knowledge base.
          </p>
        </div>
      )}
    </section>
  );
}
