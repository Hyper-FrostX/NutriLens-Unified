import { useState } from "react";
import Icon from "../../components/ui/Icon";
import Button from "../../components/ui/Button";
import Spinner from "../../components/ui/Spinner";
import { LABEL_SCAN_DISCLOSURES } from "../../components/imageProcessingDisclosureText.js";
import LabelPhotoPreview from "./LabelPhotoPreview";
import { EMPTY_CROP, MAX_LABEL_PHOTOS, rotateCrop } from "./labelPhotos.js";

const opposite = { top: "bottom", right: "left", bottom: "top", left: "right" };
const qualityAdvice = {
  small_image: "Move closer or use a higher-resolution photo.",
  low_contrast: "Use brighter, even light so the text stands out.",
  blur: "Hold the camera steady and wait for the small print to focus.",
  possible_glare: "Tilt the package away from direct light to reduce glare.",
};
const photoRoles = [
  ["auto", "Automatic"],
  ["front", "Front of package"],
  ["nutrition", "Nutrition panel"],
  ["ingredients", "Ingredients and allergens"],
  ["barcode", "Barcode or packaging details"],
];
const photoAdvice = {
  nutrition: "Keep the heading, units and every nutrition column in the frame.",
  ingredients: "Keep the complete ingredient list and any allergen or shared-equipment statements in the frame.",
  barcode: "Keep the whole barcode and the blank margins at both ends in the frame.",
};

