import { useEffect, useState } from "react";
import Spinner from "./ui/Spinner";
import Icon from "./ui/Icon";
import Button from "./ui/Button";

export default function KnowledgeBaseExplorer({ apiBaseUrl }) {
  const [additives, setAdditives] = useState([]);
  const [filterLevel, setFilterLevel] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    async function fetchKnowledgeBase() {
      setIsLoading(true);
      setError("");
      try {
        let url = `${apiBaseUrl}/additives/knowledge-base`;
        const params = new URLSearchParams();
        if (filterLevel !== "all") {
          params.append("concern_level", filterLevel);
        }
        if (searchQuery.trim()) {
          params.append("query", searchQuery.trim());
        }
        if (params.toString()) {
          url += `?${params.toString()}`;
        }

        const response = await fetch(url);
        if (!response.ok) {
          throw new Error(`Failed to load knowledge base (HTTP ${response.status})`);
        }
        const data = await response.json();
        setAdditives(data.additives || []);
      } catch (err) {
        setError(err.message);
      } finally {
        setIsLoading(false);
      }
    }

    fetchKnowledgeBase();
  }, [apiBaseUrl, filterLevel, searchQuery]);

  return (
    <div className="stack stack--lg anim-rise">
      <div className="card card--pad-lg stack">
        <div className="card__head">
          <div>
            <p className="eyebrow">Curated encyclopedia</p>
            <h2 style={{ fontSize: "var(--step-2)" }}>
              Food Additive &amp; Ingredient Knowledge Base
            </h2>
          </div>
          <span className="chip chip--brand num">{additives.length} Entries</span>
        </div>

        <p className="small muted">
          Browse catalog matches with explicit source-verification status. Unverified legacy claims
          are withheld; verified regulatory or scientific facts are jurisdiction- and
          context-specific and do not determine product exposure or safety.
        </p>

        <div className="row row--between">
          <div className="row" role="group" aria-label="Filter by verification status">
            <button
              type="button"
              className="chip chip--select"
              aria-pressed={filterLevel === "all"}
              onClick={() => setFilterLevel("all")}
            >
              All Additives
            </button>
            <button
              type="button"
              className="chip chip--select"
              aria-pressed={filterLevel === "review_required"}
              onClick={() => setFilterLevel("review_required")}
            >
              Review Required
            </button>
            <button
              type="button"
              className="chip chip--select"
              aria-pressed={filterLevel === "informational"}
              onClick={() => setFilterLevel("informational")}
            >
              Verified Information
            </button>
          </div>

          <div className="row row--tight grow" style={{ maxWidth: 420 }}>
            <input
              type="text"
              className="input"
              placeholder="Search name, E-number, or purpose (e.g. E171)..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              aria-label="Search food additives knowledge base"
            />
            {searchQuery && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setSearchQuery("")}
                aria-label="Clear search"
              >
                <Icon name="close" size={14} />
              </Button>
            )}
          </div>
        </div>
      </div>

      {error && (
        <div className="panel panel--danger" role="alert">
          <p className="small">{error}</p>
        </div>
      )}

      {isLoading ? (
        <div className="empty">
          <Spinner />
          <p className="small muted">Loading curated knowledge base…</p>
        </div>
      ) : additives.length === 0 ? (
        <div className="empty">
          <div className="empty__icon">
            <Icon name="book" size={26} />
          </div>
          <p className="empty__title">No additives match your search</p>
          <p className="empty__text">No additives match your current filters or search query.</p>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setFilterLevel("all");
              setSearchQuery("");
            }}
          >
            Reset Filters
          </Button>
        </div>
      ) : (
        <div className="kb-grid stagger">
          {additives.map((item) => {
            const isReview = item.verification_status === "REVIEW_REQUIRED";
            const levelText = isReview
              ? "Review required"
              : item.verification_status === "PROVISIONAL"
                ? "Provisional"
                : "Verified facts";

            return (
              <article className="card stack stack--sm" key={item.id}>
                <div className="card__head">
                  <div className="row row--tight">
                    <h3 className="card__title">{item.name}</h3>
                    {item.e_number && <span className="chip">{item.e_number}</span>}
                  </div>
                  <span className={`chip ${isReview ? "chip--warn" : "chip--brand"}`}>
                    {levelText}
                  </span>
                </div>

                <div className="stack stack--xs small muted">
                  <div>
                    <span className="eyebrow">Functional purpose</span>
                    <p>{item.purpose}</p>
                  </div>
                  <div>
                    <span className="eyebrow">Evidence &amp; limitations</span>
                    <p>{item.concern_summary}</p>
                  </div>
                  <div>
                    <span className="eyebrow">Regulatory reference</span>
                    <p>{item.regulatory_status}</p>
                  </div>
                </div>

                <div className="panel panel--info">
                  <p className="xsmall muted">{item.recommendation}</p>
                </div>

                <div className="xsmall faint" style={{ marginTop: "auto" }}>
                  Source: {item.evidence_source}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
