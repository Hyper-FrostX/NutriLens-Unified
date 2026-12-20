import assert from "node:assert/strict";
import test from "node:test";

import { mealVerdict } from "../../food/frontend/src/verdict.js";
import { scoreVerdict } from "../src/features/nutrition/scoreVerdict.js";

const item = (overrides = {}) => ({ low_confidence: false, user_corrected: false, ...overrides });

test("meal with no items is flagged as needing a look, not confident", () => {
  assert.deepEqual(mealVerdict({ items: [], warnings: [] }), { tone: "caution", label: "No items found" });
});

test("meal with missing items and warnings fields does not throw", () => {
  assert.deepEqual(mealVerdict({}), { tone: "caution", label: "No items found" });
  assert.deepEqual(mealVerdict(undefined), { tone: "caution", label: "No items found" });
});

test("one uncorrected low-confidence item reads '1 to review'", () => {
  const meal = { items: [item(), item({ low_confidence: true })] };
  assert.deepEqual(mealVerdict(meal), { tone: "caution", label: "1 to review" });
});

test("several low-confidence items are counted", () => {
  const meal = { items: [item({ low_confidence: true }), item({ low_confidence: true })] };
  assert.deepEqual(mealVerdict(meal), { tone: "caution", label: "2 to review" });
});

test("a corrected low-confidence item no longer needs review", () => {
  const meal = { items: [item({ low_confidence: true, user_corrected: true })] };
  assert.deepEqual(mealVerdict(meal), { tone: "good", label: "Confident" });
});

test("warnings alone downgrade to 'Check notes'", () => {
  const meal = { items: [item()], warnings: ["Category averages used"] };
  assert.deepEqual(mealVerdict(meal), { tone: "caution", label: "Check notes" });
});

test("low-confidence items take precedence over warnings", () => {
  const meal = { items: [item({ low_confidence: true })], warnings: ["x"] };
  assert.equal(mealVerdict(meal).label, "1 to review");
});

test("clean meal is confident", () => {
  assert.deepEqual(mealVerdict({ items: [item()], warnings: [] }), { tone: "good", label: "Confident" });
});

test("mealVerdict does not mutate its input", () => {
  const meal = Object.freeze({ items: Object.freeze([Object.freeze(item({ low_confidence: true }))]) });
  assert.doesNotThrow(() => mealVerdict(meal));
});

test("score tones map to the shared Good / Caution / Avoid pills", () => {
  assert.deepEqual(scoreVerdict("ok"), { tone: "good", word: "Good" });
  assert.deepEqual(scoreVerdict("warn"), { tone: "caution", word: "Caution" });
  assert.deepEqual(scoreVerdict("danger"), { tone: "avoid", word: "Avoid" });
});

test("unscored or unknown tones never claim a verdict", () => {
  assert.equal(scoreVerdict("neutral"), null);
  assert.equal(scoreVerdict(undefined), null);
  assert.equal(scoreVerdict("constructor"), null);
});
