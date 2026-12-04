# 0036: Intervals at several levels

- Status: **implemented**, 4 December 2026 (after 0.11: step 2 of 4).
- Changes: `src/anytrellis/stats.py` (`errorbar_parts`, `_errorbar_given`,
  `_errorbar_parts`, `interval_widths`, `INNER_WIDTH`), `plot.py` (`errorbar(level=,
  ymin=/ymax=/xmin=/xmax=` lists, `cap=None`), `describe.py`; `tests/test_trellis.py`,
  `tests/test_page_summaries.py`; `docs/user/how-to/distributions.md`, the cheat sheet,
  the gallery.

## Context

An error bar shows one interval. ggdist's point-interval (and Bayesian plots generally)
shows two or more at once: a thick 66% interval over a thin 95% one, so a reader sees both
where the mean probably is and how far it might be. Users with intervals they computed
(a model's quantiles) want the same from their columns.

## Decision

- **`level=` takes several levels** with `extent="ci"`: `level=(0.66, 0.95)`. Each level
  is one interval around the same mean, computed as the single one is (Student's t), in
  memory and from a database page (the database's counts, means and standard deviations
  serve every level). Their order doesn't matter: they are drawn by width. Other extents
  have one interval and refuse several levels.
- **Given ends take lists**: `ymin=["lo50", "lo95"], ymax=["hi50", "hi95"]` (or `xmin=`
  and `xmax=`), paired in order, from the narrowest to the widest. A row is drawn when its
  widest interval has both ends; a narrower one with an end missing is left out of that
  row.
- **Thickness, not colour or opacity, tells them apart.** The widest interval is
  `linewidth` wide, the narrowest 2.5 times that, those between in between. Each is a line
  part of its own (the widest first, under the others), so no renderer draws anything new
  and the width channel (0030) is not needed. The colour stays the group's.
- **Caps**: `cap=` now defaults to 0.25 for one interval and none for several, as
  point-intervals are drawn. Asked for, only the widest interval has them.
- **Tooltips** list each interval, the narrowest first ("66% CI", "95% CI"; given: each
  pair of columns). All the intervals of a bar are one family: a brush on any of them
  selects the bar's rows.
- **The description** names the levels: "Error bars (66% and 95%) of …".

## Known limits

- No gradient or slab (ggdist's `stat_slab`, `stat_gradientinterval`): a violin or a
  density shows the shape instead.
- `extent="se"`/`"sd"` don't take multiples (±1 and ±2 SE); `level=` with `"ci"` does
  that job.
- Lines have round ends in every renderer, so a bar reaches half its width past its end:
  about 1.9 px for the narrowest interval at the default `linewidth`. ggdist draws butt
  ends; a per-layer line end would have to go into all three renderers and `figure.py`.
- With `size=` smaller than the narrowest interval's width, the point hides in its bar.
