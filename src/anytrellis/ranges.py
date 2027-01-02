"""Number columns as facets: split into ranges, a panel each (``cut``).

A panel per value suits a few values (4, 6 and 8 cylinders) and names written as numbers
(lot 1 to 300). A quantity (a weight) has nearly as many values as rows, so a plot splits it
into ranges by itself (``is_quantity``) and says so; ``cut()`` says which ranges.

The ranges are a column more of each table that has the numbers (``Table.cut``), which a
database computes too, so that pages, filters and summaries go by it as by any category.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from anytrellis.data import MISSING_LABEL, Column, Table, number_label

RANGES = 4
"""How many ranges a column is split into, if not said."""
FEW_VALUES = 12
"""A column of so many different values or fewer has a panel for each."""
ROWS_PER_VALUE = 10
"""Whole numbers with so many rows per value are taken for names (a lot, a year)."""


@dataclass(frozen=True)
class Cut:
    """What ``cut()`` returns: a number column and how to split it."""

    column: str
    into: int | tuple[float, ...] = RANGES


def cut(column: str, into: int | Sequence[float] = RANGES) -> Cut:
    """Split a number column into ranges, a panel each: for ``wrap=``, ``row=``, ``col=`` and
    ``page=``.

    ```python
    at.Trellis(cars, wrap=at.cut("horsepower"))             # 4 ranges, about as many rows each
    at.Trellis(cars, wrap=at.cut("horsepower", 6))          # 6 of them
    at.Trellis(cars, wrap=at.cut("horsepower", [100, 150])) # under 100, 100 to 149, 150 or more
    ```

    Each range starts at its first number and stops before the next range's. Rows without a
    number have a panel of their own, ``(missing)``.

    Args:
        column: The number column.
        into: How many ranges, of about as many rows each, between round numbers; or the
            numbers to split at, in order. Equal values are never parted, so a column with
            one value in most of its rows may give fewer ranges.
    """
    if not isinstance(column, str):
        raise TypeError(f"cut() takes a column's name, got {type(column).__name__}")
    if isinstance(into, int | np.integer) and not isinstance(into, bool):
        if into < 2:
            raise ValueError(f"cut({column!r}, {into}): give at least 2 ranges")
        return Cut(column, int(into))
    what = f"cut({column!r}, {into!r})"
    if isinstance(into, str | bool | float) or not hasattr(into, "__iter__"):
        raise TypeError(f"{what}: give how many ranges, or a list of numbers to split at")
    try:
        at = tuple(float(v) for v in into)
    except (TypeError, ValueError):
        raise TypeError(f"{what}: the places to split at are numbers") from None
    if not at:
        raise ValueError(f"{what}: give at least one number to split at")
    if not all(map(math.isfinite, at)) or any(b <= a for a, b in itertools.pairwise(at)):
        raise ValueError(f"{what}: give finite numbers to split at, each higher than the last")
    return Cut(column, tuple(int(v) if v.is_integer() else v for v in at))


@dataclass(frozen=True)
class Ranges:
    """A number column's ranges, found in the data."""

    source: str
    breaks: tuple[float, ...]
    """Where each range but the first starts."""
    labels: tuple[str, ...]
    values: int = 0
    """How many different values it has, when the plot chose to split it (0: ``cut()``)."""

    @property
    def name(self) -> str:
        """The name of the column of ranges (a table's own are never called so)."""
        return f"__range_of_{self.source}"

    def column(self, read: Column) -> Column:
        """The range of each row, from the numbers as read (text, in a table with a row per
        range: as it is)."""
        levels = (*self.labels, MISSING_LABEL)
        if read.kind == "category":
            texts = np.asarray(read.values, dtype=object)
            more = tuple(v for v in read.levels if v not in levels)
            used = set(read.levels)
            keep = (*(v for v in self.labels if v in used), *more,
                    *((MISSING_LABEL,) if MISSING_LABEL in used else ()))  # fmt: skip
            return Column(self.name, "category", texts, keep)
        v = read.values
        codes = np.searchsorted(np.asarray(self.breaks, dtype=float), v, side="right")
        codes = np.where(np.isnan(v), len(self.labels), codes).astype(np.int64)
        here = np.unique(codes)
        kept = tuple(levels[i] for i in here)
        return Column(self.name, "category", np.array(levels, dtype=object)[codes], kept,
                      np.searchsorted(here, codes).astype(np.int64))  # fmt: skip

    def expr(self, table: Table) -> Any:
        """The range of each row, for a lazy table's query (none: a row without a number)."""
        import narwhals as nw

        c = nw.col(self.source)
        dtype = table.dtype(self.source)
        if not dtype.is_numeric():
            return c.cast(nw.String).alias(self.name)
        out = nw.lit(self.labels[-1])
        for at, label in reversed(list(zip(self.breaks, self.labels, strict=False))):
            out = nw.when(c < at).then(nw.lit(label)).otherwise(out)
        present = ~c.is_null()
        if dtype.is_float():
            present = present & ~c.is_nan()
        return nw.when(present).then(out).otherwise(nw.lit(None, dtype=nw.String)).alias(self.name)


@dataclass(frozen=True)
class _Counts:
    """A number column's values: how many, how many different, whether all whole, the ends."""

    rows: int
    distinct: int
    whole: bool
    lo: float
    hi: float


def _in_memory(table: Table, name: str) -> np.ndarray:
    v = table.numbers(name)
    return v[np.isfinite(v)]


