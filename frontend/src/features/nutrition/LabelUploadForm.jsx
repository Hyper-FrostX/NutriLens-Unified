import { useState } from "react";
import Icon from "../../components/ui/Icon";
import Button from "../../components/ui/Button";
import Spinner from "../../components/ui/Spinner";
import ImageProcessingDisclosure from "../../components/ImageProcessingDisclosure";

export default function LabelUploadForm({
  fileInputRef, selectedImage, previewUrl, uploadError, isUploading, onSelectImage, onSubmit, onManualEntry,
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
        <div className="preview label-upload-preview">
          <img src={previewUrl} alt="Selected food label" />
          {!isUploading && (
            <button type="button" className="btn btn--sm btn--icon preview__clear"
              aria-label="Remove selected image" onClick={() => onSelectImage(null)}>
              <Icon name="close" size={16} />
            </button>
          )}
        </div>
      ) : (
        <div className={isDragOver ? "dropzone is-over" : "dropzone"}
          onDragOver={(event) => { event.preventDefault(); setIsDragOver(true); }}
          onDragLeave={() => setIsDragOver(false)}
          onDrop={(event) => {
            event.preventDefault();
            setIsDragOver(false);
            onSelectImage(event.dataTransfer.files?.[0]);
          }}>
          <span className="dropzone__icon"><Icon name="upload" size={26} /></span>
          <h2 className="dropzone__title">Upload a label photo</h2>
          <p className="dropzone__hint">Keep the nutrition table and ingredients in frame.</p>
          <Button type="button" variant="primary" onClick={() => fileInputRef.current?.click()}>Browse files</Button>
          <p className="small muted">JPG, PNG or WebP up to 15 MB</p>
        </div>
      )}
      {uploadError && <p className="panel panel--danger small" role="alert">{uploadError}</p>}
      {selectedImage && (
        <Button type="submit" variant="primary" size="lg" block disabled={isUploading}>
          {isUploading && <Spinner />}
          {isUploading ? "Reading label…" : "Analyze Food Label"}
        </Button>
      )}
      <div className="row row--between">
        <Button type="button" variant="ghost" size="sm" onClick={onManualEntry} disabled={isUploading}>
          Enter label values
        </Button>
        <details className="label-upload-disclosure small muted">
          <summary>Image processing</summary>
          <ImageProcessingDisclosure />
        </details>
      </div>
    </form>
  );
}
