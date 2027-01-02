# 0059: Plots without rows, levels without rows, and names that aren't

- Status: **implemented**, 1 January 2027 (after 0.13; the roadmap's "nothing silent").
- Changes: `names.py`, `code.py` (`recorded`), `data.py` (`declared`, `in_order`),
  `facets.py` (`build_grid`), `left_out.py`, `plot.py` (`_nothing`), `describe.py`,
  `figure.py`, `core/view.ts`; `tests/test_clear_start.py`, `js/test/tooltip.mjs`.

## Context

A query that found nothing gave a blank plot, no panel at all with `wrap=`, or for some marks
an error from deep inside. A level that an enum declares and the data hasn't went missing
without a word. `x=df["dose"]`, as other packages take it, failed with "cannot convert Python
type 'str' to Float64".

## Decision

- **No rows is not an error.** A dashboard's filter may rightly find nothing. One empty panel,
  whatever the facets, with "No rows to show"; the same when every row is left out (0057).
- **Levels without rows get a note, not a panel.** An enum of fifty countries would fill the
  page with blanks. `empty="levels"` draws them: ggplot2's `drop=FALSE`, which 0049 left for
  an option of its own. It counts what the type declares and what `order()` lists.
- **No note for levels only `order()` lists**: 0049 makes listing a whole domain the normal
  way to order, and warns of likely mistakes.
- **The note isn't in saved images**: nothing drawn is wrong without it. The description has it.
- **Names are checked where the call is made**, for every mark, before anything reads the
  data. Series and expressions aren't accepted instead: a name also titles the axis, links
  plots and is found in a database, which a loose column can't be.

## Known limits

- A pandas table that was filtered still declares the levels filtered out, and has the note;
  pandas can't tell these from levels that should be there.
- Levels without rows on an axis or in a legend are left out without a note.
