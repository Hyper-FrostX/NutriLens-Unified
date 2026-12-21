import { useEffect, useRef, useState } from "react";
import LabelReviewForm from "./LabelReviewForm";
import LabelUploadForm from "./LabelUploadForm";
import NutritionReport from "./NutritionReport";
import ScanPreferences from "./ScanPreferences";
import { openCamera } from "../../../../food/frontend/src/camera.js";
import ProductQuestionAnswer from "./ProductQuestionAnswer";
import { buildProductQuestionContext } from "./productQuestionContext";
import { revokeInactiveImagePreviewUrls } from "../../components/imagePreviewUrls.js";
import Button from "../../components/ui/Button";
import {
  getApiErrorMessage, hasNutritionPanelConflict, isAcceptedImage, packagingDetailLabels, prepareReviewData,
  hydrateScopedQualifiers, retainUncertainNutrition,
} from "./nutritionUtils.js";
import { EMPTY_CROP, MAX_LABEL_PHOTO_BYTES, MAX_LABEL_PHOTOS, prepareLabelPhoto, rotateCrop } from "./labelPhotos.js";
import {
  buildLabelCorrections, buildProductAnalysisPayload,
  isRouteUnavailableStatus, normalizeProductAnalysisResponse, toLegacyLabelPayload,
} from "./productAnalysisUtils.js";
import "../../styles/label-results.css";

const DEFAULT_API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "/api/label").replace(/\/+$/, "");
const preferenceKeys = ["healthConditions", "allergens", "dietaryPreferences", "nutritionGoals"];
const connectionMessage = "Label analysis needs a connection to the running LabelLens server. Check the server and try again.";

function metadata(extraction) {
  if (!extraction) return null;
  const ingredients = extraction.extracted_fields?.ingredients_text;
  const servingColumn = extraction.nutrition_columns?.find(({ basis }) => basis === "per_serving");
  return {
    ingredient_evidence: ingredients?.issue || /(?:…|\.{3})/.test(extraction.ingredients_text ?? "")
      ? "partial" : extraction.ingredients?.length ? "readable" : "missing",
    printed_per_serving: servingColumn && !hasNutritionPanelConflict(extraction.processing) ? Object.fromEntries(
      Object.entries(servingColumn.nutrients ?? {}).flatMap(([key, item]) => !item.issue && !item.qualifier
        && Number.isFinite(item.value) && item.unit ? [[key, { value: item.value, unit: item.unit }]] : []),
    ) : undefined,
    nutrition_columns: retainUncertainNutrition(extraction.nutrition_columns),
    fields: (extraction.fields ?? []).slice(0, 100).map((field) => ({
      field_name: field.field_name,
      field_type: field.field_type,
      source_image: field.source_image,
      confidence_state: field.confidence_state,
      ocr_confidence: field.ocr_confidence,
      processing_method: field.processing_method,
      review_status: field.review_status,
      source_region: field.source_region ? {
        region_type: field.source_region.region_type,
        source_coordinates: field.source_region.source_coordinates,
      } : null,
    })),
    regions: (extraction.regions ?? []).slice(0, 20).map((region) => ({
      region_type: region.region_type,
      source_coordinates: region.source_coordinates,
      processing_method: region.processing_method,
      confidence_state: region.confidence_state,
    })),
    processing: extraction.processing ?? null,
    scan_mode: extraction.scan_mode ?? null,
    ocr_quality: extraction.ocr_quality ?? null,
    symbol_detection: extraction.symbol_detection ?? null,
    validation: extraction.validation ?? null,
    conflicting_fields: [...new Set((extraction.conflicts ?? []).map(({ field }) => field))],
  };
}

async function readResponse(response, action) {
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(Array.isArray(data?.detail)
      ? "Check the label values and try again."
      : getApiErrorMessage(data, response.status, action));
  }
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    throw new Error("Could not read the response. Try again.");
  }
  return data;
}

