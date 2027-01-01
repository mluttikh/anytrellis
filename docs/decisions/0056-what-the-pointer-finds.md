# 0056: A point or a line before the area it is in

- Status: **implemented**, 1 January 2027 (after 0.13). Found by the maintainer in the docs.
- Changes: `core/scene.ts` (`pick`), `core/view.ts` (`hover`, `clickSelect`, `stepMark`,
  `skipped`); `js/test/core.test.ts`, `js/test/tooltip.mjs`.

## Context

The tooltip went to the mark nearest the pointer. Inside a band, a bar or a tile that
distance is 0, and from a point it is never quite 0. So points with a fitted band, on bars or
on a heat map couldn't be hovered or clicked, whichever was drawn first: 1 of 27 in the
documentation's own plot.

## Decision

- **Inside a filled mark, a point or a line the pointer is on comes first**: on it, or
  within 3 px of its edge. Elsewhere inside, the filled mark answers, so a band's interval
  and a tile's value stay easy to read among points and contour lines. Not the usual 10 px:
  a few dozen points would leave nothing of a box or a tile.
- **The order of the layers doesn't matter, unless the filled mark is solid**: what a solid
  one covers can't be seen, so it isn't found. Solid: its opacity times its colour's alpha.
- **The pointer in a point: the point**, not a line passing closer by. Where the point is one
  of the line's own, the one on top, as before: a coloured line lists every series.
- **Outside filled marks the nearest within 10 px**, as before.
- **Marks hidden by showing one legend entry alone are passed over**; the nearest mark being
  hidden gave no tooltip at all.
- **The arrow keys show the mark they step to**, not what the pointer would find there, so
  each mark is reached, covered ones too.

## Known limits

- A line is found within 10 px of its data points, not along its whole length, as before.
