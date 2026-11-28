import { useCallback, useEffect, useRef, useState } from "react";

import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import { fetchScanHistoryPage } from "./scanHistoryApi";
import { mergeScanHistoryPages } from "./ingredientReview";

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

  const requestController = useRef(null);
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
              const score = latestReport?.health_score;
              const productName =
                scan.extracted_label?.extracted_data?.product_name ||
                latestReport?.analysis_data?.input?.product_name ||
                `Scan #${scan.id}`;
              return (
                <article className="card stack stack--xs" key={scan.id}>
                  <div className="card__head">
                    <span className="eyebrow">{formatScanDate(scan.created_at)}</span>
                    {score != null && (
                      <span className="chip chip--brand num">{score} / 100</span>
                    )}
                  </div>
                  <h3 className="card__title truncate">{productName}</h3>
                  <p className="xsmall faint">
                    Status: {scan.scan_status || "COMPLETED"}
                  </p>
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
