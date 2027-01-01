"""An axis's ticks as ``axis()`` gives them: ``spacing=``, ``every=`` and ``ticks=``, checked
when given and written into the spec when the plot is built (ticks.ts and figure.py draw
them)."""

from __future__ import annotations

import datetime as dt
import itertools
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from anytrellis.figure import (
    DAY,
    HOUR,
    MIN_GAP,
    MINUTE,
    MONTHS,
    SECOND,
    _date,
    _time_label,
    format_number,
    step_decimals,
)
from anytrellis.formats import axis_format
from anytrellis.transforms import TRANSFORMS, scalar

TIME_UNITS: dict[str, tuple[str, float]] = {
    "ms": ("fixed", 1),
    "millisecond": ("fixed", 1),
    "second": ("fixed", SECOND),
    "minute": ("fixed", MINUTE),
    "hour": ("fixed", HOUR),
    "day": ("fixed", DAY),
    "week": ("fixed", 7 * DAY),
    "month": ("months", 1),
    "quarter": ("months", 3),
    "year": ("years", 1),
}
"""A time step's units (``every="2 weeks"``): fixed ms, or calendar months or years."""


def time_step(text: str, axis: str = "x", setting: str = "every") -> tuple[str, float]:
    """``"1 month"``, ``"2 weeks"``, ``"6 hours"``, ``"year"``: (unit, size), size in ms
    for a fixed step, else in months or years."""
    m = re.fullmatch(r"\s*(\d+)?\s*([a-z]+?)s?\s*", text.lower())
    unit = TIME_UNITS.get(m.group(2)) if m else None
    n = int(m.group(1) or 1) if m else 0
    if unit is None or n < 1:
        raise ValueError(f"axis({axis!r}, {setting}={text!r}): a time step is a whole number and "
                         "a unit, such as '1 month', '2 weeks' or '6 hours' (units: "
                         f"{', '.join(TIME_UNITS)})")  # fmt: skip
    return unit[0], unit[1] * n


