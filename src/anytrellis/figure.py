"""Images of a plot without a browser: the plot as an SVG drawn in Python, as the browser
draws it (``js/src/core``: layout, ticks, drawing, the Canvas 2D marks, the selection and
the legend), and that SVG as a PNG with the optional ``resvg_py``.

What it shows is the plot as shown: the zoom the browser last reported (``plot._view``),
the selection, a linked plot's highlight and the opened panel. A plot never shown: all of
its data, ``DEFAULT_WIDTH`` pixels wide.

Text is measured with Helvetica's widths, near enough the system font the browser uses:
labels sit, thin out and fit as they do on screen.
"""

from __future__ import annotations

import datetime as dt
import functools
import io
import itertools
import json
import math
import re
import struct
import warnings
import zlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any
from xml.sax.saxutils import escape

import numpy as np

from anytrellis.channels import (
    SWARM_REACH,
    arrow_heads,
    dash_pattern,
    dash_pieces,
    shape_paths,
    swarm,
)
from anytrellis.codec import Buffers
from anytrellis.compared import OUTLINE, compared_note, outline, reference_name, references
from anytrellis.equal import Ranges, fit_equal, linked_panels
from anytrellis.facets import place
from anytrellis.formats import axis_format, number_format
from anytrellis.pages import page_list, pins_of
from anytrellis.selection import (
    boxes_meet_polygon,
    brush_parts,
    ends_before,
    in_polygon,
    legend_range,
)
from anytrellis.styling import rgba
from anytrellis.theme import CONTEXTS, NARROW, PRESETS
from anytrellis.transforms import TRANSFORMS, forward, inverse

if TYPE_CHECKING:
    from anytrellis.pages import Paging
    from anytrellis.plot import Trellis

THEMES: dict[str, dict[str, str]] = {
    "light": {
        "bg": "#ffffff", "text": "#1b2430", "muted": "#5e6875", "grid": "#e3e7ec",
        "panel": "#f6f7f9", "strip": "#e9ecf0", "strip_text": "#2b3440", "axis": "#a3abb5",
        "accent": "#1f77b4",
    },
    "dark": {
        "bg": "#12171d", "text": "#e5e9ed", "muted": "#98a3af", "grid": "#232b34",
        "panel": "#171d24", "strip": "#222a33", "strip_text": "#d5dbe1", "axis": "#4a5562",
        "accent": "#4dabf7",
    },
}  # fmt: skip
"""The widget's colours (widget.css), light and dark."""

ROW_LABEL_MAX = 120
"""The widest a level row label gets (px); a longer one is cut."""
BOLD = 1.06
"""Strip text is semibold: about this much wider."""

FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, 'DejaVu Sans', sans-serif"
FONT_SIZE = 12.0
"""The text's size (px) unless the theme sets another (look ``font_size``)."""
DEFAULT_WIDTH = 800
"""The width of a plot never shown (CSS pixels)."""
PNG_SCALE = 2.0

TICK = 4
STRIP_PAD = 4
"""A strip's room at either end, and between a name and its value."""
MIN_PANEL = 24
HEADER = 26
"""The header over the plot (its title), when there is a title: at least this high."""
TITLE = 1.15
"""The title's size, in the page's text size (widget.css .atr-title)."""
CAPTION = 11 / 12
"""The caption's size, in the page's text size (widget.css .atr-caption)."""
FOCUS_MIN = 320
RIGHT_MOST = 0.35
"""A legend right of the plot takes at most this share of its width."""
FOCUS_MAX = 720
"""An opened panel's plot is about the grid's height, within these (px)."""
FADED = 0.15
"""How much of its opacity an unselected mark keeps."""
LINE = 1.35
"""A line's height, in its text size (widget.css .atr-root)."""

KIND_CAPSULE, KIND_RECT, KIND_TRAP, KIND_POINT = 0, 1, 2, 3


# ---- text -----------------------------------------------------------------------------------

_WIDTHS = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)  # fmt: skip
"""Helvetica's advance widths (1/1000 em) of the printable ASCII characters."""
_OTHER = {"·": 278, "−": 584, "…": 1000, "–": 556, "—": 1000, "°": 400, "µ": 556, "×": 584}


def text_width(text: str, size: float = FONT_SIZE, *, bold: bool = False) -> float:
    """About how wide ``text`` is at ``size`` px."""
    total = 0
    for ch in text:
        o = ord(ch)
        if 32 <= o < 127:
            total += _WIDTHS[o - 32]
        elif ch in _OTHER:
            total += _OTHER[ch]
        else:
            total += 1000 if o >= 0x2E80 else 556
    return total * size / 1000 * (1.06 if bold else 1.0)


def wrap_text(text: str, width: float, size: float = FONT_SIZE) -> list[str]:
    """``text`` in lines at most ``width`` px wide, broken between words (a longer word: a
    line of its own, cut); its own line breaks kept."""
    lines: list[str] = []
    for para in text.splitlines() or [""]:
        line = ""
        for word in para.split():
            wider = f"{line} {word}" if line else word
            if line and text_width(wider, size) > width:
                lines.append(line)
                line = word
            else:
                line = wider
        lines.append(fit(line, width, size))
    return lines


def fit(text: str, width: float, size: float = FONT_SIZE, *, bold: bool = False) -> str:
    """``text`` cut with an ellipsis to fit ``width`` px."""
    if text_width(text, size, bold=bold) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) >> 1
        if text_width(text[:mid] + "…", size, bold=bold) <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + "…" if lo else ""


# ---- numbers as JavaScript writes them ------------------------------------------------------


def _round(v: float) -> float:
    """``Math.round``: halves up."""
    return float(math.floor(v + 0.5))


def _fixed(v: float, digits: int) -> str:
    """``Number.prototype.toFixed``: halves away from zero; no minus on zero."""
    if v == 0:
        v = 0.0
    if abs(v) >= 1e21:  # as String(v): 1e+24
        return repr(float(v))
    q = Decimal(v).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return f"{q:f}"


def _js(v: float) -> str:
    """``String(number)`` for the numbers drawn: no ``.0`` on whole ones."""
    if v == 0:
        return "0"
    if float(v).is_integer() and abs(v) < 1e21:
        return str(int(v))
    return repr(float(v))


def _n(v: float) -> str:
    """A coordinate in the SVG: at most two decimals."""
    return _js(_round(v * 100) / 100)


# ---- ticks (ticks.ts) -----------------------------------------------------------------------

Tick = tuple[float, str]

MIN_GAP = 8
"""Ticks are never closer than this (px): Heer and Bostock (CHI 2010)."""


def spacing_of(ax: dict[str, Any], along: str) -> float:
    """The px between ticks an axis asks for (``axis(spacing=)``): 80 along x, 36 along y."""
    return ax.get("spacing") or (80 if along == "x" else 36)


def tick_options(ax: dict[str, Any], pixels: float) -> dict[str, Any]:
    """The tick options of an axis drawn ``pixels`` long (ticks.ts: tickOptions)."""
    return {
        "pixels": pixels,
        "every": ax.get("every"),
        "given": ax.get("ticks"),
        "nth": ax.get("nth"),
    }


def y_tick_count(kind: str, lo: float, hi: float, h: float, spacing: float = 36) -> int:
    """How many steps a y axis of ``h`` px divides [lo, hi] into."""
    if kind != "band":
        return max(2, math.floor(h / spacing))
    shown = max(1.0, hi - lo)
    return max(2, math.floor(shown / max(1, math.ceil(15 / (h / shown)))))


def ticks(kind: str, lo: float, hi: float, origin: float, count: int,
          levels: list[str] | None = None, format: str | None = None, *, pixels: float = 0.0,
          every: Any = None, given: list[Any] | None = None,
          nth: int | None = None) -> list[Tick]:  # fmt: skip
    """Ticks over [lo, hi] (axis units relative to ``origin``), dividing it into about
    ``count`` steps, labelled by ``format`` when one is given (formats.py); a step or ticks
    of the axis's own, and its length (``pixels``) for MIN_GAP (ticks.ts: ticks)."""

    def auto() -> list[Tick]:
        out = _placed_ticks(kind, lo, hi, origin, count, levels, pixels, every)
        f = axis_format(kind, format)
        if f is None:
            return out
        return [(v, f(inverse(kind, v + origin) if kind in TRANSFORMS else v + origin))
                for v, _ in out]  # fmt: skip

    out = auto() if given is None else _given_ticks(given, lo, hi, pixels, auto)
    n = nth or 1
    if n <= 1:
        return out
    at = list(range(len(out))) if given is not None else _ordinals(kind, out, origin)
    return [t if _floor_mod(k, n) == 0 else (t[0], "") for t, k in zip(out, at, strict=True)]


def _ordinals(kind: str, ts: list[Tick], origin: float) -> list[int]:
    """Each tick's place on its step's grid, from a fixed point (ticks.ts: ordinals)."""
    if len(ts) < 2:
        return [0] * len(ts)
    step = ts[1][0] - ts[0][0]
    if kind == "band":
        return [int(_js_round(v)) for v, _ in ts]
    if kind == "number":
        return [int(_js_round(v / step)) for v, _ in ts]
    if kind == "time":
        dates = [_date(v + origin) for v, _ in ts]
        if step >= 28 * DAY and all((v + origin) % DAY == 0 and d.day == 1
                                    for (v, _), d in zip(ts, dates, strict=True)):  # fmt: skip
            months = [d.year * 12 + d.month - 1 for d in dates]
            return [int(_js_round(m / (months[1] - months[0]))) for m in months]
        return [int(_js_round((v + origin) / step)) for v, _ in ts]
    return list(range(len(ts)))


def period_ticks(kind: str, lo: float, hi: float, origin: float, count: int,
                 levels: list[str] | None = None, format: str | None = None, *,
                 pixels: float = 0.0, **opts: Any) -> list[Tick]:  # fmt: skip
    """A time axis's labels in the middle of their periods (ticks.ts: periodTicks)."""
    span = hi - lo
    if not span > 0:
        return []
    wide = ticks(kind, lo - span, hi + span, origin, count * 3, levels, format,
                 pixels=pixels * 3, **opts)  # fmt: skip
    out: list[Tick] = []
    labelled = [k for k, (_, label) in enumerate(wide) if label]
    for i, j in itertools.pairwise(labelled):  # to the next labelled tick
        mid = (wide[i][0] + wide[j][0]) / 2
        if lo <= mid <= hi:
            out.append((mid, wide[i][1]))
    return out


def _given_ticks(given: list[Any], lo: float, hi: float, pixels: float,
                 auto: Callable[[], list[Tick]]) -> list[Tick]:  # fmt: skip
    """The given ticks in view, none closer than MIN_GAP; fewer than two: the automatic
    ones around them (ticks.ts: givenTicks)."""
    if not (hi > lo) or not math.isfinite(lo) or not math.isfinite(hi) or not given:
        return []
    slack = (hi - lo) * 1e-9
    shown = sorted(((float(v), str(s)) for v, s in given if lo - slack <= v <= hi + slack),
                   key=lambda t: t[0])  # fmt: skip
    if len(shown) >= 2:
        least = MIN_GAP * (hi - lo) / pixels if pixels > 0 else 0.0
        kept: list[Tick] = []
        for t in shown:
            if not kept or t[0] - kept[-1][0] >= least - 1e-12:
                kept.append(t)
        return kept
    filled = auto()
    step = filled[1][0] - filled[0][0] if len(filled) >= 2 else hi - lo
    out = [t for t in filled if all(abs(g[0] - t[0]) >= step / 2 for g in shown)]
    return sorted(out + shown, key=lambda t: t[0])


def _placed_ticks(kind: str, lo: float, hi: float, origin: float, count: int,
                  levels: list[str] | None, pixels: float = 0.0,
                  every: Any = None) -> list[Tick]:  # fmt: skip
    if not (hi > lo) or not math.isfinite(lo) or not math.isfinite(hi):
        return []
    count = max(1, count)
    least = MIN_GAP * (hi - lo) / pixels if pixels > 0 else 0.0
    if kind == "band":
        return _band_ticks(lo, hi, levels or [], count)
    if kind == "time":
        if isinstance(every, list | tuple):
            unit, size = _time_every(every, least)
            placed = _time_ticks_by(lo + origin, hi + origin, unit, size)
            return [(v - origin, s) for v, s in placed]
        return [(v - origin, s) for v, s in _time_ticks(lo + origin, hi + origin, count)]
    if kind == "log":
        return [(v - origin, s) for v, s in _log_ticks(lo + origin, hi + origin, count)]
    if kind in ("sqrt", "symlog"):
        if isinstance(every, int | float):
            placed = _every_scale_ticks(kind, lo + origin, hi + origin, every, least)
            return [(v - origin, s) for v, s in placed]
        return [(v - origin, s) for v, s in _scale_ticks(kind, lo + origin, hi + origin, count)]
    if isinstance(every, int | float) and every > 0:
        step = every * math.ceil(least / every - 1e-9) if every < least else float(every)
    else:
        step = extended_step(hi - lo, count + 1, least)
    first = math.ceil(lo / step - 1e-9)
    last = math.floor(hi / step + 1e-9)
    decimals = step_decimals(step)
    out: list[Tick] = []
    i = first
    while i <= last and len(out) < 1000:
        v = i * step or 0.0
        out.append((v, format_number(v + origin, step, decimals)))
        i += 1
    return out


def step_decimals(step: float) -> int:
    """The decimals that write a step's multiples exactly (0.25: 2; 20: 0), at most 12."""
    for d in range(12):
        x = step * 10.0**d
        if abs(x - _js_round(x)) < 1e-6 * max(1.0, abs(x)):
            return d
    return 12


def _js_round(x: float) -> float:
    """``Math.round``: halves up."""
    return math.floor(x + 0.5)


def _floor_mod(a: float, b: float) -> float:
    """``a`` modulo ``b``, floored as R's ``%%`` (labeling's own)."""
    return a - math.floor(a / b) * b


_Q = (1, 5, 2, 2.5, 4, 3)
_W = (0.25, 0.2, 0.5, 0.05)


@functools.lru_cache(maxsize=2048)
def extended_step(span: float, m: int, least: float = 0.0) -> float:
    """The step Talbot, Lin and Hanrahan's extended method scores best for ``m`` labels
    over a range ``span`` wide starting at 0, none under ``least`` (ticks.ts:
    extendedStep): from the width alone, so panning never changes it."""
    if not (span > 0) or not math.isfinite(span):
        return 1.0
    m = max(2, m)
    dmin, dmax = 0.0, span
    n = len(_Q)
    best_score, best = -2.0, 0.0
    j = 1
    while True:
        for i, q in enumerate(_Q):
            sm = 1 - i / (n - 1) - j + 1
            if _W[0] * sm + _W[1] + _W[2] + _W[3] < best_score:
                return best if best > 0 else nice_step(span, m - 1)
            k = 2
            while True:
                dm = 2 - (k - 1) / (m - 1) if k >= m else 1
                if _W[0] * sm + _W[1] + _W[2] * dm + _W[3] < best_score:
                    break
                delta = (dmax - dmin) / (k + 1) / j / q
                z = math.ceil(math.log10(delta))
                while True:
                    step = j * q * 10.0**z
                    cm = _coverage_max(dmin, dmax, step * (k - 1))
                    if _W[0] * sm + _W[1] * cm + _W[2] * dm + _W[3] < best_score:
                        break
                    z += 1
                    if step < least:
                        continue
                    min_start = math.floor(dmax / step) * j - (k - 1) * j
                    max_start = math.ceil(dmin / step) * j
                    for start in range(min_start, max_start + 1):
                        lmin = start * (step / j)
                        lmax = lmin + step * (k - 1)
                        rest = _floor_mod(lmin, step)
                        zero = ((rest < step * 1e-10 or step - rest < step * 1e-10)
                                and lmin <= 0 <= lmax)  # fmt: skip
                        s = 1 - i / (n - 1) - j + (1 if zero else 0)
                        c = 1 - 0.5 * ((dmax - lmax) ** 2 + (dmin - lmin) ** 2) \
                            / (0.1 * (dmax - dmin)) ** 2  # fmt: skip
                        r = (k - 1) / (lmax - lmin)
                        rt = (m - 1) / (max(lmax, dmax) - min(dmin, lmin))
                        g = 2 - max(r / rt, rt / r)
                        score = _W[0] * s + _W[1] * c + _W[2] * g + _W[3]
                        if score > best_score:
                            best_score, best = score, step
                k += 1
        j += 1


def _coverage_max(dmin: float, dmax: float, span: float) -> float:
    rng = dmax - dmin
    if span <= rng:
        return 1.0
    half = (span - rng) / 2
    return 1 - 0.5 * (2 * half * half) / (0.1 * rng) ** 2


def _every_scale_ticks(kind: str, lo: float, hi: float, every: float,
                       least: float) -> list[Tick]:  # fmt: skip
    """A sqrt or symlog axis's ticks at multiples of ``every`` (its values), none closer than
    ``least`` (its units) (ticks.ts: everyScaleTicks)."""
    a, b = float(inverse(kind, lo)), float(inverse(kind, hi))
    if not every > 0:
        return []
    step = every * max(1, math.ceil((b - a) / every / 2000))
    decimals = step_decimals(step)
    out: list[Tick] = []
    i = math.ceil(a / step - 1e-9)
    while i * step <= b + step * 1e-9 and len(out) < 1000:
        v = i * step or 0.0
        i += 1
        if kind == "sqrt" and v < 0:
            continue
        u = float(forward(kind, v))
        if u < lo - 1e-9 or u > hi + 1e-9:
            continue
        if out and u - out[-1][0] < least - 1e-12:
            continue
        out.append((u, format_number(v, step, decimals)))
    return out


def nice_step(span: float, count: float) -> float:
    """A 1, 2 or 5 times a power of ten step giving about ``count`` steps over ``span``."""
    raw = span / count
    power = 10.0 ** math.floor(math.log10(raw))
    f = raw / power
    nice = 1 if f < 1.5 else 2 if f < 3.5 else 5 if f < 7.5 else 10
    return nice * power


def format_number(v: float, step: float, decimals: int) -> str:
    if abs(v) < step * 1e-6:
        v = 0.0
    a = abs(v)
    if a >= 1e5 and step >= 1e3:
        div, suffix = ((1e12, "T") if a >= 1e12 else (1e9, "G") if a >= 1e9
                       else (1e6, "M") if a >= 1e6 else (1e3, "k"))  # fmt: skip
        d = step_decimals(step / div)
        return f"{_fixed(v / div, min(d, 6))}{suffix}"
    return _fixed(v, min(decimals, 12)).replace("-", "−", 1)


def _log_ticks(lo: float, hi: float, count: int) -> list[Tick]:
    out: list[Tick] = []

    def label(v: float) -> str:
        return format_number(v, v, max(0, -math.floor(math.log10(v) + 1e-9)))

    if hi - lo < 1:
        a, b = 10.0**lo, 10.0**hi
        step = nice_step(b - a, count)
        decimals = max(0, -math.floor(math.log10(step) + 1e-9))
        i = math.ceil(a / step - 1e-9)
        while i * step <= b * (1 + 1e-12) and len(out) < 1000:
            v = i * step
            if v > 0:
                out.append((math.log10(v), format_number(v, step, decimals)))
            i += 1
        return out
    decades = hi - lo
    every = max(1, math.ceil(decades / count))
    mults = [1, 2, 5] if every == 1 and decades * 3 <= count * 1.5 else [1]
    for e in range(math.floor(lo), math.ceil(hi) + 1):
        if len(out) >= 1000:
            break
        if e % every:
            continue
        for m in mults:
            value = math.log10(m) + e
            if lo - 1e-9 <= value <= hi + 1e-9:
                out.append((value, label(m * 10.0**e)))
    return out


def _scale_ticks(kind: str, lo: float, hi: float, count: int) -> list[Tick]:
    """A sqrt or symlog axis's ticks (ticks.ts: scaleTicks), none closer than 0.4 of an
    even step: round values, the finest step not crowded; or a symlog axis's decades either
    side of 0, thinned where they crowd."""
    found: list[tuple[float, str, int]] = []
    gap = (hi - lo) / count * 0.4

    def add(v: float, label: str, rank: int) -> None:
        u = float(forward(kind, v))
        if lo - 1e-9 <= u <= hi + 1e-9:
            found.append((u, label, rank))

    if kind == "symlog" and hi - lo >= 1:
        decades = hi - lo
        every = max(1, math.ceil(decades / count))
        mults = [1, 2, 5] if every == 1 and decades * 3 <= count * 1.5 else [1]
        add(0.0, "0", 0)
        top = math.ceil(max(abs(lo), abs(hi)))
        for e in range(top + 1):
            if len(found) >= 1000:
                break
            if e % every:
                continue
            for m in mults:
                v = m * 10.0**e
                label = format_number(v, v, max(0, -math.floor(math.log10(v) + 1e-9)))
                add(v, label, 1 if m == 1 else 2)
                add(-v, "−" + label, 1 if m == 1 else 2)
    else:
        a, b = float(inverse(kind, lo)), float(inverse(kind, hi))
        for c in range(count, 0, -1):
            found.clear()
            step = nice_step(b - a, c)
            decimals = max(0, -math.floor(math.log10(step) + 1e-9))
            i = math.ceil(a / step - 1e-9)
            while i * step <= b + step * 1e-9 and len(found) < 1000:
                v = i * step or 0.0
                i += 1
                if kind == "sqrt" and v < 0:
                    continue
                add(v, format_number(v, step, decimals), 0 if v == 0 else 2)
            if all(q[0] - p[0] >= gap - 1e-12 for p, q in itertools.pairwise(found)):
                break
    kept: list[tuple[float, str, int]] = []
    for t in sorted(found, key=lambda t: (t[2], abs(t[0]), t[0])):
        if all(abs(k[0] - t[0]) >= gap - 1e-12 for k in kept):
            kept.append(t)
    return [(u, label) for u, label, _ in sorted(kept)]


