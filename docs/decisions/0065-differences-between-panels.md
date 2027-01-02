# 0065: Each panel less the one it is compared with

- Status: **implemented**, 2 January 2027 (after 0.13; third of four steps on comparing groups).
- Changes: `difference.py` (new), `compared.py` (`how_shown`, `shown_as`), `stats.py`
  (`hist_parts`, `errorbar_parts`, `barstat_parts`, `smooth_parts`), `data.py`
  (`Table.replaced`), `plot.py` (`compare(show=)`, `_build`), `widget.py`, `figure.py`,
  `compose.py`; `core/compared.ts`, `core/view.ts` (the chip); `tests/test_difference.py`,
  `js/test/panels.mjs`.

## Context

Grey marks behind a panel (0063, 0064) show that two groups differ, not by how much: a reader
judges the gap between two curves badly, above all where they are steep. Heat maps can't show a
reference behind them at all. And two error bars side by side don't give the interval of the
difference: overlapping 95% intervals are often read as "no difference", wrongly.

## Decision

- **`compare(..., show="difference")`, and `"percent"`**, not a new method: the reference is
  chosen in the same way. The marks in grey stay the default.
- **Python subtracts**, in memory and for a database, by the same code after the summaries. The
  browser only asks. Matching 10 million rows takes half a second, much less than drawing them.
- **Only values at the same place, colour and group are subtracted.** No interpolation of data.
  What has no match isn't drawn, and is counted. A colour or group by a facet column is the
  panel's own, so it matches any.
- **Counts are the exception**: no rows is a count of 0. (A mean of no rows is not 0.)
- **Fits are interpolated between their samples**, as they are curves already, and only where
  both panels have one.
- **The interval is of the difference** (Welch's, of two independent means or fits; in percent by
  the delta method, which a test checks by simulation). No p-values and no correction for many
  panels: the guide says that each is a 95% interval by itself. The reference less itself is 0,
  without an interval.
- **Several rows at one place have no difference**: an average nobody asked for would be a
  guess. The layer is left out with the reason; `errorbar()` or `stat="mean"` say it.
- **Layers without a difference are left out and named**: boxes, violins, densities, ECDFs,
  hexagons, contours, horizon charts, areas, text, shares, lines at a value. With none left it is
  an error, and in the browser a message, with the marks as before.
- **The axis is another quantity's**: shared by all panels, with 0 in it and a line there, and
  without the limits, ticks, midpoint and figure-wide range given for the values. Its title says
  "yield minus 1931". A heat map gets a diverging scale around 0.
- **Refused**: a log axis (a difference has no place there; percent of a linear one does),
  margins (an "(all)" panel holds the other's rows, so they aren't independent), and `pairs()`.

- **A summary from the database is kept by what is subtracted** (`Difference.key`), so a page
  turned doesn't ask for it again.

## Known limits

- Paired data (the same subjects in both panels) gets intervals that are too wide; the guide says
  to subtract per subject first.
- Plain rows with `load="pages"` have no difference, as a page holds only its own rows.
- A saved page can't switch: it has one of the three.
