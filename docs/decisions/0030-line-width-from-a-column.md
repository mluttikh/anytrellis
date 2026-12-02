# 0030: Line width from a column

- Status: **implemented**, 2 December 2026 (tooltips and channels, step 4 of 4).
- Changes: `src/anytrellis/channels.py` (`Channels` keeps a width column's range;
  `width_factors`, `WIDTH_RANGE`; the width legend), `layers.py` (`Layer.width_by`,
  `width_range`; `Geometry.widths`), `plot.py` (`line` and `segments` take `width=` a
  column and `width_range=`: `_width`; the spec's `widths`), `figure.py`, `describe.py`;
  `js/src/core/renderers/shaders.ts` and `canvas2d.ts`, `scene.ts`, `channels.ts`
  (dashes, the legend's glyph), `legendbox.ts`, `view.ts`, `types.ts`;
  `tests/test_channels.py`; `js/test/channels.mjs` and `core.test.ts`;
  `docs/user/how-to/marks.md`.

## Context

The design review (November 2026) asked for more channels. After opacity
([0029](0029-opacity-from-a-column.md)), line width is the one ggplot2
(`aes(linewidth=)`) and Altair (`alt.StrokeWidth`) users reach for: a flow's volume, a
country's population, how much weight a series carries.

## Decision

- **`width=` takes a number column** on `line` and `segments`; a number still sets every
  segment's. A category column is refused: a width says more or less, which categories
  don't have (`dash=` is for them).
- **Each segment its own width**, in proportion from the thinnest of `width_range=` (0.5
  px) to the thickest (5 px); a segment between two rows takes their values' mean (or the
  one there), so a line thickens and thins along its way, the round caps joining the
  pieces. A missing value draws the thinnest, not nothing.
- **Shared by column name** across the layers, as colours, sizes and opacities: one range
  and one legend, of lines at the breaks' widths. Each layer maps by its own
  `width_range=`.
- **In the renderers**, a segment's width is a share of its layer's width in the
  instance's `base` (as a point's size is): both GPU shaders and Canvas 2D read it, 0
  meaning the layer's own; dashes carry their segment's. Saved images (`figure.py`) draw
  runs of one colour and one width as one path, as Canvas 2D strokes them.
- **Fixed with it**: the y range a fit reads took any instance's `base` for an area's
  floor, so points with a shape or size column counted their shape codes and size
  factors as y values. Only areas and bands' bases are read now.

## Known limits

- A dashed line's dashes are as long as its thickest segment's, in line widths: thin
  segments of it are dashed loosely.
- Areas take no width column: their outline is their fill's edge.
