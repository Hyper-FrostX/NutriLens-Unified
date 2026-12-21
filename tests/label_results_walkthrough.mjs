import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { mkdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";

export async function verifyLabelReport({
  base, cdp, evaluate, waitFor, action, upload, screenshot, setValue, latestLabelResult, escape,
}) {
  const replayDirectory = resolve(process.env.LABELLENS_LABEL_REPLAYS || ".work/consumer-report");
  const destination = resolve(process.env.LABELLENS_REPORT_SCREENSHOTS || "release/screenshots/label-results-redesign");
  await mkdir(destination, { recursive: true });
  let replays = 0;
  const screen = (name, full = false) => screenshot(name, full, destination);
  const viewport = (width, height = 850) => cdp("Emulation.setDeviceMetricsOverride", {
    width, height, deviceScaleFactor: 1, mobile: width < 700,
  });
  const pageTop = async () => {
    await evaluate('document.activeElement?.blur(); window.scrollTo({ top: 0, behavior: "instant" });');
    await waitFor("report top", `(() => {
      if (Math.abs(window.scrollY) < 1) return true;
      window.scrollTo({ top: 0, behavior: "instant" });
      return false;
    })()`);
  };
  const text = (selector) => evaluate("document.querySelector(" + JSON.stringify(selector) + ")?.innerText");
  const openPreferences = (open) => evaluate("document.querySelector('.lr-preferences').open = " + open);
  const preference = async (label, expected) => {
    await action(label);
    await waitFor("updated preferences", '!document.querySelector(\'.lr-preferences[aria-busy="true"]\')');
    await waitFor(expected, 'document.querySelector(".lr-personal")?.textContent.includes(' + JSON.stringify(expected) + ')');
  };
  async function replay(name, file) {
    const { evidence } = JSON.parse(await readFile(resolve(replayDirectory, name + "-scan.json"), "utf8"));
    await evaluate(`(() => {
      const fetchLabel = window.fetch;
      window.fetch = (url, options) => {
        if (!String(url).endsWith("/extract/label?scan_mode=ai")) return fetchLabel(url, options);
        window.fetch = fetchLabel;
        return Promise.resolve(new Response(JSON.stringify(${JSON.stringify(evidence)}), {
          headers: { "Content-Type": "application/json" },
        }));
      };
    })()`);
    await upload('.label-app input[type="file"]', file);
    await action("Analyze Food Label");
    await waitFor("rendered label " + name, 'Boolean(document.querySelector(".lr-ring"))');
    assert.match(await text(".lr-mode"), /AI Scan/);
    replays++;
    return latestLabelResult();
  }

  await viewport(1366, 960);
  await cdp("Page.navigate", { url: base + "/label-scanning" });
  await waitFor("label workspace", 'Boolean(document.querySelector(".label-upload"))');
  if (await evaluate('document.documentElement.dataset.theme !== "light"')) {
    await evaluate('document.querySelector(".module-theme button").click()');
  }
  const chips = await replay("chips", resolve(process.env.LABELLENS_CHIPS_PHOTO || resolve(process.env.USERPROFILE, "Downloads/chips.jpg")));
  assert.equal(chips.nutrition.reported_nutrients.sodium_mg, undefined);
  assert.equal(chips.nutrition.health_score.factors.some(({ category }) => category === "sodium"), false);
  assert.match(await text(".lr-watch"), /Sodium needs verification\./);
  assert.match(await text(".lr-verdict"), /High in saturated fat/);
  await pageTop();
  await screen("partial-score", true);
  await action("Check amount and unit");
  assert.equal(await evaluate("document.activeElement.id"), "label-edit-sodium_mg");
  assert.equal(await evaluate("document.activeElement.value"), "");
  await escape();
  await waitFor("correction dismissed", '!document.querySelector(".label-edit-dialog[open]")');

  await action("Scan another product");
  const biscuit = await replay("high-sugar", resolve("tests/fixtures/packaged-label.png"));
  const score = biscuit.nutrition.health_score.score;
  assert.match(await text(".lr-verdict"), /High in (added )?sugar/);
  assert.equal(await evaluate('Boolean(document.querySelector("#label-for-you"))'), false);
  assert.equal(await evaluate('document.querySelectorAll(".lr-alt-list > li").length'), 2);
  assert.equal(await evaluate('document.querySelector(".lr-ring-center strong").textContent'), String(score));
  await setValue(".lr-select", "per_package");
  assert.equal(await evaluate('document.querySelector(".lr-select").value'), "per_package");
  assert.match(await text(".lr-verdict"), /per 100 g/);
  await setValue(".lr-select", "per_100g");
  await pageTop();
  await screen("desktop-complete", true);

  await viewport(390);
  await pageTop();
  await screen("mobile-complete", true);
  const compare = '.lr-alt-list button';
  await evaluate(`document.querySelector(${JSON.stringify(compare)}).focus()`);
  for (const type of ["keyDown", "keyUp"]) await cdp("Input.dispatchKeyEvent", {
    type, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, ...(type === "keyDown" ? { text: "\r" } : {}),
  });
  await waitFor("comparison sheet", 'Boolean(document.querySelector(".lr-dialog[open]"))');
  assert.equal(await evaluate('document.activeElement.getAttribute("aria-label")'), "Close comparison");
  for (let i = 0; i < 6; i++) {
    for (const type of ["keyDown", "keyUp"]) await cdp("Input.dispatchKeyEvent", { type, key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
    assert.equal(await evaluate('document.activeElement === document.body || Boolean(document.activeElement.closest(".lr-dialog"))'), true);
  }
  assert.match(await text(".lr-dialog"), /per 100 g/i);
  assert.equal(await evaluate('Boolean(document.querySelector(".lr-dialog a[href^=https]"))'), true);
  await screen("product-comparison");
  await escape();
  await waitFor("comparison closed", '!document.querySelector(".lr-dialog[open]")');
  assert.equal(await evaluate('document.activeElement.matches(".lr-alt-list button")'), true);
  await action("Full nutrition facts");
  assert.equal(await evaluate('document.activeElement.textContent'), "Full nutrition facts");
  assert.equal(await evaluate('document.activeElement.parentElement.open'), true);
  await evaluate('document.activeElement.parentElement.open = false');

  await openPreferences(true);
  await preference("Diabetes", "High in sugar");
  await openPreferences(false);
  await pageTop();
  await screen("personalized-warning");
  await openPreferences(true);
  await preference("Milk / Dairy", "Avoid this product");
  await preference("Wheat", "Wheat allergy");
  await preference("High blood pressure", "High blood pressure");
  await preference("Vegan", "Vegan");
  await openPreferences(false);
  assert.equal(await evaluate('document.querySelectorAll(".label-personal-findings [data-tone=danger]").length') >= 2, true);
  assert.equal(await evaluate('document.querySelector(".lr-ring-center strong").textContent'), String(score));
  await pageTop();
  await screen("confirmed-allergen");

  const widths = [320, 360, 390, 430, 768, 1024, 1366, 1920];
  for (const theme of ["light", "dark"]) {
    if (await evaluate("document.documentElement.dataset.theme") !== theme) {
      await evaluate('document.querySelector(".module-theme button").click()');
    }
    for (const width of widths) {
      await viewport(width);
      assert.equal(await evaluate("document.documentElement.scrollWidth === document.documentElement.clientWidth"), true,
        theme + " overflow at " + width);
      assert.equal(await evaluate(`(() => {
        const target = document.querySelector(".lr-product-tools button").getBoundingClientRect();
        return target.width >= 44 && target.height >= 44 && target.right <= innerWidth;
      })()`), true);
    }
    assert.equal(await evaluate(`(() => {
      const tokens = getComputedStyle(document.querySelector(".lr-report"));
      const luminance = (name) => {
        const hex = tokens.getPropertyValue("--lr-" + name).trim().slice(1);
        const value = hex.length === 3 ? [...hex].map(channel => channel.repeat(2)).join("") : hex;
        return value.match(/../g).map(channel => parseInt(channel, 16) / 255)
          .map(channel => channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4)
          .reduce((total, channel, index) => total + channel * [.2126, .7152, .0722][index], 0);
      };
      return [["ink", "surface"], ["muted", "surface"], ["accent", "soft"],
        ["danger", "danger-bg"], ["caution", "caution-bg"], ["hero-text", "hero"], ["hero-muted", "hero"]]
        .every(([foreground, background]) => {
          const values = [luminance(foreground), luminance(background)];
          return (Math.max(...values) + .05) / (Math.min(...values) + .05) >= 4.5;
        });
    })()`), true, theme + " text contrast");
  }
  await viewport(1366, 960);
  await pageTop();
  await screen("dark-mode", true);
  await cdp("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  assert.equal(await evaluate('getComputedStyle(document.querySelector(".lr-ring-fill")).animationName'), "none");
  await evaluate('document.querySelector(".lr-product-tools button").focus()');
  await cdp("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
  assert.equal(await evaluate('document.activeElement.matches(":focus-visible") && getComputedStyle(document.activeElement).outlineWidth === "2px"'), true);

  await action("Food Scan");
  await action("Label Scanning");
  assert.match(await text(".lr-personal"), /Avoid this product/);
  await openPreferences(true);
  await action("Clear all");
  await waitFor("general report restored", '!document.querySelector("#label-for-you")');
  assert.equal(await evaluate('document.querySelector(".lr-ring-center strong").textContent'), String(score));
  await openPreferences(false);
  await evaluate('document.querySelector(".lr-chat").scrollIntoView({ block: "center", behavior: "instant" })');
  assert.equal(await text(".label-chat__identity h2"), "LabelLens Assistant");
  assert.match(await text(".label-chat__product-context"), /Discussing .+/);
  assert.equal(await evaluate('document.querySelectorAll(".label-chat__turn").length'), 0);
  await screen("assistant-desktop-dark-empty");
  await evaluate(`(() => {
    const originalFetch = window.fetch.bind(window);
    window.__qaRequestCount = 0;
    window.__qaMode = "live";
    window.__qaRelease = null;
    window.fetch = (input, init) => {
      if (!String(input).endsWith("/analyze/product/question")) return originalFetch(input, init);
      window.__qaRequestCount += 1;
      const mode = window.__qaMode;
      window.__qaMode = "live";
      if (mode === "pending") return new Promise((resolve) => {
        window.__qaRelease = () => resolve(new Response(JSON.stringify({
          answer: "The label lists **14 g of sugar per serving**.\\n\\nKeep in mind:\\n- The amount is based on the printed serving.\\n- A value shown as <0.1 g stays an upper bound.\\n\\n1. Check the serving size.\\n2. Compare the same basis.",
          intent: "product_question", response_mode: "DETERMINISTIC",
        }), { headers: { "Content-Type": "application/json" } }));
      });
      if (mode === "error") return Promise.reject(new TypeError("mock network failure"));
      const answer = mode === "answer" ? "The label does not list that detail."
        : mode === "missing" ? "The scanned label does not provide that detail."
          : mode === "sugar" ? "The label shows 14 g of sugar per serving."
            : "Milk is listed in the scanned ingredients. Check the package before consuming if you have a milk allergy.";
      return Promise.resolve(new Response(JSON.stringify({
        answer, intent: mode === "sugar" ? "nutrition" : mode === "answer" || mode === "missing" ? "product_question" : "allergens",
        response_mode: "DETERMINISTIC",
        evidence: mode === "sugar" ? { requested_nutrient: "sugar_g" }
          : mode === "answer" || mode === "missing" ? null
            : { declared_allergens: ["Milk"], declared_matches: [{ allergen: "Dairy", matched_text: "Milk" }] },
      }), { headers: { "Content-Type": "application/json" } }));
    };
  })()`);
  const initialRequests = await evaluate("window.__qaRequestCount");
  assert.equal(await evaluate('document.querySelector(".label-chat__send").disabled'), true,
    "an empty question cannot be submitted");
  await setValue("#product-question", "Keep this unsent draft");
  await action("Expand conversation");
  await waitFor("expanded draft", 'document.querySelector(".label-chat")?.matches(":modal")');
  assert.equal(await evaluate('document.querySelector("#product-question").value'), "Keep this unsent draft");
  await action("Collapse conversation");
  await waitFor("draft returned to report", '!document.querySelector(".label-chat")?.matches(":modal")');
  assert.equal(await evaluate('document.querySelector("#product-question").value'), "Keep this unsent draft");
  assert.equal(await evaluate("window.__qaRequestCount"), initialRequests, "an unsent draft does not trigger a request on expand");
  await setValue("#product-question", "");
  const firstSuggestion = await evaluate('document.querySelector(".label-chat__suggestion")?.textContent');
  assert.ok(firstSuggestion);
  await evaluate('document.querySelector(".label-chat__suggestion").click()');
  assert.equal(await evaluate('document.querySelector("#product-question").value'), firstSuggestion);
  assert.equal(await evaluate("window.__qaRequestCount"), initialRequests, "choosing a suggestion only fills the composer");
  await evaluate('window.__qaMode = "sugar"');
  await cdp("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
  await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 });
  await waitFor("suggested question answer", 'document.querySelector(".label-chat__assistant-message")?.textContent.includes("14 g of sugar")');
  assert.equal(await evaluate("window.__qaRequestCount"), initialRequests + 1, "one selected question sends exactly one request");
  assert.equal(await evaluate('Array.from(document.querySelectorAll(".label-chat__suggestion")).some((chip) => chip.textContent === ' + JSON.stringify(await evaluate('document.querySelector(".label-chat__turn .label-chat__user-message").textContent')) + ')'), false,
    "an already asked question is not suggested again");
  await setValue("#product-question", "Does this contain milk?");
  await evaluate('document.querySelector("#product-question").focus()');
  const beforeShiftEnter = await evaluate("window.__qaRequestCount");
  await cdp("Input.dispatchKeyEvent", { type: "keyDown", key: "Shift", code: "ShiftLeft", modifiers: 8 });
  await cdp("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", modifiers: 8 });
  await cdp("Input.insertText", { text: "\n" });
  await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", modifiers: 8 });
  await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: "Shift", code: "ShiftLeft" });
  assert.equal(await evaluate("window.__qaRequestCount"), beforeShiftEnter, "Shift+Enter inserts a line without submitting");
  assert.match(await evaluate('document.querySelector("#product-question").value'), /\n/);
  await setValue("#product-question", "Does this contain milk?");
  await cdp("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
  await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 });
  await waitFor("grounded answer", 'document.querySelector(".label-chat__turn:nth-child(2) .label-chat__assistant-message")?.textContent.toLowerCase().includes("milk")');
  assert.equal(await evaluate("window.__qaRequestCount"), initialRequests + 2, "one send creates exactly one question request");
  await screen("assistant-desktop-dark-conversation");

  const conversationCount = await evaluate('document.querySelectorAll(".label-chat__turn").length');
  const requestsBeforeExpand = await evaluate("window.__qaRequestCount");
  await action("Expand conversation");
  await waitFor("expanded assistant dialog", 'document.querySelector(".label-chat")?.matches(":modal")');
  assert.equal(await evaluate('document.querySelector(".label-chat").getAttribute("aria-modal")'), "true");
  assert.equal(await evaluate('document.documentElement.style.overflow'), "hidden");
  assert.equal(await evaluate('document.querySelectorAll(".label-chat__turn").length'), conversationCount);
  await screen("assistant-expanded-desktop");
  await action("Collapse conversation");
  await waitFor("assistant returned to report", '!document.querySelector(".label-chat")?.matches(":modal")');
  assert.equal(await evaluate("window.__qaRequestCount"), requestsBeforeExpand, "expand and collapse do not request another answer");
  assert.equal(await evaluate('document.activeElement.getAttribute("aria-label")'), "Expand conversation");

  await evaluate('document.querySelector(".module-theme button").click()');
  assert.equal(await evaluate('document.documentElement.dataset.theme'), "light");
  assert.equal(await evaluate('document.querySelectorAll(".label-chat__turn").length'), conversationCount);
  await screen("assistant-desktop-light-conversation");
  await evaluate('document.querySelector(".module-theme button").click()');
  await viewport(390, 844);
  await evaluate('document.querySelector(".lr-chat").scrollIntoView({ block: "center", behavior: "instant" })');
  await action("Expand conversation");
  await waitFor("mobile assistant dialog", 'document.querySelector(".label-chat")?.matches(":modal")');
  assert.equal(await evaluate('document.documentElement.scrollWidth === document.documentElement.clientWidth'), true);
  assert.equal(await evaluate('document.querySelector(".label-chat__composer textarea").getBoundingClientRect().bottom <= innerHeight'), true);
  await screen("assistant-mobile-dark-conversation");
  for (const width of [320, 360, 390, 430, 768, 1024, 1366, 1920]) {
    await viewport(width, width < 700 ? 844 : 960);
    await evaluate("new Promise((resolve) => setTimeout(resolve, 80))", true);
    const layout = await evaluate(`(() => {
      const panel = document.querySelector(".label-chat").getBoundingClientRect();
      const send = document.querySelector(".label-chat__send").getBoundingClientRect();
      const composer = document.querySelector(".label-chat__composer textarea").getBoundingClientRect();
      return {
        noOverflow: document.documentElement.scrollWidth === document.documentElement.clientWidth,
        panelInViewport: panel.left >= -1 && panel.right <= innerWidth + 1,
        sendTarget: send.width >= 44 && send.height >= 44,
        composerVisible: composer.bottom <= innerHeight + 1,
      };
    })()`);
    assert.equal(layout.noOverflow, true, "assistant page has no overflow at " + width);
    assert.equal(layout.panelInViewport, true, "expanded panel fits at " + width);
    assert.equal(layout.sendTarget, true, "send control keeps a 44px target at " + width);
    assert.equal(layout.composerVisible, true, "composer remains visible at " + width);
  }
  await viewport(390, 844);
  await evaluate('document.querySelector(".module-theme button").click()');
  assert.equal(await evaluate('document.documentElement.dataset.theme'), "light");
  assert.equal(await evaluate('document.querySelectorAll(".label-chat__turn").length'), conversationCount);
  await screen("assistant-mobile-light-conversation");
  await action("Collapse conversation");
  await waitFor("mobile assistant collapsed", '!document.querySelector(".label-chat")?.matches(":modal")');
  await evaluate('document.querySelector(".module-theme button").click()');
  await viewport(1366, 960);
  await evaluate('document.querySelector(".lr-chat").scrollIntoView({ block: "center", behavior: "instant" })');

  const longQuestion = "Can you explain how this product fits my nutrition preferences and what details on this scanned label I should compare with other packaged products? ".repeat(3);
  await evaluate('window.__qaMode = "answer"');
  await setValue("#product-question", longQuestion);
  assert.equal(await evaluate('document.querySelector("#product-question").value.length'), longQuestion.length);
  assert.equal(await evaluate('document.querySelector("#product-question").getBoundingClientRect().height <= 160'), true,
    "a long user question grows within the composer limit");
  await evaluate('document.querySelector(".label-chat__composer").requestSubmit()');
  const longQuestionTurn = conversationCount + 1;
  await waitFor("long user question answer", 'document.querySelector(".label-chat__turn:nth-child(' + longQuestionTurn + ') .label-chat__assistant-message")?.textContent.includes("does not list")');
  assert.equal(await evaluate("window.__qaRequestCount"), initialRequests + 3, "a long question makes one request");
  await setValue("#product-question", "");
  assert.equal(await evaluate('document.querySelector(".label-chat__send").disabled'), true);
  assert.equal(await evaluate("window.__qaRequestCount"), initialRequests + 3, "empty input does not make a request");

  const pendingTurn = longQuestionTurn + 1;
  await evaluate('window.__qaMode = "pending"');
  await setValue("#product-question", "Can you summarize the nutrition details?");
  await evaluate('document.querySelector(".label-chat__composer").requestSubmit()');
  await waitFor("assistant loading indicator", 'Boolean(document.querySelector(".label-chat__assistant-message--loading"))');
  await screen("assistant-loading");
  assert.equal(await evaluate('document.querySelector(".label-chat__assistant-message--loading").getAttribute("role")'), "status");
  await evaluate("window.__qaRelease?.()");
  await waitFor("long structured answer", 'document.querySelector(".label-chat__turn:nth-child(' + pendingTurn + ') .label-chat__answer-text")?.textContent.includes("<0.1 g")');
  assert.equal(await evaluate('document.querySelectorAll(".label-chat__turn:nth-child(' + pendingTurn + ') .label-chat__answer-text ul li").length'), 2);
  assert.equal(await evaluate('document.querySelectorAll(".label-chat__turn:nth-child(' + pendingTurn + ') .label-chat__answer-text ol li").length'), 2);
  assert.equal(await evaluate('document.querySelector(".label-chat__turn:nth-child(' + pendingTurn + ') .label-chat__answer-text strong")?.textContent'), "14 g of sugar per serving");
  assert.match(await text(".label-chat__turn:nth-child(" + pendingTurn + ") .label-chat__answer-text"), /<0\.1 g/);
  await screen("assistant-long-response");

  await evaluate('window.__qaMode = "error"');
  await setValue("#product-question", "Can you compare this with another product?");
  await evaluate('document.querySelector(".label-chat__composer").requestSubmit()');
  await waitFor("friendly question error", 'document.querySelector(".label-chat__assistant-message--error [role=alert]")?.textContent.includes("I could not connect")');
  await screen("assistant-error");
  await evaluate('window.__qaMode = "answer"');
  await action("Try again");
  const errorTurn = pendingTurn + 1;
  await waitFor("recoverable answer retry", 'document.querySelector(".label-chat__turn:nth-child(' + errorTurn + ') .label-chat__answer-text")?.textContent.includes("does not list")');
  assert.equal(await evaluate('document.querySelectorAll(".label-chat__turn").length'), errorTurn,
    "the failed question remains once and retry does not duplicate it");
  await evaluate('window.__qaMode = "missing"');
  await setValue("#product-question", "Does the label list vitamin D?");
  await evaluate('document.querySelector(".label-chat__composer").requestSubmit()');
  await waitFor("missing label information", 'document.querySelector(".label-chat__turn:nth-child(' + (errorTurn + 1) + ') .label-chat__answer-text")?.textContent.includes("does not provide")');
  assert.equal(await evaluate('document.querySelectorAll(".label-chat__turn").length'), errorTurn + 1);
  await evaluate('document.querySelector(".label-chat__messages").scrollTop = 0; document.querySelector(".label-chat__messages").dispatchEvent(new Event("scroll"))');
  if (await evaluate('document.querySelector(".label-chat__latest") !== null')) {
    await action("Scroll to latest message");
  }
  await viewport(1366, 960);
  if (await evaluate('document.documentElement.dataset.theme !== "dark"')) {
    await evaluate('document.querySelector(".module-theme button").click()');
  }
  assert.equal(await evaluate('document.documentElement.dataset.theme'), "dark");
  await evaluate('document.querySelector(".lr-chat").scrollIntoView({ block: "center", behavior: "instant" })');

  await action("Scan another product");
  await action("Enter label values");
  await setValue("#label-edit-productName", "A long product name with no uploaded photo and a goal-friendly nutrition panel");
  await setValue("dialog select", "per_serving");
  await setValue("#label-edit-sugar_g", "0");
  await setValue("#label-edit-sodium_mg", "0");
  await setValue("#label-edit-protein_g", "0");
  await action("Save and update results");
  await waitFor("review state without serving size", 'document.querySelector(".lr-verdict")?.innerText.includes("Confirm the serving size")');
  assert.equal(await evaluate('Boolean(document.querySelector(".lr-product-image img, .lr-ring"))'), false);
  await action("Confirm serving size");
  assert.equal(await evaluate("document.activeElement.id"), "label-edit-servingSize");
  await setValue("#label-edit-servingSize", "25 g");
  await setValue("#label-edit-saturated_fat_g", "0");
  await action("Save and update results");
  await waitFor("score from verified zero amounts", 'document.querySelector(".lr-ring-center strong")?.textContent === "100"');
  assert.equal(await evaluate('document.querySelectorAll(".label-chat__turn").length'), 0,
    "a new product report starts without the previous product's conversation");
  assert.match(await text(".lr-metrics"), /Protein\s+0\s*g/);
  assert.match(await text(".lr-alternatives"), /Compare similar products/);
  await openPreferences(true);
  await preference("Lower sugar", "Low sugar on this label");
  assert.match(await text('.lr-person[data-finding="lower_sugar"]'), /0 g total sugars/);
  await openPreferences(false);

  const credentials = { email: `report-${randomUUID()}@example.com`, password: `Test-${randomUUID()}` };
  const api = (path, payload, token) => fetch(base + "/api/label" + path, {
    method: "POST", headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: JSON.stringify(payload),
  });
  assert.equal((await api("/auth/register", { ...credentials, name: "Browser verification" })).status, 201);
  const authentication = await api("/auth/login", credentials);
  assert.equal(authentication.status, 200);
  const { access_token: accessToken } = await authentication.json();
  const savedResponse = await api("/analyze/product", {
    product_name: "Saved partial report", basis: "per_100g", sugar_g: 2, sugar_unit: "g", sodium_mg: 100, sodium_unit: "mg",
    corrections_confirmed: true, save_to_history: true,
  }, accessToken);
  assert.equal(savedResponse.status, 200);
  const saved = await savedResponse.json();
  assert.equal(saved.nutrition.health_score.coverage, "partial");
  await evaluate('document.querySelector("#label-account button").click()');
  await waitFor("sign-in form", 'Boolean(document.querySelector("#label-account input[type=email]"))');
  await setValue("#label-account input[type=email]", credentials.email);
  await setValue("#label-account input[type=password]", credentials.password);
  await evaluate('document.querySelector("#label-account button[type=submit]").click()');
  await waitFor("signed-in account", 'document.querySelector("#label-account button").innerText.includes("Account")');
  await escape();
  await evaluate('document.querySelector(".drawer-toggle").click()');
  await action("History");
  await action("View report");
  await waitFor("saved partial report", 'document.querySelector(".lr-product h1")?.innerText === "Saved partial report"');
  assert.equal(await evaluate('document.querySelector(".lr-ring").getAttribute("aria-label")'),
    `Partial estimate, ${saved.nutrition.health_score.score_interval.min} to ${saved.nutrition.health_score.score_interval.max} out of 100`);
  await action("Back to scan history");
  await waitFor("returned to history", 'Boolean(document.querySelector(".history-grid"))');
  await action("View report");
  await waitFor("restored report before qualified replay", 'Boolean(document.querySelector(".lr-report"))');
  await action("Scan another product");
  await replay("maggi", resolve("real-product-tests/maggi.jpg"));
  await waitFor("empty external catalog state", '[...document.querySelectorAll(".lr-product-meta")].some((item) => item.innerText.includes("No external catalog match"))');
  let qualifiedText = await text(".lr-report");
  assert.match(qualifiedText, /≤\s*6\.2\s*g/i);
  assert.match(qualifiedText, /≤\s*0\.1\s*g/i);
  await setValue(".lr-select", "per_100g");
  qualifiedText = await text(".lr-report");
  assert.match(qualifiedText, /≤\s*8\.2\s*g/i);
  assert.match(qualifiedText, /≤\s*0\.13\s*g/i);
  await screen("multiple-qualified-readings", true);
  return { replays, widths, themes: ["light", "dark"], withheldSodium: true, multipleAllergens: true,
    clearAll: true, scorePreserved: score, keyboardAndReducedMotion: true, moduleStatePreserved: true,
    comparison: true, question: true, manualServingCorrection: true, verifiedZeros: true, savedReport: true };
}
