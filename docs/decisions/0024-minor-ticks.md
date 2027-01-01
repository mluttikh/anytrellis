# 0024: Minor ticks on number and time axes

- Status: **implemented**, 1 December 2026 (axis control, step 4 of 6); positions given
  (`minor=[...]`), 1 January 2027.
- Changes: `js/src/core/ticks.ts` (`minorTicks` takes `minor`; `numberParts`,
  `fixedParts`, `stepMinors`), `drawing.ts` (`xMinors`, `yMinors`: fainter gridlines and
  2 px marks on a drawn axis), `types.ts` (`AxisSpec.minor`); `src/anytrellis/figure.py`
  (the same, for images: `minor_ticks`, `number_parts`, `_fixed_parts`, `_step_minors`,
  `_x_minors`, `_y_minors`), `axes.py` (`check_minor`, `minor_spec`), `plot.py`
  (`axis(minor=)`); `tests/test_axis_minor.py`, `tests/test_ticks.py` and
  `js/test/tick-cases.json` (264 cases with minor ticks), `js/test/layout.mjs` (the
  `minor` and `positions` pages); `docs/user/how-to/scales.md`. Positions: `givenMinors`
  (`ticks.ts`), `_given_minors` (`figure.py`).

## Context

Only log axes had minor ticks: faint gridlines at 2 to 9 times each decade. The axis
report (November 2026) asked for them on number and time axes, as matplotlib's
`AutoMinorLocator` and ggplot2's minor breaks give, and a way to turn a log axis's off.

## Decision

- **Off unless asked** on number and time axes: `minor=True`, a number of parts (2 to 20)
  or `False`. Absent, a log axis keeps its own; `False` turns them off. A log axis takes
  only `True` or `False` (its minor ticks are its decades' multiples). Category, sqrt and
  symlog axes refuse these: their steps don't cut evenly in what the reader sees.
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

## Positions given (January 2027)

Data on an uneven grid asked for ticks at its points, with labels on a few. Empty labels in
`ticks=` gave every point a full tick, so those with labels didn't stand out. Of 19 tools
checked, 12 take a list of minor positions (Matplotlib, ggplot2, Plotly, Bokeh, MATLAB,
Origin and others).

- **`minor=` takes a list, an array or a column**, rather than a setting of its own: two
  settings for one thing would need a rule for which wins. In the axis's values or dates; on
  number, time, log, sqrt and symlog axes (on a log axis in place of its own). Categories
  refuse it. Labels (a dict) are refused, naming `ticks=`; so are missing and infinite values.
- **A tick wins** within half a pixel, so the whole grid can be given, labelled points too.
- **The view stays**: positions outside it aren't drawn and never widen the axis (Matplotlib
  widens it).
- **All or none, by what they cover**: all are drawn while their 1 px lines cover at most a
  fifth of the axis, else none until zoomed in. Evenly spaced, that is the 5 px above. Tried
  and refused: dropping those closer than 5 px (the reader sees a grid that isn't the
  data's), none when any two are closer (one close pair takes all away), and the median gap
  (a cluster of over half the positions takes the others away, and panning made them come
  and go). A cluster covers little, and reads as the band it is.

## Known limits

- Evenly spaced positions right at the limit may come and go while panning, as one more
  enters the view; `minor=n` doesn't.
- Positions are the same in every panel, as `ticks=` are.

- A month's step isn't cut into weeks or days: months don't divide evenly.
- `minor` is the same in every panel; with free scales each panel's minor ticks follow
  its own ticks.
