import { useEffect, useRef, useState } from "react";
import LabelReviewForm from "./LabelReviewForm";
import LabelUploadForm from "./LabelUploadForm";
import NutritionReport from "./NutritionReport";
import ScanPreferences from "./ScanPreferences";
import { openCamera } from "../../../../food/frontend/src/camera.js";
import ProductQuestionAnswer from "./ProductQuestionAnswer";
import { buildProductQuestionContext } from "./productQuestionContext";
import { revokeInactiveImagePreviewUrls } from "../../components/imagePreviewUrls.js";
import Icon from "../../components/ui/Icon";
import Button from "../../components/ui/Button";
import { getApiErrorMessage, isAcceptedImage, prepareReviewData } from "./nutritionUtils.js";
import { EMPTY_CROP, MAX_LABEL_PHOTOS, prepareLabelPhoto, previewCrop } from "./labelPhotos.js";
import {
  buildLabelCorrections, buildProductAnalysisPayload, getComplianceStatusLabel,
  isRouteUnavailableStatus, normalizeProductAnalysisResponse, toLegacyLabelPayload,
} from "./productAnalysisUtils.js";
import "../../styles/label-results.css";

const DEFAULT_API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "/api/label").replace(/\/+$/, "");
const MAX_IMAGE_BYTES = 15 * 1024 * 1024;
const missingLabels = {
  basis: "measurement basis", nutrition: "nutrition values",
  ingredients: "ingredient list", serving_size_text: "serving size",
};
const packagingLabels = {
  name_of_food: "Product name",
  ingredient_list: "Ingredients",
  nutrition_information: "Nutrition information",
  allergen_declaration: "Allergen declaration",
  vegetarian_declaration: "Vegetarian symbol",
  fssai_license_number: "FSSAI license number",
  net_quantity: "Net quantity",
  date_markings: "Date markings",
};

