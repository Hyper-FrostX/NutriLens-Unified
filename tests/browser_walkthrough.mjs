import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

const base = process.env.LABELLENS_TEST_URL || "http://127.0.0.1:8000";
const reference = process.env.NUTRIAI_REFERENCE_URL;
const output = resolve(process.env.LABELLENS_SCREENSHOTS || ".work/screenshots");
const fixtures = resolve(process.env.NUTRIAI_FIXTURES || ".work/benchmark");
const profile = resolve(".work", "chrome-" + Date.now());
const executable = process.env.CHROME_PATH || (process.platform === "win32"
  ? "C:/Program Files/Google/Chrome/Application/chrome.exe"
  : "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome");
await mkdir(output, { recursive: true });
const chrome = spawn(executable, [
  "--headless", "--disable-background-networking", "--no-first-run", "--no-default-browser-check",
  "--proxy-server=http://127.0.0.1:9",
  "--remote-debugging-port=0", "--user-data-dir=" + profile, "--window-size=1440,1000", "about:blank",
], { stdio: "ignore", windowsHide: true });
let socket;
const errors = [];
const checks = {};
const labelResponses = [];

async function until(description, operation, timeout = 35000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const value = await operation();
    if (value) return value;
    await delay(120);
  }
  throw new Error("Timed out waiting for " + description);
}

