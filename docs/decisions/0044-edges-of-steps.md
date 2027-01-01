# 0044: The edges of steps are decimals

- Status: **implemented**, 1 January 2027 (after 0.12).
- Changes: `src/anytrellis/steps.py` (new), `styling.py` (`NumberScale.breaks`), `stats.py`
  (`bin_edges`), `summaries.py` (`hist`, `_buckets`), `pairs.py`; `selection.py`
  (`ends_before`), `figure.py`, `plot.py`, `js/src/core/selection.ts` (`endsBefore`);
  `tests/test_steps.py`.

## Context

A value on an edge belongs to the step above. Edges were made by multiplying floats, and
`3 * 0.1` is 0.30000000000000004, so a value read as 0.3 fell in the step below. Of 0.1,
0.2 ... 0.9 in steps of 0.1, three were in the wrong one: a colour off, and in a histogram a
gap beside a bar twice as high. Data with one decimal, as instruments give, meets this often.

## Decision

- **An edge is the float its decimal reads as**: computed in decimal, rounded once. Not a
  tolerance when comparing: each place that compares (NumPy, the browser, a database's
  query, a filter made from a selection) would need the same one, and where one lacked it a
  bar would hold other rows than a click on it selects. Exact edges need nothing of them.
- **A query finds the step exactly.** Dividing by the width rounds too, so the query takes
  the nearest multiple and compares the value with that edge, computed by one division that
  rounds as the decimal does (`step_expr`).
- **The range of the data may pass the outer edges by a billionth of a step** and still end
  there: `0.1 + 0.2` as the highest value makes no bin of its own after 0.3.
- **Choosing a step of a colour scale leaves out its upper edge**, whose values have the
  next step's colour; the last step holds its edge. The selection stays `(low, high)`; the
  rule follows from `high` being an edge between two steps, also for a range given from
  Python. A gradient's range holds both ends, as 0039 has it.

## Known limits

- A value computed to just under an edge (`1 - 0.9`, 0.09999999999999998) is below it, and
  so are some 32-bit floats (0.7 is stored as 0.699999988). Round such a column first.
- More than 64 bins of a width with many digits (`binwidth=1/3`) are found in a database by
  dividing, so a value exactly on an edge may be counted one bin off.
- The small histograms of a paged plot's filters have twenty bins over the exact range, not
  round ones; they are for brushing, not for reading counts.
