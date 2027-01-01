"""The rows a plot can't draw: how many, and why.

A row is drawn at its columns on the axes. One whose number or time there is missing or
infinite, or has no place on the axis's scale (0 on a log axis), is left out of the layer;
so is a point whose size column has no value. Categories are never left out: a missing one
is the category ``(missing)``, on an axis and as a panel. Rows outside an axis's range
(``limits=``, a zoom) are drawn, out of view.

Each row counts once, at the first of its columns that leaves it out. A lazy table read a
page at a time (``load="pages"``) is counted by its database, in one query.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from anytrellis.data import Table

MISSING, INFINITE = "missing", "infinite"
OFF = {"log": "0 or less", "sqrt": "below 0"}
"""Each scale with values it has no place for (``transforms.DOMAIN``): which."""
AXES = {"log": "a log axis", "sqrt": "a square-root axis"}

Check = tuple[str, str]
"""A column a row is drawn by, and its axis's scale ("" : any number)."""


@dataclass(frozen=True)
class LeftOut:
    """A table's rows left out of its layers."""

    name: str
    """The layer whose table it is; "" for the plot's own data."""
    total: int
    """The table's rows."""
    rows: int
    """Those left out of a layer at least."""
    partly: bool
    """Whether some of them are drawn by another layer, or in another panel."""
    reasons: tuple[tuple[str, str, str, int], ...]
    """(column, reason, scale, rows), each row once."""


def left_out(name: str, table: Table, layers: Sequence[Sequence[Check]],
             lazily: bool = False) -> LeftOut | None:  # fmt: skip
    """The rows of ``table`` left out of ``layers`` (each layer's columns), or None: none
    is. ``lazily``: counted in its database."""
    wanted = tuple(dict.fromkeys(tuple(dict.fromkeys(
        c for c in checks if c[0] in table and table.kind(c[0]) != "category"))
        for checks in layers))  # fmt: skip
    if not any(wanted):
        return None
    count = _counted if lazily else _looked_at
    total, rows, partly, by = table.memo(("left out", wanted), lambda: count(table, wanted))
    if not rows:
        return None
    reasons = tuple((*key, n) for key, n in by if n)
    return LeftOut(name, total, rows, partly, reasons)


_Counts = tuple[int, int, bool, list[tuple[tuple[str, str, str], int]]]


def _looked_at(table: Table, layers: Sequence[Sequence[Check]]) -> _Counts:
    """Counted in the columns read."""
    n = table.n
    some = np.zeros(n, dtype=bool)
    every = np.ones(n, dtype=bool)
    by: dict[tuple[str, str, str], int] = {}
    for checks in layers:
        out = np.zeros(n, dtype=bool)
        for column, scale in checks:
            v = table.column(column).values
            tests: list[tuple[str, Callable[[], np.ndarray]]] = [
                (MISSING, lambda v=v: np.isnan(v)),
                (INFINITE, lambda v=v: np.isinf(v)),
            ]
            if scale in OFF:
                tests.append((OFF[scale], lambda v=v, s=scale: v <= 0 if s == "log" else v < 0))
            for reason, test in tests:
                mask = test()
                if not mask.any():
                    continue
                key = (column, reason, scale if reason == OFF.get(scale) else "")
                by[key] = by.get(key, 0) + int((mask & ~some).sum())
                some |= mask
                out |= mask
        every &= out
    rows = int(some.sum())
    return n, rows, rows > int((some & every).sum()), list(by.items())


