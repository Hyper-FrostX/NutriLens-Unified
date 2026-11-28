import { useEffect, useRef, useState } from "react";
import Button from "./ui/Button";
import Icon from "./ui/Icon";
import Spinner from "./ui/Spinner";
import { revokeInactiveImagePreviewUrls } from "./imagePreviewUrls.js";
import ImageProcessingDisclosure from "./ImageProcessingDisclosure";
import {
  MAX_INGREDIENT_TEXT_LENGTH,
  validateIngredientText,
} from "../features/nutrition/ingredientReview.js";

const MAX_IMAGE_BYTES = 15 * 1024 * 1024;
const ACCEPTED_IMAGE_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);

const PRESETS = [
  {
    title: "Bakery with Dough Conditioners",
    text: "Enriched wheat flour, water, high fructose corn syrup, potassium bromate, calcium propionate, salt, soy lecithin",
    description: "Contains flour improver (potassium bromate), mold inhibitor, and natural lecithin",
  },
  {
    title: "Citrus Soft Drink",
    text: "Carbonated water, high fructose corn syrup, citric acid, brominated vegetable oil (BVO), sodium benzoate, yellow 5",
    description: "Contains BVO stabilizer, sodium benzoate preservative, and yellow 5 azo dye",
  },
  {
    title: "Whitened Confectionery",
    text: "Sugar, corn syrup, titanium dioxide (E171), red 40, citric acid, carnauba wax",
    description: "Features titanium dioxide whitening agent and red 40 food coloring",
  },
  {
    title: "Diet Carbonated Beverage",
    text: "Carbonated water, caramel color IV (E150d), aspartame, acesulfame potassium, phosphoric acid, citric acid",
    description: "Features intense artificial sweeteners and ammoniated caramel color",
  },
  {
    title: "Oat, Honey & Almond Granola",
    text: "Organic rolled oats, wildflower honey, coconut oil, roasted almonds, cinnamon, sea salt",
    description: "Example ingredient list with oats, honey, almonds, cinnamon, and salt",
  },
];

