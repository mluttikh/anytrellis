# 0063: Another panel's marks show among a panel's own

- Status: **implemented**, 2 January 2027 (after 0.13; first of four steps on comparing groups).
- Changes: `compared.py` (`how_compared`, `outline`, `compared_note`), `plot.py` (the layers'
  `compared`, `description`), `figure.py` (`compared_with`, `_draw_outlines`);
  `core/compared.ts`, `core/view.ts` (`outlineOf`, `comparedText`, `withNote`);
  `tests/test_compared.py`, `js/test/panels.mjs`.

## Context

`compare()` and `facet="exclude"` draw other rows in grey under a panel's own marks. That works
for lines and points. Bars hid the grey ones wherever they were higher, which is where a
comparison matters, and a heat map hid all of them while the header said "in grey". Saved images
and the description didn't name the panel compared with. With free y axes, 106 of 151 points
fell outside another panel without a word.

## Decision

- **Bars and areas get an outline on top, as well as the grey below.** The grey tells which
  shape is the other's; the outline shows it where the panel's own marks cover it. Only marks
  at least half opaque get one (`SEEN_THROUGH`): through others the grey is visible.
- **In the theme's text colour**, the one that stands out on the background, the grey and the
  palette's colours, in light and dark. A `facet="exclude"` layer with a colour of its own is
  outlined in that.
- **Bars that touch have one outline**: a histogram's shape, stacked or not, without its bins'
  sides or its colours' borders. Bars apart have one each, as do the colours stacked in them.
  No line along the base.
- **Python decides per layer** (`compared` in the spec: `bars`, `steps`, `top`, `covered`), so
  the browser and the images can't differ in which. The outline itself is computed in both
  languages; a test runs both on the same bars.
- **Tiles say that nothing is drawn** (heat maps, hexagons, filled contours, horizons). Their
  values are colours, which no outline carries; a difference view is the answer for them.
- **The plot names the panel compared with** in the header, under saved images and in the
  description and the figure's label, in the same words. As in [0057](0057-rows-not-shown.md),
  a saved plot has no header to say it.
- **What doesn't fit the other panels' axes is said**, by the ranges the plot starts with, not
  the zoomed ones: zooming in hides marks on purpose.

## Known limits

- A stacked histogram is outlined as a whole, so its colours aren't compared one by one.
- An area's outline is the upper edge of each series, without its sides.
- In a grid of rows and columns, `compare()` takes one cell. Comparing with a row or a column is
  the next step.