def check_spacing(axis: str, value: Any) -> float | int:
    """``axis(spacing=)``: px between ticks, at least MIN_GAP."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"axis({axis!r}, spacing=...) is a number of px, got {value!r}")
    if not value >= MIN_GAP:
        raise ValueError(f"axis({axis!r}, spacing={value!r}): ticks are at least {MIN_GAP} px "
                         "apart, closer than that a grid misleads more than it helps")  # fmt: skip
    return value


def check_every(axis: str, value: Any) -> Any:
    """``axis(every=)``: a number above 0, a time step (``"1 month"``) or a timedelta."""
    if isinstance(value, str):
        time_step(value, axis)
    elif isinstance(value, dt.timedelta | np.timedelta64):
        if not _ms(value) > 0:
            raise ValueError(f"axis({axis!r}, every=...): the step is longer than 0, got {value!r}")
    elif isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"axis({axis!r}, every=...) is a number, a time step such as "
                        f"'1 month', or a timedelta; got {value!r}")  # fmt: skip
    elif not value > 0:
        raise ValueError(f"axis({axis!r}, every={value!r}): the step is above 0")
    return value


def check_min_span(axis: str, value: Any) -> Any:
    """``axis(min_span=)``: a number above 0, a length of time (``"1 day"``) or a timedelta."""
    if isinstance(value, str):
        time_step(value, axis, "min_span")
        return value
    timed = isinstance(value, dt.timedelta | np.timedelta64)
    if not timed and (isinstance(value, bool) or not isinstance(value, int | float)):
        raise TypeError(f"axis({axis!r}, min_span=...) is a number, a length of time such as "
                        f"'1 day', or a timedelta; got {value!r}")  # fmt: skip
    if not 0 < (_ms(value) if timed else value) < float("inf"):
        raise ValueError(f"axis({axis!r}, min_span={value!r}): the span is above 0")
    return value


def min_span_units(axis: str, value: Any, kind: str) -> float:
    """``axis(min_span=)`` in the axis's units (ms on a time axis; a month or a year: its
    mean length)."""
    timed = isinstance(value, str | dt.timedelta | np.timedelta64)
    if kind == "time" and timed:
        if not isinstance(value, str):
            return _ms(value)
        unit, size = time_step(value, axis, "min_span")
        return size * {"fixed": 1.0, "months": 365.25 / 12 * DAY, "years": 365.25 * DAY}[unit]
    if kind == "number" and not timed:
        return float(value)
    holds, give = {
        "time": ("times", "a length of time such as '1 day' or a timedelta"),
        "number": ("numbers", "a number"),
    }.get(kind, ("categories", "min_span='auto': they have no width"))
    raise ValueError(f"axis({axis!r}, min_span={value!r}): the {axis} axis holds {holds}; "
                     f"give {give}")  # fmt: skip


def check_midpoint(axis: str, value: Any) -> Any:
    """``axis(midpoint=)``: a value of the axis (a number, a date or datetime, or its text)."""
    if isinstance(value, bool):
        raise TypeError(f"axis({axis!r}, midpoint=...) is the value in the middle, such as "
                        f"midpoint=0; got {value!r}")  # fmt: skip
    if isinstance(value, int | float):
        if not math.isfinite(value):
            raise ValueError(f"axis({axis!r}, midpoint={value!r}): the midpoint is a finite value")
    elif not isinstance(value, str | dt.date | np.datetime64):
        raise TypeError(f"axis({axis!r}, midpoint=...) is a number, or a time axis's date or "
                        f"datetime; got {value!r}")  # fmt: skip
    return value


def check_midpoint_kind(axis: str, value: Any, kind: str) -> None:
    """Whether a midpoint suits the axis as its data make it."""
    timed = not isinstance(value, int | float)
    if kind == "band":
        raise ValueError(f"axis({axis!r}, midpoint={value!r}): the {axis} axis holds "
                         "categories, which have no middle value; take it away with "
                         "midpoint='auto'")  # fmt: skip
    if timed != (kind == "time"):
        holds, give = ("times", "a date or datetime") if kind == "time" else ("numbers", "a number")
        raise ValueError(f"axis({axis!r}, midpoint={value!r}): the {axis} axis holds {holds}; "
                         f"give {give}")  # fmt: skip


def check_ticks(axis: str, value: Any) -> list[Any] | dict[Any, str]:
    """``axis(ticks=)``: values, or ``{value: label}``."""
    if isinstance(value, Mapping):
        for v, label in value.items():
            if not isinstance(label, str):
                raise TypeError(f"axis({axis!r}, ticks={{...}}): {v!r}'s label is a string, "
                                f"got {label!r}")  # fmt: skip
        return {_plain(v): label for v, label in value.items()}
    if not _listed(value):
        raise TypeError(f"axis({axis!r}, ticks=...) is a list of values or a dict of values "
                        f"to labels, got {value!r}")  # fmt: skip
    return _values(value)


def _listed(value: Any) -> bool:
    """Whether a value is a list, an array or a column (not a string)."""
    listed = isinstance(value, Sequence | np.ndarray) or hasattr(value, "to_list")
    return listed and not isinstance(value, str | bytes)


def _values(value: Any) -> list[Any]:
    """A list, an array or a column as a list of Python's own numbers."""
    return [_plain(v) for v in (value.to_list() if hasattr(value, "to_list") else value)]


def _plain(value: Any) -> Any:
    """A NumPy number (of any width) or date as Python's own; other values as they are."""
    if isinstance(value, np.datetime64):
        return value.astype("datetime64[ms]").item()  # of ns, item() is a whole number
    number = isinstance(value, np.integer | np.floating) and not isinstance(value, np.timedelta64)
    return value.item() if number else value


