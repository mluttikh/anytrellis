# 0039: Limits for number colours

- Status: **implemented**, 31 December 2026 (after 0.12; a user's request).
- Changes: `src/anytrellis/styling.py` (`NumberScale.limits`, `open`, `span`, `breaks`),
  `plot.py` (`colormap(limits=)`, `_color_limits`, `_ColorScales`, `_legend_in`),
  `selection.py` (`legend_range`), `figure.py` (the legend, `select`),
  `js/src/core/selection.ts` (`LegendRange`, `binRange`, `toggleBin`), `legendbox.ts`,
  `figurelegend.ts`, `view.ts`, `types.ts` (`LegendSpec.open`); `tests/test_colors.py`,
  `test_page_mode.py`, `js/test/legends.mjs`; `docs/user/how-to/colours.md`.

## Context

A number colour's scale ran from the data's lowest value to its highest. One outlier
recoloured every mark, a map couldn't be held to a specification (±2 mm), and two plots of
different data had different colours for one value, so a figure couldn't collect their
legends. Clipping the column instead loses the values and still leaves the scale's ends to
the data.

## Decision

- **`colormap(limits=(low, high))`**, the word and the form of `axis(limits=)`: either end
  None, `"auto"` for the data's range.
- **Values outside take the end colours** (matplotlib, Plotly; ggplot2 greys them unless
  `oob = squish`). Grey already means missing here.
- **An end that is a limit is always marked** (`≤ -2`, `≥ 2`), whether or not a value lies
  beyond it: clipped colours without a mark would be read wrongly, and plots with the same
  limits keep the same legend, which a figure collects as one.
- **Such an end is open when selecting**: a drag to it, or a click on its bin, takes in the
  values beyond, which look the same. A range's open end is `null` in the brush (JSON has no
  infinity) and infinite in `t.selection`. A range given from Python is taken as given:
  `(1, 2)` stops at 2, `(1, None)` doesn't.
- **Binned limits are edges.** Rounding outwards would move a specification's bounds, so two
  limits give exactly `bins` even steps, round or not; one limit, round steps from it. An
  end bin is labelled by its inner edge (`< −1.5`, `≥ 1.5`), which is what its colour says.
- **Refused**: a quantile scale (its steps come from the values), a column of times, and a
  plot with several number colour columns (one range rarely suits both).

## Known limits

- No limits per column, for a plot with several number colours.
- `midpoint=` doesn't reach a binned scale: its colours are spread evenly over the bins, so a
  diverging colormap is centred only between limits as far on both sides.
- Points drawn as cells take the colour of their mean: a lone value outside may not show
  until zoomed in.
