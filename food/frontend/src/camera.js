import { el } from "./dom.js";

function photoFromCanvas(canvas) {
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (blob) resolve(new File([blob], "camera-photo.jpg", { type: "image/jpeg" }));
      else reject(new Error("Could not save the photo."));
    }, "image/jpeg", 0.96);
  });
}

function drawPhoto(source, width, height, degrees) {
  const canvas = document.createElement("canvas");
  const sideways = degrees % 180 !== 0;
  canvas.width = sideways ? height : width;
  canvas.height = sideways ? width : height;
  const context = canvas.getContext("2d");
  context.translate(canvas.width / 2, canvas.height / 2);
  context.rotate(degrees * Math.PI / 180);
  context.drawImage(source, -width / 2, -height / 2);
  return canvas;
}

export async function rotatePhoto(file, degrees) {
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    return await photoFromCanvas(drawPhoto(image, image.naturalWidth, image.naturalHeight, degrees));
  } finally {
    URL.revokeObjectURL(url);
  }
}

const cameraErrors = {
  NotAllowedError: "Camera access was denied. Allow it in your browser settings or upload an image.",
  NotFoundError: "No camera was found. Connect a camera or upload an image.",
  NotReadableError: "Could not start the camera. Close other apps using it or upload an image.",
};

export function openCamera({ onPhoto, onUpload, label = false }) {
  const video = el("video", { autoplay: true, muted: true, playsinline: true, "aria-label": "Live camera preview" });
  video.muted = true;
  const frame = el("div", { class: "scan-camera__frame", "data-label-frame": label ? "true" : "false" }, video);
  const status = el("p", { class: "small", role: "status" });
  const actions = el("div", { class: "scan-camera__actions" });
  const dialog = el("dialog", { class: "scan-camera", "aria-label": label ? "Label camera" : "Food camera" },
    el("div", { class: "scan-camera__head" },
      el("h2", { text: label ? "Photograph the label" : "Photograph your meal" }),
      el("span", { class: "scan-camera__badge", text: label ? "Label" : "Meal" })),
    frame,
    el("div", {},
      label ? el("p", { class: "scan-camera__hint", text: "Keep the nutrition table and ingredients inside the corners. Hold steady and avoid glare." })
        : el("p", { class: "scan-camera__hint", text: "Frame the whole plate from slightly above." }),
      status),
    actions);
  const opener = document.activeElement;
  let stream;
  let generation = 0;
  let devices = [];
  let deviceId;
  let captured;
  let degrees = 0;
  let closed = false;

  function stop() {
    generation += 1;
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
    video.srcObject = null;
  }

  function close() {
    if (closed) return;
    closed = true;
    stop();
    document.removeEventListener("scanner:leave", close);
    window.removeEventListener("pagehide", close);
    dialog.close();
    dialog.remove();
    opener?.focus({ preventScroll: true });
  }

  function button(text, onclick, primary = false, extraClass = "") {
    return el("button", { type: "button", class: ["btn", primary ? "btn--primary" : "btn--outline", extraClass].filter(Boolean).join(" "), text, onclick });
  }

  const capture = button("Capture Photo", () => {
    if (!video.videoWidth || !video.videoHeight) return;
    captured = drawPhoto(video, video.videoWidth, video.videoHeight, 0);
    degrees = 0;
    stop();
    showPreview();
  }, true, "scan-camera__shutter");
  capture.setAttribute("aria-label", "Capture photo");
  const switchCamera = button("Switch Camera", () => {
    const index = devices.findIndex((device) => device.deviceId === deviceId);
    deviceId = devices[(index + 1) % devices.length]?.deviceId;
    void start();
  });
  const upload = button("Upload Image", () => { close(); onUpload(); });
  const cancel = button("Cancel", close);

  function showPreview() {
    const preview = drawPhoto(captured, captured.width, captured.height, degrees);
    preview.setAttribute("role", "img");
    preview.setAttribute("aria-label", "Captured photo preview");
    frame.dataset.live = "false";
    frame.replaceChildren(preview);
    status.textContent = "Review your photo before using it.";
    const use = button("Use Photo", async () => {
      use.disabled = true;
      const request = generation;
      try {
        const file = await photoFromCanvas(preview);
        if (closed || request !== generation || !use.isConnected) return;
        close();
        onPhoto(file);
      } catch {
        if (closed || !use.isConnected) return;
        status.textContent = "Could not save the photo. Try taking it again.";
        use.disabled = false;
      }
    }, true);
    actions.replaceChildren(use, button("Retake Photo", () => { void start(); }),
      ...(label ? [button("Rotate Right", () => { degrees = (degrees + 90) % 360; showPreview(); })] : []), cancel);
  }

  async function start() {
    stop();
    captured = null;
    const request = generation;
    frame.dataset.live = "true";
    frame.replaceChildren(video);
    frame.hidden = false;
    capture.disabled = true;
    actions.replaceChildren(capture, upload, cancel);
    status.textContent = "Starting camera…";
    const media = navigator.mediaDevices;
    try {
      if (!window.isSecureContext) throw new Error("Open the app over HTTPS or on localhost to use the camera.");
      if (!media?.getUserMedia) throw new Error("This browser does not support live camera capture.");
      const next = await media.getUserMedia({
        audio: false,
        video: {
          ...(deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: "environment" } }),
          width: { ideal: label ? 2560 : 1920 }, height: { ideal: label ? 1440 : 1080 },
        },
      });
      if (closed || request !== generation) {
        next.getTracks().forEach((track) => track.stop());
        return;
      }
      stream = next;
      const track = next.getVideoTracks()[0];
      deviceId = track?.getSettings().deviceId;
      track?.addEventListener("ended", () => {
        if (request !== generation) return;
        stop();
        frame.hidden = true;
        status.textContent = "The camera disconnected. Try again or upload an image.";
        actions.replaceChildren(button("Try Again", start), upload, cancel);
      }, { once: true });
      video.srcObject = next;
      await video.play();
      if (closed || request !== generation) return;
      capture.disabled = false;
      status.textContent = "";
      const available = await media.enumerateDevices().catch(() => []);
      if (closed || request !== generation) return;
      devices = available.filter((device) => device.kind === "videoinput" && device.deviceId);
      if (devices.length > 1) actions.insertBefore(switchCamera, upload);
    } catch (error) {
      if (closed || request !== generation) return;
      stop();
      deviceId = undefined;
      frame.hidden = true;
      status.textContent = cameraErrors[error.name] ??
        (error.name === "Error" ? error.message : "The camera could not start. Try again or upload an image.");
      actions.replaceChildren(button("Try Again", start), upload, cancel);
    }
  }

  dialog.addEventListener("cancel", (event) => { event.preventDefault(); close(); });
  document.addEventListener("scanner:leave", close);
  window.addEventListener("pagehide", close);
  document.body.append(dialog);
  dialog.showModal();
  void start();
  return close;
}
