"""Time columns as facets: split into periods, a panel each (``period``).

Two kinds. A stretch (``"month"``) is one piece of time: January 2026 and January 2027 are two
panels. A repeating part (``"month of year"``) puts every January in one.

Like ranges of numbers (``ranges.py``), the periods are a column more of each table that has the
times (``Table.cut``), which a database computes too. Times are wall-clock times, in the
column's own time zone, as everywhere in a plot.
"""

from __future__ import annotations

import datetime as dt
import functools
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from anytrellis.data import Column, Table
from anytrellis.ranges import FEW_VALUES, labelled

MOST_PANELS = 12
"""The step a plot chooses gives at most so many stretches: a year its months."""
MOST_PERIODS = 10_000
"""``period()`` makes no more stretches than this."""

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
SECOND, MINUTE, HOUR, DAY = 1e3, 6e4, 3.6e6, 8.64e7
LENGTHS = {"second": SECOND, "minute": MINUTE, "hour": HOUR, "day": DAY, "week": 7 * DAY,
           "month": 31 * DAY, "quarter": 92 * DAY, "year": 366 * DAY}  # fmt: skip
"""The stretches, and how long the longest of each is, in milliseconds."""
SEVERAL: dict[str, tuple[int, ...]] = {
    "second": (1, 2, 5, 10, 15, 30), "minute": (1, 2, 5, 10, 15, 30), "hour": (1, 2, 3, 6, 12),
}  # fmt: skip
"""How many of them one stretch may be: so many as fill the next unit evenly. Years: any."""
REPEATING: dict[str, tuple[str, ...]] = {
    "hour of day": tuple(f"{h:02}:00" for h in range(24)),
    "day of week": DAYS,
    "day of month": tuple(str(d) for d in range(1, 32)),
    "month of year": MONTHS,
    "quarter of year": ("Q1", "Q2", "Q3", "Q4"),
}
"""The repeating parts, and the name of each."""
CHOSEN = ("second", "5 seconds", "15 seconds", "minute", "5 minutes", "15 minutes", "hour",
          "2 hours", "3 hours", "6 hours", "12 hours", "day", "week", "month", "quarter", "year",
          "2 years", "5 years", "10 years", "20 years", "50 years", "100 years",
          "1000 years")  # fmt: skip
"""The steps a plot chooses from, the shortest first."""


@dataclass(frozen=True)
class Period:
    """What ``period()`` returns: a time column and the step to split it by (None: one that
    suits its times)."""

    column: str
    step: str | None = None


def period(column: str, step: str | None = None) -> Period:
    """Split a time column into periods, a panel each: for ``wrap=``, ``row=``, ``col=`` and
    ``page=``.

    ```python
    at.Trellis(df, wrap=at.period("time", "month"))        # Jan 2026, Feb 2026, ...
    at.Trellis(df, wrap=at.period("time", "day of week"))  # Mon, Tue, ...: each of all weeks
    at.Trellis(df, row=at.period("time", "year"), col=at.period("time", "month of year"))
    ```

    Times are taken in the column's own time zone. Rows without a time have a panel of their
    own, ``(missing)``.

    Args:
        column: The time column.
        step: A stretch of time: ``"second"``, ``"minute"``, ``"hour"``, ``"day"``, ``"week"``
            (from Monday, named by that day), ``"month"``, ``"quarter"`` or ``"year"``, or
            several: ``"15 minutes"``, ``"6 hours"``, ``"10 years"``. Or a part that repeats:
            ``"hour of day"``, ``"day of week"``, ``"day of month"``, ``"month of year"``,
            ``"quarter of year"``. Without it, the shortest stretch that gives about 12 panels
            or fewer.
    """
    if not isinstance(column, str):
        raise TypeError(f"period() takes a column's name, got {type(column).__name__}")
    if step is not None and not isinstance(step, str):
        raise TypeError(f"period({column!r}, {step!r}): the step is a text, such as 'month'")
    if step is None or step in REPEATING:
        return Period(column, step)
    several, unit = _parsed(step) or (0, "")
    if not several:
        raise ValueError(
            f"period({column!r}, {step!r}): no such step. A stretch is one of "
            f"{', '.join(LENGTHS)}, or several, such as '6 hours'; a part that repeats, one of "
            f"{', '.join(REPEATING)}"
        )
    return Period(column, unit if several == 1 else f"{several} {unit}s")


