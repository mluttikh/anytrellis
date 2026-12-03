# 0034: Forced colours

- Status: **implemented**, 3 December 2026 (after 0.10: step 4 of 4).
- Changes: `js/src/widget.css` (a `forced-colors` block), `js/src/core/drawing.ts`
  (`readTheme` reads system colours), `view.ts` (the colours read again when the system's
  change); `js/test/contrast.mjs` (in CI's browser suite); `docs/user/how-to/accessibility.md`.

## Context

The design review (November 2026) listed "reduced-motion and forced-colours support" under
accessibility; reduced motion was done with the panels' motion (`motion.ts`). With forced
colours (Windows' contrast themes, Chartability's "respects forced colours") the browser
replaces the page's colours with the reader's system colours, but not what a canvas draws:
the plot's axes, ticks, text and grid kept the theme's greys on the system's background,
while the legend's colour squares were replaced by the system's background, so the legend
lost its meaning.

## Decision

- **The theme's variables become system colours** under `@media (forced-colors: active)`:
  text, axes, muted text and frames `CanvasText`, background, panels and strips `Canvas`,
  grid `GrayText`, accent `Highlight` (`!important`, over the light and dark themes).
- **`readTheme` resolves a system colour's name** to the colour the browser has for it now
  (a probe's computed `color`, as rgb()), so the 2-D canvases and the SVG export get a
  colour they draw.
- **The data keeps its colours**: the marks are drawn on a canvas, untouched; the legend's
  squares and gradient and the tooltip's swatches opt out (`forced-color-adjust: none`),
  as they name the data's colours. Everything else HTML (toolbar, tooltip, menus) is the
  browser's to recolour.
- **Followed while open**: a `matchMedia` listener for `forced-colors` (and the system's
  `prefers-color-scheme`, which wasn't followed either) lays the plot out again, its
  colours read again.
- **Saved images are not affected**: `save_svg`, `save_png` and the Export menu draw what
  was asked or what is on screen.

## Known limits

- The marks keep the palette's colours, which may not meet the contrast the reader's theme
  asks for; a second encoding (shapes, dashes, `label="end"`) is the way to make series
  distinguishable without colour.