MINOR_GAP = 5
"""Minor ticks closer than this (px) are left out; those given cover at most one px in this."""


def minor_ticks(kind: str, lo: float, hi: float, origin: float, major: list[Tick],
                pixels: float, minor: int | bool | list[float] | None = None
                ) -> list[float]:  # fmt: skip
    """Minor ticks between the major ones: a log axis's (unless ``minor`` is False); a
    number or time axis's with ``minor``; or those given, on any (ticks.ts: minorTicks)."""
    if not (hi > lo):
        return []
    if isinstance(minor, list):
        return _given_minors(lo, hi, major, pixels, minor)
    if kind in ("number", "time"):
        return _step_minors(kind, lo, hi, origin, major, pixels, minor) if minor else []
    if kind != "log" or minor is False:
        return []
    a, b = lo + origin, hi + origin
    taken = {_round((v + origin) * 1e6) for v, _ in major}

    def pick(mults: list[int]) -> list[float]:
        out: list[float] = []
        for e in range(math.floor(a), math.ceil(b) + 1):
            if len(out) >= 2000:
                break
            for m in mults:
                v = e + math.log10(m)
                if a <= v <= b and _round(v * 1e6) not in taken:
                    out.append(v - origin)
        return out

    if (pixels / (b - a)) * math.log10(10 / 9) >= 5:
        return pick([1, 2, 3, 4, 5, 6, 7, 8, 9])
    return pick([1]) if pixels / (b - a) >= 5 else []


def _given_minors(lo: float, hi: float, major: list[Tick], pixels: float,
                  given: list[float]) -> list[float]:  # fmt: skip
    """Minor ticks at the positions given (in order), all in view but those on a major one;
    none when their 1 px lines cover more than a fifth of the axis (ticks.ts: givenMinors)."""
    per_px = pixels / (hi - lo)
    edge = (hi - lo) * 1e-9
    out: list[float] = []
    covered = 0.0
    for v in given:
        if v < lo - edge or v > hi + edge or any(abs(m - v) * per_px < 0.5 for m, _ in major):
            continue
        if out:
            covered += min((v - out[-1]) * per_px, 1.0)
            if covered * MINOR_GAP > pixels:
                return []
        out.append(v)
    return out


def number_parts(step: float) -> int:
    """How many parts a number step cuts into by itself (ticks.ts: numberParts)."""
    f = step / 10.0 ** math.floor(math.log10(step) + 1e-9)
    for q, n in ((1, 5), (2, 4), (2.5, 5), (3, 3), (4, 4), (5, 5), (10, 5)):
        if abs(f - q) < 1e-6:
            return n
    return 2


def _fixed_parts(step: float) -> int:
    """How many parts a fixed time step cuts into by itself (ticks.ts: fixedParts)."""
    for n in range(3, 13):
        if step / n in FIXED:
            return n
    return 2 if step >= 2 and (step / 2).is_integer() else 0


def _step_minors(kind: str, lo: float, hi: float, origin: float, major: list[Tick],
                 pixels: float, minor: int | bool) -> list[float]:  # fmt: skip
    """A number or time axis's minor ticks (ticks.ts: stepMinors)."""
    if len(major) < 2:
        return []
    vals = [v for v, _ in major]
    per_px = pixels / (hi - lo)
    out: list[float] = []

    def between(a: float, step: float, n: int, start: float, to: float) -> None:
        sub = step / n if n else 0.0
        if not n >= 2 or sub * per_px < MINOR_GAP:
            return
        k = math.ceil((start - a) / sub - 1e-9)
        while a + k * sub <= to + sub * 1e-9 and len(out) < 2000:
            if k % n:
                out.append(a + k * sub)
            k += 1

    if kind == "time":
        ts = [v + origin for v in vals]
        dates = [_date(t) for t in ts]
        gap = ts[1] - ts[0]
        if gap >= 28 * DAY and all(t % DAY == 0 and d.day == 1
                                   for t, d in zip(ts, dates, strict=True)):  # fmt: skip
            index = [d.year * 12 + d.month - 1 for d in dates]
            months = index[1] - index[0]
            n = ((4 if months == 12 else number_parts(months / 12)) if months % 12 == 0
                 else months if months > 1 else 0) if minor is True else int(minor)  # fmt: skip
            if not n >= 2 or months % n:
                return []
            sub = months // n
            if sub * 28 * DAY * per_px < MINOR_GAP:
                return []
            first = _date(lo + origin)
            m = first.year * 12 + first.month - 1
            while len(out) < 2000:
                t = _utc(m // 12, m % 12)
                if t > hi + origin:
                    break
                k = m - index[0]
                if t >= lo + origin and k % sub == 0 and k % months:
                    out.append(t - origin)
                m += 1
            return out
        between(vals[0], gap, _fixed_parts(gap) if minor is True else int(minor), lo, hi)
        return out
    gaps = [b - a for a, b in itertools.pairwise(vals)]
    if all(abs(g - gaps[0]) <= 1e-9 * abs(gaps[0]) for g in gaps):
        between(vals[0], gaps[0], number_parts(gaps[0]) if minor is True else int(minor), lo, hi)
    else:  # ticks given unevenly: each gap cut alike
        for i, g in enumerate(gaps):
            if g > 0:
                between(vals[i], g, number_parts(g) if minor is True else int(minor),
                        vals[i], vals[i + 1])  # fmt: skip
    return out


def _band_ticks(lo: float, hi: float, levels: list[str], count: int) -> list[Tick]:
    first = max(0, math.ceil(lo))
    last = min(len(levels) - 1, math.floor(hi))
    n = last - first + 1
    if n <= 0:
        return []
    every = max(1, math.ceil(n / count))
    return [(float(i), levels[i]) for i in range(first, last + 1, every)]


SECOND = 1000
MINUTE = 60 * SECOND
HOUR = 60 * MINUTE
DAY = 24 * HOUR
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FIXED = [
    1, 2, 5, 10, 20, 50, 100, 200, 500,
    SECOND, 2 * SECOND, 5 * SECOND, 15 * SECOND, 30 * SECOND,
    MINUTE, 2 * MINUTE, 5 * MINUTE, 15 * MINUTE, 30 * MINUTE,
    HOUR, 3 * HOUR, 6 * HOUR, 12 * HOUR,
    DAY, 2 * DAY, 7 * DAY,
]  # fmt: skip
_EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.UTC)


def _date(t: float) -> dt.datetime:
    return _EPOCH + dt.timedelta(milliseconds=math.floor(t))


def _utc(year: int, month: int) -> float:
    """``Date.UTC(year, month, 1)``, month from 0."""
    year += month // 12
    month %= 12
    return (dt.datetime(year, month + 1, 1, tzinfo=dt.UTC) - _EPOCH) / dt.timedelta(milliseconds=1)


def _time_steps(most: float) -> list[tuple[str, float, float]]:
    """The time steps from 1 ms to ``most`` ms, smallest first: (kind, size, length in ms),
    kind "fixed" (size: ms), "months" or "years" (drawing.ts: timeSteps)."""
    out = [("fixed", float(ms), float(ms)) for ms in FIXED]
    out += [("months", float(m), m * 30 * DAY) for m in (1, 2, 3, 6)]
    p = 1
    while True:
        out += [("years", float(m * p), m * p * 365.25 * DAY) for m in (1, 2, 5)]
        if p * 365.25 * DAY > most:
            return out
        p *= 10


def _time_every(every: Sequence[Any], least: float) -> tuple[str, float]:
    """A time step given (``axis(every=)``), as many times itself as keeps its ticks
    ``least`` ms apart (ticks.ts: timeEvery)."""
    unit, n = str(every[0]), float(every[1])
    length = n if unit == "fixed" else n * 28 * DAY if unit == "months" else n * 365 * DAY
    k = math.ceil(least / length - 1e-9) if 0 < length < least else 1
    return unit, n * k


def _time_ticks(lo: float, hi: float, count: int) -> list[Tick]:
    """The calendar step nearest the span over ``count``, smaller while it gives fewer than
    two ticks (ticks.ts: timeTicks)."""
    target = (hi - lo) / count
    steps = _time_steps(target * 10)
    best = 0
    for i, (_, _, ms) in enumerate(steps):
        if abs(math.log(ms / target)) < abs(math.log(steps[best][2] / target)):
            best = i
    out = _time_ticks_by(lo, hi, steps[best][0], steps[best][1])
    i = best - 1
    while len(out) < 2 and i >= 0:
        out = _time_ticks_by(lo, hi, steps[i][0], steps[i][1])
        i -= 1
    return out


def _time_ticks_by(lo: float, hi: float, kind: str, size: float) -> list[Tick]:
    out: list[Tick] = []
    try:
        if kind == "fixed":
            shift = 4 * DAY if size % (7 * DAY) == 0 else 0  # weeks start on Mondays
            t = math.ceil((lo - shift) / size) * size + shift
            while t <= hi and len(out) < 1000:
                out.append((float(t), _time_label(t, size)))
                t += size
            return out
        if kind == "months":
            d = _date(lo)
            y, m = d.year, d.month - 1
            while len(out) < 1000:
                if m == 12:
                    m, y = 0, y + 1
                t = _utc(y, m)
                if t > hi:
                    break
                if t >= lo and m % size == 0:
                    out.append((t, str(y) if m == 0 else MONTHS[m]))
                m += 1
            return out
        year = math.ceil(_date(lo).year / size) * size
        while len(out) < 1000:
            t = _utc(int(year), 0)
            if t > hi:
                break
            if t >= lo:
                out.append((t, _js(year)))
            year += size
    except (OverflowError, ValueError):  # beyond the years datetime knows
        pass
    return out


def _time_label(t: float, step: float) -> str:
    d = _date(t)
    hm = f"{d.hour:02d}:{d.minute:02d}"
    day = f"{MONTHS[d.month - 1]} {d.day}"
    if step < SECOND:
        return f"{hm}:{d.second:02d}.{d.microsecond // 1000:03d}"
    if step < MINUTE:
        return f"{hm}:{d.second:02d}"
    if step < DAY:
        return day if t % DAY == 0 else hm
    return day


# ---- layout (layout.ts) ---------------------------------------------------------------------


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float


@dataclass
class PanelBox:
    index: int
    rect: Rect
    show_x: bool
    show_y: bool
    strip: Rect | None
    label: str
    note: str = ""
    """A paged wrap's value of the statistic sorted by, at the strip's right end."""
    pinned: bool = False
    """Pinned first on every page: a pin at its strip's left."""
    y_axis_x: float | None = None
    """Where its y axis's labels may start (left), or None: it draws none."""
    show_x_top: bool = False
    """An x axis over it, between its strip and it (``axis(side=)``)."""
    show_y_right: bool = False
    """A y axis right of it."""
    tick_edges: tuple[str, ...] = ()
    """Edges with the axis's ticks alone (``axis(panels="ticks")``), into the gap."""


SIDES = ("bottom", "top", "left", "right")


def axis_on(spec: dict[str, Any], axis: str, k: int, side: str) -> bool:
    """Whether column (x) or row (y) ``k``'s axis goes on ``side`` (layout.ts: axisOn)."""
    ax = spec[axis]
    first = ax.get("side") or ("bottom" if axis == "x" else "left")
    if ax.get("panels") == "alternate":
        return (k % 2 == 0) == (side == first)
    return first in (side, "both")


def panel_edges(spec: dict[str, Any], panels: list[dict[str, Any]],
                at: dict[tuple[int, int], int]) -> list[dict[str, str | None]]:  # fmt: skip
    """Each panel's edges: ``"axis"``, ``"ticks"`` or None (layout.ts: panelEdges)."""
    out = []
    for p in panels:

        def edge(axis: str, side: str, dr: int, dc: int, p: dict[str, Any] = p) -> str | None:
            if not spec[axis].get("show", True) or not axis_on(
                spec, axis, p["col"] if axis == "x" else p["row"], side
            ):
                return None
            n = at.get((p["row"] + dr, p["col"] + dc))
            g = "xg" if axis == "x" else "yg"
            mode = spec[axis].get("panels") or "outer"
            if n is None or panels[n][g] != p[g] or mode == "all":
                return "axis"
            return "ticks" if mode == "ticks" else None

        out.append({"bottom": edge("x", "bottom", 1, 0), "top": edge("x", "top", -1, 0),
                    "left": edge("y", "left", 0, -1),
                    "right": edge("y", "right", 0, 1)})  # fmt: skip
    return out


@dataclass(frozen=True)
class Frame:
    """The panels' box (not their strips or axes) lined up with other plots' in a figure:
    its left edge at least at ``left``, its top at least at ``top``, and its right edge
    ``right`` px from the plot's right, or further if it must (layout.ts: Frame)."""

    left: float
    top: float
    right: float


def panels_box(lay: Layout) -> Rect:
    """The box of a layout's panels (not their strips or axes): what a figure lines up
    (layout.ts: panelsBox)."""
    rects = [b.rect for b in lay.panels]
    if not rects:
        return Rect(0, 0, 0, 0)
    x0 = min(r.x for r in rects)
    y0 = min(r.y for r in rects)
    x1 = max(r.x + r.w for r in rects)
    y1 = max(r.y + r.h for r in rects)
    return Rect(x0, y0, x1 - x0, y1 - y0)


@dataclass
class Strip:
    rect: Rect
    label: str
    vertical: bool
    """Its text turned on its side (``row_labels="side"``)."""
    side: str = "top"
    """Over the columns (``"top"``) or right of the rows (``"right"``)."""
    span: bool = False
    """It spans several panels (a nested strip's outer level)."""
    pin: bool = False
    """A pinned panel's: a pin before its label."""


@dataclass
class Layout:
    width: float
    height: float
    panels: list[PanelBox]
    strips: list[Strip]
    x_title: tuple[float, float] | None
    y_title: tuple[float, float] | None
    spare: Rect | None
    x_axis_h: float = 0
    x_labels: str = "flat"
    """How a band x axis sets its labels: ``"flat"``, ``"wrap"`` or ``"angle"``."""
    font_size: float = FONT_SIZE
    """The panels' text size (px): the look's, or stepped with the panels' width."""


def panel_name(spec: dict[str, Any], index: int) -> str:
    p = spec["panels"][index]
    return " · ".join(p["keys"]) or p["label"] or f"panel {index + 1}"


def _y_labels_width(spec: dict[str, Any], domain: list[float], h: float | None,
                    fs: float) -> float:  # fmt: skip
    y = spec["y"]
    if not y.get("show", True):
        return 0.0
    if y.get("labels") == "none":
        return TICK + 4
    count = (1000 if y["kind"] == "band" else 5 if h is None
             else y_tick_count(y["kind"], domain[0], domain[1], h, spacing_of(y, "y")))  # fmt: skip
    labels = ticks(y["kind"], domain[0], domain[1], y["origin"], count, y["levels"],
                   y.get("format"), **tick_options(y, h or 0.0))  # fmt: skip
    return math.ceil(max([0.0, *(text_width(s, fs) for _, s in labels)])) + TICK + 4


def look_of(spec: dict[str, Any]) -> dict[str, Any]:
    """The spec's look (theme.py, look.ts): a preset's, with what the spec sets over it;
    its text size in pixels, the context applied (as ``Theme.spec`` sends it)."""
    t = spec.get("theme")
    if not t:
        look = PRESETS["minimal"]
    elif isinstance(t, str):
        look = PRESETS.get(t, PRESETS["minimal"])
    else:
        look = {**PRESETS[t.get("base") or "minimal"], **t}
    if "font_step" not in look:  # a preset's: "auto" or pixels, and a context
        size, k = look["font_size"], CONTEXTS[look.get("context") or "notebook"]
        auto = size == "auto"
        look = {**look, "font_size": (FONT_SIZE if auto else float(size)) * k,
                "font_step": auto, "mark_scale": k}  # fmt: skip
    return look


ANGLE_MAX = 90
"""The longest an angled x label gets (px); a longer one is cut."""
SQRT1_2 = math.sqrt(0.5)


def wrap_label(label: str) -> list[str]:
    """A label on two lines, split at the space nearest its middle (one line: no space)."""
    spaces = [i for i, c in enumerate(label) if c == " "]
    if not spaces:
        return [label]
    best = spaces[0]
    for i in spaces[1:]:
        if abs(i - len(label) / 2) < abs(best - len(label) / 2):
            best = i
    return [label[:best], label[best + 1 :]]


def x_label_mode(spec: dict[str, Any], panel_w: float, fs: float = FONT_SIZE) -> tuple[str, float]:
    """How a band x axis ``panel_w`` px wide sets its labels, and the axis's height: side by
    side when the longest fits its band (estimated, as the ticks thin them), else on two
    lines when each fits, else at 45 degrees (layout.ts: xLabelMode)."""
    flat = fs + TICK + 6
    levels = spec["x"]["levels"] if spec["x"]["kind"] == "band" else None
    want = spec["x"].get("labels")
    if want == "none":
        return "none", TICK + 4
    if want == "flat":
        return "flat", flat
    if want == "wrap":
        return "wrap", flat + _round(fs * 1.2)
    if want == "angle":
        return _angled(levels or x_label_texts(spec, panel_w), spec, fs)
    if not levels:
        return "flat", flat
    per = panel_w / len(levels)
    if max(len(lv) for lv in levels) * 0.6 * fs + 10 <= per:
        return "flat", flat

    def fits(t: str) -> bool:
        return text_width(t, fs) + 4 <= per

    if all(fits(lv) or all(fits(t) for t in wrap_label(lv)) for lv in levels):
        return "wrap", flat + _round(fs * 1.2)
    return _angled(levels, spec, fs)


def _angled(texts: list[str], spec: dict[str, Any], fs: float) -> tuple[str, float]:
    """An axis of labels at its angle (layout.ts: angled)."""
    a = angle_of(spec)
    widest = min(ANGLE_MAX, max([0.0, *(text_width(t, fs) for t in texts)]))
    return "angle", math.ceil(widest * math.sin(a) + fs * math.cos(a)) + TICK + 6


def angle_of(spec: dict[str, Any]) -> float:
    """Angled x labels' angle, in radians (``axis(angle=)``; 45 degrees)."""
    return (spec["x"].get("angle") or 45) * math.pi / 180


def x_label_texts(spec: dict[str, Any], panel_w: float) -> list[str]:
    """The labels a number or time x axis shows over its panels' ranges (the first 50)
    (layout.ts: xLabelTexts)."""
    ax = spec["x"]
    out: dict[str, None] = {}
    count = max(3, math.floor(panel_w / spacing_of(ax, "x")))
    placed = period_ticks if ax.get("period") else ticks
    for p in spec["panels"][:50]:
        shown = placed(ax["kind"], p["x"][0], p["x"][1], ax["origin"], count, ax["levels"],
                       ax.get("format"), **tick_options(ax, panel_w))  # fmt: skip
        out.update(dict.fromkeys(label for _, label in shown))
    return list(out)


def _y_title_room(spec: dict[str, Any], fs: float) -> tuple[float, float]:
    """The width of the column left of the plot holding the y title on its side, or the
    height of the line over the plot holding it level."""
    if not spec["y"]["title"]:
        return 0, 0
    if look_of(spec)["y_title"] == "side":
        return _round(fs * 1.4 + 4), 0
    return 0, _round(fs * 1.4 + 2)


def _y_title_at(spec: dict[str, Any], fs: float, side: tuple[float, float],
                left: float, top: float | None = None) -> tuple[float, float] | None:  # fmt: skip
    """Where the y title goes: on its side at ``side``, or level at the left of the line over
    the plot, from ``left``, the line ending at ``top`` (default: its own height down)."""
    w, h = _y_title_room(spec, fs)
    return side if w else (left, (6 + h if top is None else top) - h / 2) if h else None


def panel_shape(spec: dict[str, Any]) -> float | None:
    """The panels' shape, height over width, that full screen and an opened panel keep: the
    spec's aspect, unless its height or panel_height sets their height instead."""
    aspect = spec.get("aspect")
    return aspect if aspect and not spec.get("height") and not spec.get("panel_height") else None


def layout(spec: dict[str, Any], width: float, height: float | None = None,
           focused: int | None = None, page: list[int] | None = None,
           frame: Frame | None = None) -> Layout:  # fmt: skip
    """Where the panels, strips and titles sit, ``width`` px wide; ``height``: the plot's
    height, overriding the spec's; ``focused``: that panel alone; ``page``: a paged wrap's
    panels on the page shown (default: the first page's); ``frame``: where the panels' box
    goes, lined up with other plots' in a figure (not an opened panel's).

    The panels' text is the look's size; ``"auto"`` text (``font_step``) steps from it, to
    11/12 of it when the panels would be under ``NARROW`` px wide (a paged wrap's: those of
    its first page, so every page, even an empty one, has the same) and to 13/12 in an
    opened panel (layout.ts: layout). At equal units, the labels' room is measured on the
    ranges the panels start at, which their sizes widen: so laid out twice."""
    lay = _layout_once(spec, width, height, focused, page, frame)
    if not spec.get("equal"):
        return lay
    panels = list(spec["panels"])
    for box, (x, y) in zip(lay.panels, _ranges(spec, lay, {}), strict=True):
        panels[box.index] = {**panels[box.index], "x": x, "y": y}
    return _layout_once({**spec, "panels": panels}, width, height, focused, page, frame)


