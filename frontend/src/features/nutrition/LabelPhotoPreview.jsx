import { useState } from "react";
import { previewCrop } from "./labelPhotos.js";

export default function LabelPhotoPreview({ photo, alt, className = "", cropped = true, onError }) {
  const [imageSize, setImageSize] = useState(null);
  const rotation = (photo.rotation + (photo.result?.rotation ?? 0)) % 360;
  return (
    <div className={`preview label-photo-preview ${className}`} data-sideways={rotation % 180 !== 0}>
      <img key={photo.url} src={photo.url} alt={alt} onError={onError}
        onLoad={({ currentTarget }) => setImageSize({
          url: photo.url, ratio: currentTarget.naturalWidth / currentTarget.naturalHeight,
        })}
        style={{
          "--photo-ratio": imageSize?.url === photo.url ? imageSize.ratio : 1,
          rotate: `${rotation}deg`,
          clipPath: cropped ? previewCrop(photo.crop, photo.rotation) : undefined,
        }} />
    </div>
  );
}
