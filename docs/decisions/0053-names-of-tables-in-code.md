# 0053: What a table is called in `code()`

- Status: **implemented**, 1 January 2027 (after 0.12; a user's request). Extends 0010.
- Changes: `code.py` (`Names`, `Named`, `template`, `written`, `literal`), `plot.py`
  (`name_data`, `code`, `rule`), `data.py` (`is_table`, `is_column`);
  `tests/test_name_data.py`; `docs/user/how-to/settings.md`.

## Context

`code()` wrote a table as its notebook name, else `data`. A library's plot function makes its
table itself, so its users got `Trellis(data, ...)` for a table they don't have; two such
tables were both `data`; and where the notebook had another `data`, the code drew the wrong
plot without a word. Of 14 hard cases, the code made the same plot in none and a wrong one in
four. Lux guesses in the same way; teal (R) takes a table with the code that made it; mage
fills a template with the name of the user's variable.

## Decision

- **The maker of a table says how it is made, the reader's names are filled in**:
  `t.name_data(table, "lib.prepare({raw}, x={x})", raw=raw, x=x)`. Blanks are filled when the
  code is written: a table by its name then, other values as Python. In the same 14 cases: the
  same plot in ten, and never a wrong one.
- **Not `Trellis(data_code="...")`**, as was proposed: fixed text can't hold the reader's name,
  and a layer's own table needs code too. Text without blanks is allowed.
- **Not the library's own call** (`lib.profile(scan)`): what is changed by hand afterwards
  could not be written into it.
- **A table without a name has a stand-in that says so**: `data`, `data_2`, ..., one for each,
  none a name the notebook uses, each with a comment above the code. The plot's own table is
  the first.
- **Only tables are called `data`.** Times are written as Python, arrays and columns of up to
  50 values as lists; anything else is `value`, with a comment.
- **A template is checked at once** (one expression, a value for each blank and a blank for
  each value, no blank inside quotes, a table the plot has), and its code never run.
- `name_data` is not itself in the code.

## Known limits

- Nothing checks that the code makes the same table; the docs show how to test it.
- No imports are written, as before.
- The plot keeps the values given, so a source table stays in memory with it.
- A table two layers use is made twice where its code is a call.
- A caller's table that is itself an expression has no name: the code needs it filled in.
