# 0024: Minor ticks on number and time axes

- Status: **implemented**, 1 December 2026 (axis control, step 4 of 6).
- Changes: `js/src/core/ticks.ts` (`minorTicks` takes `minor`; `numberParts`,
  `fixedParts`, `stepMinors`), `drawing.ts` (`xMinors`, `yMinors`: fainter gridlines and
  2 px marks on a drawn axis), `types.ts` (`AxisSpec.minor`); `src/anytrellis/figure.py`
  (the same, for images: `minor_ticks`, `number_parts`, `_fixed_parts`, `_step_minors`,
  `_x_minors`, `_y_minors`), `axes.py` (`check_minor`, `minor_spec`), `plot.py`
  (`axis(minor=)`); `tests/test_axis_minor.py`, `tests/test_ticks.py` and
  `js/test/tick-cases.json` (264 cases with minor ticks), `js/test/layout.mjs` (the
  `minor` page); `docs/user/how-to/scales.md`.

## Context

Only log axes had minor ticks: faint gridlines at 2 to 9 times each decade. The axis
report (November 2026) asked for them on number and time axes, as matplotlib's
`AutoMinorLocator` and ggplot2's minor breaks give, and a way to turn a log axis's off.

## Decision

- **Off unless asked** on number and time axes: `minor=True`, a number of parts (2 to 20)
  or `False`. Absent, a log axis keeps its own; `False` turns them off. A log axis takes
  only `True` or `False` (its minor ticks are its decades' multiples). Category, sqrt and
  symlog axes refuse it: their steps don't cut evenly in what the reader sees.
- **Parts by the step**, as `AutoMinorLocator` does: a step whose first digit is 1, 2,
  2.5, 3, 4 or 5 cuts into 5, 4, 5, 3, 4 or 5 parts, so each minor step is itself round
  (2 into 0.5s, not 0.4s). A fixed time step cuts into the fewest parts (3 to 12) that
  make a round time step (a week into days, a day into 6 hours), else halves. Calendar
  steps cut into whole months: a year into quarters, n years by n's parts, n months into
  months.
- **Between each pair of ticks given**, when they aren't evenly spaced, each gap cut
  alike.
- **None closer than 5 px** (MINOR_GAP), so zooming out drops them all at once rather
  than crowding; none where a tick is.
- **Drawn as** gridlines at 0.45 of the gridlines' opacity (as a log axis's were), and
  marks 2 px long, half a tick, on a drawn axis; no labels.
- **Both languages**: minor ticks are in the shared tick cases (number, time and log);
  `layout.mjs` checks a page with them lays out as `figure.py` does.

## Known limits

- A month's step isn't cut into weeks or days: months don't divide evenly.
- `minor` is the same in every panel; with free scales each panel's minor ticks follow
  its own ticks.