def _layout_once(spec: dict[str, Any], width: float, height: float | None,
                 focused: int | None, page: list[int] | None,
                 frame: Frame | None) -> Layout:  # fmt: skip
    look = look_of(spec)
    base = look["font_size"]
    one = focused is not None and 0 <= focused < len(spec["panels"])

    def at(fs: float, page: list[int] | None = page) -> Layout:
        if one:
            assert focused is not None
            return _focus_layout(spec, width, height, focused, fs)
        return _layout_at(spec, width, height, page, fs, frame)

    if not look["font_step"]:
        return at(base)
    if one:
        return at(base * 13 / 12)
    lay = at(base)
    probe = at(base, None) if page is not None else lay
    narrowest = min([b.rect.w for b in probe.panels], default=math.inf)
    return at(base * 11 / 12) if narrowest < NARROW * base / 12 else lay


def _layout_at(spec: dict[str, Any], width: float, height: float | None,
               page: list[int] | None, fs: float,
               frame: Frame | None = None) -> Layout:  # fmt: skip
    grid = spec["grid"]
    pages = spec.get("pages")
    shown: list[int] | None = None
    panels = spec["panels"]
    if pages:  # the page's panels in turn, on a grid of the page's size
        per = pages["rows"] * pages["cols"]
        shown = page if page is not None else \
            page_list(range(len(panels)), per, pages.get("groups"))[0]  # fmt: skip
        if pages.get("grid"):  # a grid's page: each cell in its place
            panels = [spec["panels"][index] for index in shown]
        else:
            panels: list[dict[str, Any]] = []
            for k, index in enumerate(shown):
                r, c = place(k, pages["rows"], pages["cols"], grid.get("dir", "lt"))
                panels.append({**spec["panels"][index], "row": r, "col": c})
    look = look_of(spec)
    GAP = look["panel_gap"]
    rows = max(1, pages["rows"] if pages else grid["rows"])
    cols = max(1, pages["cols"] if pages else grid["cols"])
    at = {(p["row"], p["col"]): i for i, p in enumerate(panels)}

    edges = panel_edges(spec, panels, at)
    show_x = [e["bottom"] == "axis" for e in edges]
    show_y = [e["left"] == "axis" for e in edges]
    show_top = [e["top"] == "axis" for e in edges]
    show_right = [e["right"] == "axis" for e in edges]

    y_label = [_y_labels_width(spec, p["y"], None, fs) if show_y[i] else 0.0
               for i, p in enumerate(panels)]  # fmt: skip
    y_right_label = [_y_labels_width(spec, p["y"], None, fs) if show_right[i] else 0.0
                     for i, p in enumerate(panels)]  # fmt: skip
    y_axis = [0.0] * cols
    y_right = [0.0] * cols

    def gutters() -> None:
        for c in range(cols):
            y_axis[c] = y_right[c] = 0.0
        for i, p in enumerate(panels):
            c = p["col"]
            if show_y[i] and not (c > 0 and (p["row"], c - 1) not in at):
                y_axis[c] = max(y_axis[c], y_label[i])
            if show_right[i] and not (c < cols - 1 and (p["row"], c + 1) not in at):
                y_right[c] = max(y_right[c], y_right_label[i])

    gutters()
    x_axis_h = fs + TICK + 6
    x_labels = "flat"
    row_has_x = [False] * rows
    row_has_top = [False] * rows
    for i, p in enumerate(panels):
        if show_x[i] and (p["row"] == rows - 1 or (p["row"] + 1, p["col"]) in at):
            row_has_x[p["row"]] = True
        if show_top[i]:
            row_has_top[p["row"]] = True
    if pages:  # a short last page keeps the full pages' height
        if any(axis_on(spec, "x", c, "bottom") for c in range(cols)):
            row_has_x[rows - 1] = True
        if spec["x"].get("show", True) and any(axis_on(spec, "x", c, "top") for c in range(cols)):
            row_has_top[0] = True

    strip_h = _round(fs * 1.5 + 4)
    nested = grid.get("strips") != "joined"
    own = bool(grid.get("strip_label"))  # each panel's own strip, and no others
    start = grid.get("strip_from", 0)

    def depth(keys: list[list[str]] | None) -> int:
        return max(1, len(keys[0]) if keys else 1) if nested else 1

    wrap_depth = 1 if own else depth([panels[0]["keys"][start:]] if panels else None) \
        if grid["kind"] == "wrap" else 0  # fmt: skip
    col_depth = depth(grid.get("col_keys")) \
        if not own and grid["kind"] == "grid" and grid.get("col_labels") else 0  # fmt: skip
    row_depth = depth(grid.get("row_keys")) \
        if not own and grid["kind"] == "grid" and grid.get("row_labels") else 0  # fmt: skip
    wrap_strip = wrap_depth * strip_h
    top_strip = col_depth * strip_h
    # the row strips' widths, outermost level first: on their side, a strip's height; level,
    # as wide as their longest label
    row_w: list[float] = []
    for k in range(row_depth):
        if look["row_labels"] == "side":
            row_w.append(strip_h)
            continue
        labels = grid["row_labels"] if row_depth == 1 else [keys[k] for keys in grid["row_keys"]]
        widest = max([0.0, *(text_width(label, fs) for label in labels)])
        bold = BOLD if look["strip_bold"] else 1
        row_w.append(min(ROW_LABEL_MAX, math.ceil(widest * bold) + 2 * STRIP_PAD + 4))
    right_strip = sum(row_w)
    x_title_h = _round(fs * 1.4 + 4) if spec["x"]["title"] else 0
    y_title_w, y_title_h = _y_title_room(spec, fs)
    # in a figure (frame): the panels' box moved right and down, and its right edge in, to
    # line up with the other plots' (layout.ts)
    left_most = 4 + y_title_w
    left = left_most
    gap_right = GAP if right_strip else 0
    right = 10
    top = max(6 + y_title_h, frame.top - top_strip - wrap_strip if frame else 0)
    bottom = 4 + x_title_h

    def axis_rows_of(h: float) -> float:
        return sum((h if row_has_x[r] else 0) + (h if row_has_top[r] else 0) for r in range(rows))

    axis_rows = axis_rows_of(x_axis_h)

    def line_up() -> None:
        nonlocal left, right
        if frame:
            left = max(left_most, frame.left - y_axis[0])
            right = max(10, frame.right - right_strip - gap_right - y_right[cols - 1])

    line_up()

    shape = panel_shape(spec)

    def free_width() -> float:  # the width the panels share
        return (width - left - right - sum(y_axis) - sum(y_right) - (cols - 1) * GAP - right_strip
                - (GAP if right_strip else 0))  # fmt: skip

    def panel_size() -> tuple[float, float]:
        w = max(MIN_PANEL, math.floor(free_width() / cols))
        fixed = top + bottom + top_strip + axis_rows + rows * wrap_strip + (rows - 1) * GAP
        if height:
            h = (height - fixed) / rows
            # the panels' shape kept, as large as fits: narrower when the height is too low
            if shape and w * shape <= h:
                h = w * shape
            elif shape:
                w = max(MIN_PANEL, math.floor(h / shape))
        elif spec.get("panel_height"):
            h = spec["panel_height"]
        elif spec.get("height"):
            h = (spec["height"] - fixed) / rows
        elif spec.get("aspect"):
            h = w * spec["aspect"]
        else:
            h = min(300, max(90, w * 0.62))
        return w, max(MIN_PANEL, math.floor(h))

    # space=: each column's share of the width by its x range, each row's of the height by
    # its y range (the widest panel's of a column, the highest's of a row; layout.ts)
    space = spec.get("space") or {}
    col_span = [0.0] * cols
    row_span = [0.0] * rows
    for p in panels:
        col_span[p["col"]] = max(col_span[p["col"]], _span(p["x"]))
        row_span[p["row"]] = max(row_span[p["row"]], _span(p["y"]))
    col_share = _shares(col_span, bool(space.get("x")))
    row_share = _shares(row_span, bool(space.get("y")))

    def sizes(w: float, h: float) -> tuple[list[float], list[float]]:
        return ([max(MIN_PANEL, math.floor(w * s)) for s in col_share],
                [max(MIN_PANEL, math.floor(h * s)) for s in row_share])  # fmt: skip

    pw, ph = panel_size()
    col_w, row_h = sizes(pw, ph)
    for i, p in enumerate(panels):
        if show_y[i]:
            y_label[i] = max(y_label[i], _y_labels_width(spec, p["y"], row_h[p["row"]], fs))
        if show_right[i]:
            y_right_label[i] = max(y_right_label[i],
                                   _y_labels_width(spec, p["y"], row_h[p["row"]], fs))  # fmt: skip
    gutters()
    line_up()
    pw, ph = panel_size()
    col_w, row_h = sizes(pw, ph)
    # categories that don't fit side by side: on two lines or angled, the axis that high
    # (space="free_x": every band as wide, the narrowest of them all otherwise)
    levels = spec["x"].get("levels")
    bands_w = pw * cols * len(levels) / sum(col_span) if space.get("x") and levels else pw
    x_labels, x_axis_h = x_label_mode(spec, bands_w, fs)
    if x_labels != "flat":
        axis_rows = axis_rows_of(x_axis_h)
        pw, ph = panel_size()
        col_w, row_h = sizes(pw, ph)
    if frame and not shape:  # the pixels the widths rounded off: the right edge lined up
        spare = math.floor(free_width() - sum(col_w))
        for c in range(min(spare, cols)):
            col_w[c] += 1
    shift = max(0, math.floor((free_width() - sum(col_w)) / 2))  # narrowed panels: centred

    col_x: list[float] = []
    x = float(left + shift)
    for c in range(cols):
        x += y_axis[c]
        col_x.append(x)
        x += col_w[c] + y_right[c] + GAP
    row_y: list[float] = []
    y = float(top + top_strip)
    for r in range(rows):
        y += wrap_strip + (x_axis_h if row_has_top[r] else 0)
        row_y.append(y)
        y += row_h[r] + (x_axis_h if row_has_x[r] else 0) + GAP
    plot_bottom = y - GAP
    plot_right = col_x[cols - 1] + col_w[cols - 1] + y_right[cols - 1]

    def top_of(r: int) -> float:  # a row's top axes: between its strips and its panels
        return x_axis_h if row_has_top[r] else 0

    boxes = []
    for i, p in enumerate(panels):
        pw, ph = col_w[p["col"]], row_h[p["row"]]
        rect = Rect(col_x[p["col"]], row_y[p["row"]], pw, ph)
        # a wrap's own strip: its innermost level's (the outer levels': strips over it)
        strip = Rect(rect.x, rect.y - top_of(p["row"]) - strip_h, pw, strip_h - 1) \
            if wrap_strip else None  # fmt: skip
        index = shown[i] if shown is not None else i
        label = p.get("strip", p["label"]) if own \
            else p["keys"][-1] if wrap_depth > 1 else p["label"]  # fmt: skip
        y_axis_x = rect.x - y_label[i] if show_y[i] else None
        boxes.append(PanelBox(index, rect, show_x[i], show_y[i], strip, label,
                              y_axis_x=y_axis_x, show_x_top=show_top[i],
                              show_y_right=show_right[i],
                              tick_edges=tuple(e for e in SIDES
                                               if edges[i][e] == "ticks")))  # fmt: skip
    strips = []
    if col_depth == 1:
        for c, label in enumerate(grid["col_labels"]):
            strips.append(Strip(Rect(col_x[c], top, col_w[c], strip_h - 1), label, False))
    elif col_depth > 1:
        for k, a, b in nest(grid["col_keys"], col_depth):
            strips.append(Strip(Rect(col_x[a], top + k * strip_h, col_x[b] + col_w[b] - col_x[a],
                                     strip_h - 1), grid["col_keys"][a][k], False,
                                span=b > a))  # fmt: skip
    vertical = look["row_labels"] == "side"

    def row_x(k: int) -> float:  # a level's strips: right of the inner levels' (outermost last)
        return plot_right + GAP + sum(row_w[k + 1 :])

    if row_depth == 1:
        for r, label in enumerate(grid["row_labels"]):
            strips.append(Strip(Rect(row_x(0), row_y[r], row_w[0] - 1, row_h[r]), label, vertical,
                                side="right"))  # fmt: skip
    elif row_depth > 1:
        for k, a, b in nest(grid["row_keys"], row_depth):
            strips.append(Strip(Rect(row_x(k), row_y[a], row_w[k] - 1,
                                     row_y[b] + row_h[b] - row_y[a]),
                                grid["row_keys"][a][k], vertical, side="right",
                                span=b > a))  # fmt: skip
    if wrap_depth > 1:  # the outer levels' strips over the panels side by side sharing them
        for r in range(rows):
            in_row = sorted((p for p in panels if p["row"] == r), key=lambda p: p["col"])
            runs: list[list[dict[str, Any]]] = []
            for i, p in enumerate(in_row):
                if i and p["col"] == in_row[i - 1]["col"] + 1:
                    runs[-1].append(p)
                else:
                    runs.append([p])
            for run in runs:
                keys = [p["keys"][start:] for p in run]
                for k, a, b in nest(keys, wrap_depth - 1):
                    x0 = col_x[run[a]["col"]]
                    x1 = col_x[run[b]["col"]] + col_w[run[b]["col"]]
                    sy = row_y[r] - top_of(r) - wrap_strip + k * strip_h
                    strips.append(Strip(Rect(x0, sy, x1 - x0,
                                             strip_h - 1), keys[a][k], False,
                                        span=b > a))  # fmt: skip

    spare = None
    if grid["kind"] == "wrap" and panels and not pages:
        last = rows - 1
        used = max((p["col"] + 1 for p in panels if p["row"] == last), default=0)
        if 0 < used < cols:
            sx = col_x[used] - y_axis[used] + 8
            sy = (row_y[last - 1] + row_h[last - 1] + x_axis_h + GAP if last > 0
                  else row_y[last] - top_of(last) - wrap_strip)  # fmt: skip
            sb = row_y[last] + row_h[last]
            if plot_right - sx >= 60 and sb - sy >= 30:
                spare = Rect(sx, sy, plot_right - sx, sb - sy)

    centre_x = plot_right if look["x_title"] == "end" else (col_x[0] + plot_right) / 2
    centre_y = (top + top_strip + plot_bottom) / 2
    # more columns than fit at MIN_PANEL: as wide as they need, never cut off (layout.ts)
    needed = plot_right + (GAP + right_strip if right_strip else 0) + 10
    return Layout(
        width=math.ceil(needed) if needed > width + 0.5 else width,
        height=math.ceil(plot_bottom + bottom + 2),
        panels=boxes,
        strips=strips,
        x_title=(centre_x, plot_bottom + x_title_h - 2) if x_title_h else None,
        y_title=_y_title_at(
            spec, fs, (left - left_most + shift + 4 + fs, centre_y), left + shift, top
        ),
        spare=spare,
        x_axis_h=x_axis_h,
        x_labels=x_labels,
        font_size=fs,
    )


def _span(domain: list[float]) -> float:
    return max(1e-12, abs(domain[1] - domain[0]))


def _shares(spans: list[float], on: bool) -> list[float]:
    """Each column's (row's) share of the panels' width (height), as a multiple of an even
    share: by its range with ``space``, else 1 each (one without panels: the mean)."""
    known = [s for s in spans if s > 0]
    mean = sum(known) / len(known) if known else 1.0
    of = [(s or mean) if on else 1.0 for s in spans]
    return [s * len(of) / sum(of) for s in of]


def nest(keys: list[list[str]], depth: int) -> list[tuple[int, int, int]]:
    """Nested strips: for each of the first ``depth`` levels, the runs of items in turn whose
    levels up to it are the same, as (level, first, last)."""
    out = []
    for k in range(depth):
        a = 0
        for i in range(1, len(keys) + 1):
            if i < len(keys) and keys[i][: k + 1] == keys[a][: k + 1]:
                continue
            out.append((k, a, i - 1))
            a = i
    return out


def _focus_layout(spec: dict[str, Any], width: float, height: float | None,
                  index: int, fs: float) -> Layout:  # fmt: skip
    p = spec["panels"][index]
    strip_h = _round(fs * 1.5 + 4)
    x_title_h = _round(fs * 1.4 + 4) if spec["x"]["title"] else 0
    y_title_w, y_title_h = _y_title_room(spec, fs)
    left, right, top, bottom = 4 + y_title_w, 10, 6 + y_title_h, 4 + x_title_h
    total = height if height is not None else 360
    x_labels, x_axis_h = x_label_mode(
        spec, width - left - right - _y_labels_width(spec, p["y"], None, fs), fs
    )
    x_axis_h = x_axis_h if spec["x"].get("show", True) else 0

    def shown(axis: str, side: str) -> bool:  # its axes on the sides given (alternate: the first's)
        return bool(spec[axis].get("show", True)) and axis_on(spec, axis, 0, side)

    xb, xt, yl, yr = (
        shown("x", "bottom"),
        shown("x", "top"),
        shown("y", "left"),
        shown("y", "right"),
    )
    top_h = x_axis_h if xt else 0
    bottom_h = 0 if xt and not xb else x_axis_h

    def left_w(h: float | None) -> float:
        return 0.0 if yr and not yl else _y_labels_width(spec, p["y"], h, fs)

    def right_w(h: float | None) -> float:
        return _y_labels_width(spec, p["y"], h, fs) if yr else 0.0

    most = max(MIN_PANEL, math.floor(total - top - strip_h - top_h - bottom_h - bottom - 2))
    h = most
    yw, yrw = left_w(h), right_w(h)
    w = max(MIN_PANEL, width - left - yw - yrw - right)
    shift = 0
    shape = panel_shape(spec)
    if shape:
        # the panel's shape, as large as fits the height given: on the whole width, or
        # narrower and centred
        def fit(yw: float) -> tuple[float, float, int]:
            room = max(MIN_PANEL, width - left - yw - yrw - right)
            if room * shape <= most:
                w, h = room, max(MIN_PANEL, math.floor(room * shape))
            else:
                w, h = max(MIN_PANEL, math.floor(most / shape)), most
            return w, h, max(0, math.floor((room - w) / 2))

        w, h, shift = fit(yw)
        yw, yrw = left_w(h), right_w(h)  # the ticks the panel's height draws
        w, h, shift = fit(yw)
    rect = Rect(left + shift + yw, top + strip_h + top_h, w, h)
    plot_bottom = rect.y + h + bottom_h
    x_end = rect.x + w if look_of(spec)["x_title"] == "end" else rect.x + w / 2
    box = PanelBox(index, rect, xb, yl, Rect(rect.x, top, w, strip_h - 1),
                   p.get("strip", panel_name(spec, index)), y_axis_x=rect.x - yw,
                   show_x_top=xt, show_y_right=yr)  # fmt: skip
    return Layout(
        width=width,
        height=math.ceil(plot_bottom + bottom + 2),
        panels=[box],
        strips=[],
        x_title=(x_end, plot_bottom + x_title_h - 2) if x_title_h else None,
        y_title=_y_title_at(spec, fs, (shift + 4 + fs, rect.y + h / 2), left + shift),
        spare=None,
        x_axis_h=x_axis_h,
        x_labels=x_labels,
        font_size=fs,
    )


# ---- the scene: the spec's layers, read from their buffers ----------------------------------


def _array(buffers: Buffers, ref: dict[str, Any]) -> np.ndarray:
    return buffers.read(ref)


@dataclass
class _Marks:
    index: int
    spec: dict[str, Any]
    kind: int
    half_width: float
    coords: np.ndarray  # (n, 4), relative to the axis origins
    starts: np.ndarray
    colors: np.ndarray  # (n, 4) uint8
    base: np.ndarray | None
    codes: np.ndarray | None
    link: np.ndarray | None
    groups: np.ndarray | None
    values: np.ndarray | None = None
    """A number colour's value per instance (a legend's range selects by it)."""
    dash: list[list[float]] | None = None
    """A dashed line's patterns (line widths), and each segment's (None: the first)."""
    dash_codes: np.ndarray | None = None
    ends: dict[str, Any] | None = None
    """A line labelled at its ends: its series' names and colour legend (labels.ts)."""
    end_series: np.ndarray | None = None
    written: dict[str, Any] | None = None
    """Lines with their values written on them: the texts (labels.ts: lineLabels)."""
    written_series: np.ndarray | None = None
    gaps: dict[int, list[LineLabel]] = field(default_factory=dict)
    """Per panel, the values written on its lines: the lines stop at them."""


@dataclass
class _Texts:
    spec: dict[str, Any]
    coords: np.ndarray
    starts: np.ndarray
    labels: list[str]
    colors: np.ndarray | None


