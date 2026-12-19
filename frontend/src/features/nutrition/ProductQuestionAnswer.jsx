import { useState } from "react";

import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import { excessMetrics, getAllergenFindings, getHealthierAlternatives, getHealthScore, getLabelAmount, getNutritionBasis } from "./labelResults.js";
import { requestProductAnswer } from "./productQuestionApi";
import { formatAmount } from "./reportPresentation.js";

const defaultSuggestions = [
  "What allergens are listed?",
  "What does the label say about added sugar?",
  "Which ingredients were flagged?",
];

function AnswerEvidence({ intent, evidence }) {
  if (!evidence) return null;
  let rows = [];
  switch (intent) {
    case "allergens":
      rows = getAllergenFindings({
        declared: { label_text: evidence.declared_allergens, matches: evidence.declared_matches },
        ingredient_matches: evidence.ingredient_matches,
        may_contain: { label_text: evidence.may_contain, matches: evidence.may_contain_matches },
        cross_contact: { label_text: evidence.cross_contact, matches: evidence.cross_contact_matches },
      }).groups.filter(({ values }) => values.length).map(({ title, values }) => title + " · " + values.join(", "));
      break;
    case "nutrition": {
      if (evidence.requested_nutrient) break;
      const { score } = getHealthScore(evidence.health_score);
      const interval = evidence.health_score?.coverage === "partial" && evidence.health_score.score_interval;
      if (interval) rows.push("Partial Health Score · " + interval.min + "–" + interval.max + " / 100");
      else if (score !== null) rows.push("Health Score · " + score + " / 100");
      for (const nutrient of evidence.excess_nutrients ?? []) {
        const metric = excessMetrics.find(({ name }) => name === nutrient.nutrient);
        const amount = getLabelAmount(nutrient);
        if (metric && amount) {
          rows.push(metric.label + " · " + formatAmount(amount.value, amount.unit)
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
  localOnly = false,
  resultMode = false,
  suggestions = defaultSuggestions,
  disabled = false,
  portions,
  currentPortion,
}) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState(null);
  const [submittedQuestion, setSubmittedQuestion] = useState("");
  const [error, setError] = useState("");
  const [isAsking, setIsAsking] = useState(false);
  const [allowExternal, setAllowExternal] = useState(false);
  const personalized = Boolean(productContext?.food_intelligence?.personal_suitability?.profile_configured);

  async function submitQuestion(event) {
    event.preventDefault();
    const trimmedQuestion = question.trim();
    if (!trimmedQuestion || isAsking || disabled) return;

    const previousNutrient = answer?.evidence?.requested_nutrient;
    const displayedNutrition = portions && Object.fromEntries([
      ...portions, ...(currentPortion?.key === "custom" ? [currentPortion] : []),
    ].map(({ key, amounts }) => [key, Object.fromEntries(Object.entries(amounts).flatMap(([name, entry]) => {
      const amount = getLabelAmount(entry);
      return amount?.unit && !entry.qualifier ? [[name, amount]] : [];
    }))]));
    setError("");
    setSubmittedQuestion(trimmedQuestion);
    setAllowExternal(false);
    try {
      const responseData = await requestProductAnswer({
        apiBaseUrl,
        productContext: {
          question: trimmedQuestion,
          context: { ...productContext, previous_nutrient: previousNutrient,
            displayed_nutrition: displayedNutrition, displayed_portion: currentPortion?.key },
        },
        explanationLevel,
        accessToken,
        allowExternal: !localOnly && !personalized && allowExternal,
        onAuthExpired,
        onLoadingChange: setIsAsking,
      });
      setAnswer(responseData);
      setQuestion((current) => current.trim() === trimmedQuestion ? "" : current);
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  return (
    <section className={resultMode ? "lr-panel stack label-chat lr-chat" : "card card--pad-lg stack label-chat"} aria-labelledby="product-qa-title">
      <div className="card__head">
        {resultMode ? <h2 className="lr-section-title" id="product-qa-title"><Icon name="message" size={20} />Still curious?</h2>
          : <><h3 id="product-qa-title">Ask about this product</h3><Icon name="sparkle" size={20} /></>}
      </div>

      {!resultMode && <p className="small muted">
        {localOnly ? "Answers use your current label report and preferences on the LabelLens server."
          : "Answers use your current label report and run locally by default."}
      </p>}

      <div className="stack stack--sm" aria-live="polite">
        {submittedQuestion && <p className="label-chat-message label-chat-message--user small">{submittedQuestion}</p>}
        {isAsking && <p className="label-chat-message label-chat-message--answer small"><Spinner /> Checking the label report…</p>}
        {answer && !isAsking && !error && (
          <div className="label-chat-message label-chat-message--answer stack stack--xs">
            <p className="small">
              {typeof answer.answer === "string" ? answer.answer : "No answer is available for this question."}
            </p>
            <AnswerEvidence intent={answer.intent} evidence={answer.evidence} />
            {answer.response_mode === "AI_GENERATED" && (
              <p className="xsmall muted">AI-generated explanation. Check it against the label.</p>
            )}
          </div>
        )}
      </div>

      <form className="stack stack--sm" onSubmit={submitQuestion} aria-busy={isAsking}>
        <div className="row label-chat-suggestions">
          {suggestions.map((suggestion) => (
            <Button key={suggestion} type="button" variant="outline" size="sm" disabled={isAsking || disabled}
              onClick={() => setQuestion(suggestion)}>{suggestion}</Button>
          ))}
        </div>
        <label className="field" htmlFor="product-question">
          <span className={resultMode ? "sr-only" : "field__label"}>Your question</span>
          <textarea
            id="product-question"
            className="textarea"
            rows={resultMode ? "2" : "3"}
            disabled={disabled}
            maxLength="500"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder={resultMode ? "Ask about this product…" : "For example, what does the label say about added sugar?"}
            required
          />
        </label>
        {!localOnly && !personalized && <label className="small">
          <input type="checkbox" checked={allowExternal} disabled={isAsking}
            onChange={(event) => setAllowExternal(event.target.checked)} />
          {" Allow the configured AI provider to receive this question and report summary."}
        </label>}

        {error && (
          <div className="panel panel--danger" role="alert">
            <p className="small">{error}</p>
          </div>
        )}

        <Button type="submit" variant="primary" disabled={isAsking || disabled || !question.trim()}>
          {isAsking ? (
            <>
              <Spinner />
              <span>Asking…</span>
            </>
          ) : (
            <>
              <Icon name="send" size={17} />
              <span>Send question</span>
            </>
          )}
        </Button>
      </form>

    </section>
  );
}
