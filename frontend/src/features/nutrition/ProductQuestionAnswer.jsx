import { useState } from "react";

import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import { excessMetrics, getAllergenFindings, getHealthierAlternatives, getHealthScore, getLabelAmount, getNutritionBasis } from "./labelResults.js";
import { requestProductAnswer } from "./productQuestionApi";

function AnswerEvidence({ intent, evidence }) {
  if (!evidence) return null;
  let rows = [];
  switch (intent) {
    case "allergens":
      rows = getAllergenFindings({
        declared: { label_text: evidence.declared_allergens, matches: evidence.declared_matches },
        may_contain: { label_text: evidence.may_contain, matches: evidence.may_contain_matches },
      }).groups.filter(({ values }) => values.length).map(({ title, values }) => title + " · " + values.join(", "));
      break;
    case "nutrition": {
      const { score } = getHealthScore(evidence.health_score);
      if (score !== null) rows.push("Health Score · " + score + " / 100");
      for (const nutrient of evidence.excess_nutrients ?? []) {
        const metric = excessMetrics.find(({ name }) => name === nutrient.nutrient);
        const amount = getLabelAmount(nutrient);
        if (metric && amount) {
          rows.push(metric.label + " · " + [amount.value, amount.unit].filter(Boolean).join(" ")
            + " · " + getNutritionBasis(nutrient.basis ?? evidence.basis).label);
        }
      }
      break;
    }
    case "additive_code":
      if (evidence.name) rows = [[evidence.name, evidence.function].filter(Boolean).join(" · ")];
      break;
    case "ingredient_explanation":
    case "ingredient_analysis":
      rows = (Array.isArray(evidence) ? evidence : evidence.ingredients ?? []).flatMap((item) => {
        const name = item.matched_name ?? item.original_label_text;
        return name ? [[name, item.explanation].filter(Boolean).join(" · ")] : [];
      });
      break;
    case "additives":
      rows = (evidence.matched_additives ?? []).flatMap(({ name, purpose }) =>
        name ? [[name, purpose].filter(Boolean).join(" · ")] : []);
      break;
    case "alternatives":
      rows = getHealthierAlternatives({ items: Array.isArray(evidence) ? evidence : [] }).map(
        ({ name, advantages: [best] }) => name + " · " + best.direction.toLowerCase() + " " + best.label.toLowerCase());
      break;
    case "limitations":
      rows = evidence.limitations ?? [];
      break;
  }
  const visible = [...new Set(rows)].slice(0, 6);
  return visible.length ? (
    <ul className="label-answer-evidence small">
      {visible.map((row) => <li key={row}>{row}</li>)}
    </ul>
  ) : null;
}

export default function ProductQuestionAnswer({
  apiBaseUrl,
  productContext,
  explanationLevel,
  accessToken,
  onAuthExpired,
}) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState(null);
  const [error, setError] = useState("");
  const [isAsking, setIsAsking] = useState(false);

  async function submitQuestion(event) {
    event.preventDefault();
    const trimmedQuestion = question.trim();
    if (!trimmedQuestion || isAsking) return;

    setError("");
    setAnswer(null);
    try {
      const responseData = await requestProductAnswer({
        apiBaseUrl,
        productContext: {
          question: trimmedQuestion,
          context: productContext,
        },
        explanationLevel,
        accessToken,
        onAuthExpired,
        onLoadingChange: setIsAsking,
      });
      setAnswer(responseData);
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  return (
    <section className="card card--pad-lg stack" aria-labelledby="product-qa-title">
      <div className="card__head">
        <div>
          <p className="eyebrow">Product Q&amp;A</p>
          <h3 id="product-qa-title">Ask about this product</h3>
        </div>
        <Icon name="sparkle" size={20} />
      </div>

      <p className="small muted">
        When AI is enabled, the provider receives your question and report, including any profile assessment.
      </p>

      <form className="stack stack--sm" onSubmit={submitQuestion} aria-busy={isAsking}>
        <label className="field" htmlFor="product-question">
          <span className="field__label">Your question</span>
          <textarea
            id="product-question"
            className="textarea"
            rows="3"
            maxLength="500"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="For example, what does the label say about added sugar?"
            required
          />
        </label>

        {error && (
          <div className="panel panel--danger" role="alert">
            <p className="small">{error}</p>
          </div>
        )}

        <Button type="submit" variant="primary" disabled={isAsking || !question.trim()}>
          {isAsking ? (
            <>
              <Spinner />
              <span>Asking…</span>
            </>
          ) : (
            <>
              <Icon name="sparkle" size={17} />
              <span>Ask about this label</span>
            </>
          )}
        </Button>
      </form>

      {answer && (
        <div className="panel stack stack--xs" aria-live="polite">
          <p className="small">
            {typeof answer.answer === "string" ? answer.answer : "No answer is available for this question."}
          </p>
          <AnswerEvidence intent={answer.intent} evidence={answer.evidence} />
          {answer.response_mode === "AI_GENERATED" && (
            <p className="xsmall muted">AI-generated explanation. Check it against the label.</p>
          )}
        </div>
      )}
    </section>
  );
}
