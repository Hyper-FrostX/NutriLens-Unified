import assert from "node:assert/strict";
import test from "node:test";

import { parseAssistantAnswer, parseAssistantInline } from "../src/features/nutrition/productAssistantFormatting.js";

test("assistant answer parser preserves paragraphs and groups ordered and unordered lists", () => {
  assert.deepEqual(parseAssistantAnswer("The label lists 14 g per serving.\n\nCheck these items:\n- Added sugar\n- Sodium\n\n1. Read the serving size.\n2) Compare the same basis."), [
    { type: "paragraph", text: "The label lists 14 g per serving." },
    { type: "paragraph", text: "Check these items:" },
    { type: "list", ordered: false, items: ["Added sugar", "Sodium"] },
    { type: "list", ordered: true, items: ["Read the serving size.", "Compare the same basis."] },
  ]);
});

test("inline emphasis is tokenized while qualifiers and untrusted markup stay literal text", () => {
  assert.deepEqual(parseAssistantInline("**Check <0.1 g** and ≤5 mg; <script>plain text</script>."), [
    { type: "strong", text: "Check <0.1 g" },
    { type: "text", text: " and ≤5 mg; <script>plain text</script>." },
  ]);
  assert.deepEqual(parseAssistantInline("*review* `INS 330`"), [
    { type: "emphasis", text: "review" },
    { type: "text", text: " " },
    { type: "code", text: "INS 330" },
  ]);
});

test("empty or invalid answer content falls back to a short non-technical response", () => {
  assert.deepEqual(parseAssistantAnswer(""), [
    { type: "paragraph", text: "No answer is available for this question." },
  ]);
  assert.deepEqual(parseAssistantAnswer(null), [
    { type: "paragraph", text: "No answer is available for this question." },
  ]);
});
