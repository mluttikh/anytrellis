# 0047: Contour lines of a column's values: `contour(z=)`

- Status: **lines implemented**, 1 January 2027 (after 0.12; a user's request). Values
  written on the lines, on by default, come next, before the release; filled bands after it.
- Changes: `stats.py` (`value_contour`, `value_levels`, `_corner_lines`, `Extents`),
  `styling.py` (`round_steps`), `plot.py` (`contour`, `_value_contour`, `_stat_columns`,
  `_inked`), `describe.py`, `figure.py` and `js/src/core/scene.ts` (`inkLines`), `view.ts`;
  `tests/test_value_contours.py`, `js/test/marks.mjs`; `docs/user/how-to/more-marks.md`.

## Context

A heat map shows where a surface is high, not how high. Maps, weather charts and response
surfaces draw lines of equal value over it. Here `contour()` drew only the density of rows
(0011), so users traced lines elsewhere and passed them in as segments, with levels of
their own per panel.

## Decision

- **`contour(z=)`**, not a mark of its own. Both are lines of equal value over x and y;
  `z` says of what. `contour_lines()` was proposed, next to a `contour()` that draws lines
  too. What belongs to a density only (`bw_adjust=`, `gridsize=`) is refused with `z`.
- **Round levels every panel shares**, from the whole column: about ten, or a list. They
  are the steps of a binned colour scale of as many (`round_steps`, one function for both),
  so lines and colours agree. Levels at the lowest or highest value are left out: a line
  there is a dot on a peak.
- **Nothing is guessed.** The values are neither smoothed nor interpolated onto a finer
  grid. A cell with a missing corner is traced over its other three, and one with two
  missing is left open.
- **The data must be a grid**, each panel's its own, uneven steps allowed. Coordinates
  apart by rounding alone (a billionth of the range) are one. Scattered points are refused,
  with what to do: a triangulation would draw lines across gaps the data doesn't cover, and
  how to interpolate is the user's choice. Several values at a place are refused too, as
  their mean may hide that a facet is missing.
- **Each grid is traced once**, and its lines drawn in every panel that shows its rows. So
  `facet="exclude"`, `"all"` and margins lay panels' lines over each other, where pooling
  the rows would give several values a place.
- **The theme's text colour by default**, through a layer colour of none: black lines on
  light pages and white ones on dark, as a page switches. The palette's first colour, the
  default of other marks, is lost over a heat map.
- **The panels' ranges hold the whole grid**, not only the lines, so a flat panel keeps its
  place.
- **From a database, every row is read.** A grid has one row a place, so there is nothing to
  summarise first, and the levels need every panel.

## Known limits

- No filled bands: `fill=True` with `z=` is refused, with the heat map to draw instead. The
  density's bands cut cells on a diagonal and its lines don't, up to half a cell apart;
  bands for values should be cut at the lines.
- A binned colour scale with a `midpoint=` or `limits=` has other steps; give its edges as
  `levels=`.
- On a colormap's dark end the text colour reads poorly on a light page, and on its light
  end on a dark one. An opacity on the heat map, as the guide has it, suits both.
- Rotated and curvilinear grids (x and y both varying along a row) aren't grids here.
