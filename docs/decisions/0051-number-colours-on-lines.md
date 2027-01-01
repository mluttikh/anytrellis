# 0051: A number colour doesn't split a line; it may warn

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request).
- Changes: `layers.py` (`tells_apart`), `plot.py` (`_check_lines`, `_series_names`);
  `tests/test_line_colors.py`; `docs/user/how-to/marks.md`.

## Context

`line(color="slit")`, with slit positions as numbers, joined the lines of all positions into
one zigzag. With a category colour each would have been a line.

## Decision

- **Numbers colour a line along its length**, as before and as in ggplot2. A line coloured
  by a second measurement (temperature by humidity) is a use of its own; split by value, it
  would be a dot per row.
- **No guess from the data**: a plot that switched between one line and several as its data
  changed would be worse than one that needs `group=`.
- **A warning when splitting would clearly mend it**: rows of a series share an x, the colour
  tells all of those apart, and its values recur (two rows each or more, on average).
  Warning whenever one x has several colours, as was proposed, would also do so for one
  line with some moments measured twice.
- **Once for each layer**, naming the `group=` to add. Areas and bands, which are split
  the same way, warn too.
- **`redundant=True` doesn't split by a number colour either**: it adds dashes to categories.

## Known limits

- With `load="pages"`, only the rows read so far are looked at.