def _scene(spec: dict[str, Any], buffers: Buffers,
           ink: str = THEMES["light"]["text"]) -> tuple[list[_Marks], list[_Texts]]:  # fmt: skip
    """The marks and texts of a spec's layers; ``ink``: the theme's text colour, of a layer
    that has none (contour lines of values; scene.ts: ``inkLines``)."""
    marks: list[_Marks] = []
    texts: list[_Texts] = []
    for index, lr in enumerate(spec["layers"]):
        kind = lr["type"]
        if kind == "rule":
            continue
        if kind == "text":
            raw = bytes(_array(buffers, lr["labels"]))
            offsets = _array(buffers, lr["offsets"])
            labels = [raw[offsets[i] : offsets[i + 1]].decode("utf-8") for i in range(lr["count"])]
            texts.append(_Texts(lr, _array(buffers, lr["coords"]), _array(buffers, lr["starts"]),
                                labels, None if lr["colors"] is None
                                else _array(buffers, lr["colors"])))  # fmt: skip
            continue
        n = lr["count"]
        color = lr["color"]
        if color["rgba"] is not None:
            colors = _array(buffers, color["rgba"]).reshape(n, 4)
        else:
            colors = np.tile(np.array(color["solid"] or rgba(ink), np.uint8), (n, 1))
        if color.get("alphas") is not None:  # an opacity column's (scene.ts, alike)
            colors = colors.copy()
            alphas = _array(buffers, color["alphas"]).astype(np.uint32)
            colors[:, 3] = (colors[:, 3].astype(np.uint32) * alphas + 127) // 255

        def opt(ref: dict[str, Any] | None) -> np.ndarray | None:
            return None if ref is None else _array(buffers, ref)

        base = None if lr.get("base") is None else _array(buffers, lr["base"]).reshape(n, 2)
        marker = lr.get("marker") if kind == "points" else None
        if marker:  # a point's shape code and size factor, as scene.ts
            shapes, sizes = opt(marker.get("shapes")), opt(marker.get("sizes"))
            code = np.full(n, float(marker["shape"])) if shapes is None else shapes
            factor = np.ones(n) if sizes is None else sizes
            base = np.stack([code.astype(np.float64), factor.astype(np.float64)], 1)
        dash = lr.get("dash") if kind == "line" else None
        widths = opt(lr.get("widths")) if kind == "line" else None
        if widths is not None:  # a width column's segments: each a share of the width (scene.ts)
            base = np.stack([np.zeros(n), widths.astype(np.float64)], 1)
        marks.append(_Marks(
            index=index,
            spec=lr,
            kind=(KIND_RECT if kind in ("bars", "rect") else KIND_TRAP if kind in ("area", "band")
                  else KIND_POINT if marker else KIND_CAPSULE),
            half_width=lr["width"] / 2 if kind == "line" else lr["size"] / 2 if kind == "points"
            else 0.0,
            coords=_array(buffers, lr["coords"]).reshape(n, 4),
            starts=_array(buffers, lr["starts"]),
            colors=colors,
            base=base,
            codes=opt(color.get("codes")),
            link=opt(lr.get("link")),
            groups=opt(lr.get("groups")),
            values=opt(color.get("values")),
            dash=None if not dash else dash["patterns"],
            dash_codes=None if not dash else opt(dash.get("codes")),
            ends=lr.get("end_labels"),
            end_series=opt((lr.get("end_labels") or {}).get("series")),
            written=lr.get("line_labels"),
            written_series=opt((lr.get("line_labels") or {}).get("series")),
        ))  # fmt: skip
    return marks, texts


# ---- the selection (selection.ts) -----------------------------------------------------------


def select(marks: list[_Marks], brush: dict[str, Any],
           legends: Sequence[dict[str, Any]]) -> list[np.ndarray | None]:  # fmt: skip
    """Per mark layer, the instances in every brush combined in this one (None: a context
    layer), as the browser selects them."""
    each = [_select_one(marks, part, legends) for part in brush_parts(brush)]
    return [None if m[0] is None else np.logical_and.reduce(m) for m in zip(*each, strict=True)]


def _select_one(marks: list[_Marks], brush: dict[str, Any],
                legends: Sequence[dict[str, Any]]) -> list[np.ndarray | None]:  # fmt: skip
    """Per mark layer, the instances a brush selects (None: a context layer), grown by link
    keys and by a summary's parts, as the browser selects them: in the brush (and its lasso),
    or within ``near`` of a point clicked."""
    legend = brush.get("legend")
    if not legend or not (legend.get("levels") or legend.get("range")):
        legend = None
    short = bool(legend and legend.get("range")) and ends_before(
        legends[legend["index"]], legend["range"])  # fmt: skip
    lasso = np.asarray(brush["lasso"], dtype=np.float64) if brush.get("lasso") else None
    # the regions selected in: the brush, or a box round each point clicked
    regions: list[tuple[tuple[float, float], tuple[float, float], Any, Any]] = []
    if brush.get("at"):
        nx, ny = (abs(float(v)) for v in brush.get("near") or (0.0, 0.0))
        for px, py, p in brush["at"]:
            regions.append(((px - nx, px + nx), (py - ny, py + ny), p, None))
    else:
        x = tuple(sorted(brush["x"])) if brush.get("x") else (-np.inf, np.inf)
        y = tuple(sorted(brush["y"])) if brush.get("y") else (-np.inf, np.inf)
        regions.append((x, y, brush.get("panel"), lasso))
    masks: list[np.ndarray | None] = []
    keys: list[np.ndarray] = []
    for layer in marks:
        if layer.spec.get("context"):
            masks.append(None)
            continue
        n = len(layer.coords)
        mask = np.zeros(n, dtype=bool)
        pin = layer.spec.get("pin")  # a rug: its values' axis only, and not clicked
        # legend entries chosen: only the marks of their colours (a number colour's range:
        # of the values in it); none in another legend's colours
        mine = legend is not None and layer.spec["color"].get("legend") == legend["index"]
        codes = layer.codes if mine and legend is not None and legend.get("levels") else None
        values = layer.values if mine and legend is not None and legend.get("range") else None
        for (x0, x1), (y0, y1), panel, poly in regions:
            lo = 0 if panel is None else int(layer.starts[panel])
            hi = n if panel is None else int(layer.starts[panel + 1])
            if (legend and codes is None and values is None) or (pin and brush.get("at")):
                hi = lo
            c = layer.coords[lo:hi]
            ax, ay, bx, by = c[:, 0], c[:, 1], c[:, 2], c[:, 3]
            if pin:
                hit = (ax >= x0) & (ax <= x1) if pin == "y" else (ay >= y0) & (ay <= y1)
            elif layer.spec["type"] == "band" and layer.base is not None:
                b = layer.base[lo:hi]
                low = np.minimum.reduce([ay, by, b[:, 0], b[:, 1]])
                high = np.maximum.reduce([ay, by, b[:, 0], b[:, 1]])
                hit = ((np.maximum(ax, bx) >= x0) & (np.minimum(ax, bx) <= x1)
                       & (high >= y0) & (low <= y1))  # fmt: skip
                if poly is not None:
                    i = np.flatnonzero(hit)
                    hit[i] = boxes_meet_polygon(np.minimum(ax, bx)[i], np.maximum(ax, bx)[i],
                                                low[i], high[i], poly)  # fmt: skip
            elif layer.kind == KIND_RECT:
                low, high = np.minimum(ay, by), np.maximum(ay, by)
                hit = ((np.maximum(ax, bx) >= x0) & (np.minimum(ax, bx) <= x1)
                       & (high >= y0) & (low <= y1))  # fmt: skip
                if poly is not None:
                    i = np.flatnonzero(hit)
                    hit[i] = boxes_meet_polygon(np.minimum(ax, bx)[i], np.maximum(ax, bx)[i],
                                                low[i], high[i], poly)  # fmt: skip
            else:
                start = (ax >= x0) & (ax <= x1) & (ay >= y0) & (ay <= y1)
                end = (bx >= x0) & (bx <= x1) & (by >= y0) & (by <= y1)
                if poly is not None:
                    i, j = np.flatnonzero(start), np.flatnonzero(end)
                    start[i] = in_polygon(ax[i], ay[i], poly)
                    end[j] = in_polygon(bx[j], by[j], poly)
                hit = start | end
            if codes is not None and legend is not None:
                hit &= np.isin(codes[lo:hi], legend["levels"])
            if values is not None and legend is not None:
                a, b = legend_range(legend["range"])
                v = values[lo:hi]
                a, b = v.dtype.type(a), v.dtype.type(b)  # (rounded as the values are)
                hit &= (v >= a) & ((v < b) if short else (v <= b))
            mask[lo:hi] |= hit
        if layer.link is not None:
            keys.append(layer.link[mask])
        masks.append(mask)
    chosen = np.unique(np.concatenate(keys)) if keys else np.array([], dtype=np.uint32)
    if len(chosen):
        for i, layer in enumerate(marks):
            mask = masks[i]
            if mask is not None and layer.link is not None:
                masks[i] = mask | np.isin(layer.link, chosen)
    families: dict[int, list[np.ndarray]] = {}
    for layer, mask in zip(marks, masks, strict=True):
        f = layer.spec.get("family")
        if mask is not None and f is not None and layer.groups is not None:
            families.setdefault(f, []).append(layer.groups[mask])
    for i, layer in enumerate(marks):
        mask = masks[i]
        f = layer.spec.get("family")
        if mask is None or f is None or layer.groups is None or f not in families:
            continue
        groups = np.unique(np.concatenate(families[f]))
        if len(groups):
            masks[i] = mask | np.isin(layer.groups, groups)
    return masks


# ---- drawing --------------------------------------------------------------------------------


@dataclass
class _View:
    panel: int
    rect: Rect
    sx: float
    ox: float
    sy: float
    oy: float
    x: tuple[float, float]
    y: tuple[float, float]


def _ranges(spec: dict[str, Any], lay: Layout, shown: dict[str, Any]) -> list[Ranges]:
    """The range each panel laid out shows: as ``shown``, or its own; at equal units
    (``aspect="equal"``) widened to them."""
    of = [spec["panels"][box.index] for box in lay.panels]
    out = [(shown.get("x", {}).get(p["xg"], p["x"]), shown.get("y", {}).get(p["yg"], p["y"]))
           for p in of]  # fmt: skip
    if not spec.get("equal"):
        return out
    links = linked_panels(spec)
    return fit_equal([links[box.index] for box in lay.panels], out,
                     [(box.rect.w, box.rect.h) for box in lay.panels])  # fmt: skip


def _views(spec: dict[str, Any], lay: Layout, shown: dict[str, Any]) -> list[_View]:
    out = []
    for box, (x, y) in zip(lay.panels, _ranges(spec, lay, shown), strict=True):
        r = box.rect
        # (scene.ts panelMap) a reversed x runs right to left, a reversed y top to bottom
        rx, ry = bool(spec["x"].get("reverse")), bool(spec["y"].get("reverse"))
        sx = (-r.w if rx else r.w) / ((x[1] - x[0]) or 1)
        sy = (r.h if ry else -r.h) / ((y[1] - y[0]) or 1)
        ox = (r.x + r.w if rx else r.x) - x[0] * sx
        oy = (r.y if ry else r.y + r.h) - y[0] * sy
        out.append(_View(box.index, r, sx, ox, sy, oy, (x[0], x[1]), (y[0], y[1])))
    return out


def _x_ticks(spec: dict[str, Any], v: _View, mode: str = "flat",
             fs: float = FONT_SIZE) -> list[Tick]:  # fmt: skip
    ax = spec["x"]
    count = max(3, math.floor(v.rect.w / spacing_of(ax, "x")))
    if ax["kind"] == "band" and ax.get("levels"):
        longest = max(len(s) for s in ax["levels"])
        shown = max(1.0, v.x[1] - v.x[0])
        per = v.rect.w / shown
        room = (0 if mode in ("wrap", "none") else fs * 1.5 * SQRT1_2 / math.sin(angle_of(spec))
                if mode == "angle" else longest * 0.6 * fs + 10)  # fmt: skip
        count = math.floor(shown / max(1, math.ceil(room / per)))
    return ticks(ax["kind"], v.x[0], v.x[1], ax["origin"], max(2, count), ax["levels"],
                 ax.get("format"), **tick_options(ax, v.rect.w))  # fmt: skip


def _x_minors(spec: dict[str, Any], v: _View) -> list[float]:
    """A view's minor x ticks (drawing.ts: xMinors)."""
    ax = spec["x"]
    if ax["kind"] != "log" and not ax.get("minor"):
        return []
    return minor_ticks(ax["kind"], *v.x, ax["origin"], _x_ticks(spec, v), v.rect.w,
                       ax.get("minor"))  # fmt: skip


def _y_minors(spec: dict[str, Any], v: _View) -> list[float]:
    ax = spec["y"]
    if ax["kind"] != "log" and not ax.get("minor"):
        return []
    return minor_ticks(ax["kind"], *v.y, ax["origin"], _y_ticks(spec, v), v.rect.h,
                       ax.get("minor"))  # fmt: skip


def _x_periods(spec: dict[str, Any], v: _View) -> list[Tick]:
    """An x axis's labels in the middle of their periods (drawing.ts: xPeriods)."""
    ax = spec["x"]
    count = max(3, math.floor(v.rect.w / spacing_of(ax, "x")))
    return period_ticks(ax["kind"], v.x[0], v.x[1], ax["origin"], count, ax["levels"],
                        ax.get("format"), **tick_options(ax, v.rect.w))  # fmt: skip


def _y_ticks(spec: dict[str, Any], v: _View) -> list[Tick]:
    ax = spec["y"]
    count = y_tick_count(ax["kind"], v.y[0], v.y[1], v.rect.h, spacing_of(ax, "y"))
    return ticks(ax["kind"], v.y[0], v.y[1], ax["origin"], count, ax["levels"], ax.get("format"),
                 **tick_options(ax, v.rect.h))  # fmt: skip


def _hex(rgb: Any) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(int(c) for c in rgb[:3]))


def _alpha(name: str, a: float) -> str:
    return f' {name}="{_n(a)}"' if a < 1 else ""


class _Svg:
    """An SVG being written: elements, and clip paths shared by their rectangles."""

    def __init__(self, width: float, height: float, fs: float = FONT_SIZE, ids: str = "") -> None:
        self.ids = ids
        """Before each id (clip paths, gradients): unique among the plots of one image."""
        self.width = width
        self.height = height
        self.fs = fs
        """The panels' text size, its text's default."""
        self.out: list[str] = []
        self.defs: list[str] = []
        self._clips: dict[tuple[str, ...], str] = {}
        self.title = ""
        self.description = ""
        """For screen readers: the plot's title and description (export.ts ``label``)."""

    def add(self, element: str) -> None:
        self.out.append(element)

    def clip(self, r: Rect) -> str:
        key = (_n(r.x), _n(r.y), _n(r.w), _n(r.h))
        if key not in self._clips:
            cid = f"{self.ids}c{len(self._clips)}"
            self._clips[key] = cid
            self.defs.append(f'<clipPath id="{cid}"><rect x="{key[0]}" y="{key[1]}" '
                             f'width="{key[2]}" height="{key[3]}"/></clipPath>')  # fmt: skip
        return f'clip-path="url(#{self._clips[key]})"'

    def open(self, attrs: str) -> None:
        self.add(f"<g {attrs}>")

    def close(self) -> None:
        self.add("</g>")

    def rect(self, r: Rect, fill: str, extra: str = "") -> None:
        self.add(f'<rect x="{_n(r.x)}" y="{_n(r.y)}" width="{_n(r.w)}" height="{_n(r.h)}" '
                 f'fill="{fill}"{extra}/>')  # fmt: skip

    def text(self, x: float, y: float, text: str, fill: str, *, size: float | None = None,
             anchor: str = "start", baseline: str = "middle", bold: bool = False,
             extra: str = "") -> None:  # fmt: skip
        size = self.fs if size is None else size
        y += {"middle": 0.35, "top": 0.8, "bottom": -0.2}.get(baseline, 0.0) * size
        attrs = f'x="{_n(x)}" y="{_n(y)}"'
        if size != self.fs:
            attrs += f' font-size="{_n(size)}"'
        if bold:
            attrs += ' font-weight="600"'
        if anchor != "start":
            attrs += f' text-anchor="{anchor}"'
        self.add(f'<text {attrs} fill="{fill}"{extra}>{escape(text)}</text>')

    def __str__(self) -> str:
        defs = f"<defs>{''.join(self.defs)}</defs>" if self.defs else ""
        w, h = _n(self.width), _n(self.height)
        role, about = "", ""
        if self.title or self.description:
            role = ' role="img"'
            about = f"<title>{escape(self.title or self.description)}</title>"
            if self.title and self.description:
                about += f"<desc>{escape(self.description)}</desc>"
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
                f'viewBox="0 0 {w} {h}" font-family="{FONT}" font-size="{_n(self.fs)}"{role}>'
                f"{about}{defs}{''.join(self.out)}</svg>")  # fmt: skip


def legend_key(lg: dict[str, Any]) -> str:
    """What makes two plots' legends the same one (figurelegend.ts: legendKey): all of it."""
    return json.dumps(lg, sort_keys=True)


def figure_legend(plots: list[Trellis], width: float, theme: str,
                  ids: str = "") -> tuple[str, float]:  # fmt: skip
    """The legends of a figure's plots, each once, as under a plot (figurelegend.ts): an SVG
    ``width`` wide and its height ("", 0: none). Not those of a plot with ``legend("none")``,
    nor those naming the lines at their ends; the entries chosen are the first plot's that
    has the legend."""
    th = THEMES[theme]
    groups: list[list[_Entry]] = []
    seen: set[str] = set()
    size = None
    for plot in plots:
        spec, _ = plot._shown_scene()
        if (spec.get("legend_position") or "auto") == "none":
            continue
        chosen = (plot._current_selection() or {}).get("legend") or None
        for index, lg in enumerate(spec["legends"]):
            key = legend_key(lg)
            if lg.get("direct") or key in seen:
                continue
            seen.add(key)
            size = size or look_of(spec)["font_size"]
            mine = {"legend": {**chosen, "index": 0}} if chosen and chosen.get("index") == index \
                else None  # fmt: skip
            groups += _legend_groups({**spec, "legends": [lg]}, mine)
    if not groups:
        return "", 0.0
    placed, h = _legend_below(groups, width)
    svg = _Svg(width, h, size or FONT_SIZE, ids)
    _draw_legend(svg, placed, 0, th)
    return str(svg), h


def grid_axes(spec: dict[str, Any]) -> tuple[bool, bool]:
    """Which axes draw grid lines (never a band's): as the look says; ``"auto"``, y, and x
    too for points (a scatter reads off both) or when y is a band (bars along x)."""
    x, y = spec["x"]["kind"] != "band", spec["y"]["kind"] != "band"
    grid = look_of(spec)["grid"]
    if grid == "auto":
        return x and (not y or any(lr["type"] == "points" for lr in spec["layers"])), y
    return x and grid in ("x", "both"), y and grid in ("y", "both")


def _draw_back(svg: _Svg, spec: dict[str, Any], views: list[_View], th: dict[str, str]) -> None:
    look = look_of(spec)
    grid_x, grid_y = grid_axes(spec)
    alpha = look["grid_opacity"]
    stroke = f'stroke="{th["text"]}" stroke-opacity="{_n(alpha)}"'
    minor_stroke = f'stroke="{th["text"]}" stroke-opacity="{_n(0.45 * alpha)}"'
    for v in views:
        r = v.rect
        if look["panel_fill"]:
            svg.rect(r, th["panel"])
        d: list[str] = []
        if grid_x:
            for value, _ in _x_ticks(spec, v, "flat", svg.fs):
                x = _round(v.ox + value * v.sx) + 0.5
                d.append(f"M{_n(x)} {_n(r.y)}V{_n(r.y + r.h)}")
        if grid_y:
            for value, _ in _y_ticks(spec, v):
                y = _round(v.oy + value * v.sy) + 0.5
                d.append(f"M{_n(r.x)} {_n(y)}H{_n(r.x + r.w)}")
        minor: list[str] = []
        if grid_x:
            for value in _x_minors(spec, v):
                x = _round(v.ox + value * v.sx) + 0.5
                minor.append(f"M{_n(x)} {_n(r.y)}V{_n(r.y + r.h)}")
        if grid_y:
            for value in _y_minors(spec, v):
                y = _round(v.oy + value * v.sy) + 0.5
                minor.append(f"M{_n(r.x)} {_n(y)}H{_n(r.x + r.w)}")
        if not d and not minor:
            continue
        svg.open(svg.clip(r))
        if d:
            svg.add(f'<path d="{"".join(d)}" fill="none" {stroke}/>')
        if minor:
            svg.add(f'<path d="{"".join(minor)}" fill="none" {minor_stroke}/>')
        svg.close()


def _swarm_marks(spec: dict[str, Any], lay: Layout, marks: list[_Marks]) -> None:
    """Swarmed points (``jitter="swarm"``) moved across their bands, at each panel's size
    and initial scales (view.ts: layOutSwarms): their coordinates themselves, so a brush
    selects them where they are drawn."""
    on_x = spec["x"]["kind"] == "band"
    for layer in marks:
        if not layer.spec.get("swarm"):
            continue
        home = layer.coords
        coords = home.copy()
        radii = layer.half_width * (layer.base[:, 1] if layer.base is not None
                                    else np.ones(len(home)))  # fmt: skip
        a, b = (0, 1) if on_x else (1, 0)
        reach = SWARM_REACH * float(layer.spec.get("slot") or 1)  # dodged: a colour's slot
        for box in lay.panels:
            p = spec["panels"][box.index]
            r = box.rect
            spans, sizes = (
                ((p["x"], p["y"]), (r.w, r.h)) if on_x else ((p["y"], p["x"]), (r.h, r.w))
            )
            # px per unit across the bands, and along the numbers (scene.ts: panelMap)
            band = abs(sizes[0] / ((spans[0][1] - spans[0][0]) or 1))
            along = abs(sizes[1] / ((spans[1][1] - spans[1][0]) or 1))
            lo, hi = int(layer.starts[box.index]), int(layer.starts[box.index + 1])
            rows = np.arange(lo, hi)
            rows = rows[np.isfinite(home[rows, 0]) & np.isfinite(home[rows, 1])]
            for c in dict.fromkeys(home[rows, a].tolist()):
                members = rows[home[rows, a] == c]
                off = swarm(home[members, b] * along, radii[members], reach * band)
                coords[members, a] = home[members, a] + off / band
                coords[members, a + 2] = coords[members, a]
        layer.coords = coords


