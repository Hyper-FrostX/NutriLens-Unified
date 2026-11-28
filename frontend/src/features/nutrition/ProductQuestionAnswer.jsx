import { useState } from "react";

import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import { getAssistantModeLabel } from "./productAnalysisUtils";
import { requestProductAnswer } from "./productQuestionApi";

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
        Uses the configured server-side AI assistant when available, otherwise a deterministic
        product-data fallback. AI explanations are not verified facts and are limited to this report.
      </p>
      <p className="xsmall faint">
        When enabled by the server, your question and this report context (including any profile
        assessment) are sent to the configured AI provider. Avoid including personal information.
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
          <span className="chip chip--brand" role="status" style={{ width: "fit-content" }}>
            {getAssistantModeLabel(answer)}
          </span>
          {typeof answer.answer === "string" ? (
            <p className="small">{answer.answer}</p>
          ) : answer.answer != null ? (
            <pre className="evidence-pre">{JSON.stringify(answer.answer, null, 2)}</pre>
          ) : (
            <p className="small muted">The backend did not return an answer.</p>
          )}
          {answer.evidence != null && (
            <details className="disclosure">
              <summary>
                {answer.response_mode === "AI_GENERATED"
                  ? "Evidence paths supplied to the AI"
                  : "Evidence used"}
              </summary>
              <pre className="evidence-pre">{JSON.stringify(answer.evidence, null, 2)}</pre>
            </details>
          )}
          {answer.missing_information?.length > 0 && (
            <div className="stack stack--xs">
              <strong className="small">Information not available</strong>
              <ul className="xsmall muted">
                {answer.missing_information.map((item, index) => (
                  <li key={`${item}-${index}`}>• {item}</li>
                ))}
              </ul>
            </div>
          )}
          {answer.limitations != null ? (
            <div className="stack stack--xs">
              <strong className="small">Limitations</strong>
              {Array.isArray(answer.limitations) ? (
                <ul className="xsmall muted">
                  {answer.limitations.map((limitation, index) => (
                    <li key={index}>
                      • {typeof limitation === "string" ? limitation : JSON.stringify(limitation)}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="xsmall muted">
                  {typeof answer.limitations === "string"
                    ? answer.limitations
                    : JSON.stringify(answer.limitations)}
                </p>
              )}
            </div>
          ) : (
            <p className="xsmall faint">No separate limitations field was returned by the backend.</p>
          )}
        </div>
      )}
    </section>
  );
}