def _ms(value: Any) -> float:
    if isinstance(value, np.timedelta64):
        return float(value.astype("timedelta64[us]").astype(np.int64)) / 1000
    return value / dt.timedelta(milliseconds=1)


def every_spec(axis: str, every: Any, kind: str) -> float | list[Any]:
    """A step as the spec holds it: a number, or a time step ``[unit, size]``."""
    if kind == "log":
        raise ValueError(f"axis({axis!r}, every=...): a log axis's ticks are its decades, not "
                         "even steps; choose them with ticks=[...]")  # fmt: skip
    if kind == "time":
        if isinstance(every, str):
            return list(time_step(every, axis))
        if isinstance(every, dt.timedelta | np.timedelta64):
            return ["fixed", _ms(every)]
        raise ValueError(f"axis({axis!r}, every={every!r}): the {axis} axis holds times; give "
                         "a time step such as '1 month' or a timedelta")  # fmt: skip
    if not isinstance(every, int | float):
        raise ValueError(f"axis({axis!r}, every={every!r}): the {axis} axis holds numbers; "
                         "give a number")  # fmt: skip
    return float(every)


def ticks_spec(axis: str, given: list[Any] | dict[Any, str], kind: str,
               levels: list[str] | None, origin: float,
               format: str | None) -> list[list[Any]]:  # fmt: skip
    """The ticks given, as the spec holds them: each ``[value, label]``, its value in axis
    units relative to ``origin``, its label the one given, else written by ``format``,
    else as the axis would write it."""
    pairs = list(given.items()) if isinstance(given, dict) else [(v, None) for v in given]
    at = [_axis_value(axis, v, kind, levels) for v, _ in pairs]
    f = axis_format(kind, format)
    values = [_data_value(v, u, kind) for (v, _), u in zip(pairs, at, strict=True)]
    auto = _labels(kind, values, levels, at)
    return [[u - origin, label if label is not None
             else f(x) if f is not None else a]
            for (_, label), u, x, a in zip(pairs, at, values, auto, strict=True)]  # fmt: skip


def _axis_value(axis: str, value: Any, kind: str, levels: list[str] | None,
                setting: str = "ticks") -> float:  # fmt: skip
    """A tick's value in axis units (a category: its index)."""
    if kind == "band":
        lookup = {v: i for i, v in enumerate(levels or [])}
        if str(value) not in lookup:
            raise ValueError(f"axis({axis!r}, ticks=...): {value!r} is not a category of the "
                             f"{axis} axis")  # fmt: skip
        return float(lookup[str(value)])
    if kind in TRANSFORMS:
        return scalar(kind, value, "tick's")
    if kind == "time" and not isinstance(value, int | float):
        return float(np.datetime64(value, "ms").astype(np.int64))
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"axis({axis!r}, {setting}=...): the {axis} axis holds numbers, "
                         f"got {value!r}")  # fmt: skip
    return float(value)


def _data_value(value: Any, at: float, kind: str) -> float:
    """A tick's value as a format takes it: a time in ms, a number as it is."""
    if kind in TRANSFORMS:
        return float(value)
    return at


def _labels(kind: str, values: list[float], levels: list[str] | None,
            at: list[float]) -> list[str]:  # fmt: skip
    """Ticks' labels as the axis writes its own: categories as they are; times as their
    step says (years, months, days); numbers to the decimals they need, all alike."""
    if kind == "band":
        return [(levels or [])[int(u)] for u in at]
    if kind == "time":
        return _time_labels(values)
    if kind == "log":
        return [format_number(v, v, step_decimals(v)) for v in values]
    ordered = sorted(set(values))
    gaps = [b - a for a, b in itertools.pairwise(ordered) if b > a]
    step = min(gaps) if gaps else abs(values[0]) if values and values[0] else 1.0
    decimals = max((step_decimals(abs(v)) for v in values), default=0)
    return [format_number(v, step, decimals) for v in values]


