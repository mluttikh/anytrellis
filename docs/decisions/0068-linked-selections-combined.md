# 0068: Linked plots can combine their selections

- Status: **implemented**, 2 January 2027 (after 0.13).
- Changes: `linking.py` (`Link.combine`, `_chosen` per plot, `_show_in`, `_picked`, `_state`),
  `plot.py` (`_selected_mask`, `_selected_rows_query`, `_linked_state`), `widget.py` (`_linked` in
  place of `_live`, the `combine` message), `figure.py`; `savedlink.ts` (`LinkGroup`,
  `combinedText`), `selection.ts` (`inBoth`), `view.ts` (`computeSelection`, the select chip);
  `tests/test_linking_combine.py`, `js/test/savedlink.mjs`.

## Context

A selection in one linked plot took the other plot's away, so "3000 to 4000 pounds and 80 to 120
horsepower" could not be asked with the mouse. Other tools are divided: Vega-Lite, Crosstalk and
SAS/IML replace by default, HoloViews, Qlik and Looker combine. Wills (Handbook of Data
Visualization, chapter 9) gives the reason: views that remember each selection suit "which objects
satisfy this description?", and those that don't suit looking for what is unusual.

## Decision

- **Both, and the reader can switch.** `combine="all"` sets how a link starts; a button in the
  header of a plot with a selection, and `Link.combine`, change it. Which one is right depends on
  the question, not on the plot.
- **Replacing stays the default**, though breaking changes were allowed. Clicking a country here
  and another there, to look around, would otherwise find nothing.
- **All, never any.** "All of these" is understood; a mix of and and or is where people go wrong
  (Young and Shneiderman, 1993). `combine=` is a word, not a flag, so `"any"` has a place if it is
  ever needed. Within a plot, Shift+click still adds marks.
- **A plot is sent what the other plots select, in all of them**, and narrows that by its own brush
  itself. The same rule serves one selection and several. The plot brushed doesn't wait for
  Python, and is sent nothing while its brush moves.
- **With `on=`, keys are combined, not rows.** A country that had many children in one year and long
  lives in another is in both selections. The header counts what is combined ("3 values of
  country"), never marks, which would hide that.
- **Every selection stays to be seen**, and an empty result is said ("0 rows in both selections").
  Esc and a click clear only the plot's own; in a plot without one they do nothing, so a stray
  click doesn't undo several selections. "Clear all" does.
- **From combined to not, the selection made last stays.**

## Considered

- Shift+drag to combine: it zooms here, and elsewhere Shift adds, the opposite.
- A third shade for marks in this plot's brush but not in another's: more to explain; the brush
  drawn already shows it.
- A colour per selection: clashes with `color=`, and `compare()` compares groups.

## Known limits

- Within one plot (`Trellis(link=)`) a brush in another panel replaces the first, unless its own
  `combine="all"` is set (0069).
- A line's piece belongs to the rows at both ends. In the plot that was brushed it can stand out
  when one end is in its own brush and the other end in the other plots' selections.