def _sides(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Rects' low and high sides (px, at least 1 apart), to the 0.01 px they are written in;
    sides that differ by rounding alone are one."""
    low = np.minimum(a, b)
    sides = np.concatenate([low, np.maximum(np.maximum(a, b), low + 1)])
    uniq, at = np.unique(sides, return_inverse=True)
    written = np.round(uniq, 2)
    same = np.flatnonzero(np.diff(uniq) < 0.002)  # (each with the one before: no chains)
    shared = written.copy()
    shared[same + 1] = written[same]
    sides = shared[at.ravel()]
    return sides[: len(a)], sides[len(a) :]


def _draw_marks(svg: _Svg, layer: _Marks, coords: np.ndarray, colors: np.ndarray,
                views: list[_View], base_x: np.ndarray, base_y: np.ndarray,
                source: int | None = None) -> None:  # fmt: skip
    """One pass over a layer's marks in every view: runs of one colour as one path, as the
    Canvas 2D renderer draws them. ``source``: panel ``source``'s marks in every other."""
    opacity = float(layer.spec["opacity"])
    kind = layer.kind
    width = max(0.5, layer.half_width * 2)
    for v in views:
        if source is not None and v.panel == source:
            continue
        p = v.panel if source is None else source
        start, end = int(layer.starts[p]), int(layer.starts[p + 1])
        if end <= start:
            continue
        # the spec's coordinates less the panel's base, in float32, as the GPU gets them
        c = coords[start:end].astype(np.float64)
        pin = layer.spec.get("pin")
        # a pinned axis (a rug's): pixels from the panel's left or bottom edge (scene.ts)
        bx_ = 0.0 if pin == "x" else float(base_x[p])
        by_ = 0.0 if pin == "y" else float(base_y[p])
        c32 = (c - [bx_, by_, bx_, by_]).astype(np.float32).astype(np.float64)
        sx, sy = (1.0 if pin == "x" else v.sx), (-1.0 if pin == "y" else v.sy)
        ox = v.rect.x if pin == "x" else v.ox + bx_ * v.sx
        oy = v.rect.y + v.rect.h if pin == "y" else v.oy + by_ * v.sy
        ax, ay = ox + c32[:, 0] * sx, oy + c32[:, 1] * sy
        bx, by = ox + c32[:, 2] * sx, oy + c32[:, 3] * sy
        rgba = colors[start:end]
        keep = np.isfinite(ax + ay + bx + by) & (rgba[:, 3] > 0)
        r = v.rect
        reach = width / 2 + 1
        keep &= (np.maximum(ax, bx) >= r.x - reach) & (np.minimum(ax, bx) <= r.x + r.w + reach)
        ba = bb = None
        # a width column's segments: each one's width (renderer.ts; a share of the layer's)
        sized = kind == KIND_CAPSULE and layer.base is not None
        widths = np.maximum(0.5, layer.half_width * 2 * layer.base[start:end, 1]) \
            if sized and layer.base is not None else None  # fmt: skip
        # segments' arrowheads, from the whole segments: drawn after them (view.ts: arrowSet)
        arrow = layer.spec.get("arrow") if kind == KIND_CAPSULE else None
        heads = None
        if arrow:
            own = np.full(len(ax), width) if widths is None else widths
            h, hsrc = arrow_heads(ax, ay, bx, by, arrow, own)
            heads = (h, rgba[hsrc], keep[hsrc], None if widths is None else widths[hsrc])
        if layer.dash is not None:  # a dashed line: its dashes, each a capsule (channels.ts)
            codes = None if layer.dash_codes is None else layer.dash_codes[start:end]
            pieces, src = dash_pieces(ax, ay, bx, by, codes, layer.dash, width)
            ax, ay, bx, by = pieces[:, 0], pieces[:, 1], pieces[:, 2], pieces[:, 3]
            rgba = rgba[src]
            keep = keep[src]
            widths = None if widths is None else widths[src]
        if source is None and layer.gaps.get(v.panel):  # open where a value is written
            pieces, src = line_gaps(ax, ay, bx, by, layer.gaps[v.panel])
            ax, ay, bx, by = pieces[:, 0], pieces[:, 1], pieces[:, 2], pieces[:, 3]
            rgba = rgba[src]
            keep = keep[src]
        if heads is not None:
            h, h_rgba, h_keep, h_widths = heads
            ax, ay = np.concatenate([ax, h[:, 0]]), np.concatenate([ay, h[:, 1]])
            bx, by = np.concatenate([bx, h[:, 2]]), np.concatenate([by, h[:, 3]])
            rgba = np.concatenate([rgba, h_rgba])
            keep = np.concatenate([keep, h_keep])
            if widths is not None and h_widths is not None:
                widths = np.concatenate([widths, h_widths])
        if kind == KIND_TRAP and layer.base is not None:
            b = layer.base[start:end].astype(np.float64) - by_
            b32 = b.astype(np.float32).astype(np.float64)
            ba, bb = oy + b32[:, 0] * v.sy, oy + b32[:, 1] * v.sy
            keep &= np.isfinite(ba + bb)
        else:
            keep &= (np.maximum(ay, by) >= r.y - reach) & (np.minimum(ay, by) <= r.y + r.h + reach)
        idx = np.flatnonzero(keep)
        if not len(idx):
            continue
        shapes: list[str] = []
        if kind == KIND_POINT and layer.base is not None:  # each point's shape
            b = layer.base[start:end][idx]
            shapes = shape_paths(np.rint(b[:, 0]), ax[idx], ay[idx], layer.half_width * b[:, 1])
            pieces = np.zeros((len(idx), 0))
            fmt = ""
        elif kind == KIND_RECT:
            # each side where it is, not a place and a width, rounded apart: a side two tiles
            # share is then one number, and no pixel between them stays bare
            x0, x1 = _sides(ax[idx], bx[idx])
            y0, y1 = _sides(ay[idx], by[idx])
            pieces = np.stack([x0, y0, x1, y1, x0], axis=1)
            fmt = "M%.2f %.2fH%.2fV%.2fH%.2fz"
        elif kind == KIND_TRAP and ba is not None and bb is not None:
            pieces = np.stack([ax, ay, bx, by, bx, bb, ax, ba], axis=1)[idx]
            fmt = "M%.2f %.2fL%.2f %.2fL%.2f %.2fL%.2f %.2fz"
        else:
            nudge = np.where((ax == bx) & (ay == by), 0.01, 0.0)
            pieces = np.stack([ax, ay, bx + nudge, by], axis=1)[idx]
            fmt = "M%.2f %.2fL%.2f %.2f"
        packed = rgba[idx].astype(np.uint32)
        packed = (packed[:, 0] << 24) | (packed[:, 1] << 16) | (packed[:, 2] << 8) | packed[:, 3]
        changes = np.diff(packed) != 0
        if widths is not None:  # a run: one colour and one width, as canvas2d.ts strokes it
            changes |= np.diff(widths[idx]) != 0
        cuts = [0, *(np.flatnonzero(changes) + 1).tolist(), len(idx)]
        rows = pieces.tolist()
        svg.open(svg.clip(r))
        for a, z in itertools.pairwise(cuts):
            color = rgba[idx[a]]
            d = "".join(shapes[a:z]) if shapes else "".join(fmt % tuple(row) for row in rows[a:z])
            alpha = color[3] / 255 * opacity
            if kind == KIND_CAPSULE:
                stroke = width if widths is None else float(widths[idx[a]])
                svg.add(f'<path d="{d}" fill="none" stroke="{_hex(color)}" '
                        f'stroke-width="{_n(stroke)}" stroke-linecap="round"'
                        f'{_alpha("stroke-opacity", alpha)}/>')  # fmt: skip
            else:
                # rects edge to edge (tiles, cells): no seams between them
                crisp = ' shape-rendering="crispEdges"' if kind == KIND_RECT else ""
                svg.add(f'<path d="{d}" fill="{_hex(color)}"{_alpha("fill-opacity", alpha)}'
                        f"{crisp}/>")  # fmt: skip
        svg.close()


# ---- text by the data (labels.ts) ------------------------------------------------------------

END_GAP = 5.0
"""Room between a line's end and its name (px)."""


@dataclass
class EndLabel:
    """A line's series name at its last point in view (labels.ts: EndLabel)."""

    panel: int
    x: float
    y: float
    text: str
    color: str
    w: float


def end_labels(marks: list[_Marks], views: list[_View], measure: Callable[[str], float],
               fs: float) -> list[EndLabel]:  # fmt: skip
    """The names at the ends of the lines labelled so: each series once, in the panel where
    its line ends rightmost (then the top one), moved apart up or down in each panel; those
    too far from their lines left out."""
    out: list[EndLabel] = []
    for layer in marks:
        if layer.ends is None or layer.end_series is None:
            continue
        best: dict[int, tuple[_View, float, float, int]] = {}
        for v in views:
            r = v.rect
            lo, hi = int(layer.starts[v.panel]), int(layer.starts[v.panel + 1])
            if hi <= lo:
                continue
            c = layer.coords[lo:hi].astype(np.float64)
            px = v.ox + c[:, [0, 2]] * v.sx
            py = v.oy + c[:, [1, 3]] * v.sy
            ok = (px >= r.x - 0.5) & (px <= r.x + r.w + 0.5) & np.isfinite(py)
            series = layer.end_series[lo:hi]
            here: dict[int, tuple[float, float, int]] = {}
            for j, k in zip(*np.nonzero(ok), strict=True):
                s, x = int(series[j]), float(px[j, k])
                if s not in here or x > here[s][0]:
                    here[s] = (x, float(py[j, k]), lo + int(j))
            for s, (x, y, i) in here.items():
                had = best.get(s)
                if had is None or r.x > had[0].rect.x + 0.5 or \
                        (abs(r.x - had[0].rect.x) <= 0.5 and r.y < had[0].rect.y):  # fmt: skip
                    best[s] = (v, x, y, i)
        for s, (v, x, y, i) in best.items():
            r = v.rect
            text = layer.ends["names"][s] if s < len(layer.ends["names"]) else ""
            w = measure(text)
            ay = min(r.y + r.h, max(r.y, y))
            lx = max(r.x + 2, min(x + END_GAP, r.x + r.w - 2 - w))
            out.append(EndLabel(v.panel, lx, ay, text, _hex(layer.colors[i]), w))
    kept: list[EndLabel] = []
    for v in views:
        mine = [e for e in out if e.panel == v.panel]
        r = v.rect
        kept += [mine[i] for i in spread(mine, r.y + fs / 2, r.y + r.h - fs / 2, fs + 2, 2 * fs)]
    return kept


@dataclass
class LineLabel:
    """A value on its line (labels.ts: LineLabel): its middle (px), its turn and its room."""

    panel: int
    x: float
    y: float
    angle: float
    w: float
    h: float
    text: str
    color: str
    alpha: float


LABEL_SIZE = 0.9
"""A value's size on its line, as a share of the text's."""
LABEL_PAD = 3.0
"""Room between a value and the ends of its line (px)."""
LABEL_EVERY = 320.0
"""A long line has its value about this often (px)."""
_STEP = 4.0
"""Lines are looked at every so many px."""
_STUB = 3
"""The line seen on either side of its value, at least (steps)."""
_BEND = 0.04
"""The most a line may be longer than the straight way under its value (a share)."""


@dataclass
class _Run:
    """A line in view: a point every ``_STEP`` px, its layer, level and first segment."""

    layer: _Marks
    level: int
    first: int
    points: np.ndarray


def _runs(layer: _Marks, v: _View) -> list[_Run]:
    """A layer's lines as they run through a panel (labels.ts: runsOf)."""
    lo, hi = int(layer.starts[v.panel]), int(layer.starts[v.panel + 1])
    if layer.written_series is None or hi <= lo:
        return []
    c = layer.coords[lo:hi].astype(np.float64)
    r = v.rect
    a = np.stack([v.ox + c[:, 0] * v.sx - r.x, v.oy + c[:, 1] * v.sy - r.y], axis=1)
    b = np.stack([v.ox + c[:, 2] * v.sx - r.x, v.oy + c[:, 3] * v.sy - r.y], axis=1)
    t0, t1 = _inside(a, b - a, np.zeros(2), np.array([r.w, r.h]))
    level = layer.written_series[lo:hi]
    seen = (t0 <= t1) & np.isfinite(a + b).all(axis=1)
    # a line goes on from a segment to the next where they meet, in view
    on = np.zeros(len(c), dtype=bool)
    on[1:] = (c[1:, :2] == c[:-1, 2:]).all(axis=1) & (level[1:] == level[:-1]) & \
        seen[1:] & seen[:-1] & (t0[1:] <= 0) & (t1[:-1] >= 1)  # fmt: skip
    out = []
    starts = np.flatnonzero(seen & ~on)
    stops = np.r_[np.flatnonzero(~on)[1:], len(c)]
    stop_of = dict(zip(np.flatnonzero(~on).tolist(), stops.tolist(), strict=True))
    for s in starts.tolist():
        e = stop_of[s]
        ends = a[s:e] + t1[s:e, None] * (b[s:e] - a[s:e])
        pts = np.concatenate([(a[s] + t0[s] * (b[s] - a[s]))[None], ends])
        along = np.r_[0.0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]
        want = np.arange(0.0, along[-1] + 1e-9, _STEP)
        points = np.stack([np.interp(want, along, pts[:, k]) for k in (0, 1)], axis=1)
        out.append(_Run(layer, int(level[s]), lo + s, points))
    return out


def _inside(a: np.ndarray, d: np.ndarray, lo: np.ndarray,
            hi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """The shares t0..t1 of the lines from ``a`` along ``d`` that are in a box (none: t0
    above t1)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        p, q = (lo - a) / d, (hi - a) / d
    still = d == 0
    within = (a >= lo) & (a <= hi)
    near = np.where(still, np.where(within, -np.inf, np.inf), np.minimum(p, q))
    far = np.where(still, np.where(within, np.inf, -np.inf), np.maximum(p, q))
    return np.maximum(near.max(axis=1), 0.0), np.minimum(far.min(axis=1), 1.0)


def _local(x: np.ndarray, y: np.ndarray, b: LineLabel) -> np.ndarray:
    """Points from a label's middle, along it and across."""
    c, s = math.cos(b.angle), math.sin(b.angle)
    dx, dy = x - b.x, y - b.y
    return np.stack([dx * c + dy * s, -dx * s + dy * c], axis=1)


def _overlap(a: LineLabel, b: LineLabel) -> bool:
    """Whether two turned boxes overlap (separating axes)."""
    if math.hypot(a.x - b.x, a.y - b.y) > (math.hypot(a.w, a.h) + math.hypot(b.w, b.h)) / 2:
        return False
    for t in (a.angle, a.angle + math.pi / 2, b.angle, b.angle + math.pi / 2):
        c, s = math.cos(t), math.sin(t)
        reach = sum((abs(math.cos(o.angle) * c + math.sin(o.angle) * s) * o.w
                     + abs(-math.sin(o.angle) * c + math.cos(o.angle) * s) * o.h) / 2
                    for o in (a, b))  # fmt: skip
        if abs((a.x - b.x) * c + (a.y - b.y) * s) >= reach:
            return False
    return True


def line_labels(layers: list[_Marks], v: _View, fs: float) -> None:
    """The values written on the lines in a panel, into each layer's ``gaps`` (labels.ts:
    lineLabels): where a line is straight, level and away from the panel's edges, clear of
    other values, other lines and itself further on. Longer lines first; a line with no
    such place has none."""
    runs = [run for layer in layers for run in _runs(layer, v)]
    if not runs:
        return
    size = fs * LABEL_SIZE
    every = np.concatenate([run.points for run in runs])
    of = np.repeat(np.arange(len(runs)), [len(run.points) for run in runs])
    nth = np.concatenate([np.arange(len(run.points)) for run in runs])
    r = v.rect
    placed: list[LineLabel] = []
    for n in sorted(range(len(runs)), key=lambda k: -len(runs[k].points)):
        run = runs[n]
        pts, layer = run.points, run.layer
        assert layer.written is not None
        text = layer.written["names"][run.level]
        w, h = text_width(text, size) + 2 * LABEL_PAD, size
        half = math.ceil(w / 2 / _STEP)
        if len(pts) < 2 * half + 2 * _STUB:  # too short to carry its value and still be seen
            continue
        a, b, m = pts[: -2 * half], pts[2 * half :], pts[half : len(pts) - half]
        d = b - a
        bend = 2 * half * _STEP / np.maximum(np.hypot(d[:, 0], d[:, 1]), 1) - 1
        angle = np.arctan2(d[:, 1], d[:, 0])
        angle = np.where(angle > math.pi / 2, angle - math.pi, angle)
        angle = np.where(angle <= -math.pi / 2, angle + math.pi, angle)
        mid = (a + b + 2 * m) / 4
        c, s = np.abs(np.cos(angle)), np.abs(np.sin(angle))
        ex, ey = (w * c + h * s) / 2, (w * s + h * c) / 2
        edge = np.minimum(np.minimum(mid[:, 0] - ex, r.w - mid[:, 0] - ex),
                          np.minimum(mid[:, 1] - ey, r.h - mid[:, 1] - ey))  # fmt: skip
        cost = 25 * bend + angle**2 + 4 / (np.maximum(edge, 0) + 4)
        ok = (bend <= _BEND) & (edge >= 2)
        ok[:_STUB] = ok[len(ok) - _STUB :] = False
        found = np.flatnonzero(ok)
        most = max(1, math.floor(len(pts) * _STEP / LABEL_EVERY + 0.5))
        mine: list[int] = []
        color = layer.colors[run.first]
        for k in found[np.argsort(cost[found], kind="stable")].tolist():
            if len(mine) >= most:
                break
            if any(abs(o - k) * _STEP < LABEL_EVERY * 0.6 for o in mine):
                continue
            box = LineLabel(v.panel, float(mid[k, 0]), float(mid[k, 1]), float(angle[k]), w, h,
                            text, _hex(color), float(color[3]) / 255)  # fmt: skip
            if any(_overlap(o, box) for o in placed):
                continue
            under = (np.abs(_local(every[:, 0], every[:, 1], box)) < [w / 2, h / 2]).all(axis=1)
            own = (of == n) & (nth >= k - 1) & (nth <= k + 2 * half + 1)
            if (under & ~own).any():
                continue
            mine.append(k)
            placed.append(box)
            layer.gaps.setdefault(v.panel, []).append(box)
    for box in placed:  # from the panel's corner to the plot's
        box.x += r.x
        box.y += r.y


def line_gaps(ax: np.ndarray, ay: np.ndarray, bx: np.ndarray, by: np.ndarray,
              labels: list[LineLabel]) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """Segments less what is under a label: the pieces left (x0, y0, x1, y1 a row), and the
    segment each is of (labels.ts: lineGaps)."""
    pieces = np.stack([ax, ay, bx, by], axis=1)
    src = np.arange(len(pieces))
    for b in labels:
        p, q = _local(pieces[:, 0], pieces[:, 1], b), _local(pieces[:, 2], pieces[:, 3], b)
        half = np.array([b.w, b.h]) / 2
        t0, t1 = _inside(p, q - p, -half, half)
        cut = t0 < t1
        if not cut.any():
            continue
        s, d = pieces[cut, :2], pieces[cut, 2:] - pieces[cut, :2]
        u0, u1 = t0[cut, None], t1[cut, None]
        before = np.concatenate([s, s + u0 * d], axis=1)[u0[:, 0] > 0]
        after = np.concatenate([s + u1 * d, s + d], axis=1)[u1[:, 0] < 1]
        src = np.concatenate([src[~cut], src[cut][u0[:, 0] > 0], src[cut][u1[:, 0] < 1]])
        pieces = np.concatenate([pieces[~cut], before, after])
        order = np.argsort(src, kind="stable")
        pieces, src = pieces[order], src[order]
    return pieces, src


def spread(ls: Sequence[Any], lo: float, hi: float, gap: float, far: float) -> list[int]:
    """Labels' ``y`` moved apart to at least ``gap`` inside ``lo``..``hi``; one that would
    move more than ``far`` left out. The indices kept, by y (labels.ts: spread)."""
    order = sorted(range(len(ls)), key=lambda i: ls[i].y)
    want = [lb.y for lb in ls]
    kept: list[int] = []
    last = -math.inf
    for i in order:
        y = max(want[i], lo, last + gap)
        if y - want[i] > far or y > hi + far:
            continue
        ls[i].y = y
        last = y
        kept.append(i)
    nxt = math.inf
    for i in reversed(kept):
        ls[i].y = min(ls[i].y, hi, nxt - gap)
        nxt = ls[i].y
    return kept


_DIRS = [(1, 0), (-1, 0), (0, -1), (0, 1), (1, -1), (-1, -1), (1, 1), (-1, 1)]
_SPOTS = [(ring, d) for ring in (0, 1, 2) for d in _DIRS]
"""The spots tried around a point: ring k at d + 1.2 k label heights."""


def repel(points: list[tuple[int, float, float, float]], h: float, r: Rect,
          d: float) -> list[tuple[int, float, float, tuple[float, float] | None]]:  # fmt: skip
    """Each label (index, x, y, width) at the first spot around its point where it covers
    no label placed before it nor a point, inside the panel; none: left out. Returns
    (index, the text's left, its middle, the point when a leader line goes back)
    (labels.ts: repel)."""
    boxes: dict[tuple[int, int], list[tuple[float, float, float, float]]] = {}
    size = 32.0

    def keys(x: float, y: float, w: float, hh: float) -> list[tuple[int, int]]:
        return [(i, j) for i in range(math.floor(x / size), math.floor((x + w) / size) + 1)
                for j in range(math.floor(y / size), math.floor((y + hh) / size) + 1)]  # fmt: skip

    def add(x: float, y: float, w: float, hh: float) -> None:
        for k in keys(x, y, w, hh):
            boxes.setdefault(k, []).append((x, y, w, hh))

    def hits(x: float, y: float, w: float, hh: float) -> bool:
        return any(x < bx + bw and bx < x + w and y < by + bh and by < y + hh
                   for k in keys(x, y, w, hh) for bx, by, bw, bh in boxes.get(k, ()))  # fmt: skip

    for _, x, y, _ in points:
        add(x - 2, y - 2, 4, 4)
    out: list[tuple[int, float, float, tuple[float, float] | None]] = []
    for i, x, y, w in points:
        for ring, (dx, dy) in _SPOTS:
            far = d + ring * 1.2 * h
            left = x + far if dx > 0 else x - far - w if dx < 0 else x - w / 2
            top = y + far if dy > 0 else y - far - h if dy < 0 else y - h / 2
            if left < r.x or left + w > r.x + r.w or top < r.y or top + h > r.y + r.h:
                continue
            if hits(left, top, w, h):
                continue
            add(left, top, w, h)
            out.append((i, left, top + h / 2, (x, y) if ring > 0 else None))
            break
    return out


def _draw_rule(svg: _Svg, lr: dict[str, Any], v: _View) -> None:
    r = v.rect
    d = []
    panels = lr.get("panels") or [-1] * len(lr["values"])
    for value, at in zip(lr["values"], panels, strict=True):
        if at >= 0 and at != v.panel:  # from data: its panel's (−1: every panel's)
            continue
        if lr["axis"] == "x":
            x = _round(v.ox + value * v.sx) + 0.5
            d.append(f"M{_n(x)} {_n(r.y)}V{_n(r.y + r.h)}")
        else:
            y = _round(v.oy + value * v.sy) + 0.5
            d.append(f"M{_n(r.x)} {_n(y)}H{_n(r.x + r.w)}")
    if not d:
        return
    color = lr["color"]
    dash = lr.get("dash") or []
    extra = f' stroke-dasharray="{" ".join(_n(s) for s in dash)}"' if dash else ""
    svg.add(f'<path d="{"".join(d)}" fill="none" stroke="{_hex(color)}" '
            f'stroke-width="{_n(lr["width"])}"{_alpha("stroke-opacity", color[3] / 255)}'
            f"{extra}/>")  # fmt: skip


def _draw_text(svg: _Svg, t: _Texts, v: _View, th: dict[str, str]) -> None:
    lr = t.spec
    r = v.rect
    size = float(lr["size"])
    align = lr["align"]
    anchor = {"left": "start", "center": "middle", "right": "end"}
    flip = {"left": "end", "right": "start"}
    opacity = lr["opacity"] * (0.35 if lr.get("context") else 1)
    solid = (_hex(lr["color"]), lr["color"][3] / 255) if lr.get("color") else (th["text"], 1.0)
    if lr.get("repel"):  # each label where it covers no other, nor a point; else left out
        points = []
        for i in range(int(t.starts[v.panel]), int(t.starts[v.panel + 1])):
            x = v.ox + float(t.coords[i, 0]) * v.sx
            y = v.oy + float(t.coords[i, 1]) * v.sy
            if r.x <= x <= r.x + r.w and r.y <= y <= r.y + r.h:
                points.append((i, x, y, text_width(t.labels[i], size)))
        far = max(4.0, abs(lr["dx"]), abs(lr["dy"]))
        for i, x, y, leader in repel(points, size, r, far):
            fill, a = solid
            if t.colors is not None:
                fill, a = _hex(t.colors[i]), t.colors[i][3] / 255
            if leader is not None:
                to = min(max(leader[0], x), x + text_width(t.labels[i], size))
                faint = _alpha("stroke-opacity", a * opacity * 0.5)
                svg.add(f'<path d="M{_n(leader[0])} {_n(leader[1])}L{_n(to)} {_n(y)}" '
                        f'fill="none" stroke="{fill}"{faint}/>')  # fmt: skip
            svg.text(x, y, t.labels[i], fill, size=size,
                     extra=_alpha("fill-opacity", a * opacity))  # fmt: skip
        return
    margin = 200
    for i in range(int(t.starts[v.panel]), int(t.starts[v.panel + 1])):
        x = v.ox + float(t.coords[i, 0]) * v.sx + lr["dx"]
        y = v.oy + float(t.coords[i, 1]) * v.sy + lr["dy"]
        if not (r.x - margin < x < r.x + r.w + margin and r.y - size < y < r.y + r.h + size):
            continue
        fill, a = solid
        if t.colors is not None:
            fill, a = _hex(t.colors[i]), t.colors[i][3] / 255
        extra = _alpha("fill-opacity", a * opacity)
        label = t.labels[i]
        px = x - lr["dx"]
        if align != "center" and r.x <= px <= r.x + r.w:
            w = text_width(label, size)
            over = x + w > r.x + r.w if align == "left" else x - w < r.x
            if over:
                svg.text(px - lr["dx"], y, label, fill, size=size, anchor=flip[align],
                         extra=extra)  # fmt: skip
                continue
        svg.text(x, y, label, fill, size=size, anchor=anchor[align], extra=extra)


def _halo(color: str) -> str:
    """A text's halo, of the panel's colour, so it reads over the marks."""
    return (f' stroke="{color}" stroke-width="3" stroke-linejoin="round" '
            'paint-order="stroke"')  # fmt: skip


def _draw_note(svg: _Svg, n: dict[str, Any], v: _View, th: dict[str, str], fs: float,
               halo: str) -> None:  # fmt: skip
    """A note (``annotate()``), as drawing.ts draws it."""
    r = v.rect
    size = n["size"] if n.get("size") is not None else fs
    lines = n["text"].split("\n")
    lh = size * 1.2
    px = v.ox + n["x"] * v.sx if n["x"] is not None else r.x + 4
    py = v.oy + n["y"] * v.sy if n["y"] is not None else r.y + 4 + lh * len(lines) / 2
    if not (math.isfinite(px) and math.isfinite(py)):
        return
    tx, ty = px + n["dx"], py + n["dy"]
    if n["x"] is not None and n["y"] is not None and (n["dx"] or n["dy"]):
        svg.add(f'<path d="M{_n(px)} {_n(py)}L{_n(tx)} {_n(ty)}" fill="none" '
                f'stroke="{th["muted"]}"/>')  # fmt: skip
        svg.add(f'<circle cx="{_n(px)}" cy="{_n(py)}" r="2" fill="{th["muted"]}"/>')
    color = n.get("color")
    fill = th["text"] if color is None else _hex(color)
    extra = _halo(halo) + ("" if color is None else _alpha("fill-opacity", color[3] / 255))
    anchor = {"left": "start", "center": "middle", "right": "end"}[n["align"]]
    for k, line in enumerate(lines):
        svg.text(tx, ty + (k - (len(lines) - 1) / 2) * lh, line, fill, size=size,
                 anchor=anchor, extra=extra)  # fmt: skip


def _draw_front(svg: _Svg, spec: dict[str, Any], lay: Layout, views: list[_View],
                th: dict[str, str], texts: list[_Texts], brushes: list[Rect | Lasso],
                marks: list[_Marks] | None = None) -> None:  # fmt: skip
    fs = lay.font_size
    look = look_of(spec)
    rules = [lr for lr in spec["layers"] if lr["type"] == "rule"]
    notes = spec.get("notes") or []
    ends = end_labels(marks or [], views, lambda s: text_width(s, fs), fs)
    halo = th["panel"] if look["panel_fill"] else th["bg"]
    valued = [m for m in marks or [] if m.gaps]
    for v in views:
        here = [n for n in notes if n["panels"] is None or v.panel in n["panels"]]
        mine = [e for e in ends if e.panel == v.panel]
        if not rules and not here and not mine and \
                not any(m.gaps.get(v.panel) for m in valued) and \
                not any(t.starts[v.panel + 1] > t.starts[v.panel] for t in texts):  # fmt: skip
            continue
        svg.open(svg.clip(v.rect))
        for lr in rules:
            _draw_rule(svg, lr, v)
        for t in texts:
            _draw_text(svg, t, v, th)
        for e in mine:
            svg.text(e.x, e.y, e.text, e.color, size=fs, extra=_halo(halo))
        for m in valued:
            for b in m.gaps.get(v.panel, ()):
                turn = f"translate({_n(b.x)} {_n(b.y)}) rotate({_n(math.degrees(b.angle))})"
                svg.open(f'transform="{turn}"')
                svg.text(0, 0, b.text, b.color, size=fs * LABEL_SIZE, anchor="middle",
                         extra=_alpha("fill-opacity", b.alpha * m.spec["opacity"]))  # fmt: skip
                svg.close()
        for n in here:
            _draw_note(svg, n, v, th, fs, halo)
        svg.close()

    if look["frame"]:  # just outside the panels (where axis lines go)
        d = "".join(f"M{_n(v.rect.x - 0.5)} {_n(v.rect.y - 0.5)}h{_n(v.rect.w + 1)}"
                    f"v{_n(v.rect.h + 1)}h{_n(-v.rect.w - 1)}Z" for v in views)  # fmt: skip
        if d:
            svg.add(f'<path d="{d}" fill="none" stroke="{th["axis"]}"/>')

    # axes
    line_x = look["axis_lines"] in ("x", "both")
    line_y = look["axis_lines"] in ("y", "both")
    for box, v in zip(lay.panels, views, strict=True):
        d: list[str] = []
        # an axis on each edge that draws one, ticks alone on those that draw them
        for edge in ("bottom", "top"):
            if box.show_x if edge == "bottom" else box.show_x_top:
                _x_axis(svg, spec, lay, box, v, d, edge, fs, th["muted"], line_x)
        for edge in ("left", "right"):
            if box.show_y if edge == "left" else box.show_y_right:
                _y_axis(svg, spec, v, d, edge, fs, th["muted"], line_y)
        if box.tick_edges:
            _tick_edges(spec, lay, v, d, box.tick_edges, fs)
        if d:
            svg.add(f'<path d="{"".join(d)}" fill="none" stroke="{th["axis"]}"/>')

    # strips
    strip = _filled_strip if look["strip_fill"] else _flat_strip
    for box in lay.panels:
        if box.strip is not None:
            strip(svg, th, look, Strip(box.strip, box.label, False, pin=box.pinned), box.note)
    for s in lay.strips:
        strip(svg, th, look, s)

    # axis titles
    if lay.x_title and look["x_title"] == "end":
        svg.text(*lay.x_title, f"{spec['x']['title']} →", th["muted"], anchor="end")
    elif lay.x_title:
        svg.text(*lay.x_title, spec["x"]["title"], th["muted"], anchor="middle")
    if lay.y_title and look["y_title"] == "side":
        x, y = lay.y_title
        svg.open(f'transform="translate({_n(x)} {_n(y)}) rotate(-90)"')
        svg.text(0, 0, spec["y"]["title"], th["muted"], anchor="middle")
        svg.close()
    elif lay.y_title:
        svg.text(*lay.y_title, f"↑ {spec['y']['title']}", th["muted"])

    for b in brushes:
        if isinstance(b, Lasso):  # its polygon, in its panel
            path = "M" + "L".join(f"{_n(px)} {_n(py)}" for px, py in b.points) + "Z"
            svg.open(svg.clip(b.panel))
            svg.add(f'<path d="{path}" fill="{th["accent"]}" fill-opacity="0.07" '
                    f'stroke="{th["accent"]}" stroke-opacity="0.8"/>')  # fmt: skip
            svg.close()
            continue
        svg.rect(b, th["accent"], ' fill-opacity="0.07"')
        edge = Rect(_round(b.x) + 0.5, _round(b.y) + 0.5, _round(b.w) - 1, _round(b.h) - 1)
        svg.add(f'<rect x="{_n(edge.x)}" y="{_n(edge.y)}" width="{_n(edge.w)}" '
                f'height="{_n(edge.h)}" fill="none" stroke="{th["accent"]}" '
                'stroke-opacity="0.8"/>')  # fmt: skip


PIN_W = 11
"""The room a pin takes before a pinned panel's label (px)."""
GHOST = (184, 190, 198)
"""The compared panel's marks in the others: the context grey, at a share of their opacity."""
GHOST_ALPHA = 0.7


def _draw_pin(svg: _Svg, x: float, y: float, color: str) -> None:
    """A pin (a pinned panel's, in its strip): its left at x, centred on y (drawing.ts)."""
    svg.add(f'<circle cx="{_n(x + 4)}" cy="{_n(y - 1.5)}" r="3" fill="{color}"/>')
    svg.add(f'<path d="M{_n(x + 4)} {_n(y + 1.5)}V{_n(y + 5.5)}" stroke="{color}" '
            'stroke-width="1.5" stroke-linecap="round"/>')  # fmt: skip


def _filled_strip(svg: _Svg, th: dict[str, str], look: dict[str, Any], s: Strip,
                  note: str = "") -> None:  # fmt: skip
    """A filled strip: its label centred or at the left (a row's on its side), a paged wrap's
    sorted value whole at the right (drawing.ts: filledStrip)."""
    rect, label = s.rect, s.label
    bold = look["strip_bold"]
    svg.rect(rect, th["strip"])
    if s.pin:  # a pin, then the label in the room left
        _draw_pin(svg, rect.x + STRIP_PAD, rect.y + rect.h / 2, th["accent"])
        rect = Rect(rect.x + PIN_W, rect.y, rect.w - PIN_W, rect.h)
    svg.open(svg.clip(rect))
    cx, cy = rect.x + rect.w / 2, rect.y + rect.h / 2
    if s.vertical:
        svg.open(f'transform="translate({_n(cx)} {_n(cy)}) rotate(90)"')
        svg.text(0, 0, fit(label, rect.h - 6, svg.fs, bold=bold), th["strip_text"], anchor="middle",
                 bold=bold)  # fmt: skip
        svg.close()
    elif note:  # the name at the left, cut to leave the value whole at the right
        w = text_width(note, svg.fs, bold=bold)
        svg.text(rect.x + rect.w - STRIP_PAD, cy + 0.5, note, th["strip_text"], anchor="end",
                 bold=bold)  # fmt: skip
        svg.text(rect.x + STRIP_PAD, cy + 0.5,
                 fit(label, rect.w - 3 * STRIP_PAD - w, svg.fs, bold=bold), th["strip_text"],
                 bold=bold)  # fmt: skip
    elif look["strip_align"] == "left" or s.side == "right":
        svg.text(rect.x + STRIP_PAD, cy + 0.5,
                 fit(label, rect.w - 2 * STRIP_PAD, svg.fs, bold=bold), th["strip_text"],
                 bold=bold)  # fmt: skip
    else:
        svg.text(cx, cy + 0.5, fit(label, rect.w - 6, svg.fs, bold=bold), th["strip_text"],
                 anchor="middle", bold=bold)  # fmt: skip
    svg.close()


def _flat_strip(svg: _Svg, th: dict[str, str], look: dict[str, Any], s: Strip,
                note: str = "") -> None:  # fmt: skip
    """A strip with nothing behind it: the label as a title, centred or at the left (a row's
    level at the left, or on its side); one spanning several panels underlined (a row's: a
    line at its left); a paged wrap's sorted value at the right in the muted colour, the
    name keeping at least half the room (drawing.ts: flatStrip)."""
    rect, label = s.rect, s.label
    bold = look["strip_bold"]
    right = s.side == "right"
    if s.pin:
        _draw_pin(svg, rect.x + 1, rect.y + rect.h / 2, th["accent"])
        rect = Rect(rect.x + PIN_W, rect.y, rect.w - PIN_W, rect.h)
    if s.span:
        d = (f"M{_n(rect.x + 0.5)} {_n(rect.y)}V{_n(rect.y + rect.h)}" if right
             else f"M{_n(rect.x)} {_n(rect.y + rect.h - 0.5)}H{_n(rect.x + rect.w)}")  # fmt: skip
        svg.add(f'<path d="{d}" fill="none" stroke="{th["axis"]}"/>')
    svg.open(svg.clip(rect))
    if s.vertical:
        cx, cy = rect.x + rect.w / 2, rect.y + rect.h / 2
        svg.open(f'transform="translate({_n(cx)} {_n(cy)}) rotate(90)"')
        svg.text(0, 0, fit(label, rect.h - 6, svg.fs, bold=bold), th["text"], anchor="middle",
                 bold=bold)  # fmt: skip
        svg.close()
        svg.close()
        return
    x = rect.x + (STRIP_PAD if right else 1)
    y = rect.y + rect.h / 2 + 0.5
    room = rect.x + rect.w - x - 2
    if note:
        shown = fit(note, max(0.0, room / 2), svg.fs)
        svg.text(rect.x + rect.w - 1, y, shown, th["muted"], anchor="end")
        room -= text_width(shown, svg.fs) + 2 * STRIP_PAD
    if look["strip_align"] == "center" and not right and not note:
        svg.text(rect.x + rect.w / 2, y, fit(label, rect.w - 6, svg.fs, bold=bold), th["text"],
                 anchor="middle", bold=bold)  # fmt: skip
    else:
        svg.text(x, y, fit(label, room, svg.fs, bold=bold), th["text"], bold=bold)
    svg.close()


LABEL_ROOM = 6
"""Room (px) an x label leaves at its panel's right edge when another panel's x axis follows."""


def _x_axis(svg: _Svg, spec: dict[str, Any], lay: Layout, box: PanelBox, v: _View, d: list[str],
            edge: str, fs: float, muted: str, line: bool) -> None:  # fmt: skip
    """A panel's x axis under it (bottom) or over it (top): its line, ticks (into ``d``) and
    labels, as the layout sets them: flat, on two lines, angled or none; in the middle of
    their periods with ``period`` (drawing.ts: drawXAxis)."""
    r = v.rect
    top = edge == "top"
    ey = r.y if top else r.y + r.h  # the edge
    out = -1 if top else 1  # away from the panel
    end = _label_end(lay, box, edge)
    if line:
        d.append(f"M{_n(r.x)} {_n(ey + out * 0.5)}H{_n(r.x + r.w)}")
    per = r.w / max(1.0, v.x[1] - v.x[0])  # a band's width
    mode = lay.x_labels
    a = angle_of(spec)
    period = bool(spec["x"].get("period"))
    last_right = -math.inf

    def at(k: int, n: int) -> float:  # a label's middle, line k of n from the edge
        return ey - 4 - fs * (0.75 + 1.2 * (n - 1 - k)) if top else ey + 4 + fs * (0.75 + 1.2 * k)

    def label(x: float, text: str) -> None:
        nonlocal last_right
        if not text or mode == "none":
            return
        if mode == "wrap":  # centred in its band, on two lines when it needs
            lines = [text] if text_width(text, fs) + 4 <= per else wrap_label(text)
            for k, line in enumerate(lines):
                svg.text(x, at(k, len(lines)), fit(line, per - 4, fs), muted, anchor="middle")
            return
        if mode == "angle":  # under: ending at its tick; over: starting at it; in the plot
            svg.open(f'transform="translate({_n(x)} {_n(ey + out * (4 + fs * 0.5))}) '
                     f'rotate({_n(-(spec["x"].get("angle") or 45))})"')  # fmt: skip
            room = lay.width - x - 2 if top else x - 2
            svg.text(0, 0, fit(text, min(ANGLE_MAX, room / math.cos(a)), fs), muted,
                     anchor="start" if top else "end")  # fmt: skip
            svg.close()
            return
        w = text_width(text, fs)
        lx = min(max(x, r.x + w / 2), r.x + r.w - w / 2 + 6)
        if lx + w / 2 > end:  # next to a panel's axis: pulled in, its tick still at its end
            lx = end - w / 2
            if period or x > end + LABEL_ROOM or lx - w / 2 < r.x:
                return  # (a period's label stays in its period)
        if lx - w / 2 < last_right + 6:
            return
        svg.text(lx, at(0, 1), text, muted, anchor="middle")
        last_right = lx + w / 2

    # left to right (a reversed x: its ticks from high to low), each after the last
    xs = _x_ticks(spec, v, mode, fs)
    for value, text in xs[::-1] if v.sx < 0 else xs:
        x = v.ox + value * v.sx
        if x < r.x - 0.5 or x > r.x + r.w + 0.5:
            continue
        d.append(f"M{_n(_round(x) + 0.5)} {_n(ey)}V{_n(ey + out * 4)}")
        if not period:
            label(x, text)
    if spec["x"].get("minor"):  # minor ticks (axis(minor=)): shorter, unlabelled
        for value in _x_minors(spec, v):
            x = _round(v.ox + value * v.sx) + 0.5
            if r.x - 0.5 <= x <= r.x + r.w + 0.5:
                d.append(f"M{_n(x)} {_n(ey)}V{_n(ey + out * 2)}")
    if period:  # each label in the middle of its period, between the ticks that bound it
        mids = _x_periods(spec, v)
        for value, text in mids[::-1] if v.sx < 0 else mids:
            label(v.ox + value * v.sx, text)


def _y_axis(svg: _Svg, spec: dict[str, Any], v: _View, d: list[str], edge: str, fs: float,
            muted: str, line: bool) -> None:  # fmt: skip
    """A panel's y axis left or right of it: its line, ticks, minor ticks and labels, bottom
    to top, each clear of the last (drawing.ts: drawYAxis)."""
    r = v.rect
    right = edge == "right"
    ex = r.x + r.w if right else r.x  # the edge
    out = 1 if right else -1  # away from the panel
    no_labels = spec["y"].get("labels") == "none"
    if line:
        d.append(f"M{_n(ex + out * 0.5)} {_n(r.y)}V{_n(r.y + r.h)}")
    last_top = math.inf
    ys = _y_ticks(spec, v)  # bottom to top (a reversed y: from high to low)
    for value, label in ys[::-1] if v.sy > 0 else ys:
        y = v.oy + value * v.sy
        if y < r.y - 0.5 or y > r.y + r.h + 0.5:
            continue
        ty = _round(y) + 0.5
        d.append(f"M{_n(ex + out * 4)} {_n(ty)}H{_n(ex)}")
        if not label or no_labels:
            continue
        ly = min(max(y, r.y + fs / 2), r.y + r.h - fs / 2)
        if ly + fs / 2 > last_top - 2:
            continue
        svg.text(ex + out * 6, ly, label, muted, anchor="start" if right else "end")
        last_top = ly - fs / 2
    if spec["y"].get("minor"):
        for value in _y_minors(spec, v):
            y = _round(v.oy + value * v.sy) + 0.5
            if r.y - 0.5 <= y <= r.y + r.h + 0.5:
                d.append(f"M{_n(ex + out * 2)} {_n(y)}H{_n(ex)}")


def _tick_edges(spec: dict[str, Any], lay: Layout, v: _View, d: list[str],
                edges: tuple[str, ...], fs: float) -> None:  # fmt: skip
    """Ticks alone on a panel's inner edges (``axis(panels="ticks")``), into the gap
    (drawing.ts: drawTickEdges)."""
    r = v.rect
    for edge in edges:
        if edge in ("bottom", "top"):
            ey, out = (r.y, -1) if edge == "top" else (r.y + r.h, 1)
            for value, _ in _x_ticks(spec, v, lay.x_labels, fs):
                x = v.ox + value * v.sx
                if r.x - 0.5 <= x <= r.x + r.w + 0.5:
                    d.append(f"M{_n(_round(x) + 0.5)} {_n(ey)}V{_n(ey + out * 4)}")
        else:
            ex, out = (r.x + r.w, 1) if edge == "right" else (r.x, -1)
            for value, _ in _y_ticks(spec, v):
                y = v.oy + value * v.sy
                if r.y - 0.5 <= y <= r.y + r.h + 0.5:
                    d.append(f"M{_n(ex + out * 4)} {_n(_round(y) + 0.5)}H{_n(ex)}")


def _label_end(lay: Layout, box: PanelBox, edge: str = "bottom") -> float:
    """How far right ``box``'s x labels may reach: not up to the first label of an x axis
    right of it, nor into the y labels or the strip of the panel below and right of it (a
    grid's empty cell below ``box``, drawn into from both sides) (drawing.ts: labelEnd)."""
    r = box.rect
    end = r.x + r.w - LABEL_ROOM if _crowded_right(lay, box, edge) else math.inf
    if edge == "top":
        return end  # over it: the strips are above, the y labels beside
    for b in lay.panels:
        if b.rect.x <= r.x + r.w:
            continue

        def near(y: float) -> bool:
            return r.y + r.h <= y < r.y + r.h + lay.x_axis_h

        if b.y_axis_x is not None and b.y_axis_x < r.x + r.w + 8 and near(b.rect.y):
            end = min(end, b.y_axis_x - LABEL_ROOM)
        s = b.strip  # its strip (strip_label: a grid's panels have strips of their own)
        if s is not None and s.x < r.x + r.w + 8 and near(s.y):
            end = min(end, s.x - LABEL_ROOM)
    return end


def _crowded_right(lay: Layout, box: PanelBox, edge: str = "bottom") -> bool:
    """Whether the panel right of ``box`` (across the gap) draws an x axis at the same
    height (drawing.ts: crowdedRight)."""
    r = box.rect

    def level(b: PanelBox) -> bool:
        if edge == "top":
            return b.show_x_top and abs(b.rect.y - r.y) < 1
        return b.show_x and abs(b.rect.y + b.rect.h - (r.y + r.h)) < 1

    return any(
        b is not box and level(b) and b.rect.x > r.x and b.rect.x - (r.x + r.w) <= 8
        for b in lay.panels
    )  # fmt: skip


@dataclass(frozen=True)
class Lasso:
    """A lasso where it shows in a panel: its corners (px), clipped to the panel."""

    panel: Rect
    points: list[tuple[float, float]]


def _brush_rect(brush: dict[str, Any] | None, v: _View) -> Rect | Lasso | None:
    """The brush where it shows in view ``v`` (px), or None (marks clicked: none)."""
    if not brush or (not brush.get("x") and not brush.get("y")) or brush.get("at"):
        return None
    if brush.get("panel") is not None and brush["panel"] != v.panel:
        return None
    if brush.get("lasso"):
        return Lasso(v.rect, [(v.ox + a * v.sx, v.oy + b * v.sy) for a, b in brush["lasso"]])
    r = v.rect
    x0, x1, y0, y1 = r.x, r.x + r.w, r.y, r.y + r.h
    if brush.get("x"):
        a, c = (v.ox + e * v.sx for e in brush["x"])
        x0, x1 = max(x0, min(a, c)), min(x1, max(a, c))
    if brush.get("y"):
        a, c = (v.oy + e * v.sy for e in brush["y"])
        y0, y1 = max(y0, min(a, c)), min(y1, max(a, c))
    return Rect(x0, y0, x1 - x0, y1 - y0) if x1 > x0 and y1 > y0 else None


# ---- the legend (widget.css .atr-legend) ----------------------------------------------------


@dataclass
class _Entry:
    """A piece of a legend: its title, an entry (a swatch and its label), a number legend's
    end or its gradient."""

    kind: str  # "title", "item", "text" or "gradient"
    label: str = ""
    color: str = ""
    colors: tuple[str, ...] = ()
    state: str = ""  # "on", "off" or ""
    size: float = FONT_SIZE  # its text's (the page's)
    glyph: dict[str, Any] | None = None
    """An item's shape, dash or size (channels.ts: Glyph); None: a square of its colour."""
    alpha: float = 1.0
    """An item's square's opacity (an opacity column's legend)."""

    @property
    def width(self) -> float:
        bold = self.kind == "title" or self.state == "on"
        if self.kind == "gradient":
            return 90.0
        w = text_width(self.label, self.size, bold=bold)
        return w + self.swatch[0] + 4 if self.kind == "item" else w

    @property
    def swatch(self) -> tuple[float, float]:
        """The swatch's width and height (channels.ts: glyphBox)."""
        g = self.glyph or {}
        if "dash" in g:
            return 22.0, 10.0
        if "width" in g:
            return 22.0, max(10.0, math.ceil(g["width"]) + 2)
        if "size" in g:
            side = max(10.0, g["size"] + 2)
            return side, side
        return 10.0, 10.0


def _legend_label(v: float) -> str:
    """As the widget writes a number legend's ends (view.ts: fmt)."""
    if abs(v) >= 1e4 or (abs(v) < 1e-2 and v != 0):
        mantissa, exp = f"{v:.2e}".split("e")
        return f"{mantissa}e{'+' if int(exp) >= 0 else '-'}{abs(int(exp))}"
    return _js(_round(v * 100) / 100)


LEGEND_ROWS = 20
"""The most entries a legend shows (the page: then a search for the rest)."""


def _legend_groups(spec: dict[str, Any], brush: dict[str, Any] | None) -> list[list[_Entry]]:
    chosen = (brush or {}).get("legend") or None
    size = look_of(spec)["font_size"]
    groups = []
    for index, lg in enumerate(spec["legends"]):
        if lg.get("direct"):  # its levels name the lines at their ends instead
            continue
        entries = [_Entry("title", lg["title"], size=size)]
        if lg["kind"] != "number":  # an entry each (a stepped scale's ranges; shapes, sizes)
            labels = lg["labels"]
            for i, (label, color) in enumerate(zip(labels[:LEGEND_ROWS], lg["colors"],
                                                   strict=False)):  # fmt: skip
                state = ""
                if chosen and chosen.get("index") == index and chosen.get("levels"):
                    state = "on" if i in chosen["levels"] else "off"
                elif (
                    chosen
                    and chosen.get("index") == index
                    and chosen.get("range")
                    and lg.get("breaks")
                ):  # a stepped scale's bins: those in the range
                    a, b = legend_range(chosen["range"])
                    below, above = lg.get("open") or (False, False)
                    low = -np.inf if below and i == 0 else lg["breaks"][i]
                    high = np.inf if above and i == len(labels) - 1 else lg["breaks"][i + 1]
                    inside = low < b and high > a
                    state = "on" if inside else "off"
                alpha = lg["opacities"][i] if lg.get("opacities") else 1.0
                entries.append(_Entry("item", label, color, state=state, size=size,
                                      glyph=_glyph(lg, i), alpha=alpha))  # fmt: skip
            if len(labels) > LEGEND_ROWS:  # as the page shows a long legend: the first ones
                entries.append(_Entry("text", f"{len(labels) - LEGEND_ROWS} more", size=size))
        else:
            end = number_format(lg["format"]) if lg.get("format") else _legend_label
            opened = lg.get("open") or (False, False)  # an end that is a limit: and beyond
            below, above = "≤ " if opened[0] else "", "≥ " if opened[1] else ""
            entries += [_Entry("text", below + end(lg.get("lo", 0)), size=size),
                        _Entry("gradient", colors=tuple(lg["colors"]), size=size),
                        _Entry("text", above + end(lg.get("hi", 1)), size=size)]  # fmt: skip
        groups.append(entries)
    return groups


def _glyph(lg: dict[str, Any], i: int) -> dict[str, Any] | None:
    """A legend entry's shape, dash or size (view.ts: legendSwatch)."""
    glyph: dict[str, Any] = {}
    if lg.get("shapes"):
        glyph["shape"] = lg["shapes"][i]
    if lg.get("dashes"):
        glyph["dash"] = lg["dashes"][i]
        glyph["line_width"] = lg.get("line_width") or 1.5
    if lg.get("sizes"):
        glyph["size"] = lg["sizes"][i]
    if lg.get("widths"):
        glyph["width"] = lg["widths"][i]
    return glyph or None


def _draw_glyph(svg: _Svg, e: _Entry, x: float, y: float) -> None:
    """A legend entry's shape, dash or size, its box's top left at x, y (channels.ts:
    drawGlyph)."""
    g = e.glyph or {}
    w, h = e.swatch
    color = escape(e.color)
    if "dash" in g:
        lw = max(1.0, min(4.0, g["line_width"]))
        dash = dash_pattern(g["dash"], lw)
        dashes = f' stroke-dasharray="{" ".join(_n(v) for v in dash)}"' if dash else ""
        line = f"M{_n(x + lw / 2)} {_n(y + h / 2)}H{_n(x + w - lw / 2)}"
        svg.add(f'<path d="{line}" fill="none" stroke="{color}" stroke-width="{_n(lw)}" '
                f'stroke-linecap="round"{dashes}/>')  # fmt: skip
    if "width" in g:  # a width column's: a solid line of its width
        lw = g["width"]
        line = f"M{_n(x + lw / 2)} {_n(y + h / 2)}H{_n(x + w - lw / 2)}"
        svg.add(f'<path d="{line}" fill="none" stroke="{color}" stroke-width="{_n(lw)}" '
                f'stroke-linecap="round"/>')  # fmt: skip
    if "shape" in g or "size" in g:
        r = g["size"] / 2 if "size" in g else 3.0 if "dash" in g else 4.0
        d = shape_paths(np.array([g.get("shape", 0)]), np.array([x + w / 2]),
                        np.array([y + h / 2]), np.array([r]))[0]  # fmt: skip
        svg.add(f'<path d="{d}" fill="{color}"/>')


def _flow(widths: list[float], room: float, gap: float) -> list[list[tuple[int, float]]]:
    """Pieces placed in lines (flex-wrap): each line's (index, x)."""
    lines: list[list[tuple[int, float]]] = []
    x = 0.0
    for i, w in enumerate(widths):
        if not lines or (x > 0 and x + gap + w > room + 0.5):
            lines.append([])
            x = 0.0
        else:
            x += gap if lines[-1] else 0.0
        lines[-1].append((i, x))
        x += w
    return lines


@dataclass
class _Placed:
    entry: _Entry
    x: float
    y: float  # the line's top


def _wrapped(entries: list[_Entry], room: float) -> tuple[list[_Placed], float, float]:
    """A group as a flex row that wraps: its pieces, width and height. A gradient and its
    ends stay in one piece where the room has it (legendbox.ts: atr-legend-scale)."""
    widths = [e.width for e in entries]
    lines = _flow(widths, room, 10)
    if len(entries) == 4 and entries[2].kind == "gradient":
        scale = _flow(widths[1:], room, 10)
        whole = max(x + widths[1 + i] for line in scale for i, x in line)
        (first, *rest) = _flow([widths[0], whole], room, 10)
        dx = first[1][1] if not rest else 0.0  # beside the title, or on the next line
        inner = [[(1 + i, x + dx) for i, x in line] for line in scale]
        lines = [[(0, 0.0), *inner[0]], *inner[1:]] if not rest else [[(0, 0.0)], *inner]
    line_h = entries[0].size * LINE
    placed = []
    width = 0.0
    for n, line in enumerate(lines):
        for i, x in line:
            placed.append(_Placed(entries[i], x, n * (line_h + 2)))
            width = max(width, x + entries[i].width)
    return placed, width, len(lines) * line_h + (len(lines) - 1) * 2


def _column(entries: list[_Entry]) -> tuple[list[_Placed], float, float]:
    """A category group in a list: its title, then an entry a line."""
    placed, y = [], 0.0
    for n, e in enumerate(entries):
        placed.append(_Placed(e, 0.0, y))
        y += e.size * LINE + (4 if n == 0 else 3)
    return placed, max(e.width for e in entries), y - 3


def _legend_below(groups: list[list[_Entry]], width: float) -> tuple[list[_Placed], float]:
    """The legend under the plot: its pieces (from its top left) and height."""
    room = width - 16
    blocks = [_wrapped(g, room) for g in groups]
    lines = _flow([min(b[1], room) for b in blocks], room, 16)
    placed: list[_Placed] = []
    y = 2.0
    for line in lines:
        tallest = 0.0
        for i, x in line:
            pieces, _, h = blocks[i]
            placed += [_Placed(p.entry, 8 + x + p.x, y + p.y) for p in pieces]
            tallest = max(tallest, h)
        y += tallest + 4
    return placed, y - 4 + 6


def legend_width(groups: list[list[_Entry]], most: float) -> float:
    """A legend right of the plot: as wide as its widest group set as a list (a category's
    entries a line each), its padding included, at most ``most``."""
    widths = [(_column(g) if any(e.kind == "item" for e in g) else _wrapped(g, most))[1]
              for g in groups]  # fmt: skip
    return min(most, math.ceil(max(widths, default=0.0)) + 8)


def _legend_inset(groups: list[list[_Entry]], spare: Rect) -> list[_Placed] | None:
    """The legend in a wrap's empty cells, as a list, else in rows; None: it does not fit."""
    room = spare.w - 8
    for rows in (False, True):
        # a category legend: a list (rows when that is too tall); a number legend: a row
        blocks = [_wrapped(g, room) if rows or not any(e.kind == "item" for e in g)
                  else _column(g) for g in groups]  # fmt: skip
        height = sum(b[2] for b in blocks) + 8 * (len(blocks) - 1)
        if height <= spare.h + 1 and all(b[1] <= room + 1 for b in blocks):
            y = spare.y + (spare.h - height) / 2
            placed: list[_Placed] = []
            for pieces, _, h in blocks:
                placed += [_Placed(p.entry, spare.x + 4 + p.x, y + p.y) for p in pieces]
                y += h + 8
            return placed
    return None


def _draw_legend(svg: _Svg, placed: list[_Placed], dy: float, th: dict[str, str]) -> None:
    for p in placed:
        e, x, y = p.entry, p.x, p.y + dy
        mid = y + e.size * LINE / 2
        if e.kind == "title":
            svg.text(x, mid, e.label, th["text"], size=e.size, bold=True)
        elif e.kind == "text":
            svg.text(x, mid, e.label, th["muted"], size=e.size)
        elif e.kind == "gradient":
            gid = f"{svg.ids}g{len(svg.defs)}"
            last = max(1, len(e.colors) - 1)
            stops = "".join(f'<stop offset="{_n(i / last)}" stop-color="{c}"/>'
                            for i, c in enumerate(e.colors))  # fmt: skip
            svg.defs.append(f'<linearGradient id="{gid}">{stops}</linearGradient>')
            svg.add(f'<rect x="{_n(x)}" y="{_n(mid - 4)}" width="90" height="8" rx="2" '
                    f'fill="url(#{gid})"/>')  # fmt: skip
        else:
            off = e.state == "off"
            if off:
                svg.open('opacity="0.4"')
            sw, sh = e.swatch
            if e.glyph:
                _draw_glyph(svg, e, x, mid - sh / 2)
            else:
                faded = f' fill-opacity="{_n(e.alpha)}"' if e.alpha < 1 else ""
                svg.add(f'<rect x="{_n(x)}" y="{_n(mid - 5)}" width="10" height="10" rx="2" '
                        f'fill="{escape(e.color)}"{faded}/>')  # fmt: skip
            on = e.state == "on"
            svg.text(x + sw + 4, mid, e.label, th["text"] if on else th["muted"], size=e.size,
                     bold=on)  # fmt: skip
            if off:
                svg.close()


# ---- the image ------------------------------------------------------------------------------


def _shown(plot: Trellis) -> dict[str, Any]:
    """The view the browser last reported: its width and each scale group's range."""
    view = getattr(plot, "_view", None) or {}
    return {
        "width": view.get("width"),
        "x": {int(g): (float(r[0]), float(r[1])) for g, r in view.get("x", [])},
        "y": {int(g): (float(r[0]), float(r[1])) for g, r in view.get("y", [])},
    }


def _page(plot: Trellis, spec: dict[str, Any]) -> list[int] | None:
    """A paged wrap's panels on the page shown (as the browser's ``pagePanels``)."""
    pages = spec.get("pages")
    if not pages:
        return None
    return plot._page_list()[plot.page - 1]


def compared_with(plot: Trellis) -> str | None:
    """What the plot says of the panel it is compared with (None: of none), as shown."""
    ref = plot.compared
    if ref is None:
        return None
    spec, buffers = plot._shown_scene()
    if spec.get("difference"):
        return spec["difference"]["text"]
    refs = references(plot._grid, ref)
    names = [panel_name(spec, i) for i in range(len(spec["panels"]))]
    if refs is None:
        return None
    page = _page(plot, spec)
    shown = [names.index(plot.focused)] if plot.focused in names else \
        range(len(names)) if page is None else page  # fmt: skip
    layers = [(lr, _array(buffers, lr["coords"]).reshape(-1, 4), _array(buffers, lr["starts"]))
              for lr in spec["layers"] if lr["type"] not in ("rule", "text")]  # fmt: skip
    return compared_note(reference_name(plot._grid, ref), refs, shown, spec["panels"], layers)


def _draw_outlines(svg: _Svg, spec: dict[str, Any], marks: list[_Marks], views: list[_View],
                   base_x: np.ndarray, base_y: np.ndarray, refs: list[int] | None,
                   ink: str) -> None:  # fmt: skip
    """Bars and areas of the compared panel and of other panels (``facet="exclude"``),
    outlined over the panel's own, which cover them (view.ts: ``outlines``)."""
    along_y = spec["y"]["kind"] == "band" and spec["x"]["kind"] != "band"
    for layer in marks:
        how = layer.spec.get("compared")
        context = bool(layer.spec.get("context"))
        if how is None or how == "covered" or (refs is None and not context):
            continue
        for v in views:
            p = v.panel if context or refs is None else refs[v.panel]
            if p < 0 or (not context and v.panel == p):
                continue
            lo, hi = int(layer.starts[p]), int(layer.starts[p + 1])
            lines, of = outline(how, layer.coords[lo:hi], along_y)
            if not len(lines):
                continue
            colors = layer.colors[lo:hi][of].copy()
            if not context or tuple(layer.spec["color"]["solid"] or ())[:3] == GHOST:
                colors[:] = rgba(ink)
            colors[:, 3] = 255
            starts = np.zeros(len(layer.starts), dtype=np.int64)
            starts[p + 1 :] = len(lines)
            drawn = _Marks(layer.index, {"opacity": 1.0}, KIND_CAPSULE, OUTLINE / 2, lines,
                           starts, colors, None, None, None, None)  # fmt: skip
            _draw_marks(svg, drawn, lines, colors, [v], base_x, base_y,
                        None if p == v.panel else p)  # fmt: skip


def _note_sorted(spec: dict[str, Any], lay: Layout, paging: Paging,
                 pins: Sequence[int] = ()) -> None:  # fmt: skip
    """Each strip's value of the statistic sorted by, at its right, and a pinned panel's
    pin (``noteSorted``)."""
    for box in lay.panels:
        box.pinned = box.index in pins
    stats = (spec.get("pages") or {}).get("stats", [])
    stat = next((s for s in stats if s["name"] == paging.get("sort")), None)
    if stat is None:
        return
    for box in lay.panels:
        box.note = stat["text"][box.index]


@dataclass
class _Arranged:
    """A plot's image arranged (``figure_svg``): its scene, the text over and under it, the
    panels' layout and the legend's place."""

    spec: dict[str, Any]
    buffers: Buffers
    shown: dict[str, Any]
    width: float
    size: float
    title_size: float
    header: float
    subtitle: list[str]
    caption: list[str]
    sub_h: float
    cap_line: float
    cap_h: float
    top: float
    names: list[str]
    focused: int | None
    brush: dict[str, Any] | None
    placed: list[_Placed]
    legend_h: float
    above: bool
    lay: Layout
    page: list[int] | None
    inset_legend: bool

    @property
    def plot_top(self) -> float:
        """Where the panels' layout starts: under the text, and a legend over the panels."""
        return self.top + self.legend_h if self.above else self.top

    @property
    def total(self) -> float:
        return _round(self.top + self.lay.height + self.legend_h + self.cap_h)


@dataclass(frozen=True)
class Placed:
    """Where a plot's panels' box (``panels_box``) sits in its image, to line up with other
    plots' in a figure: its left edge, top, the room right of it and its height; ``free``:
    its height follows its width (no height, panel_height or aspect, no panel opened), so a
    figure may make it higher; ``total``: the image's height."""

    left: float
    top: float
    right: float
    height: float
    free: bool
    total: float
    width: float
    """The image's width: the one asked for, or what the panels need when that is more."""


def _arrange(plot: Trellis, width: float | None, height: float | None,
             page_label: str | None, frame: Frame | None,
             legends: bool = True) -> _Arranged:  # fmt: skip
    """``figure_svg``'s arrangement of ``plot``, ``frame`` (in the image) lining up its
    panels with other plots'; ``legends``: False, none (a figure shows them). Wider than
    ``width`` when its columns don't fit in it (``MIN_PANEL``)."""
    spec, buffers = plot._shown_scene()
    shown = _shown(plot)
    width = float(width or shown["width"] or DEFAULT_WIDTH)
    if width < 100:
        raise ValueError(f"width must be at least 100 px, got {width}")
    # the page's text: the header's (its title 1.15 times as big, beside the 24 px buttons),
    # the subtitle's and the caption's (widget.css .atr-header, .atr-subtitle, .atr-caption,
    # these wrapped to the width less their padding)
    size = look_of(spec)["font_size"]
    title_size = size * TITLE
    header = max(HEADER, 2 + title_size * LINE) if spec["title"] else 0
    subtitle = (
        wrap_text(spec.get("subtitle") or "", width - 16, size) if spec.get("subtitle") else []
    )
    caption = (
        wrap_text(spec.get("caption") or "", width - 16, size * CAPTION)
        if spec.get("caption")
        else []
    )
    if spec.get("left_out"):  # under the caption (view.ts: withNote)
        caption = [*caption, *wrap_text(spec["left_out"]["text"], width - 16, size * CAPTION)]
    note = compared_with(plot)
    if note is not None:  # the header's chip in the browser
        caption = [*caption, *wrap_text(f"{note}.", width - 16, size * CAPTION)]
    sub_h = len(subtitle) * size * LINE + 4 if subtitle else 0
    page_h = size * LINE + 6 if page_label else 0  # as widget.css .atr-pager's padding
    cap_line = size * CAPTION * LINE
    cap_h = len(caption) * cap_line + 8 if caption else 0
    top = header + sub_h + page_h
    stage_h = None if height is None else height - top - cap_h
    if stage_h is not None and stage_h < 60:
        raise ValueError(f"height {height} leaves no room for the plot")

    names = [panel_name(spec, i) for i in range(len(spec["panels"]))]
    focus_name = plot.focused
    focused = names.index(focus_name) if focus_name in names else None
    brush = plot._current_selection()
    position = spec.get("legend_position") or "auto"
    groups = [] if position == "none" or not legends else _legend_groups(spec, brush)

    placed: list[_Placed] = []
    legend_h = 0.0
    page = _page(plot, spec)

    def focus_height(legend_h: float) -> float:
        # with a shape (aspect): at most FOCUS_MAX high, the layout keeping the shape
        most = FOCUS_MAX if panel_shape(spec) else layout(spec, width).height
        return stage_h - legend_h if stage_h is not None else max(FOCUS_MIN, min(most, FOCUS_MAX))

    def framed(w: float, above_h: float) -> Frame | None:
        # the figure's frame, in the image, as the layout's: under the header (and a legend
        # over the panels), the layout ``w`` wide (a legend right of it)
        if frame is None or focused is not None:
            return None
        return Frame(frame.left, frame.top - top - above_h, frame.right - (width - w))

    def plot_layout(w: float, legend_h: float, above_h: float = 0.0) -> Layout:
        if focused is not None:
            return layout(spec, w, focus_height(legend_h), focused)
        return layout(spec, w, None if stage_h is None else stage_h - legend_h, page=page,
                      frame=framed(w, above_h))  # fmt: skip

    right = None
    beside = 0.0  # the width a legend right of the panels takes
    above = position == "top" and bool(groups)
    if above:  # over the panels, under the title, as wide as the plot
        placed, legend_h = _legend_below(groups, width)
        lay = plot_layout(width, legend_h, legend_h)
    elif position == "right" and groups:
        # a column right of the plot, the plot narrowed for it (layout as wide as the rest)
        lw = legend_width(groups, width * RIGHT_MOST)
        lay = plot_layout(width - lw, 0.0)
        right = _legend_inset(groups, Rect(width - lw, 0, lw, lay.height))
        placed = right or []
        beside = lw if right is not None else 0.0
    if above or right is not None:
        pass  # placed
    elif focused is None:
        lay = layout(spec, width, stage_h, page=page, frame=framed(width, 0.0))
        spare = lay.spare if position == "auto" else None
        inset = _legend_inset(groups, spare) if groups and spare is not None else None
        if inset is not None:
            placed = inset
        elif groups:
            placed, legend_h = _legend_below(groups, width)
            if stage_h is not None:
                lay = layout(spec, width, stage_h - legend_h, page=page, frame=framed(width, 0.0))
    else:
        if groups:
            placed, legend_h = _legend_below(groups, width)
        lay = plot_layout(width, legend_h)
    if lay.width > width - beside:  # everything as wide as the panels need: title, legend
        return _arrange(plot, math.ceil(lay.width + beside), height, page_label, frame, legends)
    if focused is None:
        pages = spec.get("pages") or {}
        pins = pins_of(plot._pin_indices(pages), pages["rows"] * pages["cols"]) if pages else []
        _note_sorted(spec, lay, plot.paging, pins)
    inset_legend = bool(placed) and legend_h == 0
    return _Arranged(spec, buffers, shown, width, size, title_size, header, subtitle, caption,
                     sub_h, cap_line, cap_h, top, names, focused, brush, placed, legend_h,
                     above, lay, page, inset_legend)  # fmt: skip


def figure_box(plot: Trellis, width: float | None = None, height: float | None = None,
               frame: Frame | None = None, legends: bool = True) -> Placed:  # fmt: skip
    """Where ``figure_svg`` puts the plot's panels' box in its image (``frame``: lined up;
    ``legends``: False, drawn without them)."""
    a = _arrange(plot, width, height, None, frame, legends)
    box = panels_box(a.lay)
    spec = a.spec
    free = (a.focused is None and not spec.get("height") and not spec.get("panel_height")
            and not panel_shape(spec))  # fmt: skip
    return Placed(box.x, a.plot_top + box.y, a.width - box.x - box.w, box.h, free,
                  float(a.total), a.width)  # fmt: skip


def figure_svg(plot: Trellis, *, width: float | None = None, height: float | None = None,
               theme: str = "light", ids: str = "", page_label: str | None = None,
               frame: Frame | None = None, legends: bool = True) -> str:  # fmt: skip
    """The plot as shown, as an SVG ``width`` by ``height`` CSS pixels (default: the
    width it was last shown at, else ``DEFAULT_WIDTH``; the height its layout's). ``ids``:
    before its ids, for one of several plots in an image (``compose.Concat``). ``page_label``:
    a line under the title saying which page it is, where the browser's page bar is (a PDF
    of a paged plot's pages). ``frame``: where its panels' box goes in the image, lined up
    with other plots' in a figure; ``legends``: False, drawn without its legends (a figure
    collects them, ``figure_legend``)."""
    if theme not in THEMES:
        raise ValueError(f"theme must be one of {list(THEMES)}, got {theme!r}")
    th = THEMES[theme]
    a = _arrange(plot, width, height, page_label, frame, legends)
    spec, buffers, shown, width = a.spec, a.buffers, a.shown, a.width
    size, title_size, header, subtitle = a.size, a.title_size, a.header, a.subtitle
    caption, sub_h, cap_line, cap_h, top = a.caption, a.sub_h, a.cap_line, a.cap_h, a.top
    focused, brush, placed, legend_h = a.focused, a.brush, a.placed, a.legend_h
    above, lay, page, inset_legend = a.above, a.lay, a.page, a.inset_legend

    total = _round(top + lay.height + legend_h + cap_h)  # as the page rounds the plot's box
    svg = _Svg(width, total if height is None else float(height), lay.font_size, ids)
    svg.title, svg.description = spec.get("title") or "", plot.description or ""
    svg.add(f'<rect width="100%" height="100%" fill="{th["bg"]}"/>')
    if header:
        svg.text(8, 1 + header / 2, fit(spec["title"], width - 16, title_size), th["text"],
                 size=title_size, bold=True)  # fmt: skip
    for k, line in enumerate(subtitle):
        svg.text(8, header + (k + 0.5) * size * LINE, line, th["muted"], size=size)
    if page_label:
        svg.text(8, header + sub_h + 2 + size * LINE / 2, fit(page_label, width - 16, size),
                 th["text"],
                 size=size)  # fmt: skip
    plot_top = top + legend_h if above else top
    svg.open(f'transform="translate(0 {_n(plot_top)})"' if plot_top else 'class="plot"')

    views = _views(spec, lay, shown)
    marks, texts = _scene(spec, buffers, th["text"])
    _swarm_marks(spec, lay, marks)
    base_x = np.array([p["x"][0] for p in spec["panels"]], dtype=np.float64)
    base_y = np.array([p["y"][0] for p in spec["panels"]], dtype=np.float64)
    _draw_back(svg, spec, views, th)
    if spec.get("empty") or (focused is None and page == []):  # as the browser's .atr-empty
        said = spec.get("empty") or "No panel matches the filters"
        svg.text(width / 2, lay.height * 0.4, said, th["muted"],
                 size=size, anchor="middle", baseline="top")  # fmt: skip

    refs = None if spec.get("difference") else references(plot._grid, plot.compared)
    if refs is not None:  # the marks of the panel each is compared with, grey (view.ts)
        for layer in marks:
            if layer.spec.get("context") or layer.spec.get("compared") == "covered":
                continue
            grey = np.empty_like(layer.colors)
            grey[:, :3] = GHOST
            grey[:, 3] = np.round(layer.colors[:, 3] * GHOST_ALPHA).astype(np.uint8)
            for v in views:
                if refs[v.panel] >= 0:
                    _draw_marks(svg, layer, layer.coords, grey, [v], base_x, base_y,
                                source=refs[v.panel])  # fmt: skip
    for v in views:
        line_labels(marks, v, lay.font_size)
    masks: list[np.ndarray | None] = []
    fractions: list[np.ndarray | None] = [None] * len(marks)
    if brush:
        masks = select(marks, brush, spec["legends"])
    if getattr(plot, "_highlight", None) is not None:  # and what linked plots select
        linked, fractions = _highlighted(plot, marks)
        owns = masks or [None] * len(marks)
        masks = [own if its is None else its if own is None else own & its
                 for own, its in zip(owns, linked, strict=True)]  # fmt: skip
    for layer, mask in zip(marks, masks or [None] * len(marks), strict=True):
        colors = layer.colors
        if mask is not None:
            colors = colors.copy()
            colors[:, 3] = np.floor(colors[:, 3] * FADED + 0.5).astype(np.uint8)
        _draw_marks(svg, layer, layer.coords, colors, views, base_x, base_y)
    for layer, mask, fraction in zip(marks, masks, fractions, strict=False):
        if mask is None or not mask.any():
            continue
        colors = layer.colors.copy()
        colors[~mask] = 0
        coords = layer.coords
        if fraction is not None:  # a bar's selected share, from its base up
            coords = coords.copy()
            share = np.clip(fraction, 0, 1)
            coords[:, 3] = coords[:, 1] + share * (coords[:, 3] - coords[:, 1])
        _draw_marks(svg, layer, coords, colors, views, base_x, base_y)
    _draw_outlines(svg, spec, marks, views, base_x, base_y, refs, th["text"])

    parts = brush_parts(brush) if brush else []
    rects = [b for v in views for part in parts if (b := _brush_rect(part, v)) is not None]
    _draw_front(svg, spec, lay, views, th, texts, rects, marks)
    if inset_legend:
        _draw_legend(svg, placed, 0, th)
    svg.close()
    if placed and not inset_legend:
        _draw_legend(svg, placed, top if above else top + lay.height, th)
    for k, line in enumerate(caption):
        y = top + lay.height + legend_h + 2 + (k + 0.5) * cap_line
        svg.text(8, y, line, th["muted"], size=size * CAPTION)
    return str(svg)


Masks = list[np.ndarray | None]


def _highlighted(plot: Trellis, marks: list[_Marks]) -> tuple[Masks, Masks]:
    """What another plot's selection highlights here (``anytrellis.link``): per mark layer a
    mask, and a histogram bar's selected share."""
    from anytrellis.linking import highlight_message

    message, buffers = highlight_message(plot._highlight_entries(), plot._highlight)
    masks: list[np.ndarray | None] = []
    fractions: list[np.ndarray | None] = []
    for layer in marks:
        entry = (message.get("layers") or [None] * (layer.index + 1))[layer.index]
        n = len(layer.coords)
        if layer.spec.get("context") or not entry:
            masks.append(None)
            fractions.append(None)
        elif "mask" in entry:
            bits = np.frombuffer(buffers[entry["mask"]], dtype=np.uint8)
            masks.append(np.unpackbits(bits, bitorder="little")[:n].astype(bool))
            fractions.append(None)
        else:
            share = np.frombuffer(buffers[entry["fraction"]], dtype=np.float32)[:n]
            masks.append(share > 0)
            fractions.append(share.astype(np.float64))
    return masks, fractions


def svg_to_png(svg: str, scale: float = PNG_SCALE, background: str | None = None) -> bytes:
    """PNG bytes of ``svg``, ``scale`` pixels per CSS pixel (needs the optional
    ``resvg_py``), saying it prints at the size the SVG says (``96 * scale`` dpi)."""
    try:
        import resvg_py
    except ImportError:
        raise ImportError(
            "PNG images need resvg-py: pip install 'anytrellis[png]' (or save as .svg)"
        ) from None
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg, zoom=scale, background=background))
    return png_dpi(png, CSS_DPI * scale)