def _time_labels(values: list[float]) -> list[str]:
    dates = [_date(t) for t in values]
    midnight = all(t % DAY == 0 for t in values)
    if midnight and all(d.day == 1 and d.month == 1 for d in dates):
        return [str(d.year) for d in dates]
    if midnight and all(d.day == 1 for d in dates):
        one_year = len({d.year for d in dates}) == 1
        return [str(d.year) if d.month == 1 else MONTHS[d.month - 1] if one_year
                else f"{MONTHS[d.month - 1]} {d.year}" for d in dates]  # fmt: skip
    ordered = sorted(set(values))
    gaps = [b - a for a, b in itertools.pairwise(ordered)]
    step = min(gaps) if gaps else DAY
    return [_time_label(t, step) for t in values]


LABEL_MODES = ("flat", "wrap", "angle", "none")


def check_labels(axis: str, value: Any) -> str:
    """``axis(labels=)``: ``"flat"``, ``"wrap"``, ``"angle"``, ``"none"`` or ``"every n"``
    (n of 2 or more); a y axis's labels are flat (or none, or every nth)."""
    if not isinstance(value, str):
        raise TypeError(f"axis({axis!r}, labels=...) is a string, got {value!r}")
    every = re.fullmatch(r"\s*every\s+(\d+)\s*", value)
    if value not in LABEL_MODES and not (every and int(every.group(1)) >= 2):
        raise ValueError(f"axis({axis!r}, labels={value!r}): one of 'auto', 'flat', 'wrap', "
                         "'angle', 'none' or 'every n' (n of 2 or more: 'every 2')")  # fmt: skip
    if axis == "y" and value in ("wrap", "angle"):
        raise ValueError(f"axis('y', labels={value!r}): a y axis's labels lie flat; give "
                         "'flat', 'none' or 'every n'")  # fmt: skip
    return value


def check_angle(axis: str, value: Any) -> float | int:
    """``axis(angle=)``: degrees, above 0 and at most 90; x axes only."""
    if axis == "y":
        raise ValueError("axis('y', angle=...): a y axis's labels lie flat; angle is for x")
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"axis({axis!r}, angle=...) is a number of degrees, got {value!r}")
    if not 0 < value <= 90:
        raise ValueError(f"axis({axis!r}, angle={value!r}): above 0 and at most 90 degrees")
    return value


def check_period(axis: str, value: Any) -> bool:
    """``axis(period=)``: True or False; x axes only."""
    if not isinstance(value, bool):
        raise TypeError(f"axis({axis!r}, period=...) is True or False, got {value!r}")
    if axis == "y" and value:
        raise ValueError("axis('y', period=True): period is for a time x axis")
    return value


def labels_spec(axis: str, kind: str, labels: str | None, angle: float | None,
                period: bool) -> dict[str, Any]:  # fmt: skip
    """``labels``, ``angle`` and ``period`` as the spec holds them: the labels' mode (an
    angle given and no mode: angled), every nth, the angle, and period, checked against
    what the axis holds."""
    out: dict[str, Any] = {}
    every = re.fullmatch(r"\s*every\s+(\d+)\s*", labels or "")
    if every:
        out["nth"] = int(every.group(1))
    elif labels is not None:
        if labels == "wrap" and kind != "band":
            raise ValueError(f"axis({axis!r}, labels='wrap'): wrapping is for categories; "
                             f"the {axis} axis holds {'times' if kind == 'time' else 'numbers'}, "
                             "try 'angle'")  # fmt: skip
        out["labels"] = labels
    if angle is not None:
        out["angle"] = float(angle)
        out.setdefault("labels", "angle")
    if period:
        if kind != "time":
            raise ValueError(f"axis({axis!r}, period=True): a label in the middle of its "
                             "period is for a time axis")  # fmt: skip
        out["period"] = True
    return out


