# 0058: Missing categories are grey, and repeated colours are said

- Status: **implemented**, 1 January 2027 (after 0.13; the roadmap's "nothing silent").
- Changes: `styling.py` (`built_in`, `beside_missing`), `plot.py` (`_ColorScales.colors`,
  `repeated`, `_find_repeats`), `facets.py` (`missing_last`), `channels.py`; `core/view.ts`
  (`updateChips`), `widget.css`; `tests/test_category_colours.py`, `js/test/tooltip.mjs`.

## Context

Forty categories in ten colours gave each colour to four of them, without a word. And rows
without a category took the palette's next colour, so they read as one more category, often
in the strongest colour of the plot.

## Decision

- **`(missing)` is grey** (`MISSING_COLOR`, as for a number colour) and last, also when a later
  layer adds categories. `palette={None: ...}` gives it another colour; `order()` may place it.
- **Beside missing rows, a built-in palette's own greys go last.** Petroff's fourth colour is
  within 5 (OKLab x 100) of the missing grey. Only then: other plots keep their colours.
  A list of the user's own colours is never reordered.
- **Repeated colours are said**: a warning once in Python, and a chip in the header with what
  to do. Not in images: there the legend shows the repeats and nobody can act on it.
- **No extra colours are made.** Past about ten, readers can't tell them apart.
- **Silent when the categories are told apart otherwise**: a panel each, a place on an axis,
  names at the lines' ends, a shape or dash of the same column while the pairs last, or
  no legend to look a colour up in. And with the user's own list, which repeats as given.

## Known limits

- Several panels that each have few of the many categories still get the note: the legend is
  one for all of them.
- A list of the user's own colours may hold a grey like the missing one.
