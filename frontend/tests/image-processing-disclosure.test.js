import assert from "node:assert/strict";
import test from "node:test";

import { IMAGE_PROCESSING_DISCLOSURE, LABEL_SCAN_DISCLOSURES } from "../src/components/imageProcessingDisclosureText.js";

test("each scan mode describes where the photos are processed", () => {
  assert.match(IMAGE_PROCESSING_DISCLOSURE, /local OCR/);
  assert.match(LABEL_SCAN_DISCLOSURES.offline, /without internet access/);
  assert.match(LABEL_SCAN_DISCLOSURES.ai, /sends your label photos to Google Gemini/);
});