def _counted(table: Table, layers: Sequence[Sequence[Check]]) -> _Counts:
    """Counted by the database, in one query."""
    import narwhals as nw

    seen: Any = None
    outs: list[Any] = []
    keys: list[tuple[str, str, str]] = []
    firsts: list[Any] = []
    for checks in layers:
        out: Any = None
        for column, scale in checks:
            c = nw.col(column)
            floats = table.dtype(column).is_float()
            missing = c.is_null() | c.is_nan().fill_null(False) if floats else c.is_null()
            tests = [(MISSING, missing)]
            if floats:
                tests.append((INFINITE, (~missing & ~c.is_finite()).fill_null(False)))
            if scale in OFF:
                below = c <= 0 if scale == "log" else c < 0
                tests.append((OFF[scale], (~missing & below).fill_null(False)))
            for reason, test in tests:
                keys.append((column, reason, scale if reason == OFF.get(scale) else ""))
                firsts.append(test if seen is None else test & ~seen)
                seen = test if seen is None else seen | test
                out = test if out is None else out | test
        outs.append(out)
    every = None
    for out in outs:
        if out is None:  # a layer of categories draws every row
            every = None
            break
        every = out if every is None else every & out

    def total(mask: Any) -> Any:
        return nw.when(mask).then(1).otherwise(0).sum()

    row = table.lazy.select(
        nw.len().alias("n"),
        total(seen).alias("some"),
        *([] if every is None else [total(every).alias("every")]),
        *(total(m).alias(f"r{i}") for i, m in enumerate(firsts)),
    ).collect()
    of = {name: int(row[name][0] or 0) for name in row.columns}
    by: dict[tuple[str, str, str], int] = {}
    for i, key in enumerate(keys):
        by[key] = by.get(key, 0) + of[f"r{i}"]
    return of["n"], of["some"], of["some"] > of.get("every", 0), list(by.items())


def counts(found: Sequence[LeftOut]) -> dict[tuple[str, str], int]:
    """(column, reason) to rows, over every table."""
    out: dict[tuple[str, str], int] = {}
    for f in found:
        for column, reason, _, n in f.reasons:
            out[column, reason] = out.get((column, reason), 0) + n
    return out


def headline(found: Sequence[LeftOut], what: str = "row") -> str:
    """``211 rows not shown``: for the plot's header."""
    n = sum(f.rows for f in found)
    how = "not fully shown" if any(f.partly for f in found) else "not shown"
    return f"{n:,} {what}{'' if n == 1 else 's'} {how}"


def sentence(found: Sequence[LeftOut], label: Callable[[str], str], what: str = "row") -> str:
    """``211 of 400 rows not shown: y is 0 or less on a log axis (189), x is missing (22)``."""
    parts = []
    for f in found:
        why = []
        for column, reason, scale, n in f.reasons:
            on = f" on {AXES[scale]}" if scale else ""
            why.append(f"{label(column)} is {reason}{on} ({n:,})")
        how = "not fully shown" if f.partly else "not shown"
        where = f" in {f.name}" if f.name else ""
        each = what if f.total == 1 else f"{what}s"
        parts.append(f"{f.rows:,} of {f.total:,} {each} {how}{where}: {', '.join(why)}")
    return "; ".join(parts)


NO_ROWS = "No rows to show"
"""In the panel area of a plot without a row to draw (also describe.py)."""


def absent_levels(absent: Mapping[str, tuple[Sequence[str], int]],
                  label: Callable[[str], str]) -> dict[str, str]:  # fmt: skip
    """The facet levels without rows, each column's with how many it has: for the header
    (``short``) and the whole of it (``text``)."""
    gone, total = sum(len(v) for v, _ in absent.values()), sum(n for _, n in absent.values())
    parts = []
    for column, (names, _) in absent.items():
        more = f" and {len(names) - 5:,} more" if len(names) > 5 else ""
        parts.append(f"{label(column)}: {', '.join(names[:5])}{more}")
    return {"short": f"{gone:,} of {total:,} levels {'has' if gone == 1 else 'have'} no rows",
            "text": f"No rows, so no panel, for {'; '.join(parts)}. In Python, "
                    "empty='levels' draws a panel for each."}  # fmt: skip


def spec(found: Sequence[LeftOut], label: Callable[[str], str],
         what: str = "row") -> Mapping[str, str] | None:  # fmt: skip
    """For the browser and images: what the header says, and the whole of it."""
    if not found:
        return None
    return {"short": headline(found, what), "text": sentence(found, label, what)}