export default function LabelUploadForm({
  fileInputRef, photos, selected, onSelectPhoto, uploadError, isUploading, scanPhase,
  onSelectImages, onPickFiles, onDropFiles, onSubmit, onManualEntry, onCamera, onRotate, onCrop, onRemove,
  extraction, hasPreferences, onRole, onCancel, scanMode, onScanMode,
}) {
  const [isDragOver, setIsDragOver] = useState(false);
  const photo = photos[selected];
  const result = photo?.result;
  const crop = photo && rotateCrop(photo.crop, result?.rotation ?? 0);
  const quality = (result?.quality?.issues ?? []).map((issue) => qualityAdvice[issue]).filter(Boolean);
  const insufficient = extraction?.scan_outcome === "insufficient";
  const identityConflict = extraction?.validation?.identity_conflict;
  const atLimit = photos.length >= MAX_LABEL_PHOTOS;

  return (
    <form className={"stack anim-rise label-upload" + (photo ? " card card--pad-lg" : "")} aria-label="Scan a food label" onSubmit={onSubmit}
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        if (!isUploading) setIsDragOver(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setIsDragOver(false);
      }}
      onDrop={(event) => {
        if (!event.dataTransfer.files.length) return;
        event.preventDefault();
        setIsDragOver(false);
        if (!isUploading) onDropFiles(Array.from(event.dataTransfer.files));
      }}>
      <input
        ref={fileInputRef} className="sr-only" type="file" tabIndex={-1} aria-label="Label photo"
        accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" disabled={isUploading} multiple
        onChange={(event) => {
          onSelectImages(Array.from(event.target.files ?? []));
          event.currentTarget.value = "";
        }}
      />
      {photo ? (
        <>
          {photos.length > 1 && <div className="label-photo-tabs" aria-label="Packaging photos">
            {photos.map((item, index) => (
              <Button key={item.url} type="button" variant="outline" size="sm"
                aria-pressed={selected === index} disabled={isUploading} onClick={() => onSelectPhoto(index)}>
                Photo {index + 1}
              </Button>
            ))}
          </div>}
          <LabelPhotoPreview photo={photo} alt={`Packaging photo ${selected + 1} of ${photos.length}`}
            className={`label-upload-preview${isDragOver ? " is-over" : ""}`} />
          <label className="field">
            <span className="field__label">Photo shows</span>
            <select className="select" value={photo.role ?? "auto"} disabled={isUploading}
              onChange={(event) => onRole(event.target.value)}>
              {photoRoles.map(([role, label]) => <option key={role} value={role}>{label}</option>)}
            </select>
            {(photoAdvice[photo.role] || (photo.role === "nutrition" && scanMode === "ai")) && <span className="small muted">
              {photoAdvice[photo.role]}{photo.role === "nutrition" && scanMode === "ai"
                && " AI Scan may make one additional Gemini request with a crop of this panel; disagreeing amounts are withheld for review."}
            </span>}
          </label>
          {result?.error && <p className="small" role="alert">{result.error}</p>}
          {result?.duplicate_of && <p className="small muted">Same image as photo {result.duplicate_of}.</p>}
          {quality.length > 0 && <ul className="label-photo-quality small">
            {quality.map((advice) => <li key={advice}>{advice}</li>)}
          </ul>}
          {insufficient && (
            <div className="panel panel--warn small" role="status">
              <p>We couldn't read enough information from this label. Try taking a clearer photo.</p>
              {hasPreferences && <p>A personalized assessment needs more readable label information.</p>}
            </div>
          )}
          {identityConflict && <p className="panel panel--warn small" role="status">
            These photos may show different products. Remove any photo from another package, or verify the readings against one package.
          </p>}
          <div className="label-result-actions">
            <Button type="button" variant="outline" onClick={() => onCamera(selected)} disabled={isUploading}>Retake Photo</Button>
            <Button type="button" variant="outline" onClick={() => onCamera()} disabled={isUploading || atLimit}>Take Another Photo</Button>
            <Button type="button" variant="outline" onClick={onPickFiles} disabled={isUploading || atLimit}>
              Add Photos
            </Button>
            <Button type="button" variant="ghost" onClick={onRotate} disabled={isUploading}>Rotate Right</Button>
            <Button type="button" variant="ghost" onClick={onRemove} disabled={isUploading}>Remove Photo</Button>
            {(insufficient || identityConflict) && <Button type="button" variant="ghost" onClick={onManualEntry} disabled={isUploading}>
              Edit Detected Values
            </Button>}
          </div>
          <details className="label-crop" key={photo.url}>
            <summary>Crop Label</summary>
            <p className="small muted">Trim around one panel. Keep its heading and every column you want to read.</p>
            <fieldset disabled={isUploading}>
              <legend className="sr-only">Trim photo edges</legend>
              {Object.entries(crop).map(([side, value]) => (
                <label className="small" key={side}>
                  <span>Trim {side} ({value}%)</span>
                  <input type="range" min="0" max={95 - crop[opposite[side]]} step="1" value={value}
                    onChange={(event) => onCrop({ ...crop, [side]: Number(event.target.value) })} />
                </label>
              ))}
              <Button type="button" variant="ghost" size="sm" onClick={() => onCrop(EMPTY_CROP)}>Reset Crop</Button>
            </fieldset>
          </details>
        </>
      ) : (
        <div className={isDragOver ? "dropzone is-over" : "dropzone"}>
          <span className="dropzone__icon"><Icon name="camera" size={22} /></span>
          <span className="dropzone__eyebrow">Scan · package label</span>
          <h2 className="dropzone__title">Scan a label</h2>
          <p className="dropzone__hint">Add separate photos if the nutrition and ingredients are on different sides of the package.</p>
          <div className="dropzone__actions">
            <Button type="button" variant="primary" onClick={() => onCamera()}>
              <Icon name="camera" size={17} /> Take a Photo
            </Button>
            <Button type="button" variant="outline" onClick={onPickFiles}>
              <Icon name="upload" size={17} /> Upload Image
            </Button>
          </div>
          <p className="dropzone__note">Up to four JPG, PNG or WebP photos, 15 MB each</p>
        </div>
      )}
      <label className="field">
        <span className="field__label">Scan mode</span>
        <select className="select" value={scanMode} disabled={isUploading}
          onChange={(event) => onScanMode(event.target.value)} aria-describedby="scan-mode-disclosure">
          <option value="offline">Offline Scan</option>
          <option value="ai">AI Scan</option>
        </select>
      </label>
      <p className="small muted" id="scan-mode-disclosure">
        {LABEL_SCAN_DISCLOSURES[scanMode]}
      </p>
      {uploadError && <p className="panel panel--danger small" role="alert">{uploadError}</p>}
      {isUploading && <p className="label-scan-progress small" role="status">{scanPhase}</p>}
      {isUploading && <Button type="button" variant="outline" size="sm" onClick={onCancel}>Cancel scan</Button>}
      {photo && (
        <Button type="submit" variant="primary" size="lg" block disabled={isUploading}>
          {isUploading && <Spinner />}
          {isUploading ? "Reading label…" : "Analyze Food Label"}
        </Button>
      )}
      <div className="row row--between">
        {(!(insufficient || identityConflict) || !photo) && <Button type="button" variant="ghost" size="sm" onClick={onManualEntry} disabled={isUploading}>
          Enter label values
        </Button>}
      </div>
    </form>
  );
}
