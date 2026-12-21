import { useLayoutEffect, useMemo, useRef, useState } from "react";

import Icon from "../../components/ui/Icon";
import { excessMetrics, getAllergenFindings, getHealthierAlternatives, getHealthScore, getLabelAmount, getNutritionBasis } from "./labelResults.js";
import { requestProductAnswer } from "./productQuestionApi";
import { formatAmount } from "./reportPresentation.js";
import { parseAssistantAnswer, parseAssistantInline } from "./productAssistantFormatting.js";

const defaultSuggestions = [
  "How much sugar is on the label?",
  "Which allergens are listed?",
  "How was the Health Score calculated?",
];

function normalizeQuestion(value) {
  return String(value ?? "").trim().replace(/\s+/g, " ").toLocaleLowerCase();
}

function safeErrorMessage(error) {
  const message = String(error?.message ?? "").toLocaleLowerCase();
  if (message.includes("session expired")) return "Your session expired. Sign in again to continue.";
  if (message.includes("not available on this backend")) {
    return "Questions are not available for this report yet. Your scan is still here.";
  }
  if (/429|rate limit|too many requests/.test(message)) {
    return "A few questions were sent quickly. Wait a moment, then try again.";
  }
  if (/timeout|timed out/.test(message)) return "That answer took longer than expected. Try again.";
  if (/network|connect|fetch|unreadable answer/.test(message)) {
    return "I could not connect to the answer service. Check your connection and retry.";
  }
  return "I could not load that answer. Try again.";
}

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
    <details className="label-chat__evidence">
      <summary>Evidence from this scan</summary>
      <ul>
        {visible.map((row) => <li key={row}>{row}</li>)}
      </ul>
    </details>
  ) : null;
}

function InlineAnswerText({ text }) {
  const tokens = parseAssistantInline(text);
  return tokens.map((token, index) => {
    if (token.type === "strong") return <strong key={index}>{token.text}</strong>;
    if (token.type === "emphasis") return <em key={index}>{token.text}</em>;
    if (token.type === "code") return <code key={index}>{token.text}</code>;
    return <span key={index}>{token.text}</span>;
  });
}

function AssistantAnswerText({ text }) {
  const blocks = parseAssistantAnswer(text);
  return <div className="label-chat__answer-text">
    {blocks.map((block, index) => {
      if (block.type === "list") {
        const List = block.ordered ? "ol" : "ul";
        return <List key={index}>
          {block.items.map((item, itemIndex) => <li key={itemIndex}><InlineAnswerText text={item} /></li>)}
        </List>;
      }
      return <p key={index}><InlineAnswerText text={block.text} /></p>;
    })}
  </div>;
}