def _parsed(step: str) -> tuple[int, str] | None:
    """A stretch as how many of which unit (None: it is none)."""
    found = re.fullmatch(r"(?:([1-9]\d{0,3}) )?([a-z]+?)s?", step)
    if found is None or found[2] not in LENGTHS:
        return None
    several, unit = int(found[1] or 1), found[2]
    return (several, unit) if unit == "year" or several in SEVERAL.get(unit, (1,)) else None


def _floor(ms: np.ndarray, length: float) -> np.ndarray:
    return np.floor(ms / length).astype(np.int64)


def _unit(ms: np.ndarray, unit: str) -> np.ndarray:
    """``ms`` in whole days, months or years since 1970."""
    return np.floor(ms).astype("datetime64[ms]").astype(f"datetime64[{unit}]").astype(np.int64)


@dataclass(frozen=True)
class Stretch:
    """A step's stretches of time, numbered in order."""

    several: int
    unit: str

    def at(self, ms: np.ndarray) -> np.ndarray:
        """The number of the stretch that each time (wall-clock milliseconds) is in."""
        n, unit = self.several, self.unit
        if unit in SEVERAL or unit == "day":
            return _floor(ms, n * LENGTHS[unit])
        if unit == "week":  # from Monday: 5 January 1970 was one
            return (_floor(ms, DAY) + 3) // 7
        if unit == "year":
            return (_unit(ms, "Y") + 1970) // n
        return _unit(ms, "M") // (3 if unit == "quarter" else 1)

    def start(self, number: int) -> float:
        """When a stretch starts, in wall-clock milliseconds."""
        unit = self.unit
        if unit in SEVERAL or unit == "day":
            return number * self.several * LENGTHS[unit]
        if unit == "week":
            return (number * 7 - 3) * DAY
        months = (number * self.several - 1970) * 12 if unit == "year" \
            else number * (3 if unit == "quarter" else 1)  # fmt: skip
        return float(np.datetime64(months, "M").astype("datetime64[ms]").astype(np.int64))

    @property
    def length(self) -> float:
        """How long the longest is, in milliseconds."""
        return self.several * LENGTHS[self.unit]

    def label(self, number: int) -> str:
        if self.unit == "year":
            first = number * self.several
            return str(first) if self.several == 1 else f"{first} to {first + self.several - 1}"
        when = np.datetime64(int(self.start(number)), "ms").astype("datetime64[s]").item()
        if self.unit == "quarter":
            return f"Q{when.month // 3 + 1} {when.year}"
        text = f"{MONTHS[when.month - 1]} {when.year}"
        if self.unit == "month":
            return text
        text = f"{when.day} {text}"
        if self.unit in ("week", "day"):
            return text
        return f"{text}, {when:%H:%M:%S}" if self.unit == "second" else f"{text}, {when:%H:%M}"


def _stretch(step: str) -> Stretch:
    found = _parsed(step)
    assert found is not None
    return Stretch(*found)


def _part(ms: np.ndarray, step: str) -> np.ndarray:
    """Which of a repeating step's parts each time is in."""
    if step == "hour of day":
        return _floor(ms, HOUR) % 24
    if step == "day of week":
        return (_floor(ms, DAY) + 3) % 7
    if step == "day of month":
        month = np.floor(ms).astype("datetime64[ms]").astype("datetime64[M]")
        return _unit(ms, "D") - month.astype("datetime64[D]").astype(np.int64)
    month = _unit(ms, "M") % 12
    return month // 3 if step == "quarter of year" else month


