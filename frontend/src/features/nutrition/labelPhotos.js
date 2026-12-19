export const MAX_LABEL_PHOTOS = 4;
export const MAX_LABEL_PHOTO_BYTES = 15 * 1024 * 1024;
export const EMPTY_CROP = { top: 0, right: 0, bottom: 0, left: 0 };

export function rotateCrop(crop, degrees) {
  const sides = Object.keys(EMPTY_CROP);
  const turn = (degrees / 90) % 4;
  return Object.fromEntries(sides.map((side, index) => [side, crop[sides[(index - turn + 4) % 4]]]));
}

export function previewCrop(crop, degrees) {
  return `inset(${Object.values(rotateCrop(crop, -degrees)).map((trim) => trim + "%").join(" ")})`;
}

export async function prepareLabelPhoto(photo) {
  const { file, url, crop, rotation } = photo;
  if (!rotation && !Object.values(crop).some(Boolean)) return file;

  const image = new Image();
  image.src = url;
  await image.decode();
  const sideways = rotation % 180 !== 0;
  const width = sideways ? image.naturalHeight : image.naturalWidth;
  const height = sideways ? image.naturalWidth : image.naturalHeight;
  const cropWidth = width * (100 - crop.left - crop.right) / 100;
  const cropHeight = height * (100 - crop.top - crop.bottom) / 100;
  const scale = Math.min(1, 4800 / Math.max(cropWidth, cropHeight));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(cropWidth * scale));
  canvas.height = Math.max(1, Math.round(cropHeight * scale));
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Could not prepare this photo. Try a smaller image.");
  context.fillStyle = "white";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.scale(scale, scale);
  context.translate(width / 2 - width * crop.left / 100, height / 2 - height * crop.top / 100);
  context.rotate(rotation * Math.PI / 180);
  context.drawImage(image, -image.naturalWidth / 2, -image.naturalHeight / 2);

  const encode = (type) => new Promise((resolve) => canvas.toBlob(resolve, type, 0.96));
  let blob = await encode(file.type === "image/png" ? "image/png" : "image/jpeg");
  if (blob?.size > MAX_LABEL_PHOTO_BYTES && blob.type === "image/png") blob = await encode("image/jpeg");
  if (!blob) throw new Error("Could not crop or rotate this photo. Try uploading it again.");
  if (blob.size > MAX_LABEL_PHOTO_BYTES) throw new Error("The prepared photo is larger than 15 MB. Trim more of the edges or choose a smaller image.");
  return new File([blob], file.name, { type: blob.type });
}
