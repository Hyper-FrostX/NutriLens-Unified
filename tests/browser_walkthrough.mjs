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
  const screenshot = async (name) => {
    await delay(320);
    const shot = await cdp("Page.captureScreenshot", { format: "png" });
    await writeFile(resolve(output, name + ".png"), Buffer.from(shot.data, "base64"));
  };
  const originalStyles = '[".hero", ".dropzone", ".btn--primary"].map(selector => {'
    + 'const node = document.querySelector(selector); const css = getComputedStyle(node); '
    + 'return [css.backgroundColor, css.fontFamily, css.borderRadius, css.boxShadow, css.color]; })';
  const styleReady = '!!document.querySelector(".hero") && !!document.querySelector(".dropzone") && !!document.querySelector(".btn--primary")';
  await cdp("Runtime.enable");
  await cdp("Page.enable");
  await cdp("Log.enable");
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
  await screenshot("label-scanning-upload");
  await action("Analyze Food Label");
  await waitFor("OCR review", 'document.querySelector(".label-app").innerText.includes("Confirm reviewed values")');
  assert.equal(await evaluate('Array.from(document.querySelectorAll(".label-app input")).some(node => node.value === "820")'), true);
  await action("Confirm reviewed values");
  await waitFor("label report", 'Boolean(document.querySelector(".label-app .health-score-ring"))');
  checks.labelOcrAndRuleReport = true;
  await delay(550);
  await evaluate('window.scrollBy({top: document.querySelector(".label-app .health-score-ring").closest(".card").getBoundingClientRect().top - 86, behavior: "instant"})');
  await screenshot("label-scanning-results");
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
  checks.mobileAndSharedTheme = true;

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
