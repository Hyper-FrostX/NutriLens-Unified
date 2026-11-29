export const MAX_LABEL_PHOTOS = 4;
export const EMPTY_CROP = { top: 0, right: 0, bottom: 0, left: 0 };

export function previewCrop(crop, degrees) {
  const trims = [crop.top, crop.right, crop.bottom, crop.left];
  const turn = (degrees / 90) % 4;
  return `inset(${trims.map((_, index) => trims[(index + turn) % 4] + "%").join(" ")})`;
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
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * (100 - crop.left - crop.right) / 100));
  canvas.height = Math.max(1, Math.round(height * (100 - crop.top - crop.bottom) / 100));
  const context = canvas.getContext("2d");
  context.fillStyle = "white";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.translate(width / 2 - width * crop.left / 100, height / 2 - height * crop.top / 100);
  context.rotate(rotation * Math.PI / 180);
  context.drawImage(image, -image.naturalWidth / 2, -image.naturalHeight / 2);

  const encode = (type) => new Promise((resolve) => canvas.toBlob(resolve, type, 0.96));
  let blob = await encode(file.type === "image/png" ? "image/png" : "image/jpeg");
  if (blob?.size > 15 * 1024 * 1024 && blob.type === "image/png") blob = await encode("image/jpeg");
  if (!blob) throw new Error("Could not crop or rotate this photo. Try uploading it again.");
  return new File([blob], file.name, { type: blob.type });
}