function Message({ message, onRetry }) {
  return <div className="label-chat__turn" data-message-id={message.id}>
    <div className="label-chat__user-message" aria-label="Your message">
      <p>{message.question}</p>
    </div>
    {message.status === "sending" ? (
      <div className="label-chat__assistant-message label-chat__assistant-message--loading" role="status" aria-label="LabelLens Assistant is checking this scan">
        <span className="label-chat__mini-mark" aria-hidden="true"><Icon name="message" size={16} /></span>
        <span className="label-chat__loading-copy">Checking this scan</span>
        <span className="label-chat__typing" aria-hidden="true"><i /><i /><i /></span>
      </div>
    ) : message.status === "error" ? (
      <div className="label-chat__assistant-message label-chat__assistant-message--error" role="group" aria-label="LabelLens Assistant could not answer">
        <span className="label-chat__mini-mark" aria-hidden="true"><Icon name="message" size={16} /></span>
        <div className="label-chat__answer-content">
          <p className="label-chat__error-copy" role="alert">{message.error}</p>
          <button className="label-chat__retry" type="button" onClick={() => onRetry(message.id)}>
            <Icon name="refresh" size={15} /> Try again
          </button>
        </div>
      </div>
    ) : (
      <div className="label-chat__assistant-message" aria-label="LabelLens Assistant's answer">
        <span className="label-chat__mini-mark" aria-hidden="true"><Icon name="message" size={16} /></span>
        <div className="label-chat__answer-content">
          <AssistantAnswerText text={message.answer?.answer} />
          <AnswerEvidence intent={message.answer?.intent} evidence={message.answer?.evidence} />
          {message.answer?.response_mode === "AI_GENERATED" && (
            <p className="label-chat__answer-note">AI-generated explanation. Check it against the label.</p>
          )}
        </div>
      </div>
    )}
  </div>;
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
  productPhotoUrl,
}) {
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [isAsking, setIsAsking] = useState(false);
  const [allowExternal, setAllowExternal] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [showLatest, setShowLatest] = useState(false);
  const [viewportHeight, setViewportHeight] = useState(0);
  const personalized = Boolean(productContext?.food_intelligence?.personal_suitability?.profile_configured);
  const dialogRef = useRef(null);
  const messageListRef = useRef(null);
  const composerRef = useRef(null);
  const returnFocusRef = useRef(null);
  const conversationScrollRef = useRef(0);
  const requestActiveRef = useRef(false);
  const nextIdRef = useRef(0);
  const followBottomRef = useRef(true);
  const previousOverflowRef = useRef(null);
  const product = productContext?.product ?? {};
  const productName = product.name || productContext?.product_name || "Your scanned product";
  const productBrand = product.brand || productContext?.brand || "";
  const usedQuestions = useMemo(() => new Set(messages.map(({ question: sent }) => normalizeQuestion(sent))), [messages]);
  const visibleSuggestions = (Array.isArray(suggestions) ? suggestions : defaultSuggestions)
    .filter((item) => typeof item === "string" && item.trim() && !usedQuestions.has(normalizeQuestion(item)))
    .slice(0, 4);

  function scrollToLatest(behavior = "smooth") {
    const list = messageListRef.current;
    if (!list) return;
    list.scrollTo({ top: list.scrollHeight, behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : behavior });
    followBottomRef.current = true;
    setShowLatest(false);
  }

  useLayoutEffect(() => {
    const list = messageListRef.current;
    if (!list || !followBottomRef.current) return;
    list.scrollTop = list.scrollHeight;
    setShowLatest(false);
  }, [messages]);

  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    const messageList = messageListRef.current;
    const returnFocus = returnFocusRef.current;
    if (!dialog) return undefined;
    if (!expanded) {
      if (dialog.matches(":modal")) {
        dialog.close();
        dialog.setAttribute("open", "");
      }
      return undefined;
    }

    if (dialog.open && !dialog.matches(":modal")) dialog.close();
    if (!dialog.open) dialog.showModal();
    previousOverflowRef.current = document.documentElement.style.overflow;
    document.documentElement.style.overflow = "hidden";
    const updateViewport = () => setViewportHeight(window.visualViewport?.height || window.innerHeight);
    updateViewport();
    window.visualViewport?.addEventListener("resize", updateViewport);
    if (messageList) messageList.scrollTop = conversationScrollRef.current;
    dialog.querySelector("[data-chat-collapse]")?.focus();
    return () => {
      window.visualViewport?.removeEventListener("resize", updateViewport);
      document.documentElement.style.overflow = previousOverflowRef.current ?? "";
      previousOverflowRef.current = null;
      if (dialog.matches(":modal")) {
        dialog.close();
        dialog.setAttribute("open", "");
      }
      requestAnimationFrame(() => {
        if (messageList) messageList.scrollTop = conversationScrollRef.current;
      });
      returnFocus?.focus();
      returnFocusRef.current = null;
    };
  }, [expanded]);

  useLayoutEffect(() => {
    const textarea = composerRef.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    const style = getComputedStyle(textarea);
    const lineHeight = Number.parseFloat(style.lineHeight) || 24;
    const maxHeight = lineHeight * 6 + Number.parseFloat(style.paddingTop) + Number.parseFloat(style.paddingBottom);
    textarea.style.height = Math.min(textarea.scrollHeight, maxHeight) + "px";
    textarea.style.overflowY = textarea.scrollHeight > maxHeight ? "auto" : "hidden";
  }, [question]);

  async function getAnswer(messageId, questionText) {
    if (requestActiveRef.current) return;
    requestActiveRef.current = true;
    followBottomRef.current = true;
    setIsAsking(true);
    setMessages((previous) => previous.map((message) => message.id === messageId
      ? { ...message, status: "sending", error: null } : message));
    const messageIndex = messages.findIndex((message) => message.id === messageId);
    const previousNutrient = messages.slice(0, Math.max(0, messageIndex)).reverse()
      .find((message) => message.answer?.evidence?.requested_nutrient)?.answer?.evidence?.requested_nutrient;
    const displayedNutrition = portions && Object.fromEntries([
      ...portions, ...(currentPortion?.key === "custom" ? [currentPortion] : []),
    ].map(({ key, amounts }) => [key, Object.fromEntries(Object.entries(amounts).flatMap(([name, entry]) => {
      const amount = getLabelAmount(entry);
      return amount?.unit && !entry.qualifier ? [[name, amount]] : [];
    }))]));
    try {
      const responseData = await requestProductAnswer({
        apiBaseUrl,
        productContext: {
          question: questionText,
          context: { ...productContext, previous_nutrient: previousNutrient,
            displayed_nutrition: displayedNutrition, displayed_portion: currentPortion?.key },
        },
        explanationLevel,
        accessToken,
        allowExternal: !localOnly && !personalized && allowExternal,
        onAuthExpired,
      });
      setMessages((previous) => previous.map((message) => message.id === messageId
        ? { ...message, status: "answered", answer: responseData, error: null } : message));
    } catch (requestError) {
      setMessages((previous) => previous.map((message) => message.id === messageId
        ? { ...message, status: "error", error: safeErrorMessage(requestError) } : message));
    } finally {
      requestActiveRef.current = false;
      setIsAsking(false);
    }
  }

  function submitQuestion(event) {
    event.preventDefault();
    const trimmedQuestion = question.trim();
    if (!trimmedQuestion || requestActiveRef.current || disabled) return;
    const id = ++nextIdRef.current;
    setMessages((previous) => [...previous, { id, question: trimmedQuestion, status: "sending" }]);
    setQuestion("");
    setAllowExternal(false);
    void getAnswer(id, trimmedQuestion);
  }

  function retryQuestion(messageId) {
    const failed = messages.find((message) => message.id === messageId);
    if (failed && !requestActiveRef.current) void getAnswer(messageId, failed.question);
  }

  function openExpanded() {
    conversationScrollRef.current = messageListRef.current?.scrollTop ?? 0;
    returnFocusRef.current = dialogRef.current?.querySelector('[aria-label="Expand conversation"]') ?? document.activeElement;
    setExpanded(true);
  }

  function closeExpanded() {
    conversationScrollRef.current = messageListRef.current?.scrollTop ?? conversationScrollRef.current;
    setExpanded(false);
  }

  function onComposerKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  function onMessageScroll(event) {
    const element = event.currentTarget;
    const isAtBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 90;
    followBottomRef.current = isAtBottom;
    setShowLatest(!isAtBottom && messages.length > 1);
  }

  function chooseSuggestion(suggestion) {
    setQuestion(suggestion);
    composerRef.current?.focus();
  }

  return (
    <dialog
      ref={dialogRef}
      open
      className={`lr-panel lr-chat label-chat${resultMode ? " label-chat--report" : ""}${expanded ? " label-chat--expanded" : ""}`}
      aria-labelledby="product-qa-title"
      aria-modal={expanded ? "true" : undefined}
      style={expanded && viewportHeight ? { "--assistant-viewport-height": `${viewportHeight}px` } : undefined}
      onCancel={(event) => { event.preventDefault(); closeExpanded(); }}
      onClick={(event) => { if (expanded && event.target === event.currentTarget) closeExpanded(); }}
    >
      <div className="label-chat__surface">
        <header className="label-chat__header">
          <span className="label-chat__mark" aria-hidden="true"><Icon name="message" size={21} /></span>
          <div className="label-chat__identity">
            <h2 id="product-qa-title">LabelLens Assistant</h2>
            <p className="label-chat__product-context">
              {productPhotoUrl && <img src={productPhotoUrl} alt="" className="label-chat__product-thumb" />}
              <span className="label-chat__product-copy">
                {productBrand && <span className="label-chat__brand">{productBrand}</span>}
                <span className="label-chat__product-name">Discussing {productName}</span>
              </span>
            </p>
          </div>
          {expanded ? (
            <button className="label-chat__icon-button" type="button" aria-label="Collapse conversation" title="Return to report"
              data-chat-collapse onClick={closeExpanded}><Icon name="collapse" size={19} /></button>
          ) : (
            <button className="label-chat__icon-button" type="button" aria-label="Expand conversation"
              title="Focus on conversation" onClick={openExpanded}><Icon name="expand" size={19} /></button>
          )}
        </header>

        <div className="label-chat__body">
          {messages.length === 0 ? (
            <div className="label-chat__empty">
              <p className="label-chat__eyebrow">A clearer look at your label</p>
              <h3>Ask about your scan</h3>
              <p className="label-chat__intro-copy">
                Ask about ingredients, nutrition or your preferences.
              </p>
              {visibleSuggestions.length > 0 && <div className="label-chat__suggestions" aria-label="Suggested questions">
                {visibleSuggestions.map((suggestion) => <button key={suggestion} type="button" className="label-chat__suggestion"
                  disabled={disabled || isAsking} onClick={() => chooseSuggestion(suggestion)}>{suggestion}</button>)}
              </div>}
            </div>
          ) : (
            <>
              <div className="label-chat__messages" ref={messageListRef} role="log" aria-label="Conversation with LabelLens Assistant"
                aria-live="polite" aria-relevant="additions text" onScroll={onMessageScroll}>
                {messages.map((message) => <Message key={message.id} message={message} onRetry={retryQuestion} />)}
                <div className="label-chat__bottom-anchor" aria-hidden="true" />
              </div>
              {showLatest && <button className="label-chat__latest" type="button" onClick={() => scrollToLatest()}
                aria-label="Scroll to latest message"><Icon name="arrowDown" size={16} /> Latest message</button>}
            </>
          )}
          {disabled && <p className="label-chat__disabled-note" role="status">Update your preferences before asking another question.</p>}
        </div>

        <div className="label-chat__composer-area">
          {messages.length > 0 && visibleSuggestions.length > 0 && <div className="label-chat__suggestions label-chat__suggestions--inline"
            aria-label="Suggested questions">
            {visibleSuggestions.map((suggestion) => <button key={suggestion} type="button" className="label-chat__suggestion"
              disabled={disabled || isAsking} onClick={() => chooseSuggestion(suggestion)}>{suggestion}</button>)}
          </div>}
          {!localOnly && !personalized && <label className="label-chat__privacy">
            <input type="checkbox" checked={allowExternal} disabled={isAsking || disabled}
              onChange={(event) => setAllowExternal(event.target.checked)} />
            Allow the configured AI provider to receive this question and report summary
          </label>}
          <form className="label-chat__composer" onSubmit={submitQuestion} aria-busy={isAsking}>
            <label className="sr-only" htmlFor="product-question">Ask LabelLens about this product</label>
            <textarea
              id="product-question"
              ref={composerRef}
              rows="1"
              maxLength="500"
              disabled={disabled || isAsking}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={onComposerKeyDown}
              placeholder="Ask about this product…"
              aria-describedby="product-question-hint"
            />
            <span id="product-question-hint" className="sr-only">Press Enter to send. Press Shift and Enter for a new line. Maximum 500 characters.</span>
            <button className="label-chat__send" type="submit" disabled={disabled || isAsking || !question.trim()}
              aria-label="Send question" title="Send question">
              {isAsking ? <span className="label-chat__send-loader" aria-hidden="true" /> : <Icon name="send" size={18} />}
              <span className="sr-only">Send question</span>
            </button>
          </form>
        </div>
      </div>
    </dialog>
  );
}
