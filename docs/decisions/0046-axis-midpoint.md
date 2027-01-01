# 0046: A value in the middle of an axis: `axis(midpoint=)`

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request).
- Changes: `scales.py` (`_padded`), `axes.py` (`check_midpoint`, `check_midpoint_kind`),
  `plot.py` (`axis`, `_check_midpoint`, `_limited`), `js/src/core/fit.ts`, `view.ts`
  (`fitGroups`); `tests/test_midpoint.py`, `js/test/minspan.mjs`;
  `docs/user/how-to/scales.md`.

## Context

A package drawing coefficients in a grid computed `limits=(-m, m)` from all of them. When
its caller then shared y by row, every row kept the limits of the largest. Only the plot
knows which panels share a range, so the package kept a `share_y=` argument of its own.

## Decision

- **`midpoint=`, as `colormap(midpoint=)`**: one word for one idea. `symmetric=True` was
  proposed, with `symmetric=1.0` for another value; but `True == 1` in Python, so "about 0"
  and "about 1" would be a type apart. `True` is refused, with the call to write instead.
- **Each sharing group's own**, computed with its range: the farthest value from the
  midpoint, and the usual room, to both sides.
- **In the axis's units**, so a log axis is centred in decades: ratios about 1.
- **A limit given is mirrored**, since one end and the middle make the other; two decide,
  as they do over the data. With one, `min_span` has nothing left to widen.
- **Bars reach no further than their base and value**, but the range does: the empty half
  says that nothing lies on that side.
- **Fitting y in the browser keeps it; zooming and panning by hand don't**, as `min_span`
  (0045).
- **Refused** on sqrt axes (nothing below 0), categories and horizon plots, whose bands have
  an origin of their own.

## Known limits

- Plots that share a range in a figure have it centred only if each has the same midpoint.
- The settings panel doesn't offer it. It keeps it, and `code()` writes it.
