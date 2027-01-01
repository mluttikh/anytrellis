# 0054: The data in a page is compressed

- Status: **implemented**, 1 January 2027 (after 0.12). Extends 0014 and 0043.
- Changes: `codec.py` (`packed`), `plot.py` (`_embed_html`, `SPEC_VERSION` 2), `linking.py`
  (`_keys`); `core/transport.ts` (`unpack`, `embeddedSource`), `core/savedlink.ts`,
  `core/versions.ts` (`SPEC_OLDEST`), `standalone.ts`; `tests/test_bundle.py`,
  `js/test/core.test.ts`, `js/test/embed.mjs`.

## Context

A user asked for an image mark, as pages of fine heat maps came near their site's limit of 3
MB: 28 of 64 by 64 tiles were 1.9 MB after the web server's gzip. Most of that was how the
data is stored. Numbers were put in the page as base64, which turns three bytes into four
letters: an 8-byte number that repeats is spelled in different ways, so gzip misses much of
it. Bokeh compresses its arrays before the base64.

## Decision

- **Each buffer is compressed, then made base64**, and so are a saved link's keys. No number
  changes. After gzip, 50,000 points with a number colour go from 2.41 to 1.51 MB, 12 lines
  of 1,460 points from 0.37 to 0.19, and the heat maps above from 1.89 to 1.52.
- **Only where it is smaller**: text in front (`deflate,`) says so. Short and random data stay
  as they were.
- **zlib's format, at its usual level.** It has no time or system in it, as gzip's has, so
  the same plot gives the same page on one computer. Higher levels gained nothing.
- **The browser unpacks it** (`DecompressionStream`, in every major browser since May 2023), so
  no library is added. An earlier browser says it is too old in the plot's place; a second,
  uncompressed copy or a setting isn't worth it.
- **The data version is 2**: a page's older code can't read it, and says so. New code reads
  version 1 too, so pages made before still work with a new `standalone.js`.
- **Notebooks are as before**: they get the numbers as bytes, from the same computer as a rule.

## Known limits

- Saving takes longer: 0.3 s more for a million points.
- The spec (titles, tooltip text) isn't compressed, only the web server's gzip reaches it.
- ~~A tile still has its four corners, and its value in 64 bits.~~ Solved by 0055.
