"""Equal units (``aspect="equal"``): one unit of x as long on screen as one of y.

The panels take the data's shape (``equal_shape``); whatever then differs from it, a height
given, free scales, the pixels rounded off, a zoom, widens ranges and never squeezes one:
each panel shows at least the ranges asked for, at the units a pixel its group needs
(``fit_equal``). The ranges asked for stay as they are, so a plot resized twice does not
widen twice. The browser does the same as it draws (equal.ts).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

Ranges = tuple[tuple[float, float], tuple[float, float]]
"""A panel's x and y range."""


def equal_shape(xd: Sequence[tuple[float, float]], yd: Sequence[tuple[float, float]],
                limits: tuple[float, float]) -> float:  # fmt: skip
    """The panels' height over their width that shows the widest x range and the highest y
    range at equal units, within ``limits``."""
    wide = max((hi - lo for lo, hi in xd), default=1.0)
    high = max((hi - lo for lo, hi in yd), default=1.0)
    return float(min(max(high / wide, limits[0]), limits[1]))


def linked_panels(spec: dict[str, Any]) -> list[int]:
    """Each panel's group of panels at one scale: those that share an x or a y range with
    each other, straight or through others (a sliced axis: all)."""
    panels = spec["panels"]
    root = list(range(len(panels)))

    def find(i: int) -> int:
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    for axis in ("x", "y"):
        first: dict[int, int] = {}
        sliced = spec[axis].get("share") == "sliced"
        for i, p in enumerate(panels):
            j = first.setdefault(0 if sliced else p[f"{axis}g"], i)
            root[find(i)] = find(j)
    return [find(i) for i in range(len(panels))]


def fit_equal(links: Sequence[int], ranges: Sequence[Ranges],
              sizes: Sequence[tuple[float, float]]) -> list[Ranges]:  # fmt: skip
    """``ranges`` widened about their centres to equal units in panels of ``sizes`` (width,
    height, px), the same in the panels of one of ``links``."""
    per: dict[int, float] = {}  # units a pixel
    for g, (x, y), (w, h) in zip(links, ranges, sizes, strict=True):
        per[g] = max(per.get(g, 0.0), abs(x[1] - x[0]) / w, abs(y[1] - y[0]) / h)
    return [(_about(x, per[g] * w), _about(y, per[g] * h))
            for g, (x, y), (w, h) in zip(links, ranges, sizes, strict=True)]  # fmt: skip


def _about(r: tuple[float, float], width: float) -> tuple[float, float]:
    mid = (r[0] + r[1]) / 2
    return mid - width / 2, mid + width / 2
