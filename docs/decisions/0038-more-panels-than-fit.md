# 0038: More panels than fit

- Status: **implemented**, 29 December 2026 (after 0.12; the roadmap's "nothing silent").
- Changes: `js/src/core/layout.ts` and `figure.py` (`layout`: the width needed),
  `view.ts` (`scroller`, `frame`, `stageWidth`, `reveal`, `markEdges`, `imageSize`, `paint`),
  `renderers/` (`fitDpr`, `CANVAS_MOST`, the GPU's own limit), `widget.css`; `figure.py`
  (`_arrange`, `Placed.width`, `note_widened`), `compose.py` (`_fitting`), `plot.py`
  (`_image_svg`); `tests/test_wide_grids.py`, `js/test/wide.mjs`;
  `docs/user/how-to/layout.md`.

## Context

A panel is at least 24 px wide (`MIN_PANEL`). A grid with more columns than fit at that
width was laid out past the plot's right edge and cut off there: the last columns and the
row labels were missing, on screen and in saved images, and nothing said so.

A canvas has a largest size too. WebGPU's default is 8,192 pixels a side, about 4,000 CSS
pixels on a screen of 2 pixels each: a taller plot drew its axes (on 2D canvases) without
its marks. WebGL2 gave a smaller buffer than asked, and the marks were drawn outside it.

## Decision

- **The layout says the width its panels need**, when that is more than it was given, in
  `layout.ts` and `figure.py` alike. Every panel and strip is inside `Layout.width`.
- **The browser scrolls the panels sideways** in the plot's width, natively, so touch,
  trackpads and scrollbars work as anywhere. The title, page bar, a legend under the plot
  and notices stay in place. The side with more is shaded, since a system may hide
  scrollbars until they move. The arrow keys scroll to the panel they reach.
- **Images are widened, not shrunk or cut.** Text keeps its size, and a printed length
  (`"180mm"`) is written as the size drawn. A `width=` that isn't kept is a warning that
  says what to change; without `width=` there is nothing to warn about. A figure widens as a
  whole, so its columns keep their shares.
- **Not paged automatically**: a grid's pages break its rows or columns apart, which the
  user should ask for.
- **A canvas never asks for more pixels than it may have** (`fitDpr`): the WebGPU device is
  asked for the adapter's limit (often 16,384), WebGL2's is read, and a plot larger than
  that is drawn at fewer pixels per CSS pixel. Less sharp is visible; missing marks are not.

## Known limits

- The y axis and the row strips scroll with the panels, so only one end shows at a time.
- Once the plot has the focus, a sideways swipe over a panel pans its x axis, as before;
  over the axes and strips, or with the scrollbar, it scrolls the panels.
- Marks get softer beyond the GPU's limit: with 16,384 pixels, from about 8,000 CSS px on a
  screen of 2 pixels each. Drawing only the part in view would keep them sharp.
- A column's strip label is cut to its panel's width, a few letters at 24 px; the tooltip
  has it in full.