@dataclass(frozen=True)
class Periods:
    """A time column's periods, found in the data: as ``Ranges`` are for numbers."""

    source: str
    step: str
    first: int = 0
    """The number of the first stretch and of the last (``Stretch``)."""
    last: int = -1
    values: int = field(default=0, compare=False)
    """How many different times it has, when the plot chose to split it (0: ``period()``)."""

    @property
    def repeats(self) -> bool:
        return self.step in REPEATING

    @property
    def name(self) -> str:
        """The name of the column of periods (a table's own are never called so)."""
        return f"__{self.step.replace(' ', '_')}_of_{self.source}"

    @functools.cached_property
    def labels(self) -> tuple[str, ...]:
        if self.repeats:
            return REPEATING[self.step]
        label = _stretch(self.step).label
        return tuple(label(i) for i in range(self.first, self.last + 1))

    @property
    def expected(self) -> tuple[str, ...]:
        """The periods from the first to the last, those without rows too."""
        return self.labels

    @property
    def length(self) -> float:
        """How long the longest stretch is, in milliseconds."""
        return _stretch(self.step).length

    def span(self, label: str) -> tuple[float, float] | None:
        """From when a stretch runs, and until when if it were the longest there is, so that
        all are as long (None: no stretch)."""
        if self.repeats or label not in self._place:
            return None
        stretch = _stretch(self.step)
        start = stretch.start(self.first + self._place[label])
        return start, start + self.length

    @functools.cached_property
    def _place(self) -> dict[str, int]:
        return {v: i for i, v in enumerate(self.labels)}

    def column(self, read: Column) -> Column:
        """The period of each row, from the times as read (text, in a table with a row per
        period: as it is)."""
        if read.kind == "category":
            return labelled(self.name, self.labels, read, None)
        ms = read.values
        here = np.isfinite(ms)
        codes = np.full(len(ms), len(self.labels), dtype=np.int64)
        codes[here] = _part(ms[here], self.step) if self.repeats \
            else _stretch(self.step).at(ms[here]) - self.first  # fmt: skip
        return labelled(self.name, self.labels, read, codes)

    def expr(self, table: Table) -> Any:
        """The period of each row, for a lazy table's query (none: a row without a time)."""
        import narwhals as nw

        if table.named_kind(self.source) != "time":
            return nw.col(self.source).cast(nw.String).alias(self.name)
        c = wall_clock(table, self.source)
        text = _part_text(c, self.step) if self.repeats else _text(c, _stretch(self.step))
        none = nw.lit(None, dtype=nw.String)
        return nw.when(~c.is_null()).then(text).otherwise(none).alias(self.name)


def wall_clock(table: Table, name: str) -> Any:
    """A lazy table's time column as datetimes in its own zone, without that zone."""
    import narwhals as nw

    dtype = table.dtype(name)
    if isinstance(dtype, nw.Date):
        return nw.col(name).cast(nw.Datetime("us"))
    if getattr(dtype, "time_zone", None) is not None:
        return nw.col(name).dt.replace_time_zone(None)
    return nw.col(name)


def _named(number: Any, names: Sequence[str], first: int = 1) -> Any:
    """The name of each number, counted from ``first``."""
    import narwhals as nw

    out = nw.lit(names[-1])
    for i, name in reversed(list(enumerate(names[:-1], start=first))):
        out = nw.when(number == i).then(nw.lit(name)).otherwise(out)
    return out


def _part_text(c: Any, step: str) -> Any:
    """``REPEATING``'s name of each time, as a database computes it."""
    import narwhals as nw

    if step == "hour of day":
        return _named(c.dt.hour(), REPEATING[step], first=0)
    if step == "day of week":
        return _named(c.dt.weekday(), DAYS)
    if step == "day of month":
        return c.dt.day().cast(nw.String)
    if step == "month of year":
        return _named(c.dt.month(), MONTHS)
    return _quarter(c)


def _quarter(c: Any) -> Any:
    import narwhals as nw

    m = c.dt.month()
    return nw.when(m <= 3).then(nw.lit("Q1")).otherwise(
        nw.when(m <= 6).then(nw.lit("Q2")).otherwise(
            nw.when(m <= 9).then(nw.lit("Q3")).otherwise(nw.lit("Q4"))))  # fmt: skip


def _text(c: Any, stretch: Stretch) -> Any:
    """``Stretch.label`` of each time, as a database computes it."""
    import narwhals as nw

    def joined(*parts: Any) -> Any:
        return nw.concat_str(*(nw.lit(p) if isinstance(p, str) else p for p in parts))

    def text(number: Any) -> Any:
        return number.cast(nw.Int64).cast(nw.String)

    def two(number: Any) -> Any:  # 05
        return nw.when(number < 10).then(joined("0", text(number))).otherwise(text(number))

    n, unit = stretch.several, stretch.unit
    year = c.dt.year().cast(nw.Int64)
    if unit == "year":
        first = year - year % n
        return text(year) if n == 1 else joined(text(first), " to ", text(first + n - 1))
    if unit == "quarter":
        return joined(_quarter(c), " ", text(year))
    if unit == "week":  # its Monday
        day, monday = c.dt.weekday(), c
        for back in range(1, 7):
            monday = nw.when(day == back + 1).then(c.dt.offset_by(f"-{back}d")).otherwise(monday)
        c = monday
    month = joined(_named(c.dt.month(), MONTHS), " ", text(c.dt.year()))
    if unit == "month":
        return month
    date = joined(text(c.dt.day()), " ", month)
    if unit in ("week", "day"):
        return date
    parts = [c.dt.hour(), c.dt.minute(), c.dt.second()]
    at = ("hour", "minute", "second").index(unit)
    parts[at] = parts[at] - parts[at] % n
    clock = [two(p) for p in parts[: at + 1]]
    if unit == "hour":
        return joined(date, ", ", clock[0], ":00")
    return joined(date, ", ", clock[0], ":", clock[1], *([":", clock[2]] if at == 2 else []))


