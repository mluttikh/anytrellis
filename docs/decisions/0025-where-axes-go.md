# 0025: Where axes go: panels and side

- Status: **implemented**, 1 December 2026 (axis control, step 5 of 6).
- Changes: `js/src/core/layout.ts` (`axisOn`, `panelEdges`; `PanelBox.showXTop`,
  `showYRight`, `tickEdges`, `xAxisTop`, `yAxisRight`; rows with top axes, right gutters,
  the opened panel's sides), `drawing.ts` (`drawXAxis`, `drawYAxis` on either edge,
  `drawTickEdges`; the readout on top and right axes; `labelEnd` and `crowdedRight` per
  edge), `view.ts` (zooming over a top or right axis), `motion.ts`, `types.ts`
  (`AxisSpec.panels`, `side`); `src/anytrellis/figure.py` (the same, for images:
  `axis_on`, `panel_edges`, `_x_axis`, `_y_axis`, `_tick_edges`), `axes.py`
  (`check_panels`, `check_side`, `placement_spec`), `plot.py` (`axis(panels=, side=)`);
  `tests/test_axis_panels.py`; `js/test/layout.mjs` (every page's axes on the same edges
  as figure.py's; the `sides`, `alternate` and `inner` pages);
  `docs/user/how-to/scales.md`.

## Context

A panel has drawn an axis where its neighbour on that side is missing or has another
scale, as Observable Plot and lattice do; nothing else could be chosen. The axis report
(November 2026) listed the modes other libraries give (ggplot2's `axes`, matplotlib's
`label_outer`, lattice's `alternating`, Plot's `axis: "both"`) and three rules: free and
sliced scales label every panel; opened panels and images keep their axes; paged wraps
decide per page.

## Decision

- **`panels`**: `"outer"` (as before), `"ticks"` (those, and the ticks alone, no labels,
  on every other inner edge, into the gap: no room taken), `"all"` (every panel, at the
  room of an axis per row and column) or `"alternate"` (the outer ones; column k's x axis
  on the side given when k is even, on the other when odd; row k's y axis likewise).
- **`side`**: x `"bottom"`, `"top"` or `"both"`; y `"left"`, `"right"` or `"both"`.
  Each side follows the same rule as the bottom and left did: a top axis where the panel
  above is missing or has another scale. `alternate` with `"both"` is refused.
- **Axes hug their panels**, as in Plot, matplotlib and Plotly: an x axis over a panel
  goes between its strip and it (a row's strips move up by an axis's height); a y axis on
  the right goes in a gutter right of its column, inside a grid's row strips. Labels over
  a panel mirror those under it: lines stacked up; angled labels start at their tick and
  run up to the right.
- **The neighbour rule already labels free and sliced scales on every panel** (each has
  its own group), in every mode; paged wraps apply it to each page's cells, a page keeping
  the full pages' height with a top axis as with a bottom one.
- **An opened panel** draws its axes on the sides given (alternate: the first's).
- **Both languages**: the layout's edges are written with figure.py's boxes and checked
  on every `layout.mjs` page.

## Known limits

- The axis titles stay where they were (x under the plot, y as the look sets it), whatever
  the side.
- Angled labels over the panels may reach over the next panel's top axis area, as those
  under them reach under the panel before.
