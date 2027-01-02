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
UNEVEN = 0.6
"""Whole numbers are taken for amounts when their counts of rows differ by more than this (the
standard deviation over the mean). Names (a lot, a year) have about as many rows each, however
many rows there are; an amount has many near the middle and few at the ends."""
FEW_ROWS = 2
"""With fewer rows per value than this, the counts say nothing: amounts."""
MANY_PANELS = 50
"""Numbers with a panel for each of more values than this are said to be so."""
MOST_RANGES = 200
"""``cut(width=)`` makes no more ranges than this."""


@dataclass(frozen=True)
class Cut:
    """What ``cut()`` returns: a number column and how to split it."""

    column: str
    into: int | tuple[float, ...] = RANGES
    width: float | None = None


def cut(column: str, into: int | Sequence[float] | None = None, *,
        width: float | None = None) -> Cut:  # fmt: skip
    """Split a number column into ranges, a panel each: for ``wrap=``, ``row=``, ``col=`` and
    ``page=``.

    ```python
    at.Trellis(cars, wrap=at.cut("horsepower"))             # 4 ranges, about as many rows each
    at.Trellis(cars, wrap=at.cut("horsepower", 6))          # 6 of them
    at.Trellis(cars, wrap=at.cut("horsepower", [100, 150])) # under 100, 100 to 149, 150 or more
    at.Trellis(cars, wrap=at.cut("horsepower", width=50))   # 0 to 49, 50 to 99, ...
    ```

    Each range starts at its first number and stops before the next range's. Rows without a
    number have a panel of their own, ``(missing)``.

    Args:
        column: The number column.
        into: How many ranges, of about as many rows each, between round numbers (4 if not
            given); or the numbers to split at, in order. A value with more rows than a range
            would have (the days with 0 rain) is a range of its own. Equal values are never
            parted, so a column with few different values may give fewer ranges.
        width: How wide each range is, in place of ``into``. They start at multiples of it,
            so plots of different data have the same ranges; those without rows have no panel.
    """
    if not isinstance(column, str):
        raise TypeError(f"cut() takes a column's name, got {type(column).__name__}")
    if width is not None:
        if into is not None:
            raise ValueError(f"cut({column!r}): give how to split it or width=, not both")
        if isinstance(width, bool) or not isinstance(width, int | float | np.number):
            raise TypeError(f"cut({column!r}, width={width!r}): the width is a number")
        if not (math.isfinite(width) and width > 0):
            raise ValueError(f"cut({column!r}, width={width!r}): give a finite width above 0")
        return Cut(column, width=int(width) if float(width).is_integer() else float(width))
    if into is None:
        return Cut(column)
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


def labelled(name: str, labels: tuple[str, ...], read: Column,
             codes: np.ndarray | None) -> Column:  # fmt: skip
    """A category column of ``labels``, those with rows its levels: each row's by its place
    among them (``codes``; one past the last: missing), or as the text read."""
    levels = (*labels, MISSING_LABEL)
    if codes is None:
        texts = np.asarray(read.values, dtype=object)
        more = tuple(v for v in read.levels if v not in levels)
        used = set(read.levels)
        keep = (*(v for v in labels if v in used), *more,
                *((MISSING_LABEL,) if MISSING_LABEL in used else ()))  # fmt: skip
        return Column(name, "category", texts, keep)
    here = np.unique(codes)
    kept = tuple(levels[i] for i in here)
    return Column(name, "category", np.array(levels, dtype=object)[codes], kept,
                  np.searchsorted(here, codes).astype(np.int64))  # fmt: skip


