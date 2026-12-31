# 0040: Binned colours around a midpoint

- Status: **implemented**, 31 December 2026 (after 0.12).
- Changes: `src/anytrellis/styling.py` (`NumberScale.center`, `breaks`, `positions`,
  `_around`), `plot.py` (`colormap(midpoint=)`); `tests/test_colors.py`;
  `docs/user/how-to/colours.md`.

## Context

`colormap(scale="binned", midpoint=0)` took the midpoint and ignored it: the colours were
spread evenly over the bins. With `"RdBu_r"`, deviations from -1.7 to 1.4 and one outlier at
9, a value of +1 was light blue, the colour of a value below zero.

## Decision

- **A midpoint given centres a binned scale**, as it does a diverging one: the colormap's
  middle at it, both sides equally deep, `"RdBu_r"` by default.
- **Only when given.** Most binned scales are sequential, so there is no default of 0, and a
  diverging colormap by itself centres nothing (nor does it on a linear scale): guessing
  from the colormap or from the data's signs would change a plot's colours with its data.
- **Steps start from the midpoint**, of round width, so every bin is on one side of it.
- **Limits keep their edges** (0039). A bin that then has the midpoint inside takes the
  middle colour: it holds values of both sides.
- **`midpoint="auto"`** takes it away, since `colormap()` keeps what it isn't given.

## Known limits

- A linear or quantile scale ignores `midpoint=`, so that `colormap()` calls may come in any
  order.
