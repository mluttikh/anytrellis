# 0035: Filled contours

- Status: **implemented**, 4 December 2026 (after 0.11: step 1 of 4).
- Changes: `src/anytrellis/stats.py` (`_filled_parts`, `_isobands`, `_cut_cells`,
  `FILL_OPACITY`, `CONTOUR_BLEED`), `plot.py` (`contour(fill=)`), `describe.py`;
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
  convex polygon, cut at its corners' x into trapezoids. The pieces tile each band
  exactly, tested by points against the density.
- **No seams.** Canvas 2D and SVG smooth the edges, so where two bands meet, both of
  their edges are half covered and the background shows through between them. Each band
  is drawn from the lowest up and reaches 2% of the step between levels into the band
  above it, under that band. Within a band, pieces of one colour are drawn as one path,
  which has no inner edges. WebGL doesn't smooth, but a GPU rounds each corner to its
  sub-pixel grid (SwiftShader to 1/16 px), so where one piece's edge meets two of
  another's, a pixel can fall between them. So no edge does: all the pieces of a cell are
  cut at the same x (wherever any level's line meets either triangle's sides), and the
  cells' sides are the grid's own x and y. Pieces either side of an edge share its corners
  exactly, and the rasteriser leaves nothing between them. Enlarging the pieces instead was
  tried, and it isn't enough: a cell can be under 2 px wide. A browser test looks for
  such pixels, in SwiftShader too (CI).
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
- Where translucent bands meet, the 2% that one reaches under the next shows as a very
  thin darker line.
- Cutting every piece of a cell at the same x makes many pieces: about 18,000 for three
  panels at the default `gridsize=100`, an SVG of about 1 MB.