function metadata(extraction) {
  if (!extraction) return null;
  return {
    fields: (extraction.fields ?? []).slice(0, 100).map((field) => ({
      field_name: field.field_name,
      field_type: field.field_type,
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
    ocr_quality: extraction.ocr_quality ?? null,
    symbol_detection: extraction.symbol_detection ?? null,
    validation: extraction.validation ?? null,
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

function PackagingChecks({ report }) {
  const fields = (report?.mandatory_declarations ?? []).filter((field) => packagingLabels[field.field_name]);
  if (!fields.length) return null;
  return (
    <details className="label-more">
      <summary>Packaging checks</summary>
      <ul className="label-result-rows">
        {fields.map((field) => (
          <li key={field.field_name} className="row row--between small label-check">
            <span>{packagingLabels[field.field_name]}</span>
            <span className="muted">{getComplianceStatusLabel(field.status)}</span>
          </li>
        ))}
      </ul>
    </details>
  );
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
  const [selected, setSelected] = useState(0);
  const [showUpload, setShowUpload] = useState(false);
  const [extraction, setExtraction] = useState(null);
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const [editorError, setEditorError] = useState("");
  const [isBusy, setIsBusy] = useState(false);
  const [scanPhase, setScanPhase] = useState("");
  const [isEditing, setIsEditing] = useState(false);
  const fileInputRef = useRef(null);
  const replaceFromPicker = useRef(null);
  const closeCamera = useRef(null);
  const resultSectionRef = useRef(null);
  const imagePreviewUrlsRef = useRef(new Set());
  const activeRequest = useRef(null);
  const reportRevision = useRef(0);
  const currentReport = report && (!report.owner || report.owner === accessToken) ? report : null;
  const visibleReport = showUpload ? null : currentReport;
  const hasPreferences = ["healthConditions", "allergens", "dietaryPreferences", "nutritionGoals"]
    .some((key) => preferences[key]?.length);
  useEffect(() => {
    const active = new Set(photos.map(({ url }) => url));
    revokeInactiveImagePreviewUrls(imagePreviewUrlsRef.current, active, (url) => URL.revokeObjectURL(url));
  }, [photos]);

  useEffect(() => {
    const ownedUrls = imagePreviewUrlsRef.current;
    return () => {
      closeCamera.current?.();
      activeRequest.current?.abort();
      revokeInactiveImagePreviewUrls(ownedUrls, null, (url) => URL.revokeObjectURL(url));
    };
  }, []);

  useEffect(() => {
    if (!visibleReport) return;
    const results = resultSectionRef.current;
    results?.parentElement.scrollIntoView({ block: "start", behavior: "instant" });
    results?.focus({ preventScroll: true });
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
      if (file.size > MAX_IMAGE_BYTES) {
        setError("Choose photos that are 15 MB or smaller.");
        continue;
      }
      if (added.length >= capacity) {
        setError("You can scan up to four photos of the same product.");
        break;
      }
      const url = URL.createObjectURL(file);
      imagePreviewUrlsRef.current.add(url);
      added.push({ file, url, rotation: 0, crop: EMPTY_CROP });
    }
    if (!added.length) return;
    if (replace == null) {
      setSelected(photos.length);
      setPhotos([...photos, ...added]);
    } else {
      setSelected(replace);
      setPhotos([...photos.slice(0, replace), ...added, ...photos.slice(replace + 1)]);
    }
  }

  function updatePhoto(changes) {
    setPhotos((previous) => previous.map((item, index) => index === selected
      ? { ...item, ...changes, result: null } : item));
  }

  function resetScan() {
    setPhotos([]);
    setSelected(0);
    setExtraction(null);
    setReport(null);
    setError("");
    setShowUpload(false);
  }

  async function analyze(values, source, confirmed, signal) {
    const payload = buildProductAnalysisPayload({
      ...values,
      explanationLevel,
      labelText: source?.scan_outcome === "review_required" ? "" : source?.ocr_text?.slice(0, 20000) ?? "",
      extractionMetadata: metadata(source),
      scanPreferences: hasPreferences || preferences.profileLoaded ? preferences : null,
      labelCorrections: confirmed ? buildLabelCorrections(values) : {},
      correctionsConfirmed: confirmed && Boolean(source),
    });
    const options = { method: "POST", signal, headers: { "Content-Type": "application/json" } };
    const response = await fetch(apiBaseUrl + "/analyze/product", {
      ...options,
      headers: {
        ...options.headers,
        ...(accessToken ? { Authorization: "Bearer " + accessToken } : {}),
      },
      body: JSON.stringify(payload),
    });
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
    const result = normalizeProductAnalysisResponse(data);
    return {
      result, values, confirmed, source, preview: photos[0], owner: accessToken, revision: ++reportRevision.current,
      context: buildProductQuestionContext(payload, result),
    };
  }

  async function runRequest(task, setRequestError) {
    if (activeRequest.current) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    let timedOut = false;
    const timeout = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, 180_000);
    setRequestError("");
    setIsBusy(true);
    try {
      await task(controller.signal);
    } catch (cause) {
      if (timedOut) {
        setRequestError("Reading the label took too long. Try cropping the photos or scanning fewer at a time.");
      } else if (!controller.signal.aborted) {
        setRequestError(cause instanceof TypeError ? "Could not connect to LabelLens. Try again." : cause.message);
      }
    } finally {
      clearTimeout(timeout);
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        if (!controller.signal.aborted || timedOut) setIsBusy(false);
      }
    }
  }

  function extractLabel(event) {
    event.preventDefault();
    if (!photos.length) return;
    void runRequest(async (signal) => {
      setScanPhase(photos.length === 1 ? "Reading the nutrition and ingredients on your label…"
        : `Reading and comparing ${photos.length} packaging photos…`);
      const body = new FormData();
      for (const photo of photos) body.append("file", await prepareLabelPhoto(photo));
      const data = await readResponse(await fetch(apiBaseUrl + "/extract/label", {
        method: "POST", signal, body,
      }), "Label extraction");
      setExtraction(data);
      setPhotos((previous) => previous.map((photo, index) => ({ ...photo, result: data.photos?.[index] })));
      if (data.scan_outcome === "insufficient" || data.validation?.identity_conflict) return;
      setScanPhase("Preparing your nutrition report…");
      const values = prepareReviewData(data);
      setReport(await analyze({
        ...values,
        ingredientsText: data.ingredients === null ? "" : values.ingredientsText,
      }, data, false, signal));
      setShowUpload(false);
    }, setError);
  }

  function saveCorrections(values) {
    return runRequest(async (signal) => {
      const source = visibleReport?.source ?? extraction;
      const hasValues = [values.productName, values.ingredientsText, values.declaredAllergenText,
        values.mayContainText, values.brand, values.netQuantity, values.dietaryDeclaration, values.servingsPerPackage,
        ...Object.values(values.nutrients), ...Object.values(values.additionalNutrients).map(({ value }) => value)]
        .some((value) => value?.trim());
      if (!hasValues) throw new Error("Enter a product detail, ingredient or nutrition value to start the analysis.");
      setReport(await analyze(values, source, true, signal));
      setError("");
      setIsEditing(false);
      setShowUpload(false);
    }, setEditorError);
  }

  function openEditor() {
    setEditorError("");
    setIsEditing(true);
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
  const first = visibleReport?.preview && photos.find((photo) => photo.url === visibleReport.preview.url);
  const missing = (reportSource?.validation?.missing ?? []).map((key) => missingLabels[key]).filter(Boolean);
  const editorSource = reportSource ?? extraction;
  const updatedValues = visibleReport?.confirmed ? visibleReport.values : prepareReviewData(editorSource ?? {});
  return (
    <div className={"label-consumer stack stack--lg" + (visibleReport ? " label-consumer--report" : "")}>
      {visibleReport ? (
        <>
          <header className="label-result-header">
            {first && <div className="label-result-thumbnail">
              <img src={first.url} alt="Scanned package label" style={{
                rotate: ((first.rotation + (first.result?.rotation ?? 0)) % 360) + "deg",
                clipPath: previewCrop(first.crop, first.rotation),
              }} />
            </div>}
            <div className="stack stack--xs label-result-title">
              <h1>{currentReport.result.product_overview?.name || "Label results"}</h1>
              {reportSource?.scan_outcome === "partial" && !currentReport.confirmed &&
                <p className="small muted">{missing.length ? `Missing from this scan: ${missing.join(", ")}.` : "Some label information is unavailable."} Review the values or add another photo.</p>}
              {currentReport.result.product_overview?.brand && <p className="small muted">{currentReport.result.product_overview.brand}</p>}
              {reportSource?.scan_outcome === "review_required" && !currentReport.confirmed &&
                <p className="small muted">Some readings need review. Compare the detected values with the package.</p>}
              {reportSource?.processing?.multiple_table_regions && !currentReport.confirmed &&
                <p className="small muted">More than one nutrition panel is visible. Crop to the panel for this product.</p>}
              {reportSource?.photos?.some((photo) => photo.error) &&
                <p className="small muted">A packaging photo could not be processed. Open Add or retake photos to review it.</p>}
            </div>
            <div className="label-result-actions">
              <Button variant="outline" size="sm" onClick={openEditor}>
                <Icon name="settings" size={16} />
                Edit Detected Values
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setShowUpload(true)}>Add or retake photos</Button>
              <Button variant="ghost" size="sm" onClick={resetScan}>Scan another label</Button>
            </div>
          </header>
          <NutritionReport analysisResult={currentReport.result} servingSize={currentReport.values.servingSize}
            extraction={currentReport.confirmed ? null : reportSource} resultSectionRef={resultSectionRef} />
          <div className="stack stack--xs">
            <PackagingChecks report={currentReport.result.compliance_report} />
            <details className="label-more" key={currentReport.revision}>
              <summary>Ask about this label</summary>
              <ProductQuestionAnswer apiBaseUrl={apiBaseUrl} productContext={currentReport.context}
                explanationLevel={explanationLevel} accessToken={accessToken} onAuthExpired={onAuthExpired} />
            </details>
          </div>
        </>
      ) : (
        <>
          <header className="label-upload-header stack stack--xs">
            <span className="label-upload-mark"><Icon name="scan" size={27} /></span>
            <h1>Scan a food label</h1>
            <p className="muted">Understand the nutrition, allergens and ingredients on a food package.</p>
          </header>
          <ScanPreferences preferences={preferences} onChange={onChangeScanPreferences}
            onSave={onSavePreferences} signedIn={Boolean(accessToken)} saving={isSavingPreferences}
            notice={preferenceNotice} noticeKind={preferenceNoticeKind} busy={isBusy} />
          {currentReport && <Button variant="ghost" size="sm" disabled={isBusy} onClick={() => setShowUpload(false)}>Back to results</Button>}
          <LabelUploadForm fileInputRef={fileInputRef} photos={photos} selected={selected} onSelectPhoto={setSelected}
            uploadError={error} isUploading={isBusy && !isEditing} scanPhase={scanPhase} onSelectImages={(files) => {
              const replace = replaceFromPicker.current;
              replaceFromPicker.current = null;
              selectImages(files, replace);
            }}
            onPickFiles={() => chooseFiles()} onDropFiles={(files) => selectImages(files)}
            onSubmit={extractLabel} onManualEntry={openEditor} onCamera={showCamera}
            onRotate={() => {
              const photo = photos[selected];
              updatePhoto({ rotation: (photo.rotation + (photo.result?.rotation ?? 0) + 90) % 360, crop: EMPTY_CROP });
            }}
            onCrop={(crop) => {
              const photo = photos[selected];
              updatePhoto({ crop, rotation: (photo.rotation + (photo.result?.rotation ?? 0)) % 360 });
            }}
            onRemove={() => {
              setPhotos(photos.filter((_, index) => index !== selected));
              setSelected(Math.max(0, Math.min(selected, photos.length - 2)));
            }}
            extraction={extraction} hasPreferences={hasPreferences} />
        </>
      )}
      {isEditing && (
        <LabelReviewForm values={updatedValues} extraction={editorSource}
          isSaving={isBusy} error={editorError} onSave={saveCorrections} onClose={() => setIsEditing(false)} />
      )}
    </div>
  );
}
