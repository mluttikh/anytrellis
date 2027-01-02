"""The marks drawn behind a panel's own: the compared panel's (``compare``) and the other
panels' (``facet="exclude"``).

Grey marks under the panel's own show where nothing covers them: lines, points, error bars.
Bars and areas cover them, so those get an outline on top as well. A heat map's tiles cover
everything and have no outline that says their value: nothing of them is drawn. Which of
these a layer gets is in the spec (``compared``); the browser's ``compared.ts`` draws the
same outlines and says the same in the plot's header.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Literal

import numpy as np

from anytrellis.layers import Layer

How = Literal["bars", "steps", "top", "covered"]
"""An outline per bar, one around bars that touch (a histogram's, its stacks), an area's
upper edge, or nothing at all. None: grey marks will do."""

SEEN_THROUGH = 0.5
"""Marks less opaque than this show what is under them."""
OUTLINE = 1.5
"""An outline's width (px)."""


def how_compared(layer: Layer, by_value: bool) -> How | None:
    """How another panel's marks of a drawn layer show among a panel's own. ``by_value``: a
    colour column colours it."""
    if layer.opacity < SEEN_THROUGH:
        return None
    if layer.mark == "bars":
        joined = layer.stat == "hist" or (layer.bar_width >= 1 and layer.position != "dodge")
        return "steps" if joined else "bars"
    if layer.stat == "horizon" or (by_value and layer.mark in ("rect", "band")):
        return "covered"  # tiles, hexagons, filled contours
    return "top" if layer.mark == "area" else None


def outline(how: str, coords: np.ndarray, along_y: bool) -> tuple[np.ndarray, np.ndarray]:
    """The lines (x0, y0, x1, y1) around a panel's marks, without their base, and the mark
    each is of. ``along_y``: the bars lie sideways."""
    c = np.asarray(coords, dtype=np.float64).reshape(-1, 4)
    of = np.arange(len(c))
    if how == "top":
        return c, of
    if along_y:
        lines, of = outline(how, c[:, [1, 0, 3, 2]], False)
        return lines[:, [1, 0, 3, 2]], of
    keep = np.isfinite(c).all(axis=1) & (c[:, 1] != c[:, 3])
    c, of = c[keep], of[keep]
    x0, base, x1, top = c.T
    tops = np.stack([x0, top, x1, top], axis=1)
    if how == "bars":
        sides = [np.stack([x, base, x, top], axis=1) for x in (x0, x1)]
        return np.concatenate([tops, *sides]), np.tile(of, 3)
    lines, whose = _steps(x0, x1, np.minimum(base, top), np.maximum(base, top), of)
    bases = set(zip(x0.tolist(), base.tolist(), strict=True))
    outer = np.array([e not in bases for e in zip(x0.tolist(), top.tolist(), strict=True)], bool)
    return np.concatenate([tops[outer], lines]), np.concatenate([of[outer], whose])


def _steps(x0: np.ndarray, x1: np.ndarray, lo: np.ndarray, hi: np.ndarray,
           of: np.ndarray) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """The sides of bars that touch: where one of two neighbours reaches further."""
    lines: list[tuple[float, float, float, float]] = []
    whose: list[int] = []
    if not len(x0):
        return np.zeros((0, 4)), np.zeros(0, dtype=np.int64)
    at = np.concatenate([x0, x1])
    order = np.argsort(at, kind="stable")
    near = 1e-6 * float(np.abs(x1 - x0).max())
    n = len(x0)
    i = 0
    while i < len(order):
        j = i
        sides: tuple[list[tuple[float, float]], ...] = ([], [])
        while j < len(order) and at[order[j]] - at[order[i]] <= near:
            k = int(order[j])
            sides[k >= n].append((float(lo[k % n]), float(hi[k % n])))
            j += 1
        ends = sorted(e for side in sides for span in _joined(side) for e in span)
        x = float(at[order[i]])
        for a, b in zip(ends[::2], ends[1::2], strict=True):
            if b > a:
                lines.append((x, a, x, b))
                whose.append(int(of[order[i] % n]))
        i = j
    return np.array(lines).reshape(-1, 4), np.array(whose, dtype=np.int64)


def _joined(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Spans with those that touch or overlap made one."""
    out: list[tuple[float, float]] = []
    for lo, hi in sorted(spans):
        if out and lo <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


Extent = tuple[float, float, float, float]
"""x from, x to, y from, y to, on the spec's axes."""


def compared_note(name: str, ref: int, shown: Iterable[int], panels: Sequence[Mapping[str, Any]],
                  layers: Sequence[tuple[Mapping[str, Any], np.ndarray, np.ndarray]],
                  ) -> str | None:  # fmt: skip
    """What the plot says of a comparison with panel ``ref``: its name, and where its marks
    don't show. ``layers``: each mark layer's spec, coordinates and starts. None: no other
    panel is shown."""
    others = [p for p in shown if p != ref]
    if not others:
        return None
    own = [lr for lr in layers if not lr[0].get("context")]
    drawn = [lr for lr in own if lr[0].get("compared") != "covered"]
    if own and not drawn:
        return f"Compared with {name}, which isn't drawn: these marks would cover it"
    extent = _extent(ref, panels[ref], drawn)
    out = 0 if extent is None else sum(_outside(extent, panels[p]) for p in others)
    said = f"Compared with {name}, in grey"
    if any(lr[0].get("compared") for lr in drawn):
        said += " with an outline"
    if out:
        said += f"; not all of it fits the axes of {out} {'panel' if out == 1 else 'panels'}"
    return said


def _extent(ref: int, panel: Mapping[str, Any],
            layers: Sequence[tuple[Mapping[str, Any], np.ndarray, np.ndarray]],
            ) -> Extent | None:  # fmt: skip
    """What the compared panel's marks span, of those in its own axes."""
    found = []
    (x0, x1), (y0, y1) = panel["x"], panel["y"]
    ex, ey = 1e-6 * abs(x1 - x0), 1e-6 * abs(y1 - y0)
    for spec, coords, starts in layers:
        if spec.get("pin"):
            continue  # (a rug: in pixels)
        ends = coords[int(starts[ref]) : int(starts[ref + 1])].reshape(-1, 2)
        x, y = ends[:, 0], ends[:, 1]
        inside = (x >= x0 - ex) & (x <= x1 + ex) & (y >= y0 - ey) & (y <= y1 + ey)
        if inside.any():
            found.append(ends[inside])
    if not found:
        return None
    every = np.concatenate(found)
    lo, hi = every.min(axis=0), every.max(axis=0)
    return float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1])


def _outside(extent: Extent, panel: Mapping[str, Any]) -> bool:
    """Whether some of ``extent`` is outside a panel's axes."""
    for (lo, hi), (a, b) in ((extent[:2], panel["x"]), (extent[2:], panel["y"])):
        near = 1e-6 * abs(b - a)
        if lo < a - near or hi > b + near:
            return True
    return False
