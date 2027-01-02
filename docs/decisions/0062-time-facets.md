# 0062: Time columns as facets

- Status: **implemented**, 2 January 2027 (after 0.13; approved the same day, after research).
- Changes: `periods.py` (new: `period`), `plot.py` (`_split`, `_shared_as`, `_period_domains`),
  `data.py`, `ranges.py` (`labelled`), `code.py`; `tests/test_time_facets.py`,
  `js/test/tooltip.mjs`; `docs/user/how-to/layout.md`.

## Context

A time column as a facet gave a panel per time: 2,000 hourly readings made 2,000 panels, without
a word. Months had to be made as a text column first, which sorts Apr, Aug, Dec.

Tools split times in two ways, and "month" means either: all Januaries together in openair and
Vega-Lite, January 2026 in DuckDB's `date_trunc`, both in Tableau. Gupta, Hyndman, Cook and Unwin
call them cyclic and linear.

## Decision

- **`period(column, step)`**, beside `cut()`. One word is a stretch (`"month"`: January 2026); "of"
  makes it a part that repeats (`"month of year"`: every January). So neither can be misread.
- **More than 12 different times are split by default**, by the shortest stretch that gives at
  most 12 panels: a year its months, 4 years their years. 13 are allowed when the first and last
  are in part. A chip says which step. Not where each value is meant, as for numbers (0060).
- **A column may be split twice**, by different steps: years by months of the year.
- **The time axis is the panel's own** when panels are stretches of the times along it: shared,
  each month would fill a twelfth of its panel. All are as long (`"sliced"`), and start where the
  period does, so that the same day is in the same place, also when the data start halfway. This is
  the one exception to shared axes; the description says it, `axis("x", share=True)` undoes it.
  With margins, whose panels hold every period, each panel fits its own data.
- **Wall-clock time in the column's own zone**, as the axes have it. Narwhals 2.28 truncates pandas
  times with a zone in UTC (a year in Amsterdam gave 13 months), so the periods are computed from
  the wall-clock times read, and in a database from the parts of the date.
- **Weeks start on Monday** (ISO 8601) and are named by that day: week numbers are ambiguous around
  New Year.
- **Periods without rows** have no panel, and the chip for levels without rows names them;
  `empty="levels"` draws them.

## Known limits

- No seasons, financial years, week numbers or weeks from Sunday: make a column.
- At most 10,000 stretches from the first to the last time; then an error says to take a longer
  step.
- The step chosen depends on the data. In a report that runs on new data, say it with `period()`.
