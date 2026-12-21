/* Verdict for a measured meal, in the shared Good / Caution / Avoid language.
 *
 * A meal is an estimate, so it is never "avoid": the scale here is
 * confident vs. needs a look. Pure and side-effect free so it can be tested. */

/**
 * @param {{ items?: Array<{ low_confidence?: boolean, user_corrected?: boolean }>, warnings?: string[] } | undefined} meal
 * @returns {{ tone: "good" | "caution", label: string }}
 */
export function mealVerdict(meal) {
  const items = meal?.items ?? [];
  const warnings = meal?.warnings ?? [];
  if (items.length === 0) return { tone: "caution", label: "No items found" };

  const toReview = items.filter((item) => item.low_confidence && !item.user_corrected).length;
  if (toReview > 0) {
    return { tone: "caution", label: toReview === 1 ? "1 to review" : `${toReview} to review` };
  }
  if (warnings.length > 0) return { tone: "caution", label: "Check notes" };
  return { tone: "good", label: "Confident" };
}
