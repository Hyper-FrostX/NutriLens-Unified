import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";

export async function verifyPersonalization({ base, cdp, evaluate, waitFor, action, upload, screenshot, setValue, escape }) {
  const replayRoot = resolve(process.env.LABELLENS_PERSONALIZATION_REPLAYS || ".work/label-quality-audit/resume-ai/ai");
  const text = (selector) => evaluate(`document.querySelector(${JSON.stringify(selector)})?.innerText`);
  const find = (key) => `.lr-person[data-finding="${key}"]`;
  const size = (width) => cdp("Emulation.setDeviceMetricsOverride", {
    width, height: 900, deviceScaleFactor: 1, mobile: width < 700,
  });
  const atTop = () => evaluate('window.scrollTo({ top: 0, behavior: "instant" })');
  const theme = async (name) => {
    if (await evaluate("document.documentElement.dataset.theme") !== name) {
      await evaluate('document.querySelector(".module-theme button").click()');
    }
  };
  async function load(stem, width, appearance, initial = "none") {
    const file = JSON.parse(await readFile(resolve(replayRoot, stem + ".json"), "utf8"));
    const evidence = file.calls.find(({ kind, status }) => kind === "extraction" && status === 200).body;
    await size(width);
    await cdp("Page.navigate", { url: base + "/label-scanning" });
    await waitFor("label workspace", 'Boolean(document.querySelector(".label-upload"))');
    await theme(appearance);
    await evaluate(`(() => {
      window.scanCalls = 0;
      const original = window.fetch;
      window.fetch = (url, options) => {
        if (!String(url).includes("/extract/label")) return original(url, options);
        window.scanCalls++;
        const evidence = ${JSON.stringify(evidence)};
        return Promise.resolve(new Response(JSON.stringify(evidence), { headers: { "Content-Type": "application/json" } }));
      };
    })()`);
    if (initial !== "none") {
      await evaluate('document.querySelector(".label-preferences").open = true');
      const scope = initial === "all" ? ".label-preferences button.label-pref-chip" : ".label-preferences fieldset:nth-of-type(2) button.label-pref-chip";
      const length = await evaluate(`document.querySelectorAll(${JSON.stringify(scope)}).length`);
      for (let index = 0; index < length; index++) {
        await evaluate(`document.querySelectorAll(${JSON.stringify(scope)})[${index}].click()`);
        await waitFor("preference selected", `document.querySelectorAll(${JSON.stringify(scope)})[${index}].ariaPressed === "true"`);
      }
    }
    await upload('.label-app input[type="file"]', resolve("real-product-tests", stem + ".jpg"));
    await action("Analyze Food Label");
    await waitFor("label report", 'Boolean(document.querySelector(".lr-report"))');
    await atTop();
  }
  async function preference(label, assertReady) {
    await evaluate('document.querySelector(".lr-preferences").open = true');
    await action(label);
    await waitFor("updated personalization", assertReady);
    await evaluate('document.querySelector(".lr-preferences").open = false');
    await atTop();
  }

  await load("coca", 390, "light");
  assert.equal(await evaluate('Boolean(document.querySelector("#label-for-you"))'), false);
  const originalScore = await text(".lr-ring-center");
  await preference("Diabetes", `Boolean(document.querySelector(${JSON.stringify(find("sugary_drink"))}))`);
  assert.match(await text(find("sugary_drink")), /Choose a lower-sugar drink/);
  assert.match(await text(find("sugary_drink")), /11 g total sugars · per 100 mL/);
  await screenshot("diabetes-mobile", true);
  await preference("Lower sugar", `document.querySelector(${JSON.stringify(find("sugary_drink"))})?.dataset.preferenceCount === "2"`);
  assert.match(await text(find("sugary_drink")), /Diabetes[\s\S]+Lower sugar/);
  await evaluate('document.querySelector(".lr-alt-list button").click()');
  await waitFor("personalized comparison", 'Boolean(document.querySelector(".lr-dialog[open]"))');
  assert.match(await text(".lr-dialog"), /Total sugar[\s\S]+11 g[\s\S]+0 g/);
  await screenshot("lower-sugar-comparison");
  await escape();
  await waitFor("comparison closed", '!document.querySelector(".lr-dialog[open]")');
  await setValue(".lr-select", "custom");
  await setValue(".lr-custom-portion input", "200");
  await waitFor("custom sugar quantity", 'document.querySelector(".lr-person-amount")?.innerText.includes("22 g")');
  assert.doesNotMatch(await text(find("sugary_drink")), /11 g/);
  assert.equal(await text(".lr-ring-center"), originalScore);
  await setValue("#product-question", "What should I check for diabetes?");
  await action("Send question");
  await waitFor("personalized local answer", 'document.querySelector(".label-chat-message--answer")?.innerText.includes("22 g")');
  await screenshot("diabetes-and-lower-sugar", true);
  await evaluate('document.querySelector(".lr-preferences").open = true');
  await action("Clear all");
  await waitFor("general report", '!document.querySelector("#label-for-you")');
  assert.equal(await evaluate("window.scanCalls"), 1);

  await load("snickers", 390, "light");
  await preference("Milk / Dairy", `Boolean(document.querySelector(${JSON.stringify(find("contains:dairy"))}))`);
  assert.match(await text(".lr-person-verdict"), /Avoid this product/);
  await screenshot("confirmed-milk-allergy", true);
  await preference("Vegan", `document.querySelector(${JSON.stringify(find("contains:dairy"))})?.dataset.preferenceCount === "2"`);
  await preference("Dairy-free", `document.querySelector(${JSON.stringify(find("contains:dairy"))})?.dataset.preferenceCount === "3"`);
  assert.match(await text(find("contains:dairy")), /Milk allergy[\s\S]+Vegan[\s\S]+Dairy-free/);
  assert.equal(await evaluate("window.scanCalls"), 1);
  await screenshot("milk-allergy-and-dietary-preferences", true);

  await load("snickers", 390, "dark", "all");
  const representation = () => evaluate(`Array.from(document.querySelectorAll('.lr-person[data-preference-count]'))
    .reduce((total, item) => total + Number(item.dataset.preferenceCount), 0)`);
  assert.equal(await representation(), 26);
  const initiallyVisible = await evaluate('document.querySelectorAll(".label-personal-findings > .lr-person").length');
  assert.ok(initiallyVisible <= 4);
  assert.equal(await evaluate(`document.querySelector(${JSON.stringify(find("contains:dairy"))}).closest('.lr-other-insights') === null`), true);
  await screenshot("all-26-mobile-dark", true);
  await size(1366);
  await theme("light");
  await atTop();
  await screenshot("all-26-desktop-light", true);
  await evaluate('document.querySelector(".lr-other-insights").open = true');
  assert.equal(await representation(), 26);
  assert.equal(await evaluate("document.documentElement.scrollWidth === document.documentElement.clientWidth"), true);

  await load("milk-1", 390, "light", "allergies");
  const incomplete = find("allergens:insufficient_information");
  assert.match(await text(incomplete), /Allergen information incomplete/);
  assert.equal(await evaluate(`Number(document.querySelector(${JSON.stringify(incomplete)}).dataset.preferenceCount)`), 10);
  await evaluate(`document.querySelector(${JSON.stringify(incomplete)} + ' details').open = true`);
  assert.match(await text(incomplete), /Tree nut allergy/);
  assert.equal(await evaluate(`document.querySelectorAll(${JSON.stringify(incomplete)} + ' .lr-person-affected li').length`), 10);
  assert.equal(await evaluate(`document.querySelectorAll(${JSON.stringify(incomplete)} + ' details a').length`), 1);
  await screenshot("incomplete-allergen-evidence", true);
  assert.equal(await evaluate("window.scanCalls"), 1);
  return { cases: 4, allPreferences: 26, initiallyVisible, widths: [390, 1366], themes: ["light", "dark"],
    personalizedComparison: true, additionalScansOnPreferenceChange: 0 };
}
