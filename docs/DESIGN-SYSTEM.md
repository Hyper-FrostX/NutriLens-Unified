# Design system

Direction: **warm clinical editorial**. Cream paper, deep brown-black ink, one serif for the few moments that should feel considered, a clean sans for everything you act on, mono micro-labels for metadata. Dark mode is a warm charcoal peer, not an inversion.

Food Scan (`food/frontend`) and Label Scanning (`frontend`) share one system. Neither module defines its own colours.

## Where things live

| Concern | File |
| --- | --- |
| Tokens (colour, type, radius, shadow, hero/capture surfaces) | `food/frontend/src/styles/tokens.css` — the single source of truth |
| Base elements, headings | `food/frontend/src/styles/base.css` |
| Shared components (buttons, cards, chips, segmented, camera) | `food/frontend/src/styles/components.css` |
| Hero, dropzone ("scan card"), page layouts | `food/frontend/src/styles/pages.css` |
| Verdict pill, spinner, focus ring, reduced motion | `food/frontend/src/styles/system.css` |
| Self-hosted fonts | `frontend/src/styles/fonts.css` |
| Unified shell (topbar, drawer, module switch) | `frontend/src/styles/unified.css` |
| Label report styling (reads tokens only) | `frontend/src/styles/{label-results,post-scan,labellens}.css` |

## Rules

1. **No screen defines its own colour.** Use a token; if none fits, add one to `tokens.css`, check contrast, and document it there.
2. **Verdict colours mean one thing.** `--good`, `--caution`, `--avoid` are used only for verdicts, always with an icon *and* a word (`<span class="verdict" data-tone="good|caution|avoid">`). Macro colours (protein, carbs, fat, fibre) are a separate set.
3. **One dark hero per screen.** `--hero-*` tokens. Food: the scan card on Home. Label: the health-score card on the report.
4. **Type.** Fraunces (display, optical-size axis, italic for the accent word), Inter (UI), system mono for micro-labels (`.eyebrow`, `.verdict`). Page titles use `h1` (`--step-3`); landing heroes use `.hero__title` (`--step-4`). Never set a font size inline on a page title.
5. **Radii.** `--radius-control` 12px, `--radius-card` 20px, `--radius-pill`.
6. **Capture surface** (`--capture-*`) is dark in both themes so the camera UI never changes with the theme.
7. **Accessibility.** Every text/surface pair in the tokens was checked for WCAG AA in both themes. Faint text is never placed on `--surface-3`. Focus ring is global (`:focus-visible`). Motion respects `prefers-reduced-motion`.

## Result-screen anatomy (both modules)

verdict pill → one-sentence summary / score hero → macro bars → details → evidence and correction.

## Adding a screen

Reuse `.page`, `.card`, `.eyebrow`, `.verdict`, `.chip`, `.btn`. If you reach for a new colour, a new radius, or a new heading size, stop and extend the tokens instead.
