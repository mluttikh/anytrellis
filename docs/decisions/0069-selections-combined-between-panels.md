# 0069: Selections in several panels can be combined

- Status: **implemented**, 2 January 2027 (after 0.13).
- Changes: `selection.py` (`Brush["and"]`, `brush_parts`, `brush_panel`, `with_part`), `plot.py`
  (`combine`, `_joined_brush`, `_row_mask`, `_brush_expr`, `_brushed_panels`), `query.py` (`linked`
  of several), `figure.py` (`select`), `pairs.py`, `widget.py` (`combine`), `linking.py`
  (`_state`); `selection.ts` (`brushParts`, `brushPanel`, `withPart`, `withLegend`, `select`),
  `view.ts` (`placed`, `switchCombine`, the select chip), `savedlink.ts`;
  `tests/test_combine_panels.py`, `js/test/combine.mjs`, `js/test/live-combine-panels.mjs`.

## Context

`link="country"` follows a selection through the panels, but a brush in a second panel replaced
the first. "High fertility in 1955 and low in 2005" is the question a trellis of years invites, and
it could not be asked. Linked plots combine theirs since 0068; this is the same inside one plot.

## Decision

- **`combine="all"` beside `link=`**, with the same word, switch and default as 0068: one selection
  replaces the last until the reader or the author says otherwise.
- **It needs `link=`.** A row is in one panel, so without keys nothing could be in two panels'
  selections; that is an error, not an empty plot.
- **One selection per panel.** A new one in a panel replaces that panel's; within it, Shift+click
  still adds. A selection made in every panel (`select()` without `panel=`) counts as one more.
- **Each selection is grown to its keys first, and then what is in all is kept**, so the marks
  lit, `selected()`, images and a database's query (a semi join for each) agree.
- **The other panels' brushes are in the last one's `and`.** What reads "the brush" still gets the
  one made last; what selects goes through one function per language (`brush_parts`,
  `brushParts`). The legend's colours belong to the whole and narrow every part.
- **`selection` is a list while combining.** One dict would have hidden the others. Its type is
  `Any`: a union would make every `selection["x"]` an error to type checkers, in code that never
  combines.
- **Esc clears the selection of the panel the pointer is on, or else the last made; a click on no
  mark clears that panel's.** "Clear all" clears them all.
- **The header counts keys** ("16 values of country in both selections"), never marks; `pairs()`
  counts rows.
- **In linked plots, what is in all of a plot's panels is its selection.** One "Combine" button
  there switches the plot's panels and the link, rather than two buttons with the same word.
- **A panel selected in is read, wherever its page is**: its keys are needed on the page shown.

## Known limits

- A layer without the `link=` columns has no keys, so with selections in two panels none of its
  marks is selected.
- Under 560 px the switch is hidden, as the others in the header are.
