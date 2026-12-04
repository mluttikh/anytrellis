# 0037: Colours side by side in a band

- Status: **implemented**, 4 December 2026 (after 0.11: step 3 of 4).
- Changes: `src/anytrellis/plot.py` (`points(position=)`, `_dodge_slot`, `DODGE_WIDTH`,
  the spec's `slot`), `figure.py` (`_swarm_marks`), `js/src/core/view.ts`
  (`layOutSwarms`), `types.ts` (`slot`); `tests/test_swarm.py`, `js/test/channels.mjs`,
  `js/test/pages.py`; `docs/user/how-to/distributions.md`, the cheat sheet, the
  ggplot2/seaborn page, the gallery.

## Context

0033 listed "no dodge by colour within a band" as a limit. With `color=` a second
category, a swarm (or a jittered strip) mixes the colours in one cloud, so comparing them
means reading colour, not position. seaborn's `swarmplot(dodge=True)`/`stripplot(dodge=True)`
and ggbeeswarm's `dodge.width` give each colour its own place. Points over dodged boxes
need the same, or they sit between the boxes.

## Decision

- **`points(position="dodge")`**, the word boxes, violins, error bars and bars already use
  for it (default `"identity"`: as before). Each level of the colour column has a slot,
  0.8 of the band split evenly, in the legend's order; a point moves to its colour's slot
  in Python, before jitter. The slots are those of a dodged `box()`, `violin()` or
  `errorbar()` of the same column at their default `width=0.8`, so points over boxes sit
  over their own box.
- **Within the slot**: `jitter=` is a fraction of the slot, not the band; a swarm reaches
  0.45 of the slot, as it reaches 0.45 of an undodged band. The spec's layer carries
  `slot` (a share of the band) for the browser and `figure.py` to lay swarms out with; the
  swarm already lays out each distinct centre on its own, so the slots' centres split it
  with no other change.
- **Every level keeps its slot** in every band, present or not, so a colour is always in
  the same place (as dodged boxes are).
- **Refused** without categories on an axis or with `color=` not a category column (no
  slots to give). Coloured by the band's own column, there is one colour a band: the
  points stay in its middle. A summary's own points (outliers, error bars' means) are
  placed by their summary and not moved again.

## Known limits

- The slots fill 0.8 of the band; dodged boxes with another `width=` don't line up with
  them (no `width=` on points).
- A missing colour's points stay at the band's middle, between the slots.
