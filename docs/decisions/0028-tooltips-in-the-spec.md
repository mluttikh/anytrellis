# 0028: Tooltip columns in the spec

- Status: **implemented**, 2 December 2026 (tooltips and channels, step 2 of 4).
- Changes: `src/anytrellis/plot.py` (`_mark_spec` inlines every layer's tooltip columns:
  `_inline_tips`, before only summaries'; `TIP_CELLS`); `tests/test_tooltip_formats.py`;
  `js/test/pages.py` and `tooltip.mjs`; `docs/user/how-to/share.md`,
  `docs/user/reference/mouse-and-keys.md`; decision 0001.

## Context

The `tooltip=` columns of points, lines, bars and the other plain marks were asked of
Python on hover ([0001](0001-python-computes-the-browser-draws.md)). A saved page has no
Python, so its tooltips, and the documentation's, showed only x, y and the colour. A
summary's tooltips (a box's outliers) already came in the spec, up to `TIP_CELLS` values.

## Decision

- **Every layer's tooltip columns go in the spec**, as a summary's do: their text, a row
  each, and each mark's row (`tips`, `tip_rows`). The browser already reads them; nothing
  changes in JavaScript.
- **Only the rows the layer draws**, in the order its marks first draw them: a paged
  plot's widget sends the pages around the one shown, a thinned line its kept vertices.
  The order makes a database plot saved a chunk of panels at a time give the same spec as
  one read at once.
- **Capped at `TIP_CELLS` (50,000) values a layer**, rows times columns. Past that the
  widget asks Python on hover as before, and a saved page shows the marks' own values.
  A typical page grows by 10 to 25 kB; hovering in the notebook no longer waits for Python.
- Values are written as hovering wrote them, with the formats of
  [0027](0027-tooltip-formats.md).

## Known limits

- A saved page of more than 50,000 tooltip values a layer shows none of them; sample or
  summarise first, as the size section of the sharing how-to says.