def pdf_pages(pages: list[tuple[str, bytes]]) -> bytes:
    """One PDF of the pages of several (``svg_to_pdf``'s), in turn, each with a bookmark of
    its name (needs the optional ``pypdf``)."""
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        raise ImportError(
            "a PDF of several pages needs pypdf: pip install 'anytrellis[pdf]'"
        ) from None
    out = PdfWriter()
    for name, pdf in pages:
        at = len(out.pages)
        out.append(PdfReader(io.BytesIO(pdf)))
        out.add_outline_item(title=name, page_number=at)
    out.page_mode = "/UseOutlines"  # the bookmarks shown: the pages by name
    buffer = io.BytesIO()
    out.write(buffer)
    return buffer.getvalue()


# ---- sizes for print: mm, cm, in, pt and dpi ---------------------------------------------

CSS_DPI = 96.0
"""CSS pixels per inch: a plot's sizes are CSS pixels, 1/96 inch printed."""

UNITS = {"px": 1.0, "in": CSS_DPI, "cm": CSS_DPI / 2.54, "mm": CSS_DPI / 25.4, "pt": CSS_DPI / 72}
"""CSS pixels per unit of a length (``"180mm"``)."""

Length = float | str
"""A size: CSS pixels, or a string with a unit: ``"180mm"``, ``"18cm"``, ``"7in"``,
``"500pt"``, ``"680px"``."""


