import { useState } from "react";
import Icon from "../../components/ui/Icon";
import Button from "../../components/ui/Button";
import Spinner from "../../components/ui/Spinner";
import ImageProcessingDisclosure from "../../components/ImageProcessingDisclosure";

export default function LabelUploadForm({
  fileInputRef, selectedImage, previewUrl, uploadError, isUploading, scanPhase,
  onSelectImage, onSubmit, onManualEntry, onCamera, onRotate, rotation, insufficient, hasPreferences,
}) {
  const [isDragOver, setIsDragOver] = useState(false);

  return (
    <form className="card card--pad-lg stack anim-rise label-upload" aria-label="Scan a food label" onSubmit={onSubmit}>
      <input
        ref={fileInputRef} className="sr-only" type="file" tabIndex={-1} aria-label="Label photo"
        accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" disabled={isUploading}
        onChange={(event) => {
          onSelectImage(event.target.files?.[0]);
          event.currentTarget.value = "";
        }}
      />
      {selectedImage ? (
        <>
          <div className="preview label-upload-preview">
            <img src={previewUrl} alt="Selected food label" style={{ rotate: rotation + "deg" }} />
          </div>
          {insufficient && (
            <div className="panel panel--warn small" role="status">
              <p>We couldn't read enough information from this label. Try taking a clearer photo.</p>
              {hasPreferences && <p>A personalized assessment needs more readable label information.</p>}
            </div>
          )}
          <div className="label-result-actions">
            <Button type="button" variant="outline" onClick={onCamera} disabled={isUploading}>Retake Photo</Button>
            <Button type="button" variant="outline" onClick={() => fileInputRef.current?.click()} disabled={isUploading}>
              Upload Another Image
            </Button>
            <Button type="button" variant="ghost" onClick={onRotate} disabled={isUploading}>Rotate Right</Button>
            {insufficient && <Button type="button" variant="ghost" onClick={onManualEntry} disabled={isUploading}>
              Edit Detected Values
            </Button>}
          </div>
        </>
      ) : (
        <div className={isDragOver ? "dropzone is-over" : "dropzone"}
          onDragOver={(event) => { event.preventDefault(); setIsDragOver(true); }}
          onDragLeave={() => setIsDragOver(false)}
          onDrop={(event) => {
            event.preventDefault();
            setIsDragOver(false);
            onSelectImage(event.dataTransfer.files?.[0]);
          }}>
          <span className="dropzone__icon"><Icon name="image" size={28} /></span>
          <h2 className="dropzone__title">Add a label photo</h2>
          <p className="dropzone__hint">Keep the nutrition table and ingredients in frame.</p>
          <div className="label-result-actions">
            <Button type="button" variant="primary" onClick={onCamera}>
              <Icon name="camera" size={17} /> Take a Photo
            </Button>
            <Button type="button" variant="outline" onClick={() => fileInputRef.current?.click()}>
              <Icon name="upload" size={17} /> Upload Image
            </Button>
          </div>
          <p className="small muted">JPG, PNG or WebP up to 15 MB</p>
        </div>
      )}
      {uploadError && <p className="panel panel--danger small" role="alert">{uploadError}</p>}
      {isUploading && <p className="label-scan-progress small" role="status">{scanPhase}</p>}
      {selectedImage && (
        <Button type="submit" variant="primary" size="lg" block disabled={isUploading}>
          {isUploading && <Spinner />}
          {isUploading ? "Reading label…" : "Analyze Food Label"}
        </Button>
      )}
      <div className="row row--between">
        {!insufficient && <Button type="button" variant="ghost" size="sm" onClick={onManualEntry} disabled={isUploading}>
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
