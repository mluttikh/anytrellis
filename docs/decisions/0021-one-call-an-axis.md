# 0021: One call an axis

- Status: **implemented**, 30 November 2026 (axis control, step 1 of 6; the ticks follow
  in the same release).
- Changes: `src/anytrellis/plot.py` (`Trellis.axis`, `_axis_given`, `_axis_reset`,
  `MOVED_ARGS`, `MOVED_METHODS`, `_moved_message`, `legend(format=)`; the constructor's
  `**moved`), `figure.py` and `js/src/core/layout.ts` (an axis not shown: no ticks, labels
  or title, and no room kept for them), `js/src/core/types.ts` (`AxisSpec.show`),
  `pairs.py`, `shortcuts.py`; `tests/test_axis.py`, `js/test/layout.mjs` (the `hidden`
  page); `docs/user/how-to/scales.md` and the guides that named the old calls,
  `reference/upgrading.md`.

## Context

What an axis does was spread over six places: `share_x=`/`share_y=` and
`x_scale=`/`y_scale=` (constructor arguments, properties and the methods `share()` and
`scale()`), `x_title=`/`y_title=`, `limits(x=, y=)` and `format(x=, y=, color=)`. Each
method took both axes as keywords, so a setting for one axis was in a different call from
another setting for the same axis, and `format()` also held the colour legend's. The axis
work planned next (ticks, label fitting, minor ticks, which panels draw an axis, the
side) would have needed a seventh and eighth place. anytrellis is 0.x and may break its
API; doing it once, before those settings arrive, keeps them from landing on the old
shape.

The libraries looked at (report: axis control, November 2026) put an axis's settings in
one place: ggplot2's `scale_x_continuous(limits=, breaks=, labels=, trans=)` with
`facet_wrap(scales=)` beside it, Vega-Lite's `scale` and `axis` objects on a channel,
Plotly's `update_xaxes(...)`, Makie's `Axis(...)`, matplotlib's `Axis` object. Plotly's
`update_xaxes` (one call a direction, each changing what it names) is the closest to a
plot that is drawn while it is being changed.

## Decision

- **`axis(axis, *, limits, scale, format, share, title, show, reset)`**, `axis` one of
  `"x"`, `"y"` or `"both"`. Each call changes what it names and keeps the rest, so the
  settings panel, the notebook and the code can each change one thing. `"auto"` puts one
  setting back as the plot starts (its default: y per row for `repeat=`), `reset=True`
  all of an axis's, before what the same call gives.
- **Data, never functions.** Every setting is a value the browser can use as it zooms
  (0001); no formatter or tick callable, since the browser recomputes the ticks.
- **`show=False`** draws no axis, neither ticks, labels nor title, and gives its room to
  the panels; the grid lines stay. The spec says so (`AxisSpec.show`) only when hidden.
  `figure.py` lays it out as `layout.ts` does (checked by `layout.mjs`).
- **`code()` writes one `axis()` call an axis**, after the layers, holding what differs
  from the start in a fixed order (limits, scale, format, share, title, show); the
  recorded `axis()` calls themselves are not replayed.
- **The colour legend's format is the legend's**: `legend(format=)`.
- **What moved says where.** The old constructor arguments are typed `Never` (a type
  checker flags them), and at run time each is a `TypeError` that writes the call to use
  with its value (`share_y is now set with axis(): t.axis("y", share="row")`); the old
  methods and properties raise `AttributeError` the same way. The shortcuts and pandas'
  `df.plot` refuse them alike, while `logx=`, `logy=`, `loglog=`, `xlabel=` and `ylabel=`
  go to `axis()`.
- **Inside, the settings panel's ids stay** (`share_x`, `x_scale`, ...): they are message
  names, not API.
- **Figures keep their own words.** `concat(share_x=, share_y=)` and `Concat.share()`
  share a range among plots, a figure's setting, not an axis's (0018).

## Known limits

- No public read-back of an axis's settings: `t.code()` shows them. A reader may come with
  the next steps, if they need one.
- `"both"` with `limits=` gives x and y the same range; it is there for `share=`, `show=`
  and `reset=`.
- The ticks, label fitting, minor ticks, which panels draw an axis and the side are the
  next steps (0022 on), each in `axis()`.
