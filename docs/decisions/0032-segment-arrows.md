# 0032: Arrows on segments

- Status: **implemented**, 2 December 2026 (after 0.10: step 2 of 4).
- Changes: `js/src/core/channels.ts` (`arrowHeads`, `arrowLength`), `view.ts` (`arrowSet`:
  each panel's heads drawn after its segments), `types.ts` (`arrow`);
  `src/anytrellis/channels.py` (`arrow_heads`, `arrow_length`), `figure.py`, `plot.py`
  (`segments(arrow=)`), `layers.py`; `tests/test_arrows.py`, `js/test/core.test.ts`,
  `js/test/channels.mjs`; `docs/user/how-to/more-marks.md`.

## Context

The design review (November 2026) listed "segments, arrows, dumbbells" as partial:
`segments()` drew changes and links, but a move's way showed only with a point at one end.
ggplot2 (`geom_segment(arrow = arrow())`), Observable Plot (`arrow`) and Vega-Lite draw
arrowheads; a flow, a shift between two years or a pointer to a note needs one.

## Decision

- **`segments(arrow="end" | "start" | "both")`**, None by default: a head at (x2, y2), at
  (x, y) or both.
- **An open head of two strokes** back from the tip at ±30°, as Observable Plot's and
  ggplot2's default (`arrow()`, open), drawn as two more capsules in the segment's colour
  and width, so the renderers (WebGL2, WebGPU, Canvas 2D) draw them with no new shader
  kind and saved images with no new SVG element.
- **A size in pixels**: 6 px plus twice the line's width, at most 0.6 of the segment (a
  short one keeps a head of its size; a point, none). Like a dashed line's dashes, the
  heads are made per panel at its scales (view.ts: `arrowSet`, kept while the scales and
  the instances stay the same), so a zoom keeps their size.
- **With a width column** each head takes its segment's width; with an opacity or colour
  column its colour, as the segment's.
- **Drawn after each panel's segments** (on top of them), in the browser and in
  `save_svg` alike; the browser's own SVG and PNG export draw what the screen does.
- **Not hit**: hovering a head is hovering near its segment's end, as before.

## Known limits

- No filled or closed heads, no head size option and no curved segments: the open head at
  one size answers the common need; a size option can come when asked.
- Arrows on `line()` (at a series' last point) are not drawn: a line's end is its label's
  place (`label="end"`).
