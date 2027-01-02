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

from anytrellis.facets import Grid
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


Reference = str | dict[str, str]
"""What the panels are compared with: a panel's name, or in a grid ``{"row": level}``,
``{"col": level}`` or both. Shown as a difference: a dict with ``"show"`` (``"difference"``
or ``"percent"``) too, a wrap's panel as ``"panel"``."""


def how_shown(ref: Reference | None) -> str:
    """``"marks"``, ``"difference"`` or ``"percent"``."""
    return ref.get("show", "marks") if isinstance(ref, dict) else "marks"


def shown_as(ref: Reference, show: str) -> Reference:
    """The same reference, shown another way."""
    if isinstance(ref, str):
        return ref if show == "marks" else {"panel": ref, "show": show}
    where = {k: v for k, v in ref.items() if k != "show"}
    if show != "marks":
        return {**where, "show": show}
    return where.get("panel", where)


def references(grid: Grid, ref: Reference | None) -> list[int] | None:
    """The panel each panel is compared with: the same one for all, or in a grid the one in
    the row or column given, its other facets as the panel's own. Itself where it is that
    one; −1 where there is none. None: nothing to compare with (or not in this plot)."""
    if ref is None or len(grid.panels) < 2:
        return None
    if isinstance(ref, dict) and "panel" in ref:
        ref = ref["panel"]
    if isinstance(ref, str):
        names = [" · ".join(p.keys) or p.label or f"panel {i + 1}"
                 for i, p in enumerate(grid.panels)]  # fmt: skip
        if grid.kind == "grid" or ref not in names:
            return None
        return [names.index(ref)] * len(names)
    row, col = ref.get("row"), ref.get("col")
    if grid.kind != "grid" or (row is None and col is None):
        return None
    if (row is not None and row not in grid.row_labels) or \
            (col is not None and col not in grid.col_labels):  # fmt: skip
        return None
    r = None if row is None else grid.row_labels.index(row)
    c = None if col is None else grid.col_labels.index(col)
    page = [0] * len(grid.panels) if grid.page_of is None else grid.page_of.tolist()
    at = {(g, p.row, p.col): i for i, (g, p) in enumerate(zip(page, grid.panels, strict=True))}
    return [at.get((g, p.row if r is None else r, p.col if c is None else c), -1)
            for g, p in zip(page, grid.panels, strict=True)]  # fmt: skip


def reference_name(grid: Grid, ref: Reference) -> str:
    """The reference in words: "1931 in each column"."""
    if isinstance(ref, str) or "panel" in ref:
        return ref if isinstance(ref, str) else ref["panel"]
    row, col = ref.get("row"), ref.get("col")
    if row is not None and col is not None:
        return f"{row} · {col}"
    if row is not None:
        return f"{row} in each column" if len(grid.col_labels) > 1 else row
    return f"{col} in each row" if len(grid.row_labels) > 1 else str(col)


def reference_of(grid: Grid, ref: Reference) -> str:
    """The reference as what each panel is less: "1931 in its column"."""
    return reference_name(grid, ref).replace(" in each ", " in its ") \
        if isinstance(ref, dict) and len(ref.keys() & {"row", "col"}) == 1 \
        else reference_name(grid, ref)  # fmt: skip


MarkLayer = tuple[Mapping[str, Any], np.ndarray, np.ndarray]
"""A mark layer's spec, coordinates and starts."""


def compared_note(name: str, refs: Sequence[int], shown: Iterable[int],
                  panels: Sequence[Mapping[str, Any]],
                  layers: Sequence[MarkLayer]) -> str | None:  # fmt: skip
    """What the plot says of a comparison: with what, and where that doesn't show. ``refs``:
    the panel each is compared with (``references``). None: no panel shown has another."""
    others = [p for p in shown if refs[p] != p]
    if not others:
        return None
    own = [lr for lr in layers if not lr[0].get("context")]
    drawn = [lr for lr in own if lr[0].get("compared") != "covered"]
    if own and not drawn:
        return f"Compared with {name}, which isn't drawn: these marks would cover it"
    said = f"Compared with {name}, in grey"
    if any(lr[0].get("compared") for lr in drawn):
        said += " with an outline"
    extents = {r: _extent(r, panels[r], drawn) for r in {refs[p] for p in others} if r >= 0}
    out = sum(1 for p in others if (e := extents.get(refs[p])) is not None
              and _outside(e, panels[p]))  # fmt: skip
    if out:
        said += f"; not all of it fits the axes of {_panels(out)}"
    none = sum(1 for p in others if refs[p] < 0 or _empty(refs[p], drawn))
    if none:
        said += f"; nothing to compare with in {_panels(none)}"
    return said


def _panels(n: int) -> str:
    return f"{n} {'panel' if n == 1 else 'panels'}"


def _empty(p: int, layers: Sequence[MarkLayer]) -> bool:
    """Whether panel ``p`` has no marks (not: whether they are still to be sent)."""
    return bool(layers) and all(
        starts[p] == starts[p + 1] and (spec.get("panels") is None or p in spec["panels"])
        for spec, _, starts in layers
    )


def _extent(ref: int, panel: Mapping[str, Any],
            layers: Sequence[MarkLayer],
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
