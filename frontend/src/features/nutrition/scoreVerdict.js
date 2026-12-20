/** Score tones that map to a shared verdict pill. "neutral" (unscored) deliberately has none. */
const VERDICTS = new Map([
  ["ok", Object.freeze({ tone: "good", word: "Good" })],
  ["warn", Object.freeze({ tone: "caution", word: "Caution" })],
  ["danger", Object.freeze({ tone: "avoid", word: "Avoid" })],
]);

/**
 * @param {string | undefined} scoreTone tone produced by the report presentation layer
 * @returns {{ tone: "good" | "caution" | "avoid", word: string } | null}
 */
export function scoreVerdict(scoreTone) {
  return VERDICTS.get(scoreTone) ?? null;
}