def _counts(table: Table, name: str) -> _Counts:
    """The finite values of a column, counted (a lazy table's: in the database)."""
    if table.lazy is not None:
        import narwhals as nw

        from anytrellis.query import _finite

        c = nw.col(name)
        whole = (c == c.round(0)).cast(nw.Int64).min() if not table.dtype(name).is_integer() \
            else nw.lit(1).max()  # fmt: skip
        try:
            got = table.lazy.filter(_finite(table, name)).select(
                nw.len().alias("rows"), c.n_unique().alias("distinct"), whole.alias("whole"),
                c.min().alias("lo"), c.max().alias("hi")).collect()  # fmt: skip
            rows = int(got["rows"][0])
            if not rows:
                return _Counts(0, 0, True, math.nan, math.nan)
            return _Counts(rows, int(got["distinct"][0]), bool(got["whole"][0]),
                           float(got["lo"][0]), float(got["hi"][0]))  # fmt: skip
        except Exception:
            pass
    v = _in_memory(table, name)
    if not len(v):
        return _Counts(0, 0, True, math.nan, math.nan)
    return _Counts(len(v), len(np.unique(v)), bool((v == np.round(v)).all()),
                   float(v.min()), float(v.max()))  # fmt: skip


def _quantiles(table: Table, name: str, parts: int) -> list[float]:
    """The values that part the rows into ``parts`` of as many each."""
    at = [i / parts for i in range(1, parts)]
    if table.lazy is not None:
        import narwhals as nw

        from anytrellis.query import _finite

        c = nw.col(name)
        try:
            got = table.lazy.filter(_finite(table, name)).select(
                *(c.quantile(q, interpolation="linear").alias(f"q{i}") for i, q in enumerate(at))
            ).collect()  # fmt: skip
            return [float(got[f"q{i}"][0]) for i in range(len(at))]
        except Exception:
            pass
    return [float(q) for q in np.quantile(_in_memory(table, name), at)]


def is_quantity(rows: int, distinct: int, whole: bool) -> bool:
    """Whether a number column's values are amounts, to split into ranges, rather than names
    or steps, a panel each: more than a few of them, and not whole numbers that many rows
    share."""
    return distinct > FEW_VALUES and (not whole or rows < ROWS_PER_VALUE * distinct)


def rounded(at: Sequence[float], lo: float, hi: float, whole: bool) -> tuple[float, ...]:
    """Places to split at, moved to round numbers: each by a tenth of the narrower range
    beside it at most, so the ranges keep about as many rows."""
    at = sorted({float(math.ceil(v)) if whole else v for v in at if v > lo})
    ends = [lo, *at, hi]
    out: list[float] = []
    for i, v in enumerate(at, start=1):
        gap = min((g for g in (v - ends[i - 1], ends[i + 1] - v) if g > 0), default=0.0)
        out.append(_round_near(v, gap / 10, whole))
    return tuple(sorted({v for v in out if lo < v <= hi}))


def _round_near(v: float, most: float, whole: bool) -> float:
    """The roundest number at most ``most`` from ``v``."""
    if most <= 0:
        return v
    power = math.floor(math.log10(most)) + 2
    for k in range(power, power - 4, -1):
        for m in (5, 2, 1):
            if whole and k < 0:
                return v
            step = m * 10.0**k
            near = round(v / step) * step
            if abs(near - v) <= most:
                return float(f"{near:.12g}")
    return v


def range_labels(breaks: Sequence[float], whole: bool) -> tuple[str, ...]:
    """Each range's name: ``under 75``, ``75 to 94``, ``95 or more`` (whole numbers: up to
    the last one in it; others: up to the next range's start, which is not in it)."""
    if not breaks:
        return ("all",)
    whole = whole and all(float(b).is_integer() for b in breaks)
    say = lambda v: number_label(float(v))  # noqa: E731
    out = [f"under {say(breaks[0])}"]
    for a, b in itertools.pairwise(breaks):
        last = b - 1 if whole else b
        out.append(say(a) if last == a else f"{say(a)} to {say(last)}")
    return (*out, f"{say(breaks[-1])} or more")


def find_ranges(table: Table, name: str, given: Cut | None, times: int = 1) -> Ranges | None:
    """The ranges of number column ``name``: as ``given`` says, else when it holds amounts
    (None: a panel per value). ``times``: how often each row is repeated (``repeat=``)."""
    if given is not None and not isinstance(given.into, int):
        breaks = tuple(float(v) for v in given.into)
        return Ranges(name, breaks, range_labels(breaks, _counts(table, name).whole))
    counts = _counts(table, name)
    if given is None and not is_quantity(counts.rows // times, counts.distinct, counts.whole):
        return None
    into = RANGES if given is None else given.into
    assert isinstance(into, int)
    breaks = () if not counts.rows else \
        rounded(_quantiles(table, name, into), counts.lo, counts.hi, counts.whole)  # fmt: skip
    return Ranges(name, breaks, range_labels(breaks, counts.whole),
                  counts.distinct if given is None else 0)  # fmt: skip


def ranges_note(found: Mapping[str, Ranges], label: Any) -> dict[str, str] | None:
    """What the header says of the columns the plot split by itself (``short``), and the
    whole of it (``text``)."""
    own = [r for r in found.values() if r.values]
    if not own:
        return None
    short = ", ".join(f"{len(r.labels)} ranges of {label(r.source)}" for r in own)
    text = " ".join(
        f"{label(r.source)} has {r.values:,} different values, so its panels are ranges. In "
        f"Python, cut({r.source!r}, 6) makes 6 of them, cut({r.source!r}, [...]) splits at your "
        f"numbers, and as_category({r.source!r}) gives each value a panel."
        for r in own
    )
    return {"short": short, "text": text}