@dataclass(frozen=True)
class _Times:
    """A time column's first and last, in wall-clock milliseconds, and how many different."""

    lo: float = math.inf
    hi: float = -math.inf
    distinct: int = 0


def _times(table: Table, name: str) -> _Times:
    """The times of a column, counted (a lazy table's: in the database)."""
    if table.lazy is not None:
        try:
            c = wall_clock(table, name)
            got = table.lazy.select(c.min().alias("lo"), c.max().alias("hi"),
                                    c.n_unique().alias("distinct")).collect()  # fmt: skip
            lo, hi = got["lo"][0], got["hi"][0]
            if lo is None:
                return _Times()
            epoch = dt.datetime(1970, 1, 1)  # noqa: DTZ001 - wall-clock time
            ms = dt.timedelta(milliseconds=1)
            return _Times((lo - epoch) / ms, (hi - epoch) / ms, int(got["distinct"][0]))
        except Exception:
            pass
    v = table.numbers(name)
    v = v[np.isfinite(v)]
    return _Times(float(v.min()), float(v.max()), len(np.unique(v))) if len(v) else _Times()


def _ends(step: str, lo: float, hi: float) -> tuple[int, int]:
    first, last = _stretch(step).at(np.array([lo, hi])).tolist()
    return first, last


def chosen_step(lo: float, hi: float) -> str:
    """The shortest step with at most 12 stretches from ``lo`` to ``hi``: or 13, the first and
    last of them in part (a year from the middle of a month)."""
    for step in CHOSEN:
        first, last = _ends(step, lo, hi)
        whole = hi - lo <= MOST_PANELS * _stretch(step).length
        if last - first < MOST_PANELS + whole:
            return step
    return CHOSEN[-1]


def find_periods(tables: Sequence[Table], name: str, given: Period | None) -> Periods | int:
    """The periods of time column ``name``: as ``given`` says, else when it has more than a
    few different times. How many it has, if each has a panel. ``tables``: those that have
    the column, the first the one it is judged by."""
    found = [_times(t, name) for t in tables]
    if given is None and found[0].distinct <= FEW_VALUES:
        return found[0].distinct
    values = found[0].distinct if given is None else 0
    step = None if given is None else given.step
    if step in REPEATING:
        return Periods(name, step, values=values)
    lo, hi = min(t.lo for t in found), max(t.hi for t in found)
    if lo > hi:
        return Periods(name, step or "day", values=values)
    step = step or chosen_step(lo, hi)
    first, last = _ends(step, lo, hi)
    if last - first >= MOST_PERIODS:
        raise ValueError(
            f"period({name!r}, {step!r}) makes {last - first + 1:,} panels of these times: take a "
            f"longer step ({MOST_PERIODS:,} at most), or a part that repeats, such as "
            "'day of week'"
        )
    return Periods(name, step, first, last, values)


def periods_note(found: Mapping[str, Periods],
                 label: Callable[[str], str]) -> dict[str, str] | None:  # fmt: skip
    """What the header says of the time columns the plot split by itself (``short``), and the
    whole of it (``text``)."""
    own = [p for p in found.values() if p.values]
    if not own:
        return None
    return {
        "short": ", ".join(f"{label(p.source)} by {p.step}" for p in own),
        "text": " ".join(
            f"{label(p.source)} has {p.values:,} different times, so there is a panel per "
            f"{p.step}. In Python, period({p.source!r}, 'day') takes another step, and "
            f"period({p.source!r}, 'month of year') puts the same months of every year together."
            for p in own
        ),
    }
