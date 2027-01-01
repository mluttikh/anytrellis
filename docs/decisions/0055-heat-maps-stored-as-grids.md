# 0055: Heat maps are stored as grids, not as images

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request). Extends 0054.
- Changes: `codec.py` (`add_tiles`, `read`, `refs_of`, `slim`), `plot.py` (`_layer_spec`,
  `_color_tip`, `_buffer_ids`), `figure.py` (`_array`, `select`); `core/scene.ts`
  (`corners`), `core/selection.ts`, `core/format.ts` (`sixDigits`), `core/view.ts`
  (`showTip`); `tests/test_tiles.py`, `js/test/tooltip.mjs`.

## Context

The request was `t.image(x=, y=, color=)`, a texture per panel, as a page of fine heat maps
came near its site's limit. A tile was its four corners and its value, in 64 bits each: of 15
compressed bytes a tile, 6 were corners and 8 the value. In ggplot2 and MATLAB the image
function is a second one, which puts tiles of an uneven grid in the wrong place; Plotly and
Highcharts have one function and choose how to draw it.

## Decision

- **No image mark.** An image that keeps its values for the tooltip and the legend weighs as
  much as what is below, and hover, selection, links, log axes and uneven grids would all
  need a second version. Without its values it loses the first two.
- **A grid is its columns, its rows, and each tile's place in them** (`add_tiles`), for
  `rect` only. Corners come back to the last bit. Each distinct pair of sides is stored, so a
  grid may be uneven, have gaps or differ per panel. Python tells by itself; scattered
  rectangles, a few (under 256), and a side with two widths are sent as before.
- **Not for lines and bars**: for lines it was heavier than compressing alone (0.27 MB
  against 0.19), as a point is the end of one piece and the start of the next.
- **The browser puts the corners together as it reads them**, so what draws, hovers, selects
  and links is as it was. The spec's `coords` keeps an id, which names the layer's data.
- **A number colour's values are 32-bit where nothing changes by it** (`slim`), for each mark:
  the error under a millionth of their range, whole numbers exact, and none across an edge
  of a stepped scale. Times, and values far from 0 and close together, stay in 64 bits.
- **Not less the lowest value first**: that changed the sixth digit of 13% of ordinary values,
  against 0.9%. Nor 16-bit steps, which changed nearly all.
- **A legend's range is rounded as the values are** before they are compared, in both
  languages, so a value at its end stays in it.
- **A saved page writes the value from the ones it has** when its rows are too many for
  tooltip text. In a notebook Python is asked, as before.

## Known limits

- In such a page the value's sixth digit may differ by one from the data's.
- `tooltip=` columns other than the colour are still left out of it.
- Canvas 2D, for browsers without a GPU, draws tile by tile: 53 ms for 115,000. Drawing a
  grid as an image there, and in SVG files (9 MB for the same), may come later.