@dataclass(frozen=True)
class Ranges:
    """A number column's ranges, found in the data."""

    source: str
    breaks: tuple[float, ...]
    """Where each range but the first starts. The same number twice: a range of that number
    alone, and then one of the numbers after it."""
    labels: tuple[str, ...]
    values: int = 0
    """How many different values it has, when the plot chose to split it (0: ``cut()``)."""
    outside: tuple[str, ...] = ()
    """The ranges that none of the numbers it was found in is in: below the lowest, say. Only
    a layer's own table can have rows there."""

    @property
    def expected(self) -> tuple[str, ...]:
        """The ranges that the numbers reach, in order."""
        return tuple(v for v in self.labels if v not in self.outside)

    @property
    def name(self) -> str:
        """The name of the column of ranges (a table's own are never called so)."""
        return f"__range_of_{self.source}"

    @property
    def _after(self) -> list[bool]:
        """Whether each range starts after its number, not at it."""
        return [i > 0 and b == self.breaks[i - 1] for i, b in enumerate(self.breaks)]

    def column(self, read: Column) -> Column:
        """The range of each row, from the numbers as read (text, in a table with a row per
        range: as it is)."""
        if read.kind == "category":
            return labelled(self.name, self.labels, read, None)
        v = read.values
        starts = np.asarray(self.breaks, dtype=float)
        starts = np.where(self._after, np.nextafter(starts, np.inf), starts)
        codes = np.searchsorted(starts, v, side="right")
        codes = np.where(np.isnan(v), len(self.labels), codes).astype(np.int64)
        return labelled(self.name, self.labels, read, codes)

    def expr(self, table: Table) -> Any:
        """The range of each row, for a lazy table's query (none: a row without a number)."""
        import narwhals as nw

        c = nw.col(self.source)
        dtype = table.dtype(self.source)
        if not dtype.is_numeric():
            return c.cast(nw.String).alias(self.name)
        out = nw.lit(self.labels[-1])
        each = zip(self.breaks, self._after, self.labels, strict=False)
        for at, after, label in reversed(list(each)):
            out = nw.when(c <= at if after else c < at).then(nw.lit(label)).otherwise(out)
        present = ~c.is_null()
        if dtype.is_float():
            present = present & ~c.is_nan()
        return nw.when(present).then(out).otherwise(nw.lit(None, dtype=nw.String)).alias(self.name)


@dataclass(frozen=True)
class _Counts:
    """A number column's values: how many, how many different, whether all whole, the ends,
    and how many rows each has: the standard deviation over the mean, and the most."""

    rows: int = 0
    distinct: int = 0
    whole: bool = True
    lo: float = math.nan
    hi: float = math.nan
    spread: float = 0.0
    most: int = 0


def _in_memory(table: Table, name: str) -> np.ndarray:
    v = table.numbers(name)
    return v[np.isfinite(v)]


def _by_value(table: Table, name: str) -> Any:
    """A query of a lazy table's finite values (``v``) and how many rows have each (``n``)."""
    import narwhals as nw

    from anytrellis.query import _finite

    return table.lazy.filter(_finite(table, name)).select(nw.col(name).alias("v")) \
        .group_by("v").agg(nw.len().alias("n"))  # fmt: skip


def _counts(table: Table, name: str) -> _Counts:
    """The finite values of a column, counted (a lazy table's: in the database)."""
    if table.lazy is not None:
        import narwhals as nw

        v, n = nw.col("v"), nw.col("n")
        whole = (v == v.round(0)).cast(nw.Int64).min() if not table.dtype(name).is_integer() \
            else nw.lit(1).max()  # fmt: skip
        try:
            got = _by_value(table, name).select(
                n.sum().alias("rows"), nw.len().alias("distinct"), whole.alias("whole"),
                v.min().alias("lo"), v.max().alias("hi"), n.std(ddof=0).alias("sd"),
                n.max().alias("most")).collect()  # fmt: skip
            distinct = int(got["distinct"][0])
            if not distinct:
                return _Counts()
            rows = int(got["rows"][0])
            return _Counts(rows, distinct, bool(got["whole"][0]), float(got["lo"][0]),
                           float(got["hi"][0]), float(got["sd"][0]) * distinct / rows,
                           int(got["most"][0]))  # fmt: skip
        except Exception:
            pass
    v = _in_memory(table, name)
    if not len(v):
        return _Counts()
    _, n = np.unique(v, return_counts=True)
    return _Counts(len(v), len(n), bool((v == np.round(v)).all()), float(v.min()),
                   float(v.max()), float(n.std() / n.mean()), int(n.max()))  # fmt: skip


def _frequent(table: Table, name: str, above: float) -> list[float]:
    """The values that more than ``above`` rows have, those with the most rows first."""
    if table.lazy is not None:
        import narwhals as nw

        try:
            got = _by_value(table, name).filter(nw.col("n") > above).collect()
            pairs = zip(got["v"].to_list(), got["n"].to_list(), strict=True)
            return [float(v) for v, _ in sorted(pairs, key=lambda p: (-p[1], p[0]))]
        except Exception:
            pass
    values, n = np.unique(_in_memory(table, name), return_counts=True)
    return [float(values[i]) for i in np.lexsort((values, -n)) if n[i] > above]


Between = tuple[float, float]
"""The numbers between two, without those."""
ALL: Between = (-math.inf, math.inf)


