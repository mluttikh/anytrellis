# 0049: Levels in `order()` that the data hasn't

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request).
- Changes: `facets.py` (`reorder`, `order_doubt`, `Grid.levels_of`), `plot.py`
  (`_check_orders`); `tests/test_order_levels.py`; `docs/user/how-to/colours.md`.

## Context

`order("month", months)` orders panels, bands and colours alike. On an axis and for colours
a level that the data hasn't was ignored; on a facet column it was an error. A script
listing twelve months failed on a quarter's data.

## Decision

- **Ignored everywhere.** Listing a domain's every level once is the natural way to order
  it, and a Polars `Enum` or pandas `Categorical` with absent levels worked so already.
- **A warning for what is likely a mistake**, on facets, axes and colours: none of the
  levels is in the data (`"January"` for `"Jan"`), or one differs from the data's in case
  only. The error used to catch these on facets alone.
- **Once for each `order()` call**, when the plot is built: layers may bring their tables
  after it.
- **No `missing="ignore" | "raise" | "keep"`**, which was proposed. Nobody asked for
  `"raise"`. `"keep"`, empty panels for absent levels, is about which panels exist, not
  their order: it would touch pages, margins, sorting and filtering, and should hold for an
  `Enum`'s levels too (ggplot2's `drop=FALSE`). It can come as an option of its own.

## Known limits

- Other misspellings pass without a word: that level's panel goes after those listed.
