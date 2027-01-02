# 0067: Bars that would hide others are an error

- Status: **implemented**, 2 January 2027 (after 0.13).
- Changes: `layers.py` (`hidden_bars`), `plot.py` (`_marks`, `_hidden_text`, `bars`);
  `tests/test_bar_stats.py`.

## Context

`bars()` draws a bar for each row, from 0. Rows at the same place are drawn over each other, and
only the longest shows: a plot that looks right and is wrong. Our own cheat sheet had two, yields
of two years of which each bar showed the larger. In one the years were to be side by side, but a
number colour doesn't dodge.

## Decision

- **An error, not a warning or a summary of our choice.** Nothing tells whether a sum, a mean or a
  stack was meant, and each gives other lengths. The message names the first place and its values,
  and the ways out.
- **Only where a bar hides another**: same panel, place and side of 0. Stacked bars
  (a category colour, `"fill"`) all show, and so do one up and one down.
- **`position="identity"` overlaps on purpose**, as it says, and is never checked.
- **`facet="all"` and `"exclude"`** draw several panels' bars at a place by design: only rows of the
  same panel count there. An "(all)" panel of `margins=` isn't: it stands for the rows together, so
  there it is an error.

## Known limits

- Places are compared exactly: times or numbers that differ by rounding count as two.
- Bars that overlap in part, as `width=` of the step never makes them, aren't looked for.
