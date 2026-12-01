# 0023: Fitting the labels: labels, angle and period

- Status: **implemented**, 1 December 2026 (axis control, step 3 of 6).
- Changes: `js/src/core/layout.ts` (`xLabelMode` takes `labels` and `angle`; `angled`,
  `xLabelTexts`; `XLabels` gains `"none"`; `yLabelsWidth`), `ticks.ts` (`nth`,
  `ordinals`, `periodTicks`), `drawing.ts` (`angleOf`, `xPeriods`; x labels drawn by
  mode, at their angle or in their periods), `types.ts` (`AxisSpec.labels`, `nth`,
  `angle`, `period`); `src/anytrellis/figure.py` (the same, for images: `x_label_mode`,
  `_angled`, `x_label_texts`, `period_ticks`, `_ordinals`, `_x_axis`), `axes.py`
  (`check_labels`, `check_angle`, `check_period`, `labels_spec`), `plot.py`
  (`axis(labels=, angle=, period=)`); `tests/test_axis_labels.py`, `tests/test_ticks.py`
  and `js/test/tick-cases.json` (every nth, periods), `js/test/layout.mjs` (the `angled`
  and `periods` pages); `docs/user/how-to/scales.md`.

## Context

Since 0.6 (design review item 2) a category x axis sets its labels side by side, on two
lines when they don't fit, else at 45 degrees; nothing else could be chosen. The axis
report (November 2026) asked for that ladder to be exposed, an angle up to 90, every nth
label, and labels in the middle of their periods, as Plotly's `ticklabelmode="period"`.
Wigdor and Balakrishnan (2005) found text at 90 degrees read 17 to 54% slower, and no
significant cost within 45, so 45 stays the default and 90 is there to ask for.

## Decision

- **`labels`**: `"auto"` (the ladder as it was), `"flat"`, `"wrap"` (categories only),
  `"angle"` (numbers and times too), `"none"` (ticks without labels, the axis as high, or
  as wide, as the ticks alone) or `"every n"`. A y axis's labels lie flat: `"wrap"`,
  `"angle"` and `angle=` are refused there.
- **`angle`**: above 0, at most 90 degrees. Given without a mode, the labels are angled.
  The axis is as high as the widest label (cut at 90 px) at that angle: `w sin a + fs cos
  a`, which at 45 degrees is the old height.
- **Every nth label counts from a fixed point**, so panning doesn't swap which ticks are
  labelled: a category's index, a number's multiple of the step, a month's number (steps
  of a month or more) or a fixed step's multiple since 1970; log, sqrt and symlog axes and
  ticks given count from the first in view. The others' labels are `""`; their ticks and
  grid lines stay.
- **`period`** (time x axes): the ticks mark where periods start; each label sits halfway
  to the next labelled tick, so with every nth labelled a label spans its n periods.
  Labels are placed from ticks over three times the view at the same density, so a period
  that starts left of the view still has its label.
- **Both languages**: every nth and periods are in the shared tick cases; `layout.mjs`
  checks angled and period axes lay out as `figure.py` does.

## Known limits

- Angled labels are cut at 90 px, as before.
- `"every n"` on log, sqrt and symlog axes may change which ticks are labelled as you pan.
- `period` is for x axes: a time y axis keeps its labels at the ticks.