def _within(table: Table, name: str, between: Between) -> Any:
    """A lazy table's rows with a finite value between two."""
    import narwhals as nw

    from anytrellis.query import _finite

    rows = table.lazy.filter(_finite(table, name))
    for end, keep in zip(between, (nw.col(name).__gt__, nw.col(name).__lt__), strict=True):
        if math.isfinite(end):
            rows = rows.filter(keep(end))
    return rows


def _ends(table: Table, name: str, between: Between) -> tuple[int, float, float]:
    """How many rows have a value between two, the lowest and the highest."""
    if table.lazy is not None:
        import narwhals as nw

        c = nw.col(name)
        try:
            got = (
                _within(table, name, between)
                .select(nw.len().alias("rows"), c.min().alias("lo"), c.max().alias("hi"))
                .collect()
            )
            rows = int(got["rows"][0])
            if not rows:
                return 0, math.nan, math.nan
            return rows, float(got["lo"][0]), float(got["hi"][0])
        except Exception:
            pass
    v = _in_memory(table, name)
    v = v[(v > between[0]) & (v < between[1])]
    return (len(v), float(v.min()), float(v.max())) if len(v) else (0, math.nan, math.nan)


def _quantiles(table: Table, name: str, parts: int, between: Between = ALL) -> list[float]:
    """The values that part the rows with one between two into ``parts`` of as many each."""
    at = [i / parts for i in range(1, parts)]
    if not at:
        return []
    if table.lazy is not None:
        import narwhals as nw

        c = nw.col(name)
        try:
            got = _within(table, name, between).select(
                *(c.quantile(q, interpolation="linear").alias(f"q{i}") for i, q in enumerate(at))
            ).collect()  # fmt: skip
            return [float(got[f"q{i}"][0]) for i in range(len(at))]
        except Exception:
            pass
    v = _in_memory(table, name)
    return [float(q) for q in np.quantile(v[(v > between[0]) & (v < between[1])], at)]


def is_quantity(rows: int, distinct: int, whole: bool, spread: float) -> bool:
    """Whether a number column's values are amounts, to split into ranges, rather than names
    or steps, a panel each: more than a few of them, and not whole numbers with about as many
    rows each. ``spread``: how much those counts differ (``UNEVEN``)."""
    return distinct > FEW_VALUES and (
        not whole or rows < FEW_ROWS * distinct or spread > UNEVEN)  # fmt: skip


def _split_evenly(table: Table, name: str, into: int, c: _Counts
                  ) -> tuple[tuple[float, ...], list[int]]:  # fmt: skip
    """Where to split a column into ``into`` ranges of about as many rows each, and which of
    them have no rows. A value with more rows than that is a range of its own, and the others share
    the rest."""
    if not c.rows:
        return (), []
    alone: list[float] = []
    between: list[tuple[Between, tuple[int, float, float]]] = []
    for v in _frequent(table, name, c.rows / into) if c.most > c.rows / into else []:
        marks = [-math.inf, *sorted([*alone, v]), math.inf]
        gaps = [(g, _ends(table, name, g)) for g in itertools.pairwise(marks)]
        if len(alone) + 1 + sum(e[0] > 0 for _, e in gaps) > into:
            break  # (a range each for it and the values on both sides: more than asked for)
        alone, between = sorted([*alone, v]), gaps
    if not alone:
        breaks = rounded(_quantiles(table, name, into), c.lo, c.hi, c.whole)
        return breaks, []
    parts = [int(e[0] > 0) for _, e in between]
    while any(parts) and sum(parts) + len(alone) < into:  # one more where the ranges are fullest
        full = [e[0] / (n or 1) for (_, e), n in zip(between, parts, strict=True)]
        parts[full.index(max(full))] += 1
    out: list[float] = []
    empty: list[int] = []
    for i, ((g, (_, lo, hi)), n) in enumerate(zip(between, parts, strict=True)):
        if i:
            out.append(g[0] + 1 if c.whole else g[0])
        if n:
            out += rounded(_quantiles(table, name, n, g), lo, hi, c.whole)
        if i < len(alone) and c.whole and out and out[-1] == alone[i]:
            continue  # (whole numbers that follow each other: nothing between them)
        if not n:
            empty.append(len(out))
        if i < len(alone):
            out.append(alone[i])
    return tuple(out), empty


