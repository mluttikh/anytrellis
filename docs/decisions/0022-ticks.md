# 0022: Ticks: the extended method, spacing, every and ticks

- Status: **implemented**, 30 November 2026 (axis control, step 2 of 6; in the same
  release as 0021).
- Changes: `js/src/core/ticks.ts` (`extendedStep`, `stepDecimals`, `givenTicks`,
  `everyScaleTicks`, `timeEvery`, `TickOptions`, `MIN_GAP`, `spacingOf`, `tickOptions`),
  `drawing.ts`, `layout.ts`, `types.ts` (`AxisSpec.spacing`, `every`, `ticks`,
  `TimeEvery`); `src/anytrellis/figure.py` (the same, for images), `axes.py` (the
  settings checked and written into the spec), `plot.py` (`axis(spacing=, every=,
  ticks=)`); `tests/test_ticks.py`, `js/test/ticks.test.ts` on `js/test/tick-cases.json`,
  `js/test/layout.mjs` (the `ticks` page); `docs/user/how-to/scales.md`.

## Context

Ticks were 1-2-5 steps (Heckbert's nice numbers) at one per 80 px along x and 36 along
y, and nothing about them could be set. People asked for control of the ticks; the axis
report (November 2026) found every library offers a density, a step and given values,
and that Talbot, Lin and Hanrahan's extended method (InfoVis 2010; R's `labeling`,
ggplot2's default) labels short axes better than nice numbers.

## Decision

- **The extended method picks the step from the view's width.** Talbot's search and
  weights (0.25 simplicity, 0.2 coverage, 0.5 density, 0.05 legibility as a constant; Q =
  1, 5, 2, 2.5, 4, 3) run on a range as wide as the view starting at 0, and the ticks are
  the step's multiples in view. Run on the view itself, the step changed 17 to 20 times
  while panning two widths, so ticks jumped during a drag; from the width alone panning
  never changes it, as with nice numbers. The label count asked for is the steps the
  spacing gives plus one (median gap 0.99 of the spacing, over 3,000 ranges; nice numbers
  0.92). Cached by width, count and floor. Number axes only: log, sqrt, symlog and time
  axes keep their own ticks.
- **`spacing`** is px between ticks (default 80 along x, 36 along y), at least 8: Heer and
  Bostock (CHI 2010) found gridlines under 8 px apart cost accuracy. Not on category axes,
  whose labels set their room.
- **`every`** is a step in the axis's values, sqrt and symlog included, or a time axis's:
  `"N unit"` (ms to year, quarter as 3 months) or a timedelta, in the spec as `["fixed",
  ms]`, `["months", n]` or `["years", n]`. Where its ticks would fall under 8 px apart, a
  multiple of it is used (a sqrt or symlog axis: a tick kept when far enough from the last).
  Not on log axes (their ticks are decades) or category axes.
- **`ticks`** are values or `{value: label}`: numbers, times, or a category axis's
  categories. Python writes them into the spec in axis units, each labelled (the label
  given, else `format`, else as the axis writes its own: times by their calendar step,
  numbers to the decimals they need), so the browser does no labelling. In view, none
  closer than 8 px; fewer than two in view, the automatic ticks fill in around them, so
  zooming never leaves an axis blank. `[]` draws none.
- **Data only**: all three are values in the spec; nothing calls back to Python (0001).
- **One place, both languages**: `figure.py` mirrors `ticks.ts`; 600 seeded cases
  (`tick-cases.json`) are written by Python and checked in vitest, labels exactly and
  places to 1e-12 (numpy's log10 and Math.log10 may differ in the last bit).
- **The default ticks change in the same release as `axis()`** (0021), one Upgrading entry.

## Known limits

- The legibility term is a constant: labels' widths are not part of the search; `spacing`
  keeps x labels apart.
- Ticks given are the same in every panel (no per-panel ticks: free scales already give
  each panel its own).
- No minor ticks on number and time axes yet, nor control of the labels' fitting (steps 3
  and 4: [0023](0023-fitting-the-labels.md), [0024](0024-minor-ticks.md)).
