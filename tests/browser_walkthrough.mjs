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
  const evaluate = async (expression) => {
    const result = await cdp("Runtime.evaluate", { expression, returnByValue: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description);
    return result.result.value;
  };
  const waitFor = (name, expression) => until(name, () => evaluate(expression));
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
    await cdp("DOM.setFileInputFiles", { nodeId, files: [file] });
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
  if (comparison) {
    assert.deepEqual(await evaluate(originalStyles), comparison);
    checks.foodStyleComparison = true;
  }
  await screenshot("food-scan-home");
  await evaluate("window.releaseTestNavigationMarker = true");
  await upload('input[type="file"]', resolve(fixtures, "idli.jpg"));
  await waitFor("food preview", 'Boolean(document.querySelector(".preview img"))');
  await action("Label Scanning");
  await action("Skip for now");
  await waitFor("label scanner", 'document.querySelector(".label-app input[type=file]") && !document.querySelector(".label-app").hidden');
  await action("Food Scan");
  assert.equal(await evaluate("window.releaseTestNavigationMarker"), true);
  assert.equal(await evaluate('document.querySelector("#main").innerText.includes("idli.jpg")'), true);
  checks.moduleSwitchKeepsFoodState = true;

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
  await upload('.label-app input[type="file"]', resolve("tests/fixtures/packaged-label.png"));
  await action("Analyze Food Label");
  await waitFor("results directly after OCR", 'Boolean(document.querySelector(".label-report .health-score-ring"))');
  assert.deepEqual(await evaluate('Array.from(document.querySelectorAll(".label-report > section h2"), node => node.innerText)'), [
    "Health Score", "Nutrition Overview", "Excess Nutrient Detection",
    "Allergens", "Flagged Ingredients", "Healthier Alternatives",
  ]);
  const resultText = await evaluate('document.querySelector(".label-consumer").innerText');
  assert.doesNotMatch(resultText, /structured OCR|fields requiring review|other detected label fields|alternative nutrient preference|experimental|fssai_license_number|energy_kcal/i);
  assert.equal(await evaluate(`Array.from(document.querySelectorAll(".label-consumer input, .label-consumer select, .label-consumer textarea"))
    .every(field => !field.getClientRects().length || field.closest("details:not([open])"))`), true);
  const initial = await latestLabelResult();
  assert.equal(await evaluate('Number(document.querySelector(".health-score-ring__val").innerText)'), initial.nutrition.health_score.score);
  assert.match(resultText, /Per 100 g/);
  assert.match(resultText, /820 mg/);
  assert.match(resultText, /Wheat|wheat/);
  assert.match(resultText, /No comparable alternatives/);
  assert.equal(initial.alternatives.items.length, 0);
  checks.labelOcrAndRuleReport = { score: initial.nutrition.health_score.score, orderedSections: true, technicalFieldsHidden: true };
  await screenshot("label-scanning-results", true);

  await action("Edit Detected Values");
  await waitFor("native correction dialog", 'Boolean(document.querySelector("dialog[open]"))');
  await setValue("#label-edit-sodium_mg", "120");
  await cdp("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await waitFor("cancelled correction", '!document.querySelector("dialog[open]")');
  assert.match(await evaluate('document.querySelector(".label-report").innerText'), /820 mg/);

  await action("Edit Detected Values");
  await waitFor("correction form", 'Boolean(document.querySelector("dialog[open] #label-edit-sodium_mg"))');
  await setValue("#label-edit-sodium_mg", "120");
  await setValue("#label-edit-protein_g", "");
  await setValue("dialog select", "per_serving");
  await setValue('dialog input[placeholder="For example, 30 g"]', "30 g");
  await setValue("dialog textarea", "Wheat flour, milk powder, peanut, potassium bromate");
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
  assert.equal(await evaluate('!!document.querySelector(".label-finding details a[href^=https]")'), true);
  assert.match(correctedText, /May contain\s+Peanuts/);
  assert.match(await evaluate('document.querySelector(".label-metric--protein dd").innerText'), /—/);
  checks.labelCorrection = { score: corrected.nutrition.health_score.score, missingProtein: true, declaredServing: "30 g" };
  await action("Food Scan");
  await action("Label Scanning");
  assert.equal(await evaluate('Boolean(document.querySelector(".label-app .health-score-ring"))'), true);
  checks.moduleSwitchKeepsLabelState = true;

  await cdp("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await evaluate("window.scrollTo(0, 0)");
  await waitFor("mobile layout", 'window.innerWidth === 390 && document.documentElement.scrollWidth === 390');
  assert.equal(await evaluate('Array.from(document.querySelectorAll(".module-switcher a")).filter(node => node.offsetWidth).length'), 2);
  await screenshot("label-scanning-mobile");
  await action("Food Scan");
  await waitFor("mobile food layout", 'document.documentElement.scrollWidth === 390 && !!document.querySelector(".results__totals")');
  await screenshot("food-scan-mobile");
  await evaluate('document.querySelector(".module-theme button").click()');
  assert.equal(await evaluate('document.documentElement.dataset.theme'), "light");
  await action("Label Scanning");
  assert.equal(await evaluate('document.documentElement.dataset.theme'), "light");
  assert.equal(await evaluate('document.documentElement.scrollWidth'), 390);
  await evaluate('document.querySelector("#allergens-title").scrollIntoView({ block: "center" })');
  await screenshot("label-scanning-mobile-findings");
  checks.mobileAndSharedTheme = true;

  await evaluate('Array.from(document.querySelectorAll(".label-more > summary")).find(node => node.innerText === "Ask about this label").click()');
  await setValue("#product-question", "Does this contain milk?");
  await action("Ask about this label");
  await waitFor("label question answer", 'document.querySelector(".label-more [aria-live=polite]")?.innerText.toLowerCase().includes("milk")');
  checks.labelQuestion = true;

  await action("Scan another label");
  await action("Enter label values");
  await waitFor("manual label entry", 'Boolean(document.querySelector("dialog[open]"))');
  await setValue("#label-edit-sodium_mg", "120");
  await action("Save and update results");
  await waitFor("missing nutrition basis", 'document.querySelector(".label-report")?.innerText.includes("Score unavailable")');
  const unavailable = await evaluate('document.querySelector(".label-report").innerText');
  assert.match(unavailable, /Basis not detected/);
  assert.match(unavailable, /120 mg\s+Unable to assess/);
  assert.match(unavailable, /findings may be incomplete/);
  checks.manualEntryWithoutBasis = true;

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
