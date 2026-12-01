# 0026: Tick density in the settings panel, and axis settings shared in a figure

- Status: **implemented**, 1 December 2026 (axis control, step 6 of 6).
- Changes: `src/anytrellis/plot.py` (`_settings`: the "x ticks" and "y ticks" choices;
  `_apply_settings`: `x_spacing`, `y_spacing`; `_look_settings`, `_axis_look`, used by
  `_tick_spec` and `_axis_format`), `compose.py` (`Shared.apply` gives the plots their
  look too; a plot leaving a group has its own again); `tests/test_settings.py`,
  `tests/test_compose.py`; `docs/user/how-to/settings.md`, `figures.md`.

## Context

The axis report (November 2026) kept the settings panel to one new control, tick
density (fewer, auto, more), mapped to `spacing`, the rest staying in code as the design
review advised. It also asked that plots sharing an axis in a figure
(`concat(share_x=True)`) get each other's axis settings, so shared axes look the same:
one range read through two formats or tick steps reads as two.

## Decision

- **Tick density** is a select per axis in the panel's Scales section, on every axis but
  categories' (as many shown as fit) and hidden ones: Fewer (twice the default spacing:
  160 px along x, 72 along y), Auto (no `spacing`), More (0.6 of it: 48, 22). A spacing
  of the plot's own stays a choice ("55 px apart"). The code is `axis(spacing=)`, so
  "Copy as Python" and `code()` write it.
- **What is shared** is how an axis reads: its format, `spacing`, `every`, `ticks`,
  `minor`, `labels` with `angle` (one unit: a wrap and another plot's angle don't mix),
  and `period`. Where it goes (`panels`, `side`), its title, `show`, limits and scale are
  not: the range is already shared, the kinds already match, and the rest is each plot's
  layout.
- **A plot's own setting wins**; each one it doesn't give comes from the first plot in
  the figure's order that does. Copying fills in, it never overrides what was written.
- **Python works it out** (`Trellis._axis_look`) when it builds each plot's spec, as it
  does the shared range, so the notebook, a saved page and an image agree. `Shared.apply`
  builds a plot again when its look changed, so a shown plot changed later reaches its
  partners; `code()` writes each plot's own settings alone.

## Known limits

- A plot in two figures takes the settings of the figure it was last shown or saved in,
  as with the shared range.
- Plots not sharing an axis don't share settings; to give several plots the same settings
  without sharing their range, call `axis()` on each.
