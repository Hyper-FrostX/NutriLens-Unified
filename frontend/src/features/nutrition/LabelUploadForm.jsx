import { useState } from "react";
import Icon from "../../components/ui/Icon";
import Button from "../../components/ui/Button";
import Spinner from "../../components/ui/Spinner";
import ImageProcessingDisclosure from "../../components/ImageProcessingDisclosure";
import { EMPTY_CROP, MAX_LABEL_PHOTOS, previewCrop } from "./labelPhotos.js";

const opposite = { top: "bottom", right: "left", bottom: "top", left: "right" };

export default function LabelUploadForm({
  fileInputRef, photos, selected, onSelectPhoto, uploadError, isUploading, scanPhase,
  onSelectImages, onPickFiles, onDropFiles, onSubmit, onManualEntry, onCamera, onRotate, onCrop, onRemove,
  extraction, hasPreferences,
}) {
  const [isDragOver, setIsDragOver] = useState(false);
  const photo = photos[selected];
  const result = photo?.result;
  const insufficient = extraction?.scan_outcome === "insufficient";
  const identityConflict = extraction?.validation?.identity_conflict;
  const atLimit = photos.length >= MAX_LABEL_PHOTOS;

  return (
    <form className="card card--pad-lg stack anim-rise label-upload" aria-label="Scan a food label" onSubmit={onSubmit}>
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
          <div className="preview label-upload-preview">
            <img src={photo.url} alt="Selected food label" style={{
              rotate: ((photo.rotation + (result?.rotation ?? 0)) % 360) + "deg",
              clipPath: previewCrop(photo.crop, photo.rotation),
            }} />
          </div>
          {result?.error && <p className="small" role="alert">{result.error}</p>}
          {result?.duplicate_of && <p className="small muted">Same image as photo {result.duplicate_of}.</p>}
          {insufficient && (
            <div className="panel panel--warn small" role="status">
              <p>We couldn't read enough information from this label. Try taking a clearer photo.</p>
              {hasPreferences && <p>A personalized assessment needs more readable label information.</p>}
            </div>
          )}
          {identityConflict && <p className="panel panel--warn small" role="status">
            The photos show different product names. Remove any photo from another package or review the detected values.
          </p>}
          <div className="label-result-actions">
            <Button type="button" variant="outline" onClick={() => onCamera(selected)} disabled={isUploading}>Retake Photo</Button>
            <Button type="button" variant="outline" onClick={() => onCamera()} disabled={isUploading || atLimit}>Take Another Photo</Button>
            <Button type="button" variant="outline" onClick={onPickFiles} disabled={isUploading || atLimit}>
              Add Packaging Images
            </Button>
            <Button type="button" variant="ghost" onClick={onRotate} disabled={isUploading}>Rotate Right</Button>
            <Button type="button" variant="ghost" onClick={onRemove} disabled={isUploading}>Remove Photo</Button>
            {(insufficient || identityConflict) && <Button type="button" variant="ghost" onClick={onManualEntry} disabled={isUploading}>
              Edit Detected Values
            </Button>}
          </div>
          <details className="label-crop" key={photo.url}>
            <summary>Crop Label</summary>
            <fieldset disabled={isUploading}>
              <legend className="sr-only">Trim photo edges</legend>
              {Object.entries(photo.crop).map(([side, value]) => (
                <label className="small" key={side}>
                  <span>Trim {side} ({value}%)</span>
                  <input type="range" min="0" max={95 - photo.crop[opposite[side]]} step="1" value={value}
                    onChange={(event) => onCrop({ ...photo.crop, [side]: Number(event.target.value) })} />
                </label>
              ))}
              <Button type="button" variant="ghost" size="sm" onClick={() => onCrop(EMPTY_CROP)}>Reset Crop</Button>
            </fieldset>
          </details>
        </>
      ) : (
        <div className={isDragOver ? "dropzone is-over" : "dropzone"}
          onDragOver={(event) => { event.preventDefault(); setIsDragOver(true); }}
          onDragLeave={() => setIsDragOver(false)}
          onDrop={(event) => {
            event.preventDefault();
            setIsDragOver(false);
            onDropFiles(Array.from(event.dataTransfer.files ?? []));
          }}>
          <span className="dropzone__icon"><Icon name="image" size={28} /></span>
          <h2 className="dropzone__title">Add a label photo</h2>
          <p className="dropzone__hint">Add separate photos if the nutrition and ingredients are on different sides.</p>
          <div className="label-result-actions">
            <Button type="button" variant="primary" onClick={() => onCamera()}>
              <Icon name="camera" size={17} /> Take a Photo
            </Button>
            <Button type="button" variant="outline" onClick={onPickFiles}>
              <Icon name="upload" size={17} /> Upload Image
            </Button>
          </div>
          <p className="small muted">Up to four JPG, PNG or WebP photos, 15 MB each</p>
        </div>
      )}
      {uploadError && <p className="panel panel--danger small" role="alert">{uploadError}</p>}
      {isUploading && <p className="label-scan-progress small" role="status">{scanPhase}</p>}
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
        <details className="label-upload-disclosure small muted">
          <summary>Image processing</summary>
          <ImageProcessingDisclosure />
        </details>
      </div>
    </form>
  );
}