export default function AdditiveScanner({ apiBaseUrl }) {
  const [ingredientsText, setIngredientsText] = useState("");
  const [extractedIngredientsText, setExtractedIngredientsText] = useState("");
  const [analyzedIngredientsText, setAnalyzedIngredientsText] = useState("");
  const [analysisSource, setAnalysisSource] = useState("");
  const [scanResult, setScanResult] = useState(null);
  const [isScanning, setIsScanning] = useState(false);
  const [error, setError] = useState("");
  const [isUploadingImage, setIsUploadingImage] = useState(false);
  const [scannedImageName, setScannedImageName] = useState("");
  const [scannedPreviewUrl, setScannedPreviewUrl] = useState("");
  const [foodSuggestions, setFoodSuggestions] = useState([]);
  const [dietaryAdvice, setDietaryAdvice] = useState("");
  const [visionProvider, setVisionProvider] = useState("rule_based");
  const fileInputRef = useRef(null);
  const imagePreviewUrlsRef = useRef(new Set());

  useEffect(() => {
    revokeInactiveImagePreviewUrls(
      imagePreviewUrlsRef.current,
      scannedPreviewUrl,
      (url) => URL.revokeObjectURL(url)
    );
  }, [scannedPreviewUrl]);

  useEffect(
    () => () => {
      revokeInactiveImagePreviewUrls(imagePreviewUrlsRef.current, null, (url) =>
        URL.revokeObjectURL(url)
      );
    },
    []
  );

  async function handleImageUpload(file) {
    if (!file) return;
    setError("");
    setScanResult(null);
    setExtractedIngredientsText("");
    setIngredientsText("");
    setAnalyzedIngredientsText("");
    setFoodSuggestions([]);
    setDietaryAdvice("");
    setScannedImageName("");
    setScannedPreviewUrl("");
    if (!ACCEPTED_IMAGE_TYPES.has(file.type)) {
      setError("Choose a JPEG, PNG, or WebP image.");
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setError("Image must be 15 MB or smaller.");
      return;
    }

    setIsUploadingImage(true);
    setScannedImageName(file.name);
    const objectUrl = URL.createObjectURL(file);
    imagePreviewUrlsRef.current.add(objectUrl);
    setScannedPreviewUrl(objectUrl);

    try {
      const formData = new FormData();
      formData.append("file", file);
      const response = await fetch(`${apiBaseUrl}/extract/label`, {
        method: "POST",
        body: formData,
      });

      if (!response.ok) {
        let msg = `Image analysis failed (HTTP ${response.status})`;
        try {
          const errData = await response.json();
          if (errData?.detail) msg = errData.detail;
        } catch {
          // ignore
        }
        throw new Error(msg);
      }

      const data = await response.json();
      const text =
        data.ingredients_text ||
        (Array.isArray(data.ingredients) ? data.ingredients.join(", ") : "");
      const validatedText = validateIngredientText(text);
      if (!validatedText.valid) {
        throw new Error(
          "Could not detect usable ingredient text in this image. Please enter ingredients manually or try a clearer photo."
        );
      }

      setExtractedIngredientsText(validatedText.text);
      setIngredientsText(validatedText.text);
      if (Array.isArray(data.food_suggestions) && data.food_suggestions.length > 0) {
        setFoodSuggestions(data.food_suggestions);
      } else {
        setFoodSuggestions([]);
      }
      setDietaryAdvice(data.dietary_advice || "");
      setVisionProvider(data.vision_provider || "rule_based");
    } catch (err) {
      setError(err.message || "Failed to extract label text.");
    } finally {
      setIsUploadingImage(false);
    }
  }

  async function runScan(textToScan) {
    const text = typeof textToScan === "string" ? textToScan : ingredientsText;
    const validatedText = validateIngredientText(text);
    if (!validatedText.valid) {
      setError(validatedText.error);
      return;
    }

    setError("");
    setScanResult(null);
    setIsScanning(true);

    try {
      const response = await fetch(`${apiBaseUrl}/analyze/ingredients`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ingredients_text: validatedText.text }),
      });

      if (!response.ok) {
        let msg = `Request failed (HTTP ${response.status})`;
        try {
          const data = await response.json();
          if (data?.detail) msg = data.detail;
        } catch {
          // ignore
        }
        throw new Error(msg);
      }

      const result = await response.json();
      setScanResult(result);
      setAnalyzedIngredientsText(validatedText.text);
      setAnalysisSource(
        extractedIngredientsText
          ? validatedText.text === extractedIngredientsText
            ? "Reviewed OCR text"
            : "User-corrected OCR text"
          : "Manually entered text"
      );
    } catch (err) {
      setError(
        err instanceof TypeError
          ? `Could not connect to LabelLens API at ${apiBaseUrl}. Ensure the backend is running.`
          : err.message
      );
    } finally {
      setIsScanning(false);
    }
  }

  function handlePresetSelect(presetText) {
    setExtractedIngredientsText("");
    setAnalyzedIngredientsText("");
    setAnalysisSource("");
    setScannedImageName("");
    setScannedPreviewUrl("");
    setFoodSuggestions([]);
    setDietaryAdvice("");
    setIngredientsText(presetText);
    runScan(presetText);
  }

  function updateIngredientsText(value) {
    setIngredientsText(value);
    setScanResult(null);
    setAnalyzedIngredientsText("");
    setAnalysisSource("");
    if (extractedIngredientsText && value.trim() !== extractedIngredientsText) {
      setFoodSuggestions([]);
      setDietaryAdvice("");
    }
  }

  function getVerdictDetails(result) {
    if (!result || result.total_additives_detected === 0) {
      return {
        panelClass: "panel",
        chipClass: "chip chip--brand",
        title: "No Catalog Matches",
        subtitle:
          result?.total_ingredients_scanned > 0
            ? "No current catalog entry matched. This does not establish ingredient absence or product safety."
            : "Enter an ingredient list to begin scanning.",
      };
    }

    if (result.counts.review_required > 0) {
      return {
        panelClass: "panel panel--warn",
        chipClass: "chip chip--warn",
        title: `${result.counts.review_required} Entr${result.counts.review_required > 1 ? "ies" : "y"} Require Review`,
        subtitle:
          "Legacy health and regulatory claims are withheld until authoritative sources are verified.",
      };
    }

    if (result.counts.informational > 0) {
      return {
        panelClass: "panel panel--info",
        chipClass: "chip chip--brand",
        title: "Verified Information Found",
        subtitle:
          "Verified source facts do not determine exposure or risk from a particular product.",
      };
    }

    return {
      panelClass: "panel panel--warn",
      chipClass: "chip",
      title: "No Health Assessment Available",
      subtitle: "Ingredient identity alone cannot establish product safety or risk.",
    };
  }

  const verdict = getVerdictDetails(scanResult);

  return (
    <div className="split anim-rise">
      <section className="card card--pad-lg stack">
        <div className="card__head">
          <div>
            <p className="eyebrow">Ingredient scanner</p>
            <h2 className="card__title" style={{ fontSize: "var(--step-2)" }}>
              Check for Additives &amp; Ingredients
            </h2>
          </div>
          <span className="chip">Catalog-backed</span>
        </div>

        <p className="small muted">
          Paste ingredients text or upload a label photo. LabelLens identifies additives from a
          curated scientific knowledge base, highlights functional purpose, and shows verification
          status.
        </p>

        <div className="result-row stack stack--xs">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
            className="visually-hidden"
            onChange={(event) => {
              void handleImageUpload(event.target.files?.[0]);
              event.currentTarget.value = "";
            }}
          />
          <div className="row row--between">
            <div className="row row--tight">
              <Icon name="camera" size={17} />
              <span className="small strong">Extract ingredient text from a label photo</span>
            </div>
            {scannedImageName ? (
              <div className="row row--tight">
                {scannedPreviewUrl && (
                  <img
                    src={scannedPreviewUrl}
                    alt="Scanned label thumbnail"
                    style={{ width: 32, height: 32, borderRadius: 6, objectFit: "cover" }}
                  />
                )}
                <span className="xsmall muted truncate" style={{ maxWidth: 140 }}>
                  {scannedImageName}
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={isUploadingImage}
                >
                  Change
                </Button>
              </div>
            ) : (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => fileInputRef.current?.click()}
                disabled={isUploadingImage}
              >
                {isUploadingImage ? (
                  <>
                    <Spinner />
                    <span>Analyzing…</span>
                  </>
                ) : (
                  <>
                    <Icon name="upload" size={15} />
                    <span>Upload photo</span>
                  </>
                )}
              </Button>
            )}
          </div>
          <div className="xsmall faint">
            <ImageProcessingDisclosure />
          </div>
        </div>

        <div className="stack stack--xs">
          <span className="eyebrow">Try a sample label</span>
          <div className="row">
            {PRESETS.map((preset, idx) => (
              <button
                key={idx}
                type="button"
                className="chip chip--select"
                title={preset.description}
                onClick={() => handlePresetSelect(preset.text)}
              >
                {preset.title}
              </button>
            ))}
          </div>
        </div>

        <form
          className="stack stack--sm"
          onSubmit={(e) => {
            e.preventDefault();
            runScan();
          }}
        >
          {extractedIngredientsText && (
            <section className="panel panel--info stack stack--xs" aria-labelledby="ocr-source-title">
              <h3 id="ocr-source-title" className="small strong">
                Original OCR extraction
              </h3>
              <p className="xsmall muted">This text is read-only evidence from the uploaded image.</p>
              <pre className="evidence-pre">{extractedIngredientsText}</pre>
            </section>
          )}

          <label className="field" htmlFor="ingredients-input">
            <span className="field__label">
              {extractedIngredientsText ? "Reviewed ingredients list (editable)" : "Ingredients list"}
            </span>
            <span className="field__hint">
              {extractedIngredientsText
                ? "Check and correct the OCR text. Only this edited field is submitted for analysis."
                : "Comma-separated ingredients (e.g. “wheat flour, water, titanium dioxide (E171), citric acid”)"}
            </span>
            <textarea
              id="ingredients-input"
              className="textarea"
              rows={5}
              maxLength={MAX_INGREDIENT_TEXT_LENGTH}
              placeholder="e.g. Enriched flour, water, high fructose corn syrup, potassium bromate, citric acid..."
              value={ingredientsText}
              onChange={(e) => updateIngredientsText(e.target.value)}
            />
          </label>

          {extractedIngredientsText && (
            <p className="xsmall faint" role="status">
              {ingredientsText.trim() === extractedIngredientsText
                ? "Reviewed text is unchanged from OCR."
                : "Reviewed text has been edited by you."}
            </p>
          )}

          {error && (
            <div className="panel panel--danger" role="alert">
              <p className="small">{error}</p>
            </div>
          )}

          <div className="row">
            <Button
              type="submit"
              variant="primary"
              size="lg"
              className="grow"
              disabled={isScanning || !ingredientsText.trim()}
            >
              {isScanning ? (
                <>
                  <Spinner />
                  <span>Scanning ingredients…</span>
                </>
              ) : (
                <>
                  <Icon name="search" size={17} />
                  <span>
                    {extractedIngredientsText
                      ? "Analyze reviewed ingredients"
                      : "Scan for additives"}
                  </span>
                </>
              )}
            </Button>

            {ingredientsText && (
              <Button
                type="button"
                variant="outline"
                size="lg"
                onClick={() => {
                  setIngredientsText("");
                  setExtractedIngredientsText("");
                  setAnalyzedIngredientsText("");
                  setAnalysisSource("");
                  setScannedImageName("");
                  setScannedPreviewUrl("");
                  setScanResult(null);
                  setFoodSuggestions([]);
                  setDietaryAdvice("");
                  setError("");
                }}
              >
                Clear
              </Button>
            )}
          </div>
        </form>

        <div className="panel stack stack--xs">
          <div className="row row--tight">
            <Icon name="sparkle" size={16} />
            <strong className="small">The Scientific Approach</strong>
          </div>
          <p className="xsmall muted">
            Food additives serve different technical purposes. Review each entry&apos;s source and
            verification state; a catalog match does not establish product exposure, safety, or
            health effects.
          </p>
        </div>
      </section>

      <section className="card card--pad-lg stack" aria-live="polite">
        {scanResult ? (
          <div className="stack">
            <div className="card__head">
              <p className="eyebrow">Evaluation summary</p>
              {analysisSource && <span className="chip">{analysisSource}</span>}
            </div>

            {analyzedIngredientsText && (
              <p className="xsmall faint num">
                {analyzedIngredientsText.length} characters submitted.
              </p>
            )}

            <div className={`${verdict.panelClass} stack stack--xs`}>
              <span className={verdict.chipClass} style={{ width: "fit-content" }}>
                Overall Assessment
              </span>
              <h3 className="card__title" style={{ fontSize: "var(--step-1)" }}>
                {verdict.title}
              </h3>
              <p className="small muted">{verdict.subtitle}</p>
            </div>

            <div className="grid grid--auto">
              <div className="result-row stat">
                <span className="stat__label">Scanned</span>
                <strong className="stat__value num">{scanResult.total_ingredients_scanned}</strong>
              </div>
              <div className="result-row stat">
                <span className="stat__label">Review Required</span>
                <strong className="stat__value num" style={{ color: "var(--warn)" }}>
                  {scanResult.counts.review_required}
                </strong>
              </div>
              <div className="result-row stat">
                <span className="stat__label">Verified Info</span>
                <strong className="stat__value num" style={{ color: "var(--brand)" }}>
                  {scanResult.counts.informational}
                </strong>
              </div>
            </div>

            {scanResult.matched_additives.length > 0 ? (
              <div className="stack stack--sm">
                <h4 className="eyebrow">
                  Identified Additives ({scanResult.matched_additives.length})
                </h4>
                <div className="result-list">
                  {scanResult.matched_additives.map((additive) => {
                    const isReview = additive.verification_status === "REVIEW_REQUIRED";
                    const levelLabel = isReview
                      ? "Review required"
                      : additive.verification_status === "PROVISIONAL"
                        ? "Provisional"
                        : "Verified facts";

                    return (
                      <article className="result-row stack stack--xs" key={additive.id}>
                        <div className="result-row__head">
                          <div className="row row--tight">
                            <strong>{additive.name}</strong>
                            {additive.e_number && <span className="chip">{additive.e_number}</span>}
                          </div>
                          <span className={`chip ${isReview ? "chip--warn" : "chip--brand"}`}>
                            {levelLabel}
                          </span>
                        </div>
                        <p className="xsmall faint">
                          Detected in: &ldquo;{additive.detected_in_ingredient}&rdquo;
                        </p>
                        <p className="small muted">
                          <strong style={{ color: "var(--text)" }}>Purpose:</strong>{" "}
                          {additive.purpose}
                        </p>
                        <p className="small muted">
                          <strong style={{ color: "var(--text)" }}>Evidence:</strong>{" "}
                          {additive.concern_summary}
                        </p>
                        <p className="small muted">
                          <strong style={{ color: "var(--text)" }}>Regulatory:</strong>{" "}
                          {additive.regulatory_status}
                        </p>
                        <p className="xsmall muted">{additive.recommendation}</p>
                        <p className="xsmall faint">
                          Source: {additive.evidence_source || "No verified source citation"}
                          {additive.evidence_url ? ` — ${additive.evidence_url}` : ""}
                        </p>
                      </article>
                    );
                  })}
                </div>
              </div>
            ) : (
              <div className="empty" style={{ paddingBlock: "var(--space-md)" }}>
                <div className="empty__icon">
                  <Icon name="check" size={26} />
                </div>
                <h4 className="empty__title">No Catalog Matches</h4>
                <p className="empty__text">
                  No current catalog entry matched. This does not establish ingredient absence,
                  product safety, or a complete label review.
                </p>
              </div>
            )}

            {scanResult.unmatched_ingredients.length > 0 && (
              <div className="stack stack--xs">
                <span className="eyebrow">Base &amp; Natural Ingredients</span>
                <div className="ingredient-chips">
                  {scanResult.unmatched_ingredients.map((item, index) => (
                    <span className="chip" key={index}>
                      {item}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {foodSuggestions?.length > 0 && (
              <div className="panel panel--info stack stack--sm">
                <div className="row row--between">
                  <strong className="small">General Food Suggestions</strong>
                  <span className="chip">
                    {visionProvider === "gemini"
                      ? "AI-generated ideas · not verified"
                      : "General food ideas"}
                  </span>
                </div>
                <p className="xsmall muted">
                  General suggestions only—not personalized or verified comparisons with this
                  product.
                </p>
                {dietaryAdvice && <p className="small muted">{dietaryAdvice}</p>}
                <div className="grid grid--auto">
                  {foodSuggestions.map((item, index) => (
                    <article className="result-row stack stack--xs" key={`${item.name}-${index}`}>
                      <span className="chip" style={{ width: "fit-content" }}>
                        {item.category}
                      </span>
                      <strong className="small">{item.name}</strong>
                      <p className="xsmall muted">{item.reason}</p>
                    </article>
                  ))}
                </div>
              </div>
            )}

            <p className="xsmall faint">{scanResult.guidance_note}</p>
          </div>
        ) : (
          <div className="empty">
            <div className="empty__icon">
              <Icon name="ingredients" size={28} />
            </div>
            <h2 className="empty__title">Additive scan results will appear here</h2>
            <p className="empty__text">
              Enter or select an ingredients list on the left to scan for additives, analyze their
              purpose, and review evidence-based concern levels.
            </p>
            <div className="row">
              <span className="chip">Source-aware records</span>
              <span className="chip">Review status shown</span>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
