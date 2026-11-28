import { useState } from "react";
import Icon from "../../components/ui/Icon";
import Button from "../../components/ui/Button";
import Spinner from "../../components/ui/Spinner";
import ImageProcessingDisclosure from "../../components/ImageProcessingDisclosure";

const OCR_STAGES = [
  "Preprocessing image & orientation",
  "Running multi-pass OCR extraction",
  "Parsing nutrients, ingredients & declarations",
];

export default function LabelUploadForm({
  fileInputRef,
  selectedImage,
  previewUrl,
  uploadError,
  isUploading,
  onSelectImage,
  onSubmit,
}) {
  const [isDragOver, setIsDragOver] = useState(false);

  return (
    <section className="split anim-rise" aria-label="Label image extraction">
      <form className="card card--pad-lg stack" onSubmit={onSubmit}>
        <div className="card__head">
          <div>
            <p className="eyebrow">Step 1 · Upload</p>
            <h2 className="card__title">Choose a label image</h2>
          </div>
          <span className="chip">JPG · PNG · WEBP</span>
        </div>

        <input
          ref={fileInputRef}
          className="sr-only"
          type="file"
          accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
          onChange={(event) => {
            onSelectImage(event.target.files?.[0]);
            event.currentTarget.value = "";
          }}
        />

        {isUploading && previewUrl ? (
          <div className="processing" aria-live="polite">
            <div className="scanframe scanframe__corners">
              <img src={previewUrl} alt="Scanning uploaded food label" />
              <div className="scanline" />
            </div>
            <div className="stagelist" role="list">
              {OCR_STAGES.map((label, index) => (
                <div
                  key={label}
                  className={`stage ${index === 1 ? "is-active" : index === 0 ? "is-done" : ""}`}
                  role="listitem"
                >
                  <span className="stage__mark">
                    {index === 0 ? <Icon name="check" size={13} /> : index + 1}
                  </span>
                  <span className="strong">{label}</span>
                </div>
              ))}
            </div>
          </div>
        ) : selectedImage ? (
          <div className="stack stack--sm">
            <div className="preview">
              <img src={previewUrl} alt="Selected nutrition label preview" />
              <button
                type="button"
                className="btn btn--sm btn--icon preview__clear"
                aria-label="Remove selected image"
                onClick={() => onSelectImage(null)}
              >
                <Icon name="close" size={16} />
              </button>
            </div>
            <div className="row row--between">
              <span className="small faint num">
                {selectedImage.name} · {(selectedImage.size / (1024 * 1024)).toFixed(2)} MiB
              </span>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                onClick={() => fileInputRef.current?.click()}
              >
                <Icon name="refresh" size={15} />
                <span>Replace image</span>
              </button>
            </div>
          </div>
        ) : (
          <div
            className={`dropzone ${isDragOver ? "is-over" : ""}`}
            role="button"
            tabIndex={0}
            onClick={() => fileInputRef.current?.click()}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                fileInputRef.current?.click();
              }
            }}
            onDragEnter={(event) => {
              event.preventDefault();
              setIsDragOver(true);
            }}
            onDragOver={(event) => {
              event.preventDefault();
              setIsDragOver(true);
            }}
            onDragLeave={() => setIsDragOver(false)}
            onDrop={(event) => {
              event.preventDefault();
              setIsDragOver(false);
              onSelectImage(event.dataTransfer.files?.[0]);
            }}
            aria-label="Drop a food label photo"
          >
            <div className="dropzone__icon" aria-hidden="true">
              <Icon name="upload" size={26} />
            </div>
            <div className="dropzone__title">Drop a food label photo here</div>
            <div className="dropzone__hint">
              Shoot clearly in good lighting with the nutrition table and ingredients in frame. Up to 15 MB.
            </div>
            <div className="dropzone__actions">
              <Button
                type="button"
                variant="primary"
                onClick={(event) => {
                  event.stopPropagation();
                  fileInputRef.current?.click();
                }}
              >
                <Icon name="image" size={17} />
                <span>Browse Files</span>
              </Button>
            </div>
          </div>
        )}

        {uploadError && (
          <div className="panel panel--danger" role="alert">
            <div className="row row--tight">
              <Icon name="alert" size={16} />
              <strong className="small">Upload issue</strong>
            </div>
            <p className="small muted" style={{ marginTop: "0.25rem" }}>
              {uploadError}
            </p>
          </div>
        )}

        <Button
          type="submit"
          variant="primary"
          size="lg"
          block
          disabled={!selectedImage || isUploading}
        >
          {isUploading ? (
            <>
              <Spinner />
              <span>Reading label…</span>
            </>
          ) : (
            <>
              <Icon name="scan" size={18} />
              <span>Analyze Food Label</span>
            </>
          )}
        </Button>

        <div className="xsmall faint center">
          <ImageProcessingDisclosure />
        </div>
      </form>

      <aside className="stack">
        <div className="panel panel--info stack stack--sm">
          <div className="row row--tight">
            <Icon name="sparkle" size={18} />
            <span className="eyebrow">A note on extraction</span>
          </div>
          <h3 style={{ fontSize: "var(--step-1)" }}>Check every extracted value</h3>
          <p className="small muted">
            Text recognition can misread small print, curved packaging, or multi-column tables.
            Extracted details are suggestions for your review, not verified label data.
          </p>
          <div className="row row--tight">
            <span className="chip chip--dot chip--warn">Review required before analysis</span>
            <span className="chip chip--dot chip--brand">Original OCR preserved</span>
          </div>
        </div>

        <div className="card stack stack--sm">
          <p className="eyebrow">What LabelLens inspects</p>
          <div className="stack stack--xs small muted">
            <p>• Excess sugar, added sugar, sodium &amp; saturated fat</p>
            <p>• Curated ingredient &amp; additive evidence catalog</p>
            <p>• Declared &amp; precautionary allergens</p>
            <p>• Indian packaged-food &amp; FSSAI declaration checks</p>
          </div>
        </div>
      </aside>
    </section>
  );
}
