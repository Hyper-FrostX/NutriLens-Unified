import { useEffect, useId, useMemo, useRef, useState } from "react";
import Icon from "../../components/ui/Icon";
import LabelPhotoPreview from "./LabelPhotoPreview";
import { scoreVerdict } from "./scoreVerdict.js";
import {
  basisLabel, buildReportPresentation, displayPortionFindings, displayPortionWatch, displayUnit,
  formatAmount, formatNumber, formatPercent, groupPersonalFindings, inlineBasis, printedAmount, selectNutritionPortion,
} from "./reportPresentation.js";
import { LabelDetails, IngredientOverview, ScoreDetails } from "./ReportEvidence";
import "../../styles/post-scan.css";

function SectionTitle({ icon, id, children }) {
  return <h2 className="lr-section-title" id={id}><Icon name={icon} size={20} />{children}</h2>;
}

function ProductHeader({ product, photo, scanMode, busy, onEdit, onPhotos }) {
  const menu = useRef(null);
  const [imageFailed, setImageFailed] = useState(false);
  const [catalogState, setCatalogState] = useState({ barcode: null, status: "idle", product: null });
  useEffect(() => {
    const barcode = product.barcode;
    if (!barcode) return undefined;
    const controller = new AbortController();
    fetch(`/api/label/catalog/barcode/${encodeURIComponent(barcode)}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("Catalog lookup unavailable");
        return response.json();
      })
      .then((result) => setCatalogState({ barcode, status: result.product ? "available" : "empty", product: result.product }))
      .catch((error) => { if (error.name !== "AbortError") setCatalogState({ barcode, status: "unavailable", product: null }); });
    return () => controller.abort();
  }, [product.barcode]);
  const catalogStatus = catalogState.barcode === product.barcode ? catalogState.status : product.barcode ? "loading" : "idle";
  const catalogProduct = catalogState.barcode === product.barcode ? catalogState.product : null;
  return (
    <header className="lr-product label-result-header">
      <div className="lr-product-image">
        {photo && !imageFailed ? <LabelPhotoPreview photo={photo} alt="Uploaded package photo" cropped={false}
          onError={() => setImageFailed(true)} /> : <Icon name="package" size={28} />}
      </div>
      <div className="lr-product-name">
        {product.brand && <p className="lr-brand">{product.brand}</p>}
        <h1>{product.name}</h1>
        {(product.category || product.quantity) && <p className="lr-product-meta">{[product.category, product.quantity].filter(Boolean).join(" · ")}</p>}
        {product.catalogMatch && <p className="lr-product-meta">
          Possible catalog match: <strong>{product.catalogMatch.name}</strong>
          {product.catalogMatch.brand && ` · ${product.catalogMatch.brand}`}
          {" · verify the package variant"}
          {/^https:\/\//i.test(product.catalogMatch.sourceUrl ?? "") && <>
            {" · "}<a href={product.catalogMatch.sourceUrl} target="_blank" rel="noreferrer">Verified source</a>
          </>}
        </p>}
        {catalogStatus === "loading" && <p className="lr-product-meta" role="status">Checking optional product catalog…</p>}
        {catalogStatus === "unavailable" && <p className="lr-product-meta">Product catalog unavailable. Package analysis is unaffected.</p>}
        {catalogStatus === "empty" && <p className="lr-product-meta">No external catalog match is available. Package analysis is unaffected.</p>}
        {catalogProduct && <details className="lr-disclosure lr-external-catalog">
          <summary>External catalog suggestion · verify against package</summary>
          <div className="lr-evidence-list">
            {catalogProduct.image_url && <img src={catalogProduct.image_url} alt="Open Food Facts product image" loading="lazy" />}
            <p><strong>{catalogProduct.name || "Name not provided"}</strong>{catalogProduct.brand && ` · ${catalogProduct.brand}`}</p>
            {[catalogProduct.category, catalogProduct.quantity, catalogProduct.serving_size]
              .filter(Boolean).map((value, index) => <p key={`${index}-${value}`}>{value}</p>)}
            <p>Community catalog data may be incomplete. Printed package information remains the basis of this analysis.</p>
            <p><a href={catalogProduct.source_url} target="_blank" rel="noreferrer">Open Food Facts source</a>
              {catalogProduct.modified_at && ` · Updated ${new Date(catalogProduct.modified_at * 1000).toLocaleDateString()}`}</p>
            <small>Database: ODbL / Database Contents License. Images: CC BY-SA. Verify terms before reuse.</small>
          </div>
        </details>}
        {scanMode && <span className="lr-mode"><Icon name={scanMode === "ai" ? "sparkle" : "scan"} size={13} />
          {scanMode === "ai" ? "AI Scan" : "Offline Scan"}
        </span>}
      </div>
      {(onEdit || onPhotos) && <div className="lr-product-tools">
        {onEdit && <button type="button" className="lr-button lr-icon-button" disabled={busy}
          aria-label="Edit detected values" title="Edit detected values" onClick={() => onEdit()}>
          <Icon name="edit" size={18} />
        </button>}
        {onPhotos && <details className="lr-menu" ref={menu}
          onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false; }}
          onKeyDown={(event) => {
            if (event.key === "Escape" && event.currentTarget.open) {
              event.currentTarget.open = false;
              event.currentTarget.querySelector("summary").focus();
            }
          }}>
          <summary className="lr-button lr-icon-button" aria-label="Photo options" title="Photo options"><Icon name="more" size={20} /></summary>
          <button className="lr-button" type="button" disabled={busy} onClick={() => {
            menu.current.open = false;
            onPhotos();
          }}><Icon name="camera" size={18} />Add or retake photos</button>
        </details>}
      </div>}
    </header>
  );
}

function HealthScoreRing({ score }) {
  const rangeMask = useId();
  if (score.state === "unavailable") return <span className="lr-score-review"><Icon name="scan" size={38} /></span>;
  const partial = score.state === "partial";
  const progress = partial ? score.interval.min : score.value;
  const number = partial ? score.interval.min + "–" + score.interval.max : score.value;
  return (
    <div className="health-score-ring lr-ring" data-range={partial || undefined} role="img"
      aria-label={partial ? `Partial estimate, ${score.interval.min} to ${score.interval.max} out of 100` : `${number} out of 100`}>
      <svg viewBox="0 0 144 144" aria-hidden="true">
        <circle cx="72" cy="72" r="64" className="lr-ring-track" />
        {partial && <>
          <defs><mask id={rangeMask}>
            <circle cx="72" cy="72" r="64" className="lr-ring-mask" pathLength="100"
              strokeDasharray={`0 ${progress} ${score.interval.max - progress} 100`} />
          </mask></defs>
          <circle cx="72" cy="72" r="64" className="lr-ring-range" pathLength="100" strokeDasharray="1.4 1.6" mask={`url(#${rangeMask})`} />
        </>}
        {progress > 0 && <circle cx="72" cy="72" r="64" pathLength="100" className="lr-ring-fill"
          style={{ "--ring-progress": progress }} />}
      </svg>
      <span className="lr-ring-center" aria-hidden="true"><strong>{number}</strong><span>/ 100</span></span>
    </div>
  );
}

function ProductVerdict({ score, busy, onEdit, onPhotos, onMethod }) {
  const correct = score.correction?.photo ? onPhotos : onEdit;
  const verdict = scoreVerdict(score.tone);
  return (
    <section className="lr-verdict label-score" data-tone={score.tone} aria-labelledby="health-score-title">
      <HealthScoreRing score={score} />
      <div className="lr-verdict-copy">
        {verdict && <span className="verdict" data-tone={verdict.tone}>{verdict.word}</span>}
        <p className="lr-score-label">Health Score{score.basis ? " · " + inlineBasis(score.basis) : ""}</p>
        <h2 id="health-score-title">{score.verdict}</h2>
        <p className="lr-score-reason">{score.reason}</p>
        {score.action && <p className="lr-score-advice">{score.action}</p>}
        {score.state === "partial" && score.missing.length > 0 && <p className="lr-score-gap">Needs verification · {score.missing.join(", ")}</p>}
        <div className="lr-verdict-actions">
          {score.correction && correct && <button className="lr-button lr-score-action" type="button" disabled={busy}
            onClick={() => correct(score.correction.target)}>
            {score.correction.label}<Icon name="arrowRight" size={15} />
          </button>}
          <button className="lr-button lr-score-method" type="button" onClick={onMethod}>
            <Icon name="info" size={15} />How it’s scored
          </button>
        </div>
      </div>
    </section>
  );
}

function PersonalizedInsights({ findings, preferencesPanel }) {
  const { summary, featured, secondary } = groupPersonalFindings(findings);
  const item = (group) => {
    const details = group.labels.length > 3 || group.decision || group.findings.length > 1;
    const showLabels = group.labels.length > 3 ? group.labels.slice(0, 2) : group.labels;
    const sharedGap = group.findings.length > 1 && ["incomplete", "no_signal"].includes(group.decision?.kind)
      && group.findings.every(({ explanation, recommendation }) => explanation === group.findings[0].explanation
        && recommendation === group.recommendation);
    const references = [...new Set(group.findings.flatMap(({ decision }) => decision?.references ?? []))]
      .filter((url) => /^https:\/\//i.test(url));
    return <li key={group.key} className="lr-person" data-tone={group.tone} data-finding={group.key}
      data-preference-count={group.labels.length}>
      <span className="lr-person-icon" aria-hidden="true"><Icon name={group.icon} size={18} /></span>
      <div className="lr-person-content">
        <strong>{group.title}</strong>
        <ul className="lr-person-chips" aria-label="Affected preferences">
          {showLabels.map((label) => <li key={label}>{label}</li>)}
          {showLabels.length < group.labels.length && <li>+{group.labels.length - showLabels.length} more</li>}
        </ul>
        {group.amountText && <p className="lr-person-amount">{group.amountText}</p>}
        {group.text && <p className="lr-person-evidence">{group.text}</p>}
        {group.portionText && <p className="lr-person-evidence">{group.portionText}</p>}
        {group.critical && group.findings.some(({ factor }) => factor.startsWith("dietary_preference:"))
          ? <p className="lr-person-action">Also conflicts with your selected dietary preferences.</p>
          : !group.critical && group.recommendation && <p className="lr-person-action">{group.recommendation}</p>}
        {details && <details className="lr-person-more">
          <summary>{group.labels.length > 3 ? `View affected preferences (${group.labels.length})` : "Label evidence and guidance"}</summary>
          <ul className={sharedGap ? "lr-person-affected" : undefined}>
            {group.findings.map((finding) => {
              if (sharedGap) return <li key={finding.factor}>{finding.label}</li>;
              const evidence = Array.isArray(finding.evidence) ? finding.evidence : finding.evidence?.matches ?? [];
              const supporting = [...new Set(evidence.map(({ matched_text }) => matched_text).filter(Boolean))];
              const claim = finding.evidence?.claim;
              return <li key={finding.factor}><strong>{finding.label}</strong>
                <p>{finding.explanation}</p>
                {supporting.length > 0 && <p>{supporting.join(" · ")}</p>}
                {typeof claim === "string" && <p>{claim}</p>}
                {finding.recommendation !== group.recommendation && <p>{finding.recommendation}</p>}
              </li>;
            })}
          </ul>
          {references.map((url, index) => (
            <a key={url} href={url} target="_blank" rel="noreferrer">{index ? "Comparison criteria" : "Guidance source"}</a>
          ))}
        </details>}
      </div>
    </li>;
  };
  return (
    <section className={findings.length ? "lr-personal" : "lr-personal lr-personal-empty"}
      aria-labelledby={findings.length ? "label-for-you" : undefined} aria-label={!findings.length ? "Personalization" : undefined}>
      {findings.length > 0 && <SectionTitle id="label-for-you" icon="profile">For you</SectionTitle>}
      {preferencesPanel}
      {summary && <div className="lr-person-verdict" role="status"><strong>{summary.title}</strong>
        {summary.text && <p>{summary.text}</p>}</div>}
      {featured.length > 0 && <ul className="label-personal-findings lr-person-list">{featured.map(item)}</ul>}
      {secondary.length > 0 && <details className="lr-disclosure lr-other-insights">
        <summary>{secondary.reduce((count, group) => count + group.labels.length, 0)} more preferences</summary>
        <ul className="lr-person-list">{secondary.map(item)}</ul>
      </details>}
    </section>
  );
}

function NutritionSnapshot({ snapshot, metrics, current, onBasis, portion, onPortion, onFullNutrition }) {
  const density = snapshot.groups.find(({ key }) => key === snapshot.densityBasis);
  const custom = Object.values(density?.amounts ?? {}).some(({ value }) => Number.isFinite(value));
  const customUnit = snapshot.densityBasis === "per_100ml" ? "mL" : "g";
  return (
    <section className="lr-panel lr-nutrition" aria-labelledby="label-snapshot-title">
      <header className="lr-section-head">
        <SectionTitle id="label-snapshot-title" icon="overview">Nutrition at a glance</SectionTitle>
        {snapshot.groups.length > 1 || custom
          ? <select className="lr-select" aria-label="Nutrition portion" value={current?.key ?? ""}
              onChange={(event) => onBasis(event.target.value)}>
              {snapshot.groups.map(({ key, label }) => <option value={key ?? ""} key={key ?? "unknown"}>{label}</option>)}
              {custom && <option value="custom">Custom portion</option>}
            </select>
          : <span className="lr-basis">{current?.label ?? "Amounts unavailable"}</span>}
      </header>
      {custom && current?.key === "custom" && <label className="lr-custom-portion">
        <span>Portion size ({customUnit})</span>
        <input className="input" type="number" inputMode="decimal" min="0.1" step="any"
          value={portion} onChange={(event) => onPortion(event.target.value)} />
      </label>}
      <dl className="lr-metrics" key={current?.key} aria-live="polite">
        {metrics.map(({ name, label, color }) => {
          const entry = current?.amounts[name] ?? (name === "energy_kcal" ? current?.amounts.energy_kj : null);
          const amount = entry?.unit || entry?.qualifier ? printedAmount(entry) : "";
          const scalar = !entry?.qualifier && amount;
          return <div key={name} data-nutrient={name} className="lr-metric" data-color={color}>
            <dt><Icon name={color === "energy" ? "flame" : color} size={19} />{label}</dt>
            <dd>{amount ? scalar ? <><strong>{formatNumber(entry.value)}</strong> <span>{displayUnit(entry.unit)}</span></> : <strong>{amount}</strong>
              : <span aria-label={label + " amount unavailable"}>—</span>}</dd>
          </div>;
        })}
      </dl>
      <div className="lr-nutrition-footer">
        {(snapshot.serving || current?.calculated) && <p className="lr-muted">
          {snapshot.serving && `Label serving · ${snapshot.serving}`}
          {current?.calculated && <>{snapshot.serving && " · "}Includes calculated amounts</>}
        </p>}
        <button className="lr-button lr-text-button" type="button" onClick={onFullNutrition}>Full nutrition facts<Icon name="arrowRight" size={16} /></button>
      </div>
    </section>
  );
}

function NutrientBreakdown({ rows, busy, onEdit, onReferences }) {
  return (
    <section className="lr-panel lr-watch" aria-labelledby="label-watch-title">
      <SectionTitle id="label-watch-title" icon="alert">What to watch</SectionTitle>
      {rows.length ? <ul className="lr-watch-list">
        {rows.map(({ name, label, disputed, tone, status, amount, basis, percent, row, portion }) => <li key={name} data-tone={tone}>
          <div className="lr-watch-title"><strong>{disputed ? label + " needs verification." : label}</strong>
            {amount && <strong className="lr-amount">{amount}</strong>}</div>
          {disputed ? onEdit && <button className="lr-button lr-text-button" disabled={busy} type="button"
            onClick={() => onEdit({ sodium: "sodium_mg", total_sugar: "sugar_g", added_sugar: "added_sugar_g",
              saturated_fat: "saturated_fat_g", trans_fat: "trans_fat_g" }[name])}>Check amount and unit <Icon name="edit" size={14} /></button>
            : <>
              {percent !== null && <div className="lr-progress" aria-hidden="true"><span style={{ width: Math.min(percent, 100) + "%" }} /></div>}
              <div className="lr-watch-caption">
                <span>{portion ? `${portion} portion` : basisLabel(basis)}{percent !== null && ` · ${formatPercent(percent)}% of ${row.reference_kind === "fssai_adult_label_reference" ? "daily reference" : "LabelLens guide"}`}</span>
                {status && <span className="lr-watch-status">{status}</span>}
              </div>
            </>}
        </li>)}
      </ul> : <p className="lr-muted">A readable nutrition panel is needed to assess these nutrients.</p>}
      {rows.some(({ percent }) => percent !== null) && <button type="button" className="lr-button lr-text-button"
        onClick={onReferences}>About these percentages<Icon name="info" size={15} /></button>}
    </section>
  );
}

function AlternativeImage({ src }) {
  const [failed, setFailed] = useState(false);
  return <span className="lr-alt-image">{src && !failed
    ? <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setFailed(true)} />
    : <Icon name="package" size={23} />}</span>;
}

function ProductComparison({ current, item, onClose }) {
  const dialogRef = useRef(null);
  useEffect(() => {
    const dialog = dialogRef.current;
    const opener = document.activeElement;
    dialog.showModal();
    dialog.querySelector("button").focus();
    return () => {
      dialog.close();
      opener?.focus();
    };
  }, []);
  const comparison = (rows) => rows.map(({ nutrient, label, current, alternative, unit }) => (
    <tr key={nutrient}><th scope="row">{label}</th><td>{formatAmount(current, unit)}</td><td>{formatAmount(alternative, unit)}</td></tr>
  ));
  const source = item.source;
  return <dialog ref={dialogRef} className="lr-dialog" aria-labelledby="lr-comparison-title" onCancel={(event) => {
    event.preventDefault();
    onClose();
  }} onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <div className="lr-dialog-body">
      <header className="lr-section-head">
        <h2 id="lr-comparison-title">Compare labels</h2>
        <button className="lr-button lr-icon-button" type="button" aria-label="Close comparison" onClick={onClose}><Icon name="close" size={20} /></button>
      </header>
      <div className="lr-compare-names">
        <div><p className="lr-muted">Scanned product</p><strong>{current.name}</strong></div>
        <div><p className="lr-muted">{item.brand || "Alternative"}</p><strong>{item.officialName}</strong></div>
      </div>
      <table className="lr-table lr-compare-table">
        <caption>{basisLabel(item.primary.basis)}</caption>
        <thead><tr><th scope="col">Nutrient</th><th scope="col">Scanned</th><th scope="col">Alternative</th></tr></thead>
        <tbody><tr className="lr-compare-divider"><th scope="rowgroup" colSpan="3">Improvements</th></tr>{comparison(item.improves)}</tbody>
        {item.tradeoffs.length > 0 && <tbody>
          <tr className="lr-compare-divider"><th scope="rowgroup" colSpan="3">Trade-offs</th></tr>{comparison(item.tradeoffs)}
        </tbody>}
      </table>
      {(item.notice || item.allergenGap) && <p className="lr-muted">{item.allergenGap
        ? "Allergy information is incomplete. Check the current package." : item.notice}</p>}
      {item.declarations && [["Contains", item.declarations.declared], ["May contain", item.declarations.may_contain],
        ["Shared equipment", item.declarations.cross_contact]].map(([label, values]) =>
        values?.length ? <p className="lr-muted" key={label}>{label} · {values.join(", ")}</p> : null)}
      {source && <p className="lr-muted">
        {typeof source === "object" ? <>Source · {/^https:\/\//i.test(source.source_url ?? "")
          ? <a href={source.source_url} target="_blank" rel="noreferrer">{source.source_name || "Catalog label"}</a>
          : source.source_name || "Catalog label"}{source.verified_on && " · " + source.verified_on}
          {source.source_license && " · " + source.source_license}</>
          : source === "user_saved_analysis" ? "Source · Your saved analysis" : "Catalog source details unavailable"}
      </p>}
    </div>
  </dialog>;
}

function BetterAlternatives({ product, items, score, pending, shoppingGuidance, recommendationReason, categoryIdentification }) {
  const [comparison, setComparison] = useState(null);
  return (
    <section className="lr-panel lr-alternatives" aria-labelledby="lr-alternatives-title" aria-busy={pending || undefined}>
      <SectionTitle id="lr-alternatives-title" icon="refresh">Better alternatives</SectionTitle>
      {categoryIdentification?.confidence === "suggested" && <p className="lr-muted" role="status">
        The product category is suggested by a community barcode record. Check that it matches the package before using these comparisons.
      </p>}
      {pending ? <div className="lr-loading" role="status">Updating comparisons…</div> : items.length ? <ul className="lr-alt-list">
        {items.map((item) => <li key={item.officialName + item.brand}>
          <AlternativeImage src={item.image} />
          <div className="lr-alt-copy">
            {item.brand && <p className="lr-brand">{item.brand}</p>}
            <h3>{item.name}</h3>
            <strong className="lr-alt-improvement">{item.headline}</strong>
            <p className="lr-muted">{formatNumber(item.primary.alternative)} vs {formatAmount(item.primary.current, item.primary.unit)} {inlineBasis(item.primary.basis)}</p>
            {item.source?.source_url && <p className="lr-muted lr-alt-source">
              <a href={item.source.source_url} target="_blank" rel="noreferrer">Source label</a>
              {item.source.verification_level === "community" && " · Community reported; not manufacturer verified. Check the package."}
            </p>}
            {item.notice && <p className="lr-muted">{item.notice}</p>}
          </div>
          <button className="lr-button lr-text-button" type="button" aria-label={"Compare " + item.officialName}
            onClick={() => setComparison(item)}>Compare<Icon name="arrowRight" size={15} /></button>
        </li>)}
      </ul> : <div className="lr-muted">{recommendationReason && <p>{recommendationReason}</p>}
        <p>{shoppingGuidance || (score.shoppingNutrient
          ? `Look for similar products with less ${score.shoppingNutrient} on the same basis.`
          : "Compare similar products using labels with the same measurement basis.")}</p></div>}
      {comparison && !pending && items.some((item) => item.officialName === comparison.officialName) &&
        <ProductComparison current={product} item={comparison} onClose={() => setComparison(null)} />}
    </section>
  );
}

export default function NutritionReport({
  analysisResult, servingSize, extraction, scanEvidence, resultSectionRef, preferencesPanel, photo, scanMode,
  busy, preferencesPending, onEdit, onPhotos, onReset, correctionNotice, renderQuestions, labelSource, children,
}) {
  const report = useMemo(() => buildReportPresentation(analysisResult, { servingSize, extraction, scanEvidence, preferencesPending }),
    [analysisResult, servingSize, extraction, scanEvidence, preferencesPending]);
  const [basis, setBasis] = useState(null);
  const [portion, setPortion] = useState("100");
  const defaultBasis = report.snapshot.serving && report.snapshot.groups.some(({ key }) => key === "per_serving")
    ? "per_serving" : null;
  const currentPortion = selectNutritionPortion(report.snapshot, basis ?? defaultBasis, portion);
  const watch = displayPortionWatch(report.watch, currentPortion);
  const findings = displayPortionFindings(report.findings, currentPortion);
  const numericCheck = scanEvidence?.numerical_verification;
  const numericCheckText = numericCheck?.status === "review_required"
    ? numericCheck.readings.some(({ status }) => status === "conflict")
      ? "The focused second read disagreed with the main scan. Conflicting nutrient amounts were withheld from analysis; check the printed panel."
      : "The focused second read found an amount the main scan did not read. That amount was withheld until you check the printed panel."
    : numericCheck?.status === "cross_checked"
      ? `The focused second read agreed on ${numericCheck.readings.filter(({ status }) => status === "agrees").length} nutrient amount(s). Confirm the print on the package.`
      : numericCheck?.status === "panel_not_located"
        ? "The nutrition panel could not be isolated for a second read. Verify the amounts on the package."
        : numericCheck?.status === "unavailable"
          ? "The focused second read was unavailable. The primary scan is shown for manual checking."
          : null;
  const fullNutrition = useRef(null);
  const scoreMethod = useRef(null);
  const references = useRef(null);
  function reveal(ref) {
    const section = ref.current;
    if (!section) return;
    section.open = true;
    section.querySelector("summary").focus();
    section.scrollIntoView({ block: "start" });
  }
  return (
    <article className="label-report lr-report" ref={resultSectionRef} tabIndex={-1} aria-label="Label analysis results">
      <ProductHeader product={report.product} photo={photo} scanMode={scanMode} busy={busy} onEdit={onEdit} onPhotos={onPhotos} />
      {correctionNotice && <p className="lr-notice" role="status"><Icon name="check" size={17} />{correctionNotice}</p>}
      <ProductVerdict score={report.score} busy={busy} onEdit={onEdit} onPhotos={onPhotos} onMethod={() => reveal(scoreMethod)} />
      {numericCheckText && <p className="lr-notice" role="status">{numericCheckText}</p>}
      {(preferencesPanel || findings.length > 0) && <PersonalizedInsights findings={findings} preferencesPanel={preferencesPanel} />}
      <NutritionSnapshot snapshot={report.snapshot} metrics={report.metrics} current={currentPortion}
        onBasis={setBasis} portion={portion} onPortion={setPortion} onFullNutrition={() => reveal(fullNutrition)} />
      <div className="lr-detail-grid">
        <NutrientBreakdown rows={watch} busy={busy} onEdit={onEdit} onReferences={() => reveal(references)} />
        <IngredientOverview report={report} allergens={analysisResult.allergen_analysis} onPhotos={onPhotos} busy={busy} />
      </div>
      <BetterAlternatives product={report.product} items={report.alternatives} score={report.score} pending={preferencesPending}
        shoppingGuidance={report.shoppingGuidance} recommendationReason={report.recommendationReason}
        categoryIdentification={report.categoryIdentification} />
      {renderQuestions?.(report.questions, report.snapshot.groups, currentPortion)}
      <LabelDetails report={report} analysis={analysisResult} source={labelSource ?? scanEvidence}
        extraction={scanEvidence} fullNutrition={fullNutrition} references={references} currentPortion={currentPortion}>
        <ScoreDetails score={report.score} method={scoreMethod} />
        {children}
      </LabelDetails>
      <footer className="lr-actions">
        <button className="lr-button lr-primary" type="button" onClick={onReset} disabled={busy}>
          <Icon name="scan" size={19} />Scan another product<Icon name="arrowRight" size={17} />
        </button>
      </footer>
    </article>
  );
}
