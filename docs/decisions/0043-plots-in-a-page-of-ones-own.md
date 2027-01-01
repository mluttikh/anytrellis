# 0043: Plots in a page of one's own: `embed_html` and `save_bundle`

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request).
- Changes: `src/anytrellis/bundle.py`, `embed_html` on `Trellis`, `Concat` and `Link`;
  `js/src/standalone.ts` (`update`, `watch`, `checkVersion`), `core/versions.ts`,
  `savedlink.ts` (`LinkGroup.remove`), `figurelegend.ts` (`forget`), `widget.css`;
  `tests/test_bundle.py`, `js/test/embed.mjs`; `docs/user/how-to/embed.md`.

## Context

The documentation puts many plots in a page with a private method and a copy of two files
from inside the package. Others want the same. What worked here worked partly because this
site avoided what didn't: it left instant navigation off, since a plot put in a page after
it loaded never started, and it had styles of its own for plots inside Material.

## Decision

- **`embed_html()` is the plot, `save_bundle(folder)` the code.** The method takes no
  setting of the data's form, which stays private. Figures and links have it, as they have
  `to_html`. It is one line, so Markdown takes it as one block of HTML.
- **The code is written, not pointed at.** A site serves files from its own folder, so paths
  inside the package would only be copied; and they can move. A file already the same is not
  written again, or a server watching the folder would build for ever.
- **No formatter for markdown-exec**: `print(plot.embed_html())` is a line, and works
  with anything that runs code. It isn't worth a dependency.
- **A page may change.** `standalone.js` watches it: new plots start as they come near the
  screen, as the first ones do, and plots taken off are destroyed (browsers keep about 16
  WebGL contexts). An element moved is kept; one put back starts afresh, with nothing
  chosen. Loaded twice, the code runs once.
- **The data is in an attribute** (`data-plot`), not in a `<script type="application/json">`
  as before: Material's instant navigation makes each script of a page again without its
  type, so the data ran as code and the plot lost it. A site's search doesn't read
  attributes either. `standalone.js` still reads the earlier form.
- **The code knows its version** (`save_bundle` writes it). Plots from a later anytrellis
  are drawn, with a warning in the console: most are right, but what is new may be missing. Data of
  another `SPEC_VERSION` is refused in the plot's place. The data version alone would not
  do: it only changes when old code can't read the data at all.
- **Material's styles are in `widget.css`**, not each site's.

- **The data in a page is compressed** since 0054, which made the data version 2.

## Known limits

- Only Material for MkDocs and Zensical are looked after; another theme that styles every
  button or table may need a rule or two.
- A figure's and a link's identifiers are new in each build, so their HTML is too.
- A plot put back after it was taken off forgets its zoom and selection.