export default function NutritionWorkspace({
  apiBaseUrl = DEFAULT_API_BASE_URL,
  accessToken = "",
  onAuthExpired = () => {},
  explanationLevel = "beginner",
  preferences = {},
  onChangeScanPreferences,
  onSavePreferences,
  preferenceNotice,
  preferenceNoticeKind,
  isSavingPreferences,
}) {
  const [photos, setPhotos] = useState([]);
  const [scanMode, setScanMode] = useState("ai");
  const [selected, setSelected] = useState(0);
  const [showUpload, setShowUpload] = useState(false);
  const [extraction, setExtraction] = useState(null);
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const [editorError, setEditorError] = useState("");
  const [preferenceError, setPreferenceError] = useState("");
  const [online, setOnline] = useState(() => navigator.onLine);
  const [isBusy, setIsBusy] = useState(false);
  const [isApplyingPreferences, setIsApplyingPreferences] = useState(false);
  const [scanPhase, setScanPhase] = useState("");
  const [isEditing, setIsEditing] = useState(false);
  const [editorTarget, setEditorTarget] = useState(null);
  const [correctionNotice, setCorrectionNotice] = useState("");
  const fileInputRef = useRef(null);
  const replaceFromPicker = useRef(null);
  const closeCamera = useRef(null);
  const resultSectionRef = useRef(null);
  const imagePreviewUrlsRef = useRef(new Set());
  const activeRequest = useRef(null);
  const reportRevision = useRef(0);
  const generalReport = useRef(null);
  const uploadTitleRef = useRef(null);
  const focusUpload = useRef(false);
  const currentReport = report && (!report.owner || report.owner === accessToken) ? report : null;
  const visibleReport = showUpload ? null : currentReport;
  const hasPreferences = preferenceKeys.some((key) => preferences[key]?.length);
  const preferenceSignature = JSON.stringify(preferenceKeys.map((key) => [...(preferences[key] ?? [])].sort()));
  const preferencesChanged = Boolean(visibleReport && visibleReport.preferenceSignature !== preferenceSignature);
  const focusRevision = visibleReport?.focusRevision;
  useEffect(() => {
    const active = new Set(photos.map(({ url }) => url));
    revokeInactiveImagePreviewUrls(imagePreviewUrlsRef.current, active, (url) => URL.revokeObjectURL(url));
  }, [photos]);

  useEffect(() => {
    const ownedUrls = imagePreviewUrlsRef.current;
    return () => {
      closeCamera.current?.();
      activeRequest.current?.controller.abort();
      revokeInactiveImagePreviewUrls(ownedUrls, null, (url) => URL.revokeObjectURL(url));
    };
  }, []);

  useEffect(() => {
    function updateConnection() {
      setOnline(navigator.onLine);
    }
    window.addEventListener("online", updateConnection);
    window.addEventListener("offline", updateConnection);
    return () => {
      window.removeEventListener("online", updateConnection);
      window.removeEventListener("offline", updateConnection);
    };
  }, []);

  useEffect(() => {
    if (!focusRevision) return;
    const results = resultSectionRef.current;
    results?.scrollIntoView({ block: "start", behavior: "instant" });
    results?.focus({ preventScroll: true });
  }, [focusRevision]);

  useEffect(() => {
    if (!visibleReport && focusUpload.current) {
      focusUpload.current = false;
      uploadTitleRef.current?.focus();
    }
  }, [visibleReport]);

  function selectImages(files, replace) {
    if (isBusy) return;
    setError("");
    const added = [];
    const capacity = replace == null ? MAX_LABEL_PHOTOS - photos.length : 1;
    for (const file of files) {
      if (!isAcceptedImage(file)) {
        setError("Choose a JPEG, PNG or WebP photo.");
        continue;
      }
      if (file.size > MAX_LABEL_PHOTO_BYTES) {
        setError("Choose photos that are 15 MB or smaller.");
        continue;
      }
      if (added.length >= capacity) {
        setError("You can scan up to four photos of the same product.");
        break;
      }
      const url = URL.createObjectURL(file);
      imagePreviewUrlsRef.current.add(url);
      added.push({ file, url, rotation: 0, crop: EMPTY_CROP, role: "auto" });
    }
    if (!added.length) return;
    setExtraction(null);
    if (replace == null) {
      setSelected(photos.length);
      setPhotos([...photos, ...added]);
    } else {
      setSelected(replace);
      setPhotos([...photos.slice(0, replace), ...added, ...photos.slice(replace + 1)]);
    }
  }

  function updatePhoto(changes) {
    setExtraction(null);
    setError("");
    setPhotos((previous) => previous.map((item, index) => index === selected
      ? { ...item, ...changes, result: null } : item));
  }

  function resetScan() {
    generalReport.current = null;
    focusUpload.current = true;
    setCorrectionNotice("");
    setPhotos([]);
    setSelected(0);
    setExtraction(null);
    setReport(null);
    setError("");
    setPreferenceError("");
    setShowUpload(false);
  }

  async function analyze(values, source, confirmed, signal, previousReport, scanPreferencesOverride = null) {
    const activePreferences = scanPreferencesOverride ?? preferences;
    const activePreferenceSignature = JSON.stringify(preferenceKeys.map((key) =>
      [...(activePreferences[key] ?? [])].sort()));
    const payload = buildProductAnalysisPayload({
      ...values,
      explanationLevel,
      labelText: source?.validation?.identity_conflict ? "" : source?.ocr_text?.slice(0, 20000) ?? "",
      extractionMetadata: source?.validation?.identity_conflict ? null : metadata(source),
      scanPreferences: activePreferences,
      labelCorrections: confirmed ? buildLabelCorrections(values) : {},
      correctionsConfirmed: confirmed,
    });
    if (!confirmed && !source?.validation?.identity_conflict && source?.additive_identifiers?.value) {
      payload.additive_identifiers = source.additive_identifiers.value;
    }
    if (source?.scan_mode === "ai" && !source.validation?.identity_conflict) {
      const { nutrients, ...fields } = source.extracted_fields;
      const supportingPrint = (entry) => ({ source_text: entry?.source_text?.slice(0, 500) ?? null });
      const packaging = ["fssai_license_number", ...Object.keys(packagingDetailLabels)];
      const printedEvidence = Object.fromEntries(Object.entries(fields).map(([name, entry]) => [
        name, { ...supportingPrint(entry), ...(packaging.includes(name) ? { value: entry.value } : {}) },
      ]));
      printedEvidence.nutrients = Object.fromEntries(Object.entries(nutrients).map(([name, entry]) => [
        name, supportingPrint(entry),
      ]));
      payload.extraction_metadata.printed_evidence = printedEvidence;
    }
    const options = { method: "POST", signal, headers: { "Content-Type": "application/json" } };
    const response = await fetch(apiBaseUrl + "/analyze/product", {
      ...options,
      headers: {
        ...options.headers,
        ...(accessToken ? { Authorization: "Bearer " + accessToken } : {}),
      },
      body: JSON.stringify(payload),
    });
    signal.throwIfAborted();
    if (accessToken && response.status === 401) onAuthExpired();
    let data;
    if (isRouteUnavailableStatus(response.status)) {
      const legacy = await readResponse(await fetch(apiBaseUrl + "/analyze/label", {
        ...options, body: JSON.stringify(toLegacyLabelPayload(payload)),
      }), "Label analysis");
      data = { ...legacy, nutrition_analysis: legacy };
    } else {
      data = await readResponse(response, "Label analysis");
    }
    signal.throwIfAborted();
    // The scan already ran packaging checks against structured photo evidence.
    // Keep those readings when later requests only change analysis preferences.
    if (!confirmed && source?.scan_mode === "ai" && source.compliance_report) {
      data = { ...data, compliance_report: source.compliance_report };
    }
    const result = normalizeProductAnalysisResponse(data);
    const revision = ++reportRevision.current;
    const reviewPhotos = previousReport?.reviewPhotos ?? photos.map(({ url, crop, rotation, role }, index) =>
      ({ url, crop, rotation, role, number: index + 1, result: source?.photos?.[index] }));
    return {
      result, values, confirmed, source, reviewPhotos, owner: accessToken, revision,
      focusRevision: revision, preferenceSignature: activePreferenceSignature,
      context: buildProductQuestionContext(payload, result),
    };
  }

  async function runRequest(task, setRequestError, applyingPreferences = false) {
    const pending = activeRequest.current;
    if (pending) {
      if (!applyingPreferences || !pending.applyingPreferences) return;
      pending.controller.abort();
    }
    const controller = new AbortController();
    activeRequest.current = { controller, applyingPreferences };
    let timedOut = false;
    const timeout = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, 180_000);
    setRequestError("");
    setIsBusy(true);
    setIsApplyingPreferences(applyingPreferences);
    try {
      await task(controller.signal);
    } catch (cause) {
      if (activeRequest.current?.controller !== controller) return;
      if (timedOut) {
        setRequestError("Reading the label took too long. Try cropping the photos or scanning fewer at a time.");
      } else if (!controller.signal.aborted) {
        setRequestError(cause instanceof TypeError ? connectionMessage : cause.message);
      }
    } finally {
      clearTimeout(timeout);
      if (activeRequest.current?.controller === controller) {
        activeRequest.current = null;
        setIsBusy(false);
        setIsApplyingPreferences(false);
      }
    }
  }

  function extractLabel(event) {
    event.preventDefault();
    if (!photos.length) return;
    void runRequest(async (signal) => {
      setScanPhase("Preparing photos…");
      const body = new FormData();
      for (const photo of photos) {
        body.append("file", await prepareLabelPhoto(photo));
        body.append("role", photo.role ?? "auto");
      }
      signal.throwIfAborted();
      setScanPhase(photos.length === 1 ? "Reading the nutrition and ingredients on your label…"
        : `Reading and comparing ${photos.length} packaging photos…`);
      const scanPath = scanMode === "ai" ? "/extract/label?scan_mode=ai" : "/extract/label";
      const extracted = await readResponse(await fetch(apiBaseUrl + scanPath, {
        method: "POST", signal, body,
      }), "Label extraction");
      signal.throwIfAborted();
      const data = hydrateScopedQualifiers(extracted);
      setExtraction(data);
      setPhotos((previous) => previous.map((photo, index) => ({ ...photo, result: data.photos?.[index] })));
      if (data.scan_outcome === "insufficient" || data.validation?.identity_conflict) return;
      setScanPhase("Preparing your nutrition report…");
      const values = prepareReviewData(data);
      const nextReport = await analyze(values, data, false, signal);
      generalReport.current = hasPreferences ? null : nextReport;
      setCorrectionNotice("");
      setPreferenceError("");
      setReport(nextReport);
      setShowUpload(false);
    }, setError);
  }

  function saveCorrections(values) {
    return runRequest(async (signal) => {
      const source = visibleReport?.source ?? extraction;
      const hasValues = [values.productName, values.ingredientsText, values.declaredAllergenText,
        values.mayContainText, values.crossContactText, values.productCategory, values.brand, values.netQuantity, values.dietaryDeclaration, values.servingsPerPackage,
        values.servingSize, values.barcode, values.symbolReview, ...Object.values(values.otherFields),
        ...Object.values(values.nutrients), ...Object.values(values.additionalNutrients).map(({ value }) => value)]
        .some((value) => value?.trim());
      if (!hasValues) throw new Error("Enter a product detail, ingredient or nutrition value to start the analysis.");
      const corrected = await analyze(values, source, true, signal, visibleReport);
      generalReport.current = hasPreferences ? null : corrected;
      setReport(corrected);
      setCorrectionNotice("Label values updated.");
      setPreferenceError("");
      setError("");
      setIsEditing(false);
      setShowUpload(false);
    }, setEditorError);
  }

  function applyPreferences(preferenceSnapshot) {
    return runRequest(async (signal) => {
      const nextReport = await analyze(
        visibleReport.values,
        visibleReport.source,
        visibleReport.confirmed,
        signal,
        visibleReport,
        preferenceSnapshot,
      );
      if (!preferenceKeys.some((key) => preferenceSnapshot[key]?.length)) generalReport.current = nextReport;
      setReport({ ...nextReport, focusRevision: visibleReport.focusRevision });
    }, setPreferenceError, true);
  }

  function openEditor(target) {
    setEditorError("");
    setEditorTarget(typeof target === "string" ? target : null);
    setIsEditing(true);
  }

  function changeReportPreferences(changes) {
    onChangeScanPreferences(changes);
    if (visibleReport && (!isBusy || isApplyingPreferences)) {
      const next = { ...preferences, ...changes };
      if (!preferenceKeys.some((key) => next[key]?.length) && generalReport.current?.owner === accessToken) {
        if (activeRequest.current?.applyingPreferences) {
          activeRequest.current.controller.abort();
          activeRequest.current = null;
          setIsApplyingPreferences(false);
          setIsBusy(false);
        }
        setPreferenceError("");
        setReport({ ...generalReport.current, focusRevision: visibleReport.focusRevision });
      } else {
        void applyPreferences(next);
      }
    }
  }

  function chooseFiles(replace = null) {
    replaceFromPicker.current = replace;
    fileInputRef.current?.click();
  }

  function showCamera(replace) {
    closeCamera.current = openCamera({
      label: true,
      onPhoto: (file) => selectImages([file], replace),
      onUpload: () => chooseFiles(replace),
    });
  }

  const reportSource = visibleReport?.source;
  const editorSource = reportSource ?? extraction;
  const editorPhotos = visibleReport
    ? visibleReport.reviewPhotos.filter((photo) => photos.some(({ url }) => url === photo.url))
    : photos.map((photo, index) => ({ ...photo, number: index + 1 }));
  const productPhoto = editorPhotos.find((photo) => photo.role === "front" && !photo.result?.error)
    ?? editorPhotos.find((photo) => photo.role === "auto" && !photo.result?.error && !reportSource?.validation?.identity_conflict);
  const updatedValues = visibleReport?.confirmed ? visibleReport.values : prepareReviewData({
    ...editorSource,
    compliance_report: visibleReport?.result.compliance_report ?? editorSource?.compliance_report,
  });
  const preferencesPanel = <ScanPreferences preferences={preferences} onChange={changeReportPreferences}
    onSave={onSavePreferences} signedIn={Boolean(accessToken)} saving={isSavingPreferences}
    notice={preferenceNotice} noticeKind={preferenceNoticeKind} busy={isBusy && !isApplyingPreferences}
    applying={isApplyingPreferences}
    onApply={visibleReport ? applyPreferences : null} changed={preferencesChanged} applyError={preferenceError}
    report={Boolean(visibleReport)} />;
  const reportResult = visibleReport && (!hasPreferences && preferencesChanged ? {
    ...visibleReport.result,
    food_intelligence: { ...visibleReport.result.food_intelligence, personal_suitability: null },
  } : visibleReport.result);
  function openPhotos() {
    focusUpload.current = true;
    setShowUpload(true);
  }
  return (
    <div className={"label-consumer stack stack--lg" + (visibleReport ? " label-consumer--report" : "")}>
      {!online && <p className="panel panel--warn small" role="status">The app can open offline. Scanning and analysis need a connection to the running LabelLens server.</p>}
      {visibleReport ? (
        <NutritionReport key={visibleReport.focusRevision} analysisResult={reportResult} servingSize={visibleReport.values.servingSize}
          extraction={visibleReport.confirmed || hasNutritionPanelConflict(reportSource?.processing) ? null : reportSource}
          scanEvidence={visibleReport.confirmed ? null : reportSource} labelSource={reportSource}
          resultSectionRef={resultSectionRef} preferencesPanel={preferencesPanel} photo={productPhoto}
          scanMode={reportSource ? reportSource.scan_mode ?? "offline" : null}
          busy={isBusy} preferencesPending={preferencesChanged}
          correctionNotice={correctionNotice} onEdit={openEditor} onPhotos={openPhotos} onReset={resetScan}
          renderQuestions={(suggestions, portions, currentPortion) => <ProductQuestionAnswer apiBaseUrl={apiBaseUrl}
            productContext={visibleReport.context} portions={portions} currentPortion={currentPortion}
            productPhotoUrl={productPhoto?.url}
            key={visibleReport.revision} explanationLevel={explanationLevel} accessToken={accessToken}
            onAuthExpired={onAuthExpired} localOnly resultMode suggestions={suggestions} disabled={preferencesChanged} />} />
      ) : (
        <>
          <header className="hero">
            <h1 ref={uploadTitleRef} tabIndex={-1} className="hero__title">
              What's in this <span className="hero__accent">package?</span>
            </h1>
            <p className="hero__lede">Photograph a food label and see the nutrition, allergens and ingredients explained, including what each one means for you.</p>
          </header>
          {preferencesPanel}
          {currentReport && <Button variant="ghost" size="sm" disabled={isBusy} onClick={() => setShowUpload(false)}>Back to results</Button>}
          <LabelUploadForm fileInputRef={fileInputRef} photos={photos} selected={selected} onSelectPhoto={setSelected}
            uploadError={error} isUploading={isBusy && !isEditing} scanPhase={scanPhase} onSelectImages={(files) => {
              const replace = replaceFromPicker.current;
              replaceFromPicker.current = null;
              selectImages(files, replace);
            }}
            onPickFiles={() => chooseFiles()} onDropFiles={(files) => selectImages(files)}
            onSubmit={extractLabel} onManualEntry={openEditor} onCamera={showCamera}
            scanMode={scanMode} onScanMode={(mode) => { setScanMode(mode); setError(""); }}
            onRole={(role) => updatePhoto({ role })} onCancel={() => activeRequest.current?.controller.abort()}
            onRotate={() => {
              const photo = photos[selected];
              const turn = (photo.result?.rotation ?? 0) + 90;
              updatePhoto({ rotation: (photo.rotation + turn) % 360, crop: rotateCrop(photo.crop, turn) });
            }}
            onCrop={(crop) => {
              const photo = photos[selected];
              updatePhoto({ crop, rotation: (photo.rotation + (photo.result?.rotation ?? 0)) % 360 });
            }}
            onRemove={() => {
              setExtraction(null);
              setError("");
              setPhotos(photos.filter((_, index) => index !== selected));
              setSelected(Math.max(0, Math.min(selected, photos.length - 2)));
            }}
            extraction={extraction} hasPreferences={hasPreferences} />
        </>
      )}
      {isEditing && (
        <LabelReviewForm values={updatedValues} extraction={editorSource} photos={editorPhotos} focusField={editorTarget}
          isSaving={isBusy} error={editorError} onSave={saveCorrections} onClose={() => setIsEditing(false)} />
      )}
    </div>
  );
}
