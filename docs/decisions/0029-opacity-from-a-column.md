# 0029: Opacity from a column

- Status: **implemented**, 2 December 2026 (tooltips and channels, step 3 of 4).
- Changes: `src/anytrellis/channels.py` (`Channels` keeps an opacity column's range;
  `opacity_factors`, `alpha_bytes`, `OPACITY_RANGE`; the opacity legend), `layers.py`
  (`Layer.opacity_by`, `opacity_range`; `Geometry.alphas`), `plot.py` (`points`, `bars`,
  `rect` take `opacity=` a column and `opacity_range=`: `_opacity`; the spec's
  `color.alphas`), `figure.py`, `describe.py`; `js/src/core/scene.ts`, `legendbox.ts`,
  `types.ts`; `tests/test_channels.py`; `js/test/channels.mjs`;
  `docs/user/how-to/marks.md`.

## Context

The design review (November 2026) asked for more channels. Shape, size and dash were
built (`channels.py`; shape and dash as a second encoding in
[0008](0008-accessibility.md)); opacity is the one ggplot2 (`aes(alpha=)`) and Altair
(`alt.Opacity`) users still reach for: fading the less important marks (older years,
fewer cases) so the rest stand out.

## Decision

- **`opacity=` takes a number column** on points, bars of rows and tiles (`rect`), as
  `size=` does on points; a number still sets every mark's. A summary's bars refuse it:
  a bar of many rows has no one value. Lines and areas don't take one: an opacity that
  changes along a line or an area draws seams where its pieces overlap.
- **In proportion**, from the faintest of `opacity_range=` (0.15 by default: fainter
  marks vanish on a light ground) to the most opaque (1). A category column is refused:
  opacity has no order to give categories, and ggplot2 warns against it too.
- **Shared by column name** across the layers, as colours and sizes are: one range, one
  legend. `load="pages"`: the range of every row, from the database.
- **A missing value is drawn at the faintest**, not left out: a mark that disappears for
  want of a value hides a row the reader may be looking for.
- **Each mark's opacity is a byte (`color.alphas`)**, multiplied by its colour's alpha in
  the browser (`scene.ts`) and in saved images (`figure.py`) alike. Colours, the legend's
  colour scale and selection keep working as before: dimming and isolating multiply in
  turn. A tooltip's swatch shows the colour at full strength.
- **The legend is a square per break**, at the break's opacity (the size legend's round
  numbers), in the marks' one colour or grey when a colour column colours them.

## Known limits

- Overlapping faint marks add up, so a crowd of faint points reads as a dark one; opacity
  says "less important", not an amount to read off.
- Dense points drawn as cells show counts, not opacity, until zoomed in.
