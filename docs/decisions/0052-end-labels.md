# 0052: Labels at a panel's edge are pulled inward

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request).
- Changes: `drawing.ts` (`drawXAxis`), `figure.py` (`_x_axis`), `LABEL_ROOM` in both;
  `tests/test_end_labels.py`, `js/test/layout.mjs` (the `edge-labels` page).

## Context

Panels side by side are 8 px apart. An x label near a panel's right edge, centred on its
tick, would run into the next panel's first ("AprMar"), so it was left out: a row of panels
from 0 to 100 showed 100 in the last one only, and a tick without a label in the others.

## Decision

- **Pulled inward first**, as labels at the left edge and at the plot's right edge were; left
  out only if it then meets the label before it. Over 324 layouts (numbers and dates, 2 to 5
  panels, three widths, gaps and the range padded or not) every panel has the same labels in
  312, where it was 178.
- **No option** (`axis(ends="inside")` was proposed): nothing speaks for the label left out,
  and a setting would have to be found first.
- **The tick stays where its value is**; only the text moves, and never so far that the tick
  is more than 6 px past its end.
- **6 px of room** at the edge (`LABEL_ROOM`, was 4), the least between two labels of one
  axis, so labels stay apart with `panel_gap=0` too.
- **Labels of `period=True` aren't moved**: each stands in the middle of its period, and
  moved it could stand under another.

## Known limits

- The last panel of a row has its end label up to 12 px further right than the others, past
  its edge, where there is room.