def length(value: Length | None, name: str) -> tuple[float | None, str | None]:
    """``value`` in CSS pixels, and its unit when it is one for print (mm, cm, in, pt;
    None for pixels)."""
    if value is None:
        return None, None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value), None
    if isinstance(value, str):
        m = re.fullmatch(r"\s*(\d+(?:\.\d*)?|\.\d+)\s*(px|mm|cm|in|pt)\s*", value)
        if m:
            unit = m[2]
            return float(m[1]) * UNITS[unit], None if unit == "px" else unit
    raise ValueError(f"{name} must be CSS pixels or a length such as '180mm', '18cm', "
                     f"'7in' or '500pt', got {value!r}")  # fmt: skip


def print_size(svg: str, unit: str | None) -> str:
    """``svg`` with its width and height in ``unit`` (mm, cm, in, pt), its viewBox still
    in CSS pixels: printed (and placed in a document) at that size. None: as it is."""
    if unit is None:
        return svg
    head, rest = svg.split(">", 1)
    size = lambda m: f'{m[1]}="{float(m[2]) / UNITS[unit]:.4g}{unit}"'  # noqa: E731
    return re.sub(r'\b(width|height)="([\d.]+)"', size, head, count=2) + ">" + rest


def note_widened(svg: str, width: float | None, stacklevel: int = 4) -> None:
    """Warn when ``svg`` is wider than the ``width`` asked for (None: none was)."""
    got = float(svg.split('width="', 1)[1].split('"', 1)[0])
    if width is not None and got > width + 0.5:
        warnings.warn(
            f"the image is {got:.0f} px wide, not {width:.0f}: its panels need that to be "
            f"{MIN_PANEL} px wide each. Give a larger width, or fewer columns (cols=, or pages)",
            stacklevel=stacklevel,
        )


