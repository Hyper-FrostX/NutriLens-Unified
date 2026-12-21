import { useCallback, useEffect, useRef, useState } from "react";

import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import { fetchScanHistoryPage } from "./scanHistoryApi";
import { mergeScanHistoryPages } from "./ingredientReview";
import NutritionReport from "./NutritionReport";
import ProductQuestionAnswer from "./ProductQuestionAnswer";
import { buildProductQuestionContext } from "./productQuestionContext";

function formatScanDate(iso) {
  if (!iso) return "Unknown date";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return String(iso);
  return date.toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function ScanHistoryPanel({
  apiBaseUrl,
  accessToken,
  onAuthExpired,
  onSignInClick,
  onAnalyzeClick,
}) {
  const [scans, setScans] = useState([]);
  const [hasMore, setHasMore] = useState(false);
  const [isLoading, setIsLoading] = useState(Boolean(accessToken));
  const [error, setError] = useState("");
  const [selectedReport, setSelectedReport] = useState(null);

  const requestController = useRef(null);
  const savedReportRef = useRef(null);
  const historyTrigger = useRef(null);
  const requestPage = useCallback(
    async (offset, signal) => {
      try {
        const page = await fetchScanHistoryPage({
          apiBaseUrl,
          accessToken,
          offset,
          limit: 20,
          onAuthExpired,
          signal,
        });
        setScans((prev) =>
          offset === 0 ? page.scans : mergeScanHistoryPages(prev, page.scans)
        );
        setHasMore(page.hasMore);
      } catch (err) {
        if (!signal?.aborted) setError(err.message || "Failed to load scan history.");
      } finally {
        if (!signal?.aborted) setIsLoading(false);
      }
    },
    [apiBaseUrl, accessToken, onAuthExpired]
  );

  useEffect(() => {
    if (!accessToken) return;
    const controller = new AbortController();
    requestController.current = controller;
    // oxlint-disable-next-line react/set-state-in-effect -- The fetch resolves before state updates.
    void requestPage(0, controller.signal);
    return () => controller.abort();
  }, [accessToken, requestPage]);

  useEffect(() => {
    if (selectedReport) savedReportRef.current?.focus();
    else if (historyTrigger.current) {
      document.getElementById(historyTrigger.current)?.focus();
      historyTrigger.current = null;
    }
  }, [selectedReport]);

  function loadPage(offset = 0) {
    setIsLoading(true);
    setError("");
    void requestPage(offset, requestController.current?.signal);
  }

  if (!accessToken) {
    return (
      <div className="empty anim-rise">
        <div className="empty__icon">
          <Icon name="history" size={28} />
        </div>
        <h2 className="empty__title">Sign in to view your scan history</h2>
        <p className="empty__text">
          Your saved label analyses are private to your account. Sign in to review past scans and
          scores.
        </p>
        <div className="row">
          <Button type="button" variant="primary" onClick={onSignInClick}>
            <Icon name="login" size={16} />
            <span>Sign in</span>
          </Button>
          <Button type="button" variant="outline" onClick={onAnalyzeClick}>
            <Icon name="scan" size={16} />
            <span>Scan a label</span>
          </Button>
        </div>
      </div>
    );
  }

  if (selectedReport) {
    const { report, input, label } = selectedReport;
    const scanMode = input.extraction_metadata?.scan_mode;
    const source = {
      ocr_text: label?.ocr_text,
      fields: input.extraction_metadata?.fields,
      nutrition_columns: input.corrections_confirmed ? [] : input.extraction_metadata?.nutrition_columns,
    };
    return <div className="label-consumer label-consumer--report stack">
      <div><Button variant="ghost" size="sm" type="button" onClick={() => setSelectedReport(null)}>
        <Icon name="arrowLeft" size={17} />Back to scan history
      </Button></div>
      <NutritionReport analysisResult={report} servingSize={input.serving_size_text}
        extraction={input.corrections_confirmed ? null : source} scanEvidence={source}
        labelSource={source} scanMode={scanMode} resultSectionRef={savedReportRef} onReset={onAnalyzeClick}
        renderQuestions={(suggestions) => <ProductQuestionAnswer key={selectedReport.scanId} apiBaseUrl={apiBaseUrl}
          productContext={buildProductQuestionContext(input, report)} explanationLevel={report.explanation_level}
          accessToken={accessToken} onAuthExpired={onAuthExpired} localOnly resultMode suggestions={suggestions} />} />
    </div>;
  }

  return (
    <div className="stack stack--lg anim-rise">
      <div className="section__head">
        <div>
          <p className="eyebrow">Account archive</p>
          <h2>Scan History</h2>
          <p className="small muted">Saved product label analyses from your account.</p>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={() => loadPage(0)} disabled={isLoading}>
          <Icon name="refresh" size={15} />
          <span>Refresh</span>
        </Button>
      </div>

      {error && (
        <div className="panel panel--danger" role="alert">
          <p className="small">{error}</p>
        </div>
      )}

      {isLoading && scans.length === 0 ? (
        <div className="empty">
          <Spinner />
          <p className="small muted">Loading your scan history…</p>
        </div>
      ) : scans.length === 0 ? (
        <div className="empty">
          <div className="empty__icon">
            <Icon name="history" size={28} />
          </div>
          <h3 className="empty__title">No saved scans yet</h3>
          <p className="empty__text">
            Analyze a food label while signed in and save it to build your scan history.
          </p>
          <Button type="button" variant="primary" onClick={onAnalyzeClick}>
            <Icon name="scan" size={16} />
            <span>Scan your first label</span>
          </Button>
        </div>
      ) : (
        <>
          <div className="history-grid stagger">
            {scans.map((scan) => {
              const latestReport = scan.analysis_reports?.[0];
              const report = latestReport?.analysis_data?.product_report;
              const range = report?.nutrition?.health_score?.coverage === "partial" ? report.nutrition.health_score.score_interval : null;
              const score = latestReport?.health_score;
              const productName =
                report?.product?.name || scan.extracted_label?.extracted_data?.product_name ||
                latestReport?.analysis_data?.input?.product_name ||
                `Scan #${scan.id}`;
              return (
                <article className="card stack stack--xs" key={scan.id}>
                  <div className="card__head">
                    <span className="eyebrow">{formatScanDate(scan.created_at)}</span>
                    {range ? <span className="chip chip--brand num" aria-label={`Partial estimate ${range.min} to ${range.max} out of 100`}>
                      {range.min}–{range.max} / 100
                    </span> : score != null && (
                      <span className="chip chip--brand num">{score} / 100</span>
                    )}
                  </div>
                  <h3 className="card__title truncate">{productName}</h3>
                  <p className="xsmall faint">
                    Status: {scan.scan_status || "COMPLETED"}
                  </p>
                  {report && <Button variant="ghost" size="sm" type="button" id={"saved-label-" + scan.id}
                    onClick={(event) => {
                      historyTrigger.current = event.currentTarget.id;
                      setSelectedReport({ scanId: scan.id, report, input: latestReport.analysis_data.input ?? {}, label: scan.extracted_label });
                    }}>View report</Button>}
                </article>
              );
            })}
          </div>

          {hasMore && (
            <div className="center">
              <Button
                type="button"
                variant="outline"
                disabled={isLoading}
                onClick={() => loadPage(scans.length)}
              >
                {isLoading ? <Spinner /> : "Load more"}
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