def check_minor(axis: str, value: Any) -> bool | int | list[Any]:
    """``axis(minor=)``: True (as many as suit the step), False (none), the parts each step
    is cut into, 2 to 20, or the positions themselves."""
    if isinstance(value, bool):
        return value
    if isinstance(value, Mapping):
        raise TypeError(f"axis({axis!r}, minor={{...}}): minor ticks have no labels; give a list "
                        "of positions, and those with labels as ticks={...}")  # fmt: skip
    if _listed(value):
        if isinstance(value, np.ndarray) and value.ndim != 1:
            raise ValueError(f"axis({axis!r}, minor=...): a list of positions, got an array of "
                             f"{value.ndim} dimensions")  # fmt: skip
        positions = _values(value)
        for v in positions:
            if v is None or v != v or (isinstance(v, float) and math.isinf(v)):
                raise ValueError(f"axis({axis!r}, minor=[...]): {v!r} is not a position")
        return positions
    if not isinstance(value, int):
        raise TypeError(f"axis({axis!r}, minor=...) is True, False, a number of parts or a list "
                        f"of positions, got {value!r}")  # fmt: skip
    if not 2 <= value <= 20:
        raise ValueError(f"axis({axis!r}, minor={value!r}): each step cut into 2 to 20 parts")
    return value


def minor_spec(axis: str, kind: str, minor: bool | int | list[Any] | None,
               origin: float = 0.0) -> dict[str, Any]:  # fmt: skip
    """``minor`` as the spec holds it, checked against what the axis holds: positions in
    axis units relative to ``origin``, in order, each once."""
    if minor is None:
        return {}
    if minor is not False and kind == "band":
        raise ValueError(f"axis({axis!r}, minor=...): the {axis} axis holds categories; minor "
                         "ticks are for numbers and times")  # fmt: skip
    if isinstance(minor, list):
        at = {_axis_value(axis, v, kind, None, "minor") for v in minor}
        return {"minor": [u - origin for u in sorted(at)]}
    if minor is not False and kind in ("sqrt", "symlog"):
        raise ValueError(f"axis({axis!r}, minor={minor!r}): a {kind} scale's steps don't cut "
                         "evenly; give the positions, minor=[...]")  # fmt: skip
    if kind == "log" and not isinstance(minor, bool):
        raise ValueError(f"axis({axis!r}, minor={minor!r}): a log axis's minor ticks are 2 to 9 "
                         "times each decade; give True, False or the positions, "
                         "minor=[...]")  # fmt: skip
    return {"minor": minor}


PANEL_MODES = ("outer", "ticks", "all", "alternate")
X_SIDES = ("bottom", "top", "both")
Y_SIDES = ("left", "right", "both")


def check_panels(axis: str, value: Any) -> str:
    """``axis(panels=)``: which panels draw the axis."""
    if value not in PANEL_MODES:
        modes = ", ".join(map(repr, PANEL_MODES))
        raise ValueError(f"axis({axis!r}, panels=...) is one of {modes}, got {value!r}")
    return value


def check_side(axis: str, value: Any) -> str:
    """``axis(side=)``: where the axis goes; x: bottom, top or both; y: left, right or both."""
    sides = X_SIDES if axis == "x" else Y_SIDES
    if value not in sides:
        raise ValueError(f"axis({axis!r}, side=...) is one of {', '.join(map(repr, sides))}, "
                         f"got {value!r}")  # fmt: skip
    return value


def placement_spec(axis: str, panels: str | None, side: str | None) -> dict[str, Any]:
    """``panels`` and ``side`` as the spec holds them."""
    if panels == "alternate" and side == "both":
        raise ValueError(f"axis({axis!r}, panels='alternate', side='both'): alternating axes "
                         "go on one side and then the other; give the side the first goes "
                         "on")  # fmt: skip
    out: dict[str, Any] = {}
    if panels:
        out["panels"] = panels
    if side:
        out["side"] = side
    return out
