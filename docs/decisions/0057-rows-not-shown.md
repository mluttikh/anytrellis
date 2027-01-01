# 0057: A plot says which rows it couldn't draw

- Status: **implemented**, 1 January 2027 (after 0.13; the roadmap's "nothing silent").
- Changes: `left_out.py`; `plot.py` (`left_out`, `left_out_note`, `_find_left_out`,
  `_drawn_by`), `pairs.py`, `describe.py`, `figure.py`; `core/view.ts` (`updateChips`,
  `withNote`), `widget.css`; `tests/test_left_out.py`, `js/test/tooltip.mjs`.

## Context

On a log axis 211 of 400 rows weren't drawn, and the description still said "400 rows".
Missing and infinite values went the same way. Leaving missing values out unsaid lowers
confidence and leads to wrong conclusions (Song and Szafir, 2019); ggplot2 warns in the
console, which a saved plot or a colleague doesn't see.

## Decision

- **The plot itself says it**: a chip in the header, a line under saved images, a sentence in
  the description, and `left_out` in Python. No Python warning: it would come with each
  redraw, and where the plot is read nobody sees it.
- **Counted from the columns, not the marks.** A row is left out when a column that places it
  is missing, infinite or off its axis's scale, or a point's size is missing. That holds for
  a summary's rows too (a histogram's), where no mark stands for a row.
- **A row counts once**, at its first reason, so the reasons add up to the rows.
- **"Not fully shown"** when another layer or panel draws some of them (two lines of two
  columns, `pairs()`). A layer's own table is counted apart, with the layer's name.
- **Not counted**: rows outside `limits=` or the view (drawn, and a zoom away), missing
  categories and facet levels (drawn, as `(missing)`), and missing colours (drawn).
- **`load="pages"`: the database counts**, in one query for the whole plot, kept while it is
  shown. Counting in memory takes 8 ms for 5 million rows.
- **In a header without room for the chip, the line is under the plot**: a number cut short
  would be the same silence again.
- **`left_out_note=False`** for a figure to publish whose text says it. The description keeps
  it, as its reader has no other way to know.

## Known limits

- An `errorbar()` with a missing end isn't counted: its point is drawn.
- Rows left out of one panel aren't told apart from those of another.