try {
  const port = await until("Chrome DevTools", async () => {
    try { return (await readFile(profile + "/DevToolsActivePort", "utf8")).split("\n")[0]; }
    catch { return null; }
  });
  const targets = await (await fetch("http://127.0.0.1:" + port + "/json/list")).json();
  socket = new WebSocket(targets.find((target) => target.type === "page").webSocketDebuggerUrl);
  await new Promise((done, fail) => {
    socket.addEventListener("open", done, { once: true });
    socket.addEventListener("error", fail, { once: true });
  });
  const pending = new Map();
  let id = 0;
  socket.addEventListener("message", ({ data }) => {
    const message = JSON.parse(data);
    if (message.id && pending.has(message.id)) {
      const { done, fail } = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) fail(new Error(message.error.message));
      else done(message.result);
    }
    if (message.method === "Runtime.exceptionThrown") {
      errors.push(message.params.exceptionDetails.exception?.description || message.params.exceptionDetails.text);
    }
    if (message.method === "Runtime.consoleAPICalled" && message.params.type === "error") {
      errors.push(message.params.args.map((arg) => arg.value || arg.description).join(" "));
    }
    if (message.method === "Log.entryAdded" && message.params.entry.level === "error") {
      errors.push(message.params.entry.text);
    }
    if (message.method === "Network.responseReceived" &&
        message.params.response.url === base + "/api/label/analyze/product" &&
        message.params.response.status === 200) {
      labelResponses.push(message.params.requestId);
    }
  });
  const cdp = (method, params = {}) => new Promise((done, fail) => {
    pending.set(++id, { done, fail });
    socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression, awaitPromise = false) => {
    const result = await cdp("Runtime.evaluate", { expression, returnByValue: true, awaitPromise });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description);
    return result.result.value;
  };
  const waitFor = (name, expression) => until(name, () => evaluate(expression));
  const escape = async () => {
    for (const type of ["keyDown", "keyUp"]) {
      await cdp("Input.dispatchKeyEvent", { type, key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
    }
  };
  const drawerToggle = () => evaluate('document.querySelector(".drawer-toggle").click()');
  const action = async (label) => {
    const expression = 'Array.from(document.querySelectorAll("button, a")).find((node) => '
      + 'node.offsetWidth && !node.disabled && node.innerText.trim().startsWith(' + JSON.stringify(label) + '))';
    await waitFor(label, 'Boolean(' + expression + ')');
    await evaluate(expression + '.click()');
  };
  const upload = async (selector, file) => {
    await waitFor(selector, "Boolean(document.querySelector(" + JSON.stringify(selector) + "))");
    const { root } = await cdp("DOM.getDocument");
    const { nodeId } = await cdp("DOM.querySelector", { nodeId: root.nodeId, selector });
    await cdp("DOM.setFileInputFiles", { nodeId, files: Array.isArray(file) ? file : [file] });
  };
  const screenshot = async (name, fullPage = false) => {
    await delay(320);
    const options = { format: "png" };
    if (fullPage) {
      const { cssContentSize } = await cdp("Page.getLayoutMetrics");
      options.captureBeyondViewport = true;
      options.clip = { ...cssContentSize, scale: 1 };
    }
    const shot = await cdp("Page.captureScreenshot", options);
    await writeFile(resolve(output, name + ".png"), Buffer.from(shot.data, "base64"));
  };
  const setValue = (selector, value) => evaluate(`(() => {
    const field = document.querySelector(${JSON.stringify(selector)});
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), "value").set.call(field, ${JSON.stringify(value)});
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(new Event("change", { bubbles: true }));
  })()`);
  const latestLabelResult = async () => {
    const response = await cdp("Network.getResponseBody", { requestId: labelResponses.at(-1) });
    return JSON.parse(response.base64Encoded ? Buffer.from(response.body, "base64").toString() : response.body);
  };
  const mockCamera = async (path) => {
    const photo = await readFile(path);
    return evaluate(`(() => {
      window.cameraTestTracks = [];
      window.cameraTestDenial = false;
      const devices = [
        { kind: "videoinput", deviceId: "test-rear", label: "Test rear" },
        { kind: "videoinput", deviceId: "test-front", label: "Test front" },
      ];
      Object.defineProperties(navigator.mediaDevices, {
        enumerateDevices: { configurable: true, value: async () => devices },
        getUserMedia: { configurable: true, value: async (constraints) => {
          if (window.cameraTestDenial) throw new DOMException("Test denial", "NotAllowedError");
          const img = new Image();
          img.src = "data:image/jpeg;base64,${photo.toString("base64")}";
          await img.decode();
          const canvas = document.createElement("canvas");
          canvas.width = img.naturalWidth;
          canvas.height = img.naturalHeight;
          const ctx = canvas.getContext("2d");
          ctx.drawImage(img, 0, 0);
          const stream = canvas.captureStream(20);
          const [track] = stream.getVideoTracks();
          const device = constraints.video.deviceId?.exact ?? devices[0].deviceId;
          track.getSettings = () => ({ deviceId: device });
          const timer = setInterval(() => ctx.drawImage(img, 0, 0), 60);
          const stop = track.stop.bind(track);
          track.stop = () => { clearInterval(timer); stop(); };
          window.cameraTestTracks.push(track);
          return stream;
        } },
      });
    })()`);
  };
  const originalStyles = '[".hero", ".dropzone", ".btn--primary"].map(selector => {'
    + 'const node = document.querySelector(selector); const css = getComputedStyle(node); '
    + 'return [css.backgroundColor, css.fontFamily, css.borderRadius, css.boxShadow, css.color]; })';
  const styleReady = '!!document.querySelector(".hero") && !!document.querySelector(".dropzone") && !!document.querySelector(".btn--primary")';
  await cdp("Runtime.enable");
  await cdp("Page.enable");
  await cdp("Log.enable");
  await cdp("Network.enable");
  await cdp("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });

  let comparison;
  if (reference) {
    await cdp("Page.navigate", { url: reference });
    await waitFor("original food interface", styleReady);
    comparison = await evaluate(originalStyles);
    await screenshot("upstream-food-home");
  }
  await cdp("Page.navigate", { url: base });
  await waitFor("default Food Scan", styleReady + ' && document.querySelector("[data-module-target=food]").ariaCurrent === "page"');
  if (process.env.LABELLENS_TEST_WEBCAM) {
    try {
      await cdp("Browser.grantPermissions", { origin: base, permissions: ["videoCapture"] });
      await action("Take photo");
      const width = await until("physical webcam video or error", () => evaluate(`(() => {
        const dialog = document.querySelector(".scan-camera");
        const video = dialog?.querySelector("video");
        if (video?.videoWidth) return video.videoWidth;
        if (dialog?.querySelector(".scan-camera__frame")?.hidden) return dialog.querySelector("[role=status]").textContent;
        return null;
      })()`), 10000);
      if (typeof width === "number") {
        await action("Capture Photo");
        await waitFor("physical capture preview", 'Boolean(document.querySelector(".scan-camera canvas"))');
        checks.physicalWebcam = { captured: true, width };
      } else checks.physicalWebcam = { captured: false, reason: width };
    } catch (error) {
      checks.physicalWebcam = { captured: false, reason: error.message };
    }
    if (await evaluate('Boolean(document.querySelector(".scan-camera"))')) await escape();
    try {
      await action("Label Scanning");
      await action("Take a Photo");
      const width = await until("physical label webcam", () => evaluate('document.querySelector(".scan-camera video")?.videoWidth'), 10000);
      await action("Capture Photo");
      await waitFor("physical label capture preview", 'Boolean(document.querySelector(".scan-camera canvas"))');
      checks.physicalLabelWebcam = { captured: true, width };
    } catch (error) {
      checks.physicalLabelWebcam = { captured: false, reason: error.message };
    }
    if (await evaluate('Boolean(document.querySelector(".scan-camera"))')) await escape();
    await action("Food Scan");
  }
  if (comparison) {
    assert.deepEqual(await evaluate(originalStyles), comparison);
    checks.foodStyleComparison = true;
  }
  await screenshot("food-scan-home");
  assert.equal(await evaluate('document.querySelector(".drawer-toggle").ariaExpanded'), "false");
  const closedWidth = await evaluate('document.querySelector("#main").clientWidth');
  await drawerToggle();
  await waitFor("desktop content narrows", 'document.querySelector("#main").clientWidth <= ' + (closedWidth - 250));
  await screenshot("desktop-drawer-open");
  await evaluate('document.querySelector(".drawer-close").click()');
  await waitFor("desktop content expands", 'document.querySelector("#main").clientWidth === ' + closedWidth);
  assert.equal(await evaluate('document.activeElement.classList.contains("drawer-toggle")'), true);
  checks.desktopDrawer = { closedWidth, defaultClosed: true, closeRestoresFocus: true };
  await evaluate("window.releaseTestNavigationMarker = true");
  await upload('input[type="file"]', resolve(fixtures, "idli.jpg"));
  await waitFor("food preview", 'Boolean(document.querySelector(".preview img"))');
  await action("Label Scanning");
  await waitFor("label scanner", 'document.querySelector(".label-app input[type=file]") && !document.querySelector(".label-app").hidden');
  await action("Food Scan");
  assert.equal(await evaluate("window.releaseTestNavigationMarker"), true);
  assert.equal(await evaluate('document.querySelector("#main").innerText.includes("idli.jpg")'), true);
  checks.moduleSwitchKeepsFoodState = true;

  await evaluate('document.querySelector(".preview__clear").click()');
  await mockCamera(resolve(fixtures, "idli.jpg"));
  await evaluate("window.cameraTestDenial = true");
  await action("Take photo");
  await waitFor("camera permission denial", 'document.querySelector(".scan-camera [role=status]")?.textContent.includes("denied")');
  await action("Upload Image");
  assert.equal(await evaluate('Boolean(document.querySelector(".scan-camera"))'), false);
  await evaluate("window.cameraTestDenial = false");
  await action("Take photo");
  await waitFor("food live video", 'document.querySelector(".scan-camera video")?.videoWidth > 0');
  await screenshot("food-camera-live");
  await action("Switch Camera");
  await waitFor("second device", 'window.cameraTestTracks.at(-1)?.getSettings().deviceId === "test-front" && document.querySelector(".scan-camera video")?.videoWidth > 0');
  await action("Capture Photo");
  await waitFor("food photo preview", 'Boolean(document.querySelector(".scan-camera canvas"))');
  assert.equal(await evaluate('window.cameraTestTracks.every(track => track.readyState === "ended")'), true);
  await screenshot("food-camera-preview");
  await action("Retake Photo");
  await waitFor("retake stream", 'document.querySelector(".scan-camera video")?.videoWidth > 0');
  await action("Capture Photo");
  await action("Use Photo");
  await waitFor("camera photo routed to Food Scan", 'document.querySelector("#main").innerText.includes("camera-photo.jpg")');
  checks.foodCamera = { captured: true, retake: true, switchDevice: true, permissionDenied: true, uploadFallback: true };

  await action("Analyze one dish");
  await waitFor("single Idli suggestion", 'document.querySelectorAll("[data-row]").length === 1 && document.querySelector("[data-row]").innerText.includes("Idli")');
  await evaluate('document.querySelector("button[aria-label=\\"One more Idli\\"]").click()');
  await action("Measure and cost 1 item");
  const total = await waitFor("single-dish totals", 'document.querySelector(".results__totals")?.innerText.includes("132") && document.querySelector(".results__totals").innerText');
  checks.singleDishAndPortion = total;
  await screenshot("food-scan-idli");
  await cdp("Page.navigate", { url: base });
  await upload('input[type="file"]', resolve(fixtures, "mixed-26.jpg"));
  await action("Analyze a mixed plate");
  const count = await waitFor("multiple mixed plate suggestions", 'document.querySelectorAll("[data-row]").length > 1 && document.querySelectorAll("[data-row]").length');
  await evaluate('document.querySelector("[data-row] [data-tip=\\"Not on the plate\\"]").click()');
  await waitFor("removed suggestion", 'document.querySelectorAll("[data-row]:not(.rev--removed)").length === ' + (count - 1));
  await action("Measure and cost");
  await waitFor("mixed results", 'Boolean(document.querySelector(".results__totals"))');
  checks.mixedReview = { proposed: count, kept: count - 1 };
  await screenshot("food-scan-mixed");

  await action("Label Scanning");
  await evaluate('document.querySelector(".module-theme button").click()');
  assert.equal(await evaluate('document.querySelector(".module-theme button").ariaLabel'), "Switch to dark theme");
  await screenshot("label-scanning-upload");
  await drawerToggle();
  assert.deepEqual(await evaluate('Array.from(document.querySelectorAll(".label-nav button"), node => node.textContent.trim())'), [
    "Label Analyzer", "History", "Knowledge Base", "FSSAI Guide", "Preferences",
  ]);
  await action("History");
  assert.equal(await evaluate('document.querySelector(".drawer-toggle").ariaExpanded'), "false");
  await drawerToggle();
  await action("Label Analyzer");
  checks.labelDrawerNavigation = true;
  await evaluate('document.querySelector(".label-preferences summary").click()');
  await action("Diabetes");
  await action("High blood pressure");
  await action("Milk / Dairy");
  await action("Vegetarian");
  await action("Lower sodium");
  await screenshot("label-personalization", true);
  await action("Food Scan");
  await action("Label Scanning");
  assert.equal(await evaluate('document.querySelectorAll(".label-pref-chip[aria-pressed=true]").length'), 5);
  await evaluate('document.querySelector(".label-preferences summary").click()');
  await mockCamera(resolve("tests/fixtures/packaged-label.png"));
  await action("Take a Photo");
  await waitFor("label live video", 'document.querySelector(".scan-camera video")?.videoWidth > 0');
  await screenshot("label-camera-live");
  await evaluate('document.querySelector("[data-module-target=food]").click()');
  assert.equal(await evaluate('window.cameraTestTracks.every(track => track.readyState === "ended") && !document.querySelector(".scan-camera")'), true);
  await action("Label Scanning");
  await action("Take a Photo");
  await waitFor("label camera reopening", 'document.querySelector(".scan-camera video")?.videoWidth > 0');
  await action("Capture Photo");
  const cameraWidth = await evaluate('document.querySelector(".scan-camera canvas").width');
  await action("Rotate Right");
  assert.notEqual(await evaluate('document.querySelector(".scan-camera canvas").width'), cameraWidth);
  for (let turn = 0; turn < 3; turn += 1) await action("Rotate Right");
  await screenshot("label-camera-preview");
  await cdp("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  assert.equal(await evaluate('document.documentElement.scrollWidth'), 390);
  await screenshot("label-camera-mobile");
  await cdp("Emulation.clearDeviceMetricsOverride");
  await action("Use Photo");
  await action("Analyze Food Label");
  await waitFor("results directly after OCR", 'Boolean(document.querySelector(".label-report .health-score-ring"))');
  assert.deepEqual(await evaluate('Array.from(document.querySelectorAll(".label-report > section h2"), node => node.innerText)'), [
    "Health Score", "Nutrition Overview", "Excess Nutrient Detection",
    "Allergens", "Flagged Ingredients", "Healthier Alternatives",
  ]);
  const resultText = await evaluate('document.querySelector(".label-consumer").innerText');
  assert.doesNotMatch(resultText, /structured OCR|fields requiring review|other detected label fields|alternative nutrient preference|fssai_license_number|energy_kcal/i);
  assert.equal(await evaluate(`Array.from(document.querySelectorAll(".label-consumer input, .label-consumer select, .label-consumer textarea"))
    .every(field => !field.getClientRects().length || field.closest("details:not([open])"))`), true);
  const initial = await latestLabelResult();
  assert.equal(await evaluate('Number(document.querySelector(".health-score-ring__val").innerText)'), initial.nutrition.health_score.score);
  assert.match(resultText, /Per 100 g/);
  assert.match(resultText, /820 mg/);
  assert.match(resultText, /Wheat|wheat/);
  assert.match(resultText, /Label source/);
  assert.equal(await evaluate('getComputedStyle(document.querySelector(".label-report")).display'), "grid");
  assert.ok(initial.alternatives.items.some((item) => item.source_provenance?.source_url));
  assert.ok(!initial.alternatives.items.some((item) => item.product === "Original Digestives"));
  assert.equal(initial.food_intelligence.personal_suitability.profile_configured, true);
  const factors = initial.food_intelligence.personal_suitability.assessments.map(({ factor, status }) => [factor, status]);
  assert.deepEqual(factors, [
    ["allergen:Dairy", "potential_conflict"], ["condition:Diabetes", "potential_conflict"],
    ["condition:Hypertension", "potential_conflict"], ["dietary_preference:Vegetarian", "unknown"],
    ["nutrition_goal:lower_sodium", "potential_conflict"],
  ]);
  checks.labelCamera = { captured: true, rotated: true, moduleSwitchStoppedTracks: true, ocr: true };
  checks.guestPersonalization = factors;
  checks.labelOcrAndRuleReport = { score: initial.nutrition.health_score.score, orderedSections: true, technicalFieldsHidden: true };
  await screenshot("label-scanning-results", true);

  await action("Edit Detected Values");
  await waitFor("native correction dialog", 'Boolean(document.querySelector("dialog[open]"))');
  await screenshot("edit-detected-values");
  await setValue("#label-edit-sodium_mg", "120");
  await escape();
  await waitFor("cancelled correction", '!document.querySelector("dialog[open]")');
  assert.match(await evaluate('document.querySelector(".label-report").innerText'), /820 mg/);

  await action("Edit Detected Values");
  await waitFor("correction form", 'Boolean(document.querySelector("dialog[open] #label-edit-sodium_mg"))');
  await setValue("#label-edit-sodium_mg", "120");
  await setValue("#label-edit-protein_g", "");
  await setValue("dialog select", "per_serving");
  await setValue('dialog input[placeholder="For example, 30 g"]', "30 g");
  await setValue("dialog textarea", "Wheat flour, milk powder, peanut, potassium bromate, brominated vegetable oil");
  await evaluate(`(() => {
    const fields = document.querySelectorAll("dialog textarea");
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
    setter.call(fields[2], "Peanuts");
    fields[2].dispatchEvent(new Event("input", { bubbles: true }));
  })()`);
  await action("Save and update results");
  await waitFor("corrected results", '!document.querySelector("dialog[open]") && document.querySelector(".label-report").innerText.includes("120 mg")');
  const corrected = await latestLabelResult();
  const correctedText = await evaluate('document.querySelector(".label-report").innerText');
  assert.equal(await evaluate('Number(document.querySelector(".health-score-ring__val").innerText)'), corrected.nutrition.health_score.score);
  assert.match(correctedText, /Per serving · 30 g/);
  const flagged = await evaluate('document.querySelector("#flagged-ingredients-title").closest("section").innerText');
  assert.match(flagged, /Peanut/i);
  assert.doesNotMatch(flagged, /Potassium bromate/i);
  assert.ok(corrected.ingredients.additive_analysis.matched_additives
    .some(({ id }) => id === "brominated-vegetable-oil"));
  await evaluate('document.querySelector("#flagged-ingredients-title").closest("section").querySelector(".label-more").open = true');
  assert.match(await evaluate('document.querySelector("#flagged-ingredients-title").closest("section").innerText'), /Brominated vegetable oil/i);
  checks.verifiedAdditiveInReport = true;
  assert.equal(await evaluate('!!document.querySelector(".label-finding details a[href^=https]")'), true);
  assert.match(correctedText, /May contain\s+Peanuts/);
  assert.match(await evaluate('document.querySelector(".label-metric--protein dd").innerText'), /—/);
  await evaluate("window.scrollTo(0, 0)");
  await screenshot("label-scanning-corrected", true);
  checks.labelCorrection = { score: corrected.nutrition.health_score.score, missingProtein: true, declaredServing: "30 g" };
  await action("Food Scan");
  await action("Label Scanning");
  assert.equal(await evaluate('Boolean(document.querySelector(".label-app .health-score-ring"))'), true);
  checks.moduleSwitchKeepsLabelState = true;

  await evaluate("window.scrollTo(0, 0)");
  for (const width of [360, 430, 768, 390]) {
    await cdp("Emulation.setDeviceMetricsOverride", { width, height: 844, deviceScaleFactor: 1, mobile: true });
    assert.equal(await evaluate('document.documentElement.scrollWidth'), width);
    assert.equal(await evaluate(`(() => {
      const header = document.querySelector(".unified-brand").getBoundingClientRect();
      const actions = document.querySelector(".topbar__actions").getBoundingClientRect();
      return header.right <= actions.left;
    })()`), true);
    await action("Food Scan");
    assert.equal(await evaluate('document.documentElement.scrollWidth'), width);
    await action("Label Scanning");
  }
  checks.responsiveWidths = [360, 390, 430, 768, closedWidth];
  assert.equal(await evaluate('Array.from(document.querySelectorAll(".module-switcher a")).filter(node => node.offsetWidth).length'), 2);
  await screenshot("label-scanning-mobile");
  await drawerToggle();
  await waitFor("mobile drawer overlay", 'document.querySelector(".unified-drawer").ariaModal === "true" && document.querySelector("main").inert');
  await screenshot("mobile-drawer-open");
  await cdp("Input.dispatchMouseEvent", { type: "mousePressed", x: 360, y: 300, button: "left", clickCount: 1 });
  await cdp("Input.dispatchMouseEvent", { type: "mouseReleased", x: 360, y: 300, button: "left", clickCount: 1 });
  assert.equal(await evaluate('document.querySelector(".drawer-toggle").ariaExpanded'), "false");
  await drawerToggle();
  await escape();
  assert.equal(await evaluate('document.querySelector(".drawer-toggle").ariaExpanded'), "false");
  await action("Edit Detected Values");
  await waitFor("mobile correction sheet", 'document.querySelector("dialog[open]")?.getBoundingClientRect().width === 390');
  await screenshot("edit-detected-values-mobile");
  await escape();
  checks.mobileDrawer = { backdropDismiss: true, escapeDismiss: true, correctionSheet: true };
  await action("Food Scan");
  await waitFor("mobile food layout", 'document.documentElement.scrollWidth === 390 && !!document.querySelector(".results__totals")');
  await screenshot("food-scan-mobile");
  await evaluate('document.querySelector(".module-theme button").click()');
  assert.equal(await evaluate('document.documentElement.dataset.theme'), "dark");
  assert.equal(await evaluate('document.querySelector(".module-theme button").ariaLabel'), "Switch to light theme");
  await action("Label Scanning");
  assert.equal(await evaluate('document.documentElement.dataset.theme'), "dark");
  await screenshot("label-scanning-dark");
  assert.equal(await evaluate('document.documentElement.scrollWidth'), 390);
  await evaluate('document.querySelector("#allergens-title").scrollIntoView({ block: "center" })');
  await screenshot("label-scanning-mobile-findings");
  checks.mobileAndSharedTheme = true;

  await evaluate('Array.from(document.querySelectorAll(".label-more > summary")).find(node => node.innerText === "Ask about this label").click()');
  await setValue("#product-question", "Does this contain milk?");
  await action("Send question");
  await waitFor("label question answer", 'document.querySelector(".label-chat-message--answer")?.innerText.toLowerCase().includes("milk")');
  await evaluate('document.querySelector(".label-chat").scrollIntoView({ block: "center" })');
  await screenshot("label-question-answer");
  checks.labelQuestion = true;

  await action("Scan another label");
  await evaluate('document.querySelector(".label-preferences summary").click()');
  await action("Clear all");
  assert.equal(await evaluate('document.querySelectorAll(".label-pref-chip[aria-pressed=true]").length'), 0);
  await evaluate('document.querySelector(".label-preferences summary").click()');
  await upload('.label-app input[type="file"]', resolve(fixtures, "checkerboard.jpg"));
  await action("Analyze Food Label");
  await waitFor("insufficient scan recovery", 'document.querySelector(".label-upload [role=status]")?.innerText.includes("couldn\'t read")');
  assert.equal(await evaluate('Boolean(document.querySelector(".label-report"))'), false);
  await screenshot("label-insufficient");
  await action("Rotate Right");
  assert.match(await evaluate('document.querySelector(".label-upload-preview img").style.rotate'), /90deg/);
  await action("Edit Detected Values");
  await waitFor("failed label correction form", 'Boolean(document.querySelector("dialog[open]"))');
  await escape();
  checks.insufficientLabelRecovery = true;
  await cdp("Page.navigate", { url: base + "/label-scanning" });
  await action("Enter label values");
  await waitFor("manual label entry", 'Boolean(document.querySelector("dialog[open]"))');
  await setValue("#label-edit-sodium_mg", "120");
  await action("Save and update results");
  await waitFor("missing nutrition basis", 'document.querySelector(".label-report")?.innerText.includes("Score unavailable")');
  const unavailable = await evaluate('document.querySelector(".label-report").innerText');
  assert.match(unavailable, /Basis not detected/);
  assert.match(unavailable, /120 mg\s+Unable to assess/);
  assert.match(unavailable, /too little readable ingredient or allergen information/);
  checks.manualEntryWithoutBasis = true;

  await action("Scan another label");
  await upload('.label-app input[type="file"]', [resolve("tests/fixtures/packaged-label.png"), resolve(fixtures, "checkerboard.jpg")]);
  await action("Photo 1");
  await evaluate('document.querySelector(".label-crop summary").click()');
  await setValue('.label-crop input[type="range"]', "1");
  assert.match(await evaluate('document.querySelector(".label-upload-preview img").style.clipPath'), /1%/);
  await screenshot("label-multiple-photos-crop");
  await action("Analyze Food Label");
  await waitFor("multi-photo label report", 'Boolean(document.querySelector(".label-report .health-score-ring"))');
  assert.equal((await latestLabelResult()).nutrition.health_score.score, initial.nutrition.health_score.score);
  await action("Add or retake photos");
  await action("Photo 2");
  await action("Remove Photo");
  assert.equal(await evaluate('document.querySelectorAll(".label-photo-tabs button").length'), 0);
  await action("Back to results");
  checks.multiPhotoCropAndRecovery = true;

  await action("Add or retake photos");
  await mockCamera(resolve("tests/fixtures/packaged-label.png"));
  for (let index = 2; index <= 3; index += 1) {
    await action("Take Another Photo");
    await waitFor("sequential label camera video", 'document.querySelector(".scan-camera video")?.videoWidth > 0');
    await action("Capture Photo");
    await action("Use Photo");
    await action("Photo " + index);
  }
  assert.equal(await evaluate('document.querySelectorAll(".label-photo-tabs button").length'), 3);
  checks.sequentialLabelCaptures = true;

  if (process.env.LABELLENS_REAL_NOODLES) {
    await cdp("Emulation.clearDeviceMetricsOverride");
    await cdp("Page.navigate", { url: base + "/label-scanning" });
    await upload('.label-app input[type="file"]', resolve(process.env.LABELLENS_REAL_NOODLES));
    await action("Analyze Food Label");
    await waitFor("real noodle label report", 'document.querySelector(".label-report")?.innerText.includes("629 mg")');
    const real = await latestLabelResult();
    assert.equal(real.nutrition.basis, "per_serving");
    assert.equal(real.nutrition.additional_nutrients.energy_kcal.value, 310);
    assert.match(await evaluate('document.querySelector(".label-result-header").innerText'), /ingredient list/i);
    checks.realNoodleLabel = { basis: "per_serving", energy: 310, sodium: 629, partial: true };
  }

  if (process.env.LABELLENS_REAL_LABEL) {
    await cdp("Emulation.clearDeviceMetricsOverride");
    await cdp("Page.navigate", { url: base + "/label-scanning" });
    await upload('.label-app input[type="file"]', resolve(process.env.LABELLENS_REAL_LABEL));
    await action("Analyze Food Label");
    await waitFor("real dairy label report", 'document.querySelector(".label-report")?.innerText.includes("40 mg")');
    const real = await latestLabelResult();
    assert.equal(real.nutrition.basis, "per_100ml");
    assert.equal(real.nutrition.additional_nutrients.energy_kcal.value, 62);
    assert.match(await evaluate('document.querySelector(".label-report").innerText'), /Added sugar\s+0 g/);
    await screenshot("label-real-dairy-report", true);
    checks.realDairyLabel = { basis: "per_100ml", energy: 62, sodium: 40, addedSugar: 0 };
  }

  assert.deepEqual(errors, []);
  checks.consoleErrors = errors;
  await writeFile(resolve(output, "browser-result.json"), JSON.stringify(checks, null, 2) + "\n");
  console.log(JSON.stringify(checks));
} catch (error) {
  console.error(error, { errors, checks });
  process.exitCode = 1;
} finally {
  socket?.close();
  chrome.kill();
}
