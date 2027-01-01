# 0041: One colour scale for a figure

- Status: **implemented**, 31 December 2026 (after 0.12; a user's request).
- Changes: `src/anytrellis/compose.py` (`share_color`, `SharedColors`, `ColorJoin`),
  `plot.py` (`_ColorScales.joined`, `scale_of`, `Trellis._joined_colors`), `data.py`
  (`natural_order`); `tests/test_share_color.py`, `js/test/concat.mjs`;
  `docs/user/how-to/figures.md`.

## Context

`concat()` shared x and y (0018), not colour. Two plots of one column had two scales: a value
of 1 was yellow in one and green in the other. Categories were worse: they take the
palette's colours in turn, so a plot without Asia drew Europe in the colour Asia had beside
it. `colormap(limits=)` (0039) and `palette={...}` could align them by hand, but not
the categories a legend lists.

## Decision

- **`share_color`** takes what `share_x` does (`True`, `"row"`, `"col"`), off by default, on
  `concat()` and `Concat.share(color=)`. Groups, nested figures and a plot changed later
  work as for an axis.
- **By column name**, each colour column two or more of the group's plots have. No list of
  columns: names already keep unlike columns apart, and `"row"` could be either. A figure
  in which nothing is shared is an error, not a silent no.
- **The whole scale, not its range alone**: a range in two colormaps still can't be compared.
  Each `colormap()` setting comes from the plots that give it; so do palettes. Settings that
  differ are an error. The legend's title and format come from the first plot that gives
  one, for those that give none; they don't change what a colour means, so they may differ.
- **Per column**: a plot's settings reach only the shared column of the others, not their
  other colours.
- **Categories are joined**: every plot's levels, in natural order, or in the order of the
  plot that gives one. A plot's legend lists all of them. Dodged marks keep a slot for each,
  and shapes and dashes by the column follow.
- **The legends stay as they are**: `legend="collect"` shows equal ones once. Sharing a scale
  doesn't move a legend, as sharing an axis doesn't move the axis.
- **Python works it out**; the browser gets colours and legends as before (0001).

## Known limits

- Size, opacity and width scales stay each plot's own; shapes and dashes are shared only by
  a column that is also the colour.
- A default setting given on purpose (`colormap(scale="linear")`) reads as none given.
- A horizon's bands keep their own colours.
- A plot in two figures has the colours of the one shown or saved last (as its ranges).