def _split_by_width(name: str, width: float, c: _Counts) -> tuple[float, ...]:
    """Every multiple of ``width`` from below a column's values to above them."""
    if not c.rows:
        return ()
    first, last = math.floor(c.lo / width), math.floor(c.hi / width) + 1
    if last - first > MOST_RANGES:
        raise ValueError(
            f"cut({name!r}, width={width:g}) makes {last - first:,} ranges of the values from "
            f"{c.lo:g} to {c.hi:g}: give a greater width ({MOST_RANGES} ranges at most)"
        )
    return tuple(float(f"{k * width:.12g}") for k in range(first, last + 1))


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


def _say(v: float) -> str:
    """A place to split at: in millions and more as the axes have them (``12M``), if that
    takes few digits."""
    for least, prefix in ((1e12, "T"), (1e9, "G"), (1e6, "M")):
        if abs(v) >= least:
            short = f"{v / least:.4g}"
            exact = math.isclose(float(short) * least, v, rel_tol=1e-12)
            return short + prefix if exact else number_label(float(v))
    return number_label(float(v))


def range_labels(breaks: Sequence[float], whole: bool) -> tuple[str, ...]:
    """Each range's name: ``under 75``, ``75 to 94``, ``95 or more`` (whole numbers: up to
    the last one in it; others, and millions: up to the next range's start, which is not in
    it). A number twice is a range of its own: ``0``, and then ``over 0 to 2``."""
    if not breaks:
        return ("all",)
    large = [b for b in breaks if abs(b) >= 1e6]
    short = bool(large) and all(_say(b)[-1].isalpha() for b in large)
    say = _say if short else lambda v: number_label(float(v))
    whole = whole and all(float(b).is_integer() for b in breaks)
    out = [f"under {say(breaks[0])}"]
    over = False  # (the range starts after its number)
    for a, b in itertools.pairwise(breaks):
        last = b - 1 if whole and not short else b
        if a == b or (whole and b == a + 1):
            out.append(number_label(float(a)) if whole else say(a))
        else:
            out.append(f"{'over ' if over else ''}{say(a)} to {say(last)}")
        over = a == b
    return (*out, f"over {say(breaks[-1])}" if over else f"{say(breaks[-1])} or more")


def find_ranges(table: Table, name: str, given: Cut | None, times: int = 1) -> Ranges | int:
    """The ranges of number column ``name``: as ``given`` says, else when it holds amounts.
    How many different values it has, if each has a panel. ``times``: how often each row is
    repeated (``repeat=``)."""
    c = _counts(table, name)
    into = RANGES if given is None else given.into
    if given is not None and given.width is not None:
        breaks = _split_by_width(name, given.width, c)
        labels = range_labels(breaks, c.whole)
        return Ranges(name, breaks, labels, outside=(labels[0], labels[-1]) if breaks else ())
    if not isinstance(into, int):
        breaks = tuple(float(v) for v in into)
        return Ranges(name, breaks, range_labels(breaks, c.whole))
    if given is None and not is_quantity(c.rows // times, c.distinct, c.whole, c.spread):
        return c.distinct
    breaks, empty = _split_evenly(table, name, into, c)
    labels = range_labels(breaks, c.whole)
    return Ranges(name, breaks, labels, c.distinct if given is None else 0,
                  tuple(labels[i] for i in empty))  # fmt: skip


def ranges_note(found: Mapping[str, Ranges], kept: Mapping[str, int],
                label: Any) -> dict[str, str] | None:  # fmt: skip
    """What the header says of the number columns the plot split by itself, and of those
    (``kept``) whose many values have a panel each: ``short``, and the whole of it
    (``text``)."""
    own = [r for r in found.values() if r.values]
    many = {name: n for name, n in kept.items() if n > MANY_PANELS}
    if not own and not many:
        return None
    short = [f"{len(r.expected)} ranges of {label(r.source)}" for r in own]
    short += [f"a panel for each {label(name)}" for name in many]
    text = [
        f"{label(r.source)} has {r.values:,} different values, so its panels are ranges. In "
        f"Python, cut({r.source!r}, 6) makes 6 of them, cut({r.source!r}, [...]) splits at your "
        f"numbers, and as_category({r.source!r}) gives each value a panel."
        for r in own
    ]
    text += [
        f"{label(name)} has {n:,} different whole numbers with about as many rows each, so each "
        f"has a panel. In Python, cut({name!r}) makes ranges of them, and as_category({name!r}) "
        f"says that each is meant."
        for name, n in many.items()
    ]
    return {"short": ", ".join(short), "text": " ".join(text)}
