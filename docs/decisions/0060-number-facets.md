# 0060: Number columns as facets

- Status: **implemented**, 2 January 2027 (after 0.13; approved on 29 December 2026).
- Changes: `ranges.py` (new: `cut`), `data.py` (`Table.cut`), `plot.py` (`_split`, `_keyed`),
  `facets.py` (`strip_texts`), `code.py`, `core/view.ts`; `tests/test_number_facets.py`,
  `js/test/tooltip.mjs`; `docs/user/how-to/layout.md`.

## Context

A number column as a facet gave a panel per value. That suits 4, 6 and 8 cylinders, or lot
numbers. Faceted by weight, 406 cars made about 350 panels of one point each, paged, without a
word.

## Decision

- **Amounts are split into ranges by default**: 4, of about as many rows each. lattice
  (`equal.count`) and ggplot2 (`cut_number`) can, on request; the plot without it is rarely
  wanted.
- **What an amount is**: more than 12 different values, and not whole numbers with about as many
  rows each. [0061](0061-amounts-by-uneven-counts.md) has the rule, which replaced "fewer than
  10 rows per value" before it was released.
- **It is said**: a chip ("4 ranges of weight") tells how to get a panel per value or other
  ranges. The strips say it in images, and so does the description.
- **Never where each value is meant**: after `as_category()`, `order()` with its levels listed,
  `layout=`, `panel_stats()`, or a `strip_label=` naming another column.
- **`cut(column, 6)` or `cut(column, [100, 150])`** chooses. The list holds the places to split
  at, not the outer ends, so no row falls outside: `under 100`, `100 to 149`, `150 or more`.
- **A range has its first number and not the next range's**, as a histogram's bins. Whole
  numbers are labelled by the last in the range (`100 to 149`), so nothing is ambiguous.
- **Round numbers**: each place to split at moves by at most a tenth of the narrower range
  beside it. `2200 to 2799` reads better than `2226.5 to 2822.5`, for slightly unequal counts.
- **The ranges are a column of the table**, which a database computes in its query. Pages,
  filters, selections and summaries then go by it as by any category. Its name is internal; it
  is never in the rows given back.

## Known limits

- The choice depends on the data, so a filter can change it. `cut()` or `as_category()` fixes it.
- Overlapping ranges (lattice's shingles) aren't there: a row would be in two panels.
- Frequent values, `width=` and short labels: see 0061.
- Times keep a panel per value; splitting them by week or month is a feature of its own.
- A database answers up to two more queries for each number facet, once a plot.
