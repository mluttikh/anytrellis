# 0061: Amounts are told by uneven counts, and a frequent value has its own range

- Status: **implemented**, 2 January 2027 (after 0.13; approved the same day, after research).
- Changes: `ranges.py`, `facets.py` (`_levels`), `data.py` (`Table.ranges_of`), `code.py`;
  `tests/test_number_facets.py`; `docs/user/how-to/layout.md`. Amends
  [0060](0060-number-facets.md).

## Context

0060 took whole numbers for names when 10 rows or more shared each value on average. Any amount
gets there as the table grows: 100,000 prices in whole euros made about 2,200 panels, where 300
of them made 4. Also, in the Seattle weather data 57% of the days have no rain, and the split gave
"under 3" and "3 or more": dry days and drizzle in one panel. Populations were labelled
"12000000 to 44999999".

JMP and openair split every number by default, into 5 and 4 ranges of equal counts. ggplot2,
Vega-Lite, Observable Plot, Tableau and Spotfire have ranges of a given width on request.

## Decision

- **Whole numbers are names when they have about as many rows each**: 2 or more on average, with a
  standard deviation of at most 0.6 times that. An amount has many rows near the middle and few at
  the ends, however large the table. On made-up columns of ten kinds, not used to choose the
  limit, amounts left with a panel per value went from 60% to 19%, and names wrongly split from
  23% to 21%. Splitting every number, as JMP does, would split every lot and year.
- **More than 50 panels are said**: a chip names `cut()` when whole numbers keep a panel each.
- **A value with more rows than a range would have is a range of its own**: `0`, `over 0 to 2`.
  The others share the rest, so there are no more ranges than asked for. Where there isn't room
  for the value and the ranges on both its sides, it isn't set apart.
- **`cut(column, width=500)`**: ranges from multiples of the width, labelled with both ends, so
  plots of different data have the same panels. At most 200; those without rows have no panel, and a chip says which.
- **Millions and more are labelled as axes have them** (`12M to 45M`), when all of them take at
  most 4 digits. The range then ends before the second number, as with decimals.
- **No overlapping ranges** (lattice's default): a row would be in two panels, and counts, totals
  and selections would no longer add up.

## Known limits

- Names with very different numbers of rows (stations, some with far more readings) are split, and
  amounts spread evenly (ages in a balanced survey) are not. No count can tell those.
- The database groups the rows by value to count them: 1.4 s for 20 million different numbers, on
  the computer it was written on. A frequent value takes a few more queries.
