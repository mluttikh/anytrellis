# 0033: Beeswarm points

- Status: **implemented**, 3 December 2026 (after 0.10: step 3 of 4).
- Changes: `js/src/core/channels.ts` (`swarm`), `view.ts` (`layOutSwarms`), `types.ts`
  (`swarm`); `src/anytrellis/channels.py` (`swarm`), `figure.py` (`_swarm_marks`),
  `plot.py` (`points(jitter="swarm")`), `layers.py`; `tests/test_swarm.py`,
  `js/test/core.test.ts`, `js/test/channels.mjs`; `docs/user/how-to/distributions.md`.

## Context

The design review (November 2026) listed "jittered strips and beeswarms": `jitter=` spreads
a category's points at random across its band, so equal values don't hide each other, but
the spread reads as noise. A beeswarm (seaborn's `swarmplot`, ggbeeswarm) places them side
by side, so the band's outline is the values' shape and each point is still one row.

## Decision

- **`points(jitter="swarm")`**: one more value of `jitter=`, which already says "spread
  these across their band". It needs one category axis and one number axis (refused
  otherwise, when the plot is drawn).
- **The layout**: in value order, each point goes to the offset nearest the band's middle
  where it touches no point placed before it (a gap of 1 px), the candidates being where it
  would just touch each near neighbour; of two as near, the positive side. Within 0.45 of
  the band; a band too full holds the rest at its edge, as seaborn does.
- **Laid out where drawn, in pixels.** Python does not know the panel's size in the
  browser (it follows the page's width), so the browser lays the swarm out at each panel's
  size and initial scales before a frame, and again only when a panel's size changes
  (`view.ts: layOutSwarms`); `save_svg` lays it out at the image's size
  (`figure.py: _swarm_marks`). The same algorithm in both (`channels.ts`, `channels.py`),
  checked against the same numbers.
- **The points' places themselves move** (the layer's coordinates and its instance set,
  under a new key), not a drawing offset, so hovering, brushing, lasso, selection,
  comparison and the keyboard find the points where they are drawn, with no change to any
  of them.
- **Zooming keeps the layout** of the initial scales: zooming in spreads the points apart,
  zooming out lets them overlap, as in any plot; a resize lays them out again.

## Known limits

- The layout is O(n·k) per band (k: a point's near neighbours), meant for up to a few
  hundred points a band; dense data reads better as a violin.
- No other arrangements (ggbeeswarm's quasirandom, sina): one layout answers the common
  need. (Each colour in its own slot of the band: 0037.)