def png_scale(scale: float | None, dpi: float | None) -> float:
    """PNG pixels per CSS pixel: ``dpi / 96``, else ``scale`` (default ``PNG_SCALE``)."""
    if dpi is not None and scale is not None:
        raise ValueError("give scale= or dpi=, not both (dpi=300 is scale=3.125)")
    if dpi is not None:
        if not dpi > 0:
            raise ValueError(f"dpi must be above 0, got {dpi}")
        return dpi / CSS_DPI
    scale = PNG_SCALE if scale is None else scale
    if not scale > 0:
        raise ValueError(f"scale must be above 0, got {scale}")
    return scale


def png_dpi(png: bytes, dpi: float) -> bytes:
    """``png`` saying it has ``dpi`` pixels per inch (a pHYs chunk after IHDR), so a
    document places it at its size."""
    if png[:8] != b"\x89PNG\r\n\x1a\n" or png[12:16] != b"IHDR":
        return png
    per_metre = round(dpi / 0.0254)
    data = struct.pack(">IIB", per_metre, per_metre, 1)
    chunk = struct.pack(">I", len(data)) + b"pHYs" + data
    chunk += struct.pack(">I", zlib.crc32(b"pHYs" + data) & 0xFFFFFFFF)
    end = 8 + 8 + 13 + 4  # the signature, IHDR's length, name, data and CRC
    rest = png[end:]
    while rest[4:8] == b"pHYs":  # (one already: replaced)
        rest = rest[12 + struct.unpack(">I", rest[:4])[0] :]
    return png[:end] + chunk + rest


def svg_to_pdf(svg: str) -> bytes:
    """A vector PDF of ``svg`` (its text kept as text, its fonts embedded) at the size it
    says, a CSS pixel 0.75 pt (needs the optional ``vl_convert``)."""
    try:
        import vl_convert
    except ImportError:
        raise ImportError(
            "PDF files need vl-convert-python: pip install 'anytrellis[pdf]' (or save as .svg)"
        ) from None
    head, rest = svg.split(">", 1)
    if not re.search(r'\bwidth="[\d.]+"', head):  # mm, in, ...: back to CSS pixels
        view = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', head)
        if view:
            head = re.sub(r'\bwidth="[^"]*"', f'width="{view[1]}"', head, count=1)
            head = re.sub(r'\bheight="[^"]*"', f'height="{view[2]}"', head, count=1)
    # vl-convert takes the SVG's units for points: a CSS pixel is 0.75 of one
    to_pt = lambda m: f'{m[1]}="{float(m[2]) * 0.75:.4f}"'  # noqa: E731
    head = re.sub(r'\b(width|height)="([\d.]+)"', to_pt, head, count=2)
    return bytes(vl_convert.svg_to_pdf(head + ">" + rest))
