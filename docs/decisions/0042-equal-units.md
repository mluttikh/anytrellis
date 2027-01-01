# 0042: Equal units: `aspect="equal"`

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request).
- Changes: `src/anytrellis/equal.py`, `js/src/core/equal.ts` (the rule, in each language),
  `plot.py` (`_aspect`, `_check_equal`, `_shown_panels`, the heights' setters, the settings),
  `figure.py` (`_ranges`, `layout`), `layout.ts` (`layout`), `view.ts` (`setEqual`,
  `zoomBoxOf`, `panelViews`), `stats.py` (`HexGrid.over`); `tests/test_equal.py`,
  `js/test/equal.test.ts`, `js/test/equal.mjs`; `docs/user/how-to/layout.md`.

## Context

A map's x and y are both millimetres (or metres), and a circle on it should look round.
`aspect=` is a ratio of pixels: getting it right meant knowing how wide a tile is drawn, and
the first zoom of one axis undid it. matplotlib has `set_aspect("equal")`, ggplot2
`coord_fixed()`, plotly `scaleanchor`.

## Decision

- **The panels take the data's shape** at the start: the highest y range over the widest x
  range, as drawn (tiles and padding included), between 0.02 and 5, as banking's.
- **Whatever then differs from it widens a range, about its centre, and never squeezes
  one**: a height given, full screen, free scales, pixels rounded off. A panel always shows
  at least the range asked for.
- **Ranges are widened where they are drawn, not where they are kept.** The view keeps, saves
  and reports the ranges asked for. Otherwise each resize would widen the last one's result,
  and two plots that share their zoom, at different sizes, would widen each other for ever.
- **Every way of zooming zooms both axes**: the wheel (over an axis too), a pinch, a box. To
  zoom x alone and widen y to match can't work: y still asks for its whole range, which
  takes the zoom back. A zoom box is drawn in the panel's shape, so it shows what it will
  show. A double-click on an axis resets both.
- **Panels that share a range are at one scale**, straight or through others (a grid's
  columns and rows; sliced axes): a zoom in one zooms them all as much, about their own
  centres. Panels free on both axes each have their own.
- **It goes with a height**, unlike a number or `"bank"`, which give the height up.
- **Hexagons are regular in the data's units**, so on screen.
- **The settings panel lists it** for numbers whose ranges give a shape from 0.2 to 5: weight
  against miles per gallon has no use for it.
- **Refused, with the reason**: categories, times and log, sqrt or symlog scales (no units
  in common), `space=` (it sizes panels by their ranges) and `fit_y=True` (y alone).

## Known limits

- Square cells for a heatmap of categories are not offered yet; times on both axes neither.
- A plot that shares only x with one of other proportions shows at least that x range, and
  more where its own y needs it.
- In a figure that shares one axis, undoing a zoom in one plot brings that axis back in the
  others; their other axis comes back in width, not always in place.
