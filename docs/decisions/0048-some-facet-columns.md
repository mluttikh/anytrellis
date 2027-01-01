# 0048: A layer's table with some of the facet columns

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request).
- Changes: `facets.py` (`Also`, `Grid.also_of`, `Grid.whole`, `_first_match`), `layers.py`
  (`expand`), `stats.py` (`horizon`), `plot.py` (`_check_facet_names`, `_panel_stats`);
  `tests/test_partial_facets.py`; `docs/user/how-to/tables.md`.

## Context

A layer's own table had to have every facet column (each row in its panel) or none (every
row in every panel); with some, it was refused. A table of reference values per term, in a
plot with a panel per term and a page per lot, had to be repeated for each lot.

## Decision

- **A row is drawn in every panel that matches the facet columns its table has.** All of
  them and none of them are the two ends of this one rule. ggplot2 does the same.
- **Some table still has every facet column**: the panels come from those alone. A level
  only in a partial table adds no panel.
- **A row stays one row.** It isn't repeated per panel in the table: its first matching panel
  is its own, and the others draw it too, as margins do. So a margin over several of them
  draws and counts it once, `facet="exclude"` leaves it out of all of them, and `selected()`
  gives it once.
- **A horizon** is drawn in the matching panels and, as before, not in margins.
- **The panels' statistics** (sorting, filtering) come from the first layer whose table has
  every facet column; `panel_stats()` and `layout=` still need one value per panel.
- **A warning when a column differs from a facet column in case only.** The error used to
  catch a misspelt column beside a right one, but never a table whose only facet column was
  misspelt: that was drawn in every panel without a word. Now both warn.

## Known limits

- Other misspellings (`sit` for `site`) aren't noticed: a column more in a layer's table is
  normal, and guessing at near names would warn about right ones.
- `aspect="bank"` takes such a line's slopes once, from its first panel.
