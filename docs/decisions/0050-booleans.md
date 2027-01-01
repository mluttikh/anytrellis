# 0050: Booleans: groups where they name them, numbers where they are measured

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request).
- Changes: `data.py` (`Column.flag`, `Table.named`, `named_kind`, `categorized`), the places
  that read a colour, facet, shape, dash or series column, `query.py` (`among_labels`),
  `plot.py` (`_split_along`); `tests/test_booleans.py`; `docs/user/how-to/tables.md`.

## Context

A boolean column was the numbers 0 and 1 everywhere. As a colour it drew a gradient, a
histogram split by one was refused, and panels were named `0` and `1`. A user asked for the
categories `False` and `True`.

## Decision

- **What the column is for decides.** Where it names groups (colour, facets, shapes, dashes,
  `group=`) it is the categories `False` and `True`, in that order, a missing value last.
  Where it is a quantity (a position, a size, `of=`, a summary's values) it is 0 and 1.
- **Not categories everywhere**, as was proposed: a pass rate (`bars(y="ok", stat="mean")`),
  ranking panels by it and a smooth through yes/no outcomes need the numbers.
- **One column may be both in a plot**: `points(x="temp", y="ok", color="ok")` has a number
  axis and two colours. So a table has two readings, `column()` and `named()`, and each
  place asks for the one it means; the column isn't converted for the whole plot.
- **An axis stays a number axis**, whatever the mark: one that turned into bands for some
  marks would be hard to predict. `as_category()` gives the bands.
- **Except a summary coloured by the boolean it is drawn along**
  (`bars(x="ok", stat="count", color="ok")`): categories in both, since its colours and
  positions are the same groups.
- **Conditions in a database compare booleans, not their text**, which each database writes
  in its own way.

## Known limits

- A pandas column of Python booleans with `None` is of objects, so text on an axis too (as
  before); convert it to pandas' `"boolean"`.
- A flag stored as 0 and 1 is a number column: `as_category()` makes it two groups.
