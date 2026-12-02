# 0031: Strip templates

- Status: **implemented**, 2 December 2026 (after 0.10: step 1 of 4).
- Changes: `src/anytrellis/facets.py` (`strip_columns` reads a template's fields;
  `strip_texts` fills it per panel), `plot.py` (a template checked when the plot is made;
  its columns read with the panels, from a database too); `tests/test_panel_strips.py`;
  `docs/user/how-to/layout.md`.

## Context

The design review (November 2026) listed "strip template, position and alignment" as
partial: `strip_label=` took one column, so a strip saying more than a panel's levels
needed a column made for it first (`pl.format(...)`, or the query). Alignment is the
theme's (`strip_align`) and a grid's row labels go at the side or as levels
(`row_labels`), so the template was what was left.

## Decision

- **`strip_label=` takes a template**: a string with fields in braces names columns,
  Python's format syntax (`"{country} ({region})"`); without braces it is a column, as
  before. `"a: {a}"` is ggplot2's `label_both`.
- **Each field is a column with one value per panel**, found as a plain `strip_label=`
  column's is: the facet columns always, others when the data gives each panel one. A
  column with several values in a panel is refused, naming the panel and the column; a
  panel missing a value is named by its levels, as before.
- **Names only, no format specs** (`{pop:.2f}` is refused): the values are written as the
  panels' levels are (`number_label`, the database's alike), so a strip reads the same in
  memory, from a database and in a saved image. A number to format is a column to make.
- **Checked when the plot is made**: braces that don't close, an empty `{}` or a template
  without a field are refused at once; an unknown column when the plot is drawn, as a
  plain column's is.
- **From a database** the template's columns come with the panels' combinations, in the
  same query (`load="pages"`).

## Known limits

- No functions (ggplot2's labellers as functions, `as_labeller`): a template is data, so
  `code()` writes it back and a saved page carries the strips as text.
