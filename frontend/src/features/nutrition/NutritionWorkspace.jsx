import { useEffect, useRef, useState } from "react";
import LabelReviewForm from "./LabelReviewForm";
import LabelUploadForm from "./LabelUploadForm";
import NutritionReport from "./NutritionReport";
import ScanPreferences from "./ScanPreferences";
import { openCamera, rotatePhoto } from "../../../../food/frontend/src/camera.js";
import ProductQuestionAnswer from "./ProductQuestionAnswer";
import { buildProductQuestionContext } from "./productQuestionContext";
import { revokeInactiveImagePreviewUrls } from "../../components/imagePreviewUrls.js";
import Icon from "../../components/ui/Icon";
import Button from "../../components/ui/Button";
import { getApiErrorMessage, isAcceptedImage, prepareReviewData } from "./nutritionUtils.js";
import {
  buildLabelCorrections, buildProductAnalysisPayload, getComplianceStatusLabel,
  isRouteUnavailableStatus, normalizeProductAnalysisResponse, toLegacyLabelPayload,
} from "./productAnalysisUtils.js";
import "../../styles/label-results.css";

const DEFAULT_API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "/api/label").replace(/\/+$/, "");
const MAX_IMAGE_BYTES = 15 * 1024 * 1024;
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
  const [selectedImage, setSelectedImage] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [extraction, setExtraction] = useState(null);
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const [editorError, setEditorError] = useState("");
  const [isBusy, setIsBusy] = useState(false);
  const [scanPhase, setScanPhase] = useState("");
  const [isEditing, setIsEditing] = useState(false);
  const [manualRotation, setManualRotation] = useState(0);
  const [detectedRotation, setDetectedRotation] = useState(0);
  const fileInputRef = useRef(null);
  const closeCamera = useRef(null);
  const resultSectionRef = useRef(null);
  const imagePreviewUrlsRef = useRef(new Set());
  const activeRequest = useRef(null);
  const reportRevision = useRef(0);
  const currentReport = report && (!report.owner || report.owner === accessToken) ? report : null;
  const hasPreferences = ["healthConditions", "allergens", "dietaryPreferences", "nutritionGoals"]
    .some((key) => preferences[key]?.length);
  const rotation = (manualRotation + detectedRotation) % 360;

  useEffect(() => {
    revokeInactiveImagePreviewUrls(imagePreviewUrlsRef.current, previewUrl, (url) => URL.revokeObjectURL(url));
  }, [previewUrl]);

  useEffect(() => {
    const ownedUrls = imagePreviewUrlsRef.current;
    return () => {
      closeCamera.current?.();
      activeRequest.current?.abort();
      revokeInactiveImagePreviewUrls(ownedUrls, null, (url) => URL.revokeObjectURL(url));
    };
  }, []);

  useEffect(() => {
    if (!currentReport) return;
    const results = resultSectionRef.current;
    results?.parentElement.scrollIntoView({ block: "start", behavior: "instant" });
    results?.focus({ preventScroll: true });
  }, [currentReport]);

  function selectImage(file) {
    if (isBusy) return;
    setError("");
    setExtraction(null);
    setReport(null);
    setSelectedImage(null);
    setPreviewUrl("");
    setManualRotation(0);
    setDetectedRotation(0);
    if (!file) return;
    if (!isAcceptedImage(file)) {
      setError("Choose a JPEG, PNG or WebP photo.");
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setError("Choose a photo that is 15 MB or smaller.");
      return;
    }
    const url = URL.createObjectURL(file);
    imagePreviewUrlsRef.current.add(url);
    setPreviewUrl(url);
    setSelectedImage(file);
  }

  async function analyze(values, source, confirmed, signal) {
    const payload = buildProductAnalysisPayload({
      ...values,
      explanationLevel,
      labelText: source?.ocr_text?.slice(0, 20000) ?? "",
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
      result, values, confirmed, owner: accessToken, revision: ++reportRevision.current,
      context: buildProductQuestionContext(payload, result),
    };
  }

  async function runRequest(task, setRequestError) {
    if (activeRequest.current) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    setRequestError("");
    setIsBusy(true);
    try {
      await task(controller.signal);
    } catch (cause) {
      if (!controller.signal.aborted) {
        setRequestError(cause instanceof TypeError ? "Could not connect to LabelLens. Try again." : cause.message);
      }
    } finally {
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        if (!controller.signal.aborted) setIsBusy(false);
      }
    }
  }

  function extractLabel(event) {
    event.preventDefault();
    if (!selectedImage) return;
    void runRequest(async (signal) => {
      setScanPhase("Reading the nutrition and ingredients on your label…");
      const body = new FormData();
      const image = manualRotation ? await rotatePhoto(selectedImage, manualRotation) : selectedImage;
      body.append("file", image);
      const data = await readResponse(await fetch(apiBaseUrl + "/extract/label", {
        method: "POST", signal, body,
      }), "Label extraction");
      setExtraction(data);
      setDetectedRotation(data.processing?.orientation_rotation_degrees ?? 0);
      if (data.scan_outcome === "insufficient") return;
      setScanPhase("Preparing your nutrition report…");
      const values = prepareReviewData(data);
      setReport(await analyze({
        ...values,
        ingredientsText: data.ingredients === null ? "" : values.ingredientsText,
      }, data, false, signal));
    }, setError);
  }

  function saveCorrections(values) {
    return runRequest(async (signal) => {
      setReport(await analyze(values, extraction, true, signal));
      setError("");
      setIsEditing(false);
    }, setEditorError);
  }

  function openEditor() {
    setEditorError("");
    setIsEditing(true);
  }

  function showCamera() {
    closeCamera.current = openCamera({
      label: true,
      onPhoto: selectImage,
      onUpload: () => fileInputRef.current?.click(),
    });
  }

  return (
    <div className={"label-consumer stack stack--lg" + (currentReport ? " label-consumer--report" : "")}>
      {currentReport ? (
        <>
          <header className="label-result-header">
            {previewUrl && <div className="label-result-thumbnail">
              <img src={previewUrl} alt="Scanned package label" style={{ rotate: rotation + "deg" }} />
            </div>}
            <div className="stack stack--xs label-result-title">
              <h1>{currentReport.result.product_overview?.name || "Label results"}</h1>
              {extraction?.scan_outcome === "partial" && !currentReport.confirmed &&
                <p className="small muted">Partial scan. Some label information is unavailable. Review or edit the detected values.</p>}
              {extraction?.processing?.multiple_table_regions && !currentReport.confirmed &&
                <p className="small muted">Multiple panels were detected. Upload one package panel for a fuller assessment.</p>}
            </div>
            <div className="label-result-actions">
              <Button variant="outline" size="sm" onClick={openEditor}>
                <Icon name="settings" size={16} />
                Edit Detected Values
              </Button>
              <Button variant="ghost" size="sm" onClick={() => selectImage(null)}>Scan another label</Button>
            </div>
          </header>
          <NutritionReport analysisResult={currentReport.result} servingSize={currentReport.values.servingSize}
            resultSectionRef={resultSectionRef} />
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
          <LabelUploadForm fileInputRef={fileInputRef} selectedImage={selectedImage} previewUrl={previewUrl}
            uploadError={error} isUploading={isBusy && !isEditing} scanPhase={scanPhase} onSelectImage={selectImage}
            onSubmit={extractLabel} onManualEntry={openEditor} onCamera={showCamera}
            onRotate={() => { setManualRotation((rotation + 90) % 360); setDetectedRotation(0); }}
            rotation={rotation} insufficient={extraction?.scan_outcome === "insufficient"} hasPreferences={hasPreferences} />
        </>
      )}
      {isEditing && (
        <LabelReviewForm values={currentReport?.confirmed ? currentReport.values : prepareReviewData(extraction ?? {})}
          isSaving={isBusy} error={editorError} onSave={saveCorrections} onClose={() => setIsEditing(false)} />
      )}
    </div>
  );
}
