# 0066: Panels sorted by how much they differ

- Status: **implemented**, 2 January 2027 (after 0.13; last of four steps on comparing groups).
- Changes: `difference.py` (`stats`, `Difference.key`), `plot.py` (`_with_differences`,
  `_forget_differences`, `code`, `show_view`); `tests/test_difference.py`, `js/test/panels.mjs`.

## Context

With a hundred panels, the question after "how does each differ from this one" is "which differ
most". The page bar sorts by statistics of each panel (0005), of its values only.

## Decision

- **Two statistics, while differences are shown** (0065): `difference`, the mean size of a panel's
  differences, and `mean difference`, their mean with its sign. One number can't do both: where a
  panel is above and below the reference, the mean is near 0 though it differs.
- **The mean size, not its square's root**: it is in the values' units (or percent) and easily
  said, and one outlier weighs less.
- **Of the differences drawn** by the first layer that has them: of means for error bars, counts for
  a histogram, tiles for a heat map. Each weighs the same.
- **Not by significance.** That would rank panels by their number of rows as much as by their
  difference. The guide says that small panels come first by chance, and to filter on `rows`.
- **They are ordinary statistics**: the browser sorts and filters by them without new code, and the
  strips, `stats()`, the table view and images show them. One given with `panel_stats` under the
  same name replaces it.
- **Back to the marks, a sort or filter by them is dropped**, rather than kept without effect.
  Between units and percent the sort stays and the filter's range goes.
- **`code()` writes `compare()` before the sort**, which needs it.

## Known limits

- Panels sort by their difference only while it is shown, not while the reference is drawn in grey.
- As with every statistic, for a wrap in pages (`rows=`): a grid's cells stay in place.
