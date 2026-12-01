# 0027: Tooltip formats

- Status: **implemented**, 1 December 2026 (tooltips and channels, step 1 of 4; in the spec: [0028](0028-tooltips-in-the-spec.md)).
- Changes: `src/anytrellis/plot.py` (every mark's `tooltip=` takes a dict: `_tips`;
  `_tip_formats` checks each against its column; `_tip_text` writes a value; used by
  `_tooltip` and `_inline_tips`), `layers.py` (`Layer.tooltip_formats`);
  `tests/test_tooltip_formats.py`; `docs/user/how-to/marks.md`,
  `docs/user/reference/mouse-and-keys.md`.

## Context

The design review (November 2026) listed "tooltip formats, titles, templates" as missing
(Altair's `Tooltip(format=, title=)`, Plotly's `hover_data` and `hovertemplate`). A
`tooltip=` column showed its raw value: 1311700000 for a population. The x and y already
take the axis's format, and the names already come from `labels=`.

## Decision

- **`tooltip=` takes a dict** of column to format, as Plotly Express's `hover_data`
  does: a d3-format string for numbers, a strftime string for times, `None` for as it
  is. Its order is the tooltip's. A list works as before. Plain data, so `code()` writes
  it back as given.
- **Titles come from `labels=`**, set once for the plot, as everywhere else a column's
  name shows; there is no per-tooltip title. No templates: the tooltip's layout (a title
  line, then a row a value) stays the same for every mark, which a screen reader and the
  pinned tooltip rely on.
- **Python writes the values**, with the same formatters as the axes (`formats.py`,
  checked against d3 in `js/test/d3-formats.json`), on hover and in a summary's inline
  tooltips; a database page's rows alike. A missing value is blank.
- **Checked twice**: a string that is neither format is refused when the mark is called;
  a format the column can't take (a number format on categories or times, a time format
  on numbers) when the plot is drawn, with the reason. A time format needs a `%`
  directive, as an axis's does.

## Known limits

- A number colour column not named in `tooltip=` is written as before; name it with a
  format to choose one.
