# 0035: Filled contours

- Status: **implemented**, 4 December 2026 (after 0.11: step 1 of 4).
- Changes: `src/anytrellis/stats.py` (`_filled_parts`, `_isobands`, `FILL_OPACITY`,
  `CONTOUR_BLEED`, `CONTOUR_OVERLAP`), `plot.py` (`contour(fill=)`), `describe.py`;
  `tests/test_more_marks.py`, `tests/test_page_summaries.py`, `js/test/marks.mjs`,
  `js/test/pages.py`; `docs/user/how-to/distributions.md`, the cheat sheet, the gallery.

## Context

0011 drew density contours as lines and listed "no fill" as a limit. Filled bands
(ggplot2's `geom_density_2d_filled`, seaborn's `kdeplot(fill=True)`, matplotlib's
`contourf`) read as a map's height tints: where the rows are thickest shows at a glance,
without following lines. The fill has to come from the same density as the lines, in
memory and from a database page, and be drawn alike by the three renderers and by
`figure.py` (0002, 0003).

## Decision

- **`contour(fill=True)`** fills the bands between the levels the lines would be drawn
  at: a band from each level to the next, the last one up to the top. Below the first
  level stays unfilled, so the panel's empty parts stay empty. The levels are the same in
  every panel, as the lines'.
- **The bands are trapezoids**, the shape that bands, areas and hexagons are drawn as, so
  no renderer draws anything new. Each grid cell wholly in one band is a rectangle (a
  column's run of them, one). Any other cell is cut along its diagonal into two triangles,
  over which the density is taken as linear. The part of a triangle in a band is then a
  convex polygon, and it is cut at its corners' x into trapezoids. The pieces tile each
  band exactly, tested by points against the density.
- **No seams.** Canvas 2D and SVG smooth the edges, so where two bands meet, both of
  their edges are half covered and the background shows through between them. Each band
  is drawn from the lowest up and reaches 2% of the step between levels into the band
  above it, under that band. Within a band, pieces of one colour are drawn as one path,
  which has no inner edges. In WebGL, where one piece's edge meets two of another's, the
  rounding can leave a pixel between them. Every piece is 0.2% of a cell larger each way,
  too little to see, even where the fill is translucent. A browser test looks for such
  pixels.
- **Colour.** Without `color=`, the bands take the plot's colour scale by density, with a
  colour bar, as hexagons take it by count. With a colour column (or one colour), each
  group's bands are its colour, from 0.2 opaque in the lowest band to 0.85 in the highest,
  as an opacity column draws them (0029), with its legend of densities. Nested bands of
  one colour can only differ by opacity or lightness, and opacity also lets overlapping
  groups show through.
- **Each piece is a summary row** of its group and band, with its level and its band's
  lowest density as the tooltip. Like the lines, the bands stand for no rows: a brush
  selects none.

## Known limits

- Overlapping groups' translucent bands mix their colours. More than two or three groups
  read better as lines.
- The colour bar's ends are the lowest and highest levels; the top band, above the
  highest, takes its colour.
- The pieces' seams are hidden by overlap, which shows as very thin darker lines where
  translucent bands overlap, in WebGL at a few pixels.
