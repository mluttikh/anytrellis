# 0064: In a grid, panels are compared with a row or a column

- Status: **implemented**, 2 January 2027 (after 0.13; second of four steps on comparing groups).
- Changes: `compared.py` (`Reference`, `references`, `reference_name`), `plot.py` (`compare`,
  `compared`, `_wanted_of`), `figure.py`, `widget.py` (`compare_panel`); `core/compared.ts`
  (`references`, `choices`), `core/view.ts` (`compareWith`, `toggleCompare`);
  `tests/test_compared.py`, `js/test/panels.mjs`.

## Context

`compare()` put one panel's marks in all others. In a grid of sites by years that compares
Morris in 1931 with another site in another year: two things differ at once, and the reader
can't tell which one made the difference. The usual question is this year against that one, at
each site.

## Decision

- **A reference fixes some facets; the others stay the panel's own.** `row="1931"`: the panel in
  1931's row of the same column. `col=` likewise, and both give one panel, as before.
- **With `page=`, the page stays the panel's own too**, by the same rule.
- **`row=` and `col=`, not the columns' names** (`year="1931"`): they are the arguments the
  trellis was made with, and can't clash with others. Several facets of a row take a tuple.
- **A grid refuses a joined name** (`"1931 · Morris"`), with the two arguments in the message.
  One way to say it, and no name to take apart. A wrap keeps `compare("Adelie")`.
- **Kept as it is said**: a name, or `{"row": ..., "col": ...}`, in the widget, saved pages and
  views. Older views of a grid hold a name, which now means nothing there.
- **The button and `c` ask** in a grid: this row, this column or this panel. A grid with one row
  or column has one choice and doesn't ask.
- **A panel without a counterpart is counted** in the header, images and description: an empty
  cell or one without marks would look like no difference.
- **Python and the browser each find the panels**; a test runs both on the same plots.

## Known limits

- A panel can't be compared with one of another page of a grid.
