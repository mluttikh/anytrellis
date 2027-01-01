# 0045: The least width of a range: `axis(min_span=)`

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request).
- Changes: `scales.py` (`_padded`), `axes.py` (`check_min_span`, `min_span_units`),
  `plot.py` (`axis`, `_limited`), `js/src/core/fit.ts` (new, from `view.ts`);
  `tests/test_min_span.py`, `js/test/fit.test.ts`, `js/test/minspan.mjs`;
  `docs/user/how-to/scales.md`.

## Context

With free or per-row scales, a panel of values within 1e-12 of zero got a range as narrow and
looked like a signal. The user's Bokeh plots had kept each range at least 0.02 wide.
`limits=` is one range for every panel, and `share="sliced"` makes all as wide as the
largest signal, which flattens the small real ones too.

## Decision

- **A width, not values to include.** `include=[-0.01, 0.01]` was proposed as well. It works
  around zero only: for values near 500 it would stretch the range from 0 to 500. What it
  would add beyond `min_span`, `rule()` does, and shows.
- **The width is that of the range drawn**, room at the ends included, about the data's
  centre. A constant panel takes it too, in place of the 5% of its value it gets otherwise:
  500 exactly and 500 give or take 1e-12 should look alike.
- **An end that means something stays**: a bar's base, and a limit given.
- **Off unless given.** What counts as noise is in the data's meaning; a guess (a share of
  the widest panel, say) would hide small signals without a word.
- **The browser keeps it when it fits y to the data in view**, else one key would bring the
  noise back. Zooming by hand isn't held: looking closely at noise is a choice.
- **Refused on log, sqrt and symlog axes**, where one width is another ratio or difference
  at each place, and on categories.

## Known limits

- One width for all panels; those of different units (`repeat=`) can't have one each.
- The settings panel doesn't offer it. It keeps it, and `code()` writes it.
