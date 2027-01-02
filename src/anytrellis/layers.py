"""Layers: what each mark type draws, as geometry in axis units.

Every mark becomes instances of three primitives the GPU draws: a rectangle between two
corners (bars, rects), a capsule from one point to another (a line segment; a point is a
capsule of zero length), or a trapezoid from a segment down to its base (areas). Text is
drawn as labels at points. ``Geometry`` holds them sorted by panel, with each instance's
source row (for tooltips) and colour.

Axis units: numbers as they are, times in milliseconds since 1970 (wall-clock), and
categories as their index along the axis (a band scale).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

import numpy as np

from anytrellis.data import Column, Table

if TYPE_CHECKING:
    from anytrellis.facets import Also

Mark = Literal[
    "line", "points", "bars", "area", "band", "rect", "text", "rule", "hist", "box", "density",
    "smooth", "violin", "errorbar", "horizon", "barstat", "ecdf", "segment", "hexbin",
    "contour", "rug",
]  # fmt: skip
SUMMARIES = ("hist", "box", "density", "smooth", "violin", "errorbar", "horizon", "barstat",
             "ecdf", "hexbin", "contour")  # fmt: skip
"""Marks drawn from a summary of their rows ("barstat": ``bars(stat=...)``)."""
FacetMode = Literal["auto", "include", "all", "exclude"]
Position = Literal["stack", "fill", "dodge", "identity"]
STACKED = ("stack", "fill")
"""Positions that pile a position's values on each other ("fill": then as shares of 1)."""

FACET_MODES = ("auto", "include", "all", "exclude")


@dataclass
class Layer:
    """A layer as the user gave it (``Trellis.line`` and the others)."""

    mark: Mark
    name: str
    data: Any = None
    x: str | None = None
    y: str | None = None
    color: str | None = None
    group: tuple[str, ...] = ()
    facet: FacetMode = "auto"
    width: float = 1.5
    size: float = 5.0
    opacity: float = 1.0
    position: Position = "stack"
    bar_width: float = 0.8
    tooltip: list[str] = field(default_factory=list)
    tooltip_formats: dict[str, str] = field(default_factory=dict)
    """The tooltip columns given a format (``tooltip={"pop": ".2s"}``): d3-format or strftime."""
    # rects: a second corner (else centred on x, y), a tile's height (a fraction of the step)
    x2: str | None = None
    y2: str | None = None
    rect_height: float = 1.0
    # text: the labels' column, alignment and offset (px)
    text: str | None = None
    align: Literal["left", "center", "right"] = "center"
    dx: float = 0.0
    dy: float = 0.0
    # summaries (hist, box, density): their options; on a drawn part, the summary's mark
    stat_args: dict[str, Any] = field(default_factory=dict)
    stat: str | None = None
    # lines: steps instead of slopes ("pre", "post" or "mid"), or None
    step: str | None = None
    # points: a random offset within a category band, as a fraction of its width
    jitter: float = 0.0
    # points: a beeswarm across the category's band (laid out where drawn, in pixels)
    swarm: bool = False
    # points: a shape column or one shape's name; a size column, and its sizes (px)
    shape: str | None = None
    size_by: str | None = None
    size_range: tuple[float, float] = (2.0, 14.0)
    # points, bars, rects: an opacity column, and its faintest and most opaque (0 to 1)
    opacity_by: str | None = None
    opacity_range: tuple[float, float] = (0.15, 1.0)
    # segments: arrowheads at their end (x2, y2), start or both
    arrow: Literal["start", "end", "both"] | None = None
    # lines, segments: a width column, and its thinnest and thickest (px)
    width_by: str | None = None
    width_range: tuple[float, float] = (0.5, 5.0)
    # lines: a dash column (``dash``: one dash, in px); labels at their ends ("end")
    dash_by: str | None = None
    label: str | None = None
    # shape or dash_by repeats the colour column (Trellis(redundant=True)): drawn when it
    # holds categories, else left out
    second: bool = False
    # text: labels kept out of each other's way (those with no room left out)
    repel: bool = False
    # rules: constant positions, or (with data) a column's, in each row's panel
    values: list[Any] = field(default_factory=list)
    axis: Literal["x", "y"] = "y"
    dash: list[float] = field(default_factory=list)
    colors: tuple[str, ...] = ()
    """A category colour column's colours, by level, in place of the palette (a horizon's
    bands)."""


@dataclass
class Geometry:
    """A layer's instances, sorted by panel."""

    panel: np.ndarray
    x0: np.ndarray
    y0: np.ndarray
    x1: np.ndarray
    y1: np.ndarray
    rows: np.ndarray
    """The source row of each instance in the layer's table."""
    rgba: np.ndarray | None = None
    """Per instance RGBA bytes (a colour column), or None (one colour)."""
    codes: np.ndarray | None = None
    """Per instance level of a category colour column (for tooltips)."""
    rows_end: np.ndarray | None = None
    """A line segment's end row (``rows`` is its start); None for points and bars."""
    base0: np.ndarray | None = None
    base1: np.ndarray | None = None
    """An area's base at each end of a segment (its top is y0, y1); None otherwise."""
    values: np.ndarray | None = None
    """Per instance value of a number colour column (a legend's range selects by it)."""
    shapes: np.ndarray | None = None
    """Per instance shape code of a shape column (channels.SHAPES), uint8."""
    sizes: np.ndarray | None = None
    """Per instance diameter of a size column, as a share of the largest (float32)."""
    dashes: np.ndarray | None = None
    """Per instance dash code of a dash column (channels.DASHES), uint8."""
    alphas: np.ndarray | None = None
    """Per instance opacity of an opacity column, 0 to 255 (uint8)."""
    widths: np.ndarray | None = None
    """Per segment width of a width column, as a share of the thickest (float32)."""

    @property
    def count(self) -> int:
        return len(self.panel)

    def starts(self, panels: int) -> np.ndarray:
        """Offsets: panel p holds instances ``starts[p]:starts[p + 1]``."""
        return np.searchsorted(self.panel, np.arange(panels + 1)).astype(np.uint32)

    def take(self, order: np.ndarray) -> Geometry:
        return Geometry(
            self.panel[order], self.x0[order], self.y0[order], self.x1[order], self.y1[order],
            self.rows[order],
            None if self.rgba is None else self.rgba[order],
            None if self.codes is None else self.codes[order],
            None if self.rows_end is None else self.rows_end[order],
            None if self.base0 is None else self.base0[order],
            None if self.base1 is None else self.base1[order],
            None if self.values is None else self.values[order],
            None if self.shapes is None else self.shapes[order],
            None if self.sizes is None else self.sizes[order],
            None if self.dashes is None else self.dashes[order],
            None if self.alphas is None else self.alphas[order],
            None if self.widths is None else self.widths[order],
        )  # fmt: skip


def axis_values(column: Column, levels: list[str] | None) -> np.ndarray:
    """A column in axis units: numbers and times as they are, categories as band indices
    (NaN for a value not on the axis)."""
    if column.kind != "category":
        return column.values
    lookup = {v: float(i) for i, v in enumerate(levels or [])}
    # the column's own levels to the axis's, then each row by its code
    mapped = np.array([lookup.get(lv, np.nan) for lv in column.levels] + [np.nan])
    return mapped[column.level_codes()]  # a code of -1: the NaN at the end


def expand(
    panel_of: np.ndarray | None,
    n: int,
    panels: int,
    mode: FacetMode,
    also: Also | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """The rows each panel draws, as (rows, panel) pairs.

    ``auto`` and ``include``: each row in its own panel (``auto``: in every panel when the
    data has no facet columns); ``all``: every row in every panel; ``exclude``: in every
    panel, the rows of the other panels (context). ``also``: the panels where each panel's
    rows are drawn too (``Grid.also_of``: margins, and the other panels that match a table
    with some of the facet columns).
    """
    rows = np.arange(n, dtype=np.int64)
    if mode == "all" or (panel_of is None and mode == "auto"):
        return np.tile(rows, panels), np.repeat(np.arange(panels, dtype=np.int64), n)
    if panel_of is None:
        raise ValueError(
            f"facet={mode!r} needs the facet columns in the layer's data; it has none of them"
        )
    keep = panel_of >= 0
    picked, owner = rows[keep], panel_of[keep]
    if also is not None:  # its own panel's rows, in the others too
        at, others = also.extra(owner)
        picked, owner = np.concatenate([picked, picked[at]]), np.concatenate([owner, others])
    if mode == "exclude":
        out_rows = [rows[keep][~np.isin(rows[keep], picked[owner == p])] for p in range(panels)]
        out_panel = [np.full(len(r), p, dtype=np.int64) for p, r in enumerate(out_rows)]
        return np.concatenate(out_rows), np.concatenate(out_panel)
    return picked, owner


STEPS = ("pre", "post", "mid")


def tells_apart(series: np.ndarray, x: np.ndarray, color: np.ndarray) -> bool:
    """Whether a number colour looks like the name of several lines joined as one: rows of
    a series share an x, the colour tells those apart everywhere, and its values recur (in
    two rows or more, on average), as a measurement's along one line don't."""
    ok = np.isfinite(x) & np.isfinite(color)
    series, x, color = series[ok], x[ok], color[ok]
    if len(np.unique(color)) * 2 > len(color):
        return False
    order = np.lexsort((color, x, series))
    s, x, c = series[order], x[order], color[order]
    together = (s[1:] == s[:-1]) & (x[1:] == x[:-1])
    return bool(together.any() and not (together & (c[1:] == c[:-1])).any())


def line_geometry(
    rows: np.ndarray, panel: np.ndarray, x: np.ndarray, y: np.ndarray, series: np.ndarray,
    step: str | None = None,
) -> Geometry:  # fmt: skip
    """Segments between consecutive points of each series (sorted by x), in each panel; a
    point with no neighbour is a dot (a segment of zero length). ``step``: as steps (see
    ``_steps``)."""
    xs, ys, ss = x[rows], y[rows], series[rows]
    order = np.lexsort((xs, ss, panel))
    return polyline(rows[order], panel[order], xs[order], ys[order], ss[order], step)


def polyline(rows: np.ndarray, panel: np.ndarray, xs: np.ndarray, ys: np.ndarray,
             ss: np.ndarray, step: str | None = None) -> Geometry:  # fmt: skip
    """``line_geometry`` of points already sorted by panel, series and x: their rows, panel,
    x, y and series (a point that is not finite breaks its series)."""
    valid = np.isfinite(xs) & np.isfinite(ys)
    same = (panel[1:] == panel[:-1]) & (ss[1:] == ss[:-1]) & valid[1:] & valid[:-1]
    pairs = np.flatnonzero(same)
    touched = np.zeros(len(rows), dtype=bool)
    touched[pairs] = True
    touched[pairs + 1] = True
    dots = np.flatnonzero(valid & ~touched)
    if step is not None:
        return _steps(pairs, dots, panel, xs, ys, rows, step)
    first = np.concatenate([pairs, dots])
    second = np.concatenate([pairs + 1, dots])
    geom = Geometry(panel[first], xs[first], ys[first], xs[second], ys[second], rows[first],
                    rows_end=rows[second])  # fmt: skip
    return geom.take(np.argsort(geom.panel, kind="stable"))


def _steps(pairs: np.ndarray, dots: np.ndarray, panel: np.ndarray, xs: np.ndarray,
           ys: np.ndarray, rows: np.ndarray, step: str) -> Geometry:  # fmt: skip
    """A step line: between points a and b, a level and a riser. ``post``: a's value holds
    until b; ``pre``: b's value from a on; ``mid``: each holds to halfway.

    Every level starts at its point (so hovering it reports the point), and so does every
    riser but ``mid``'s, which runs between two levels: the browser hovers the levels of a
    step line, not its risers. Each point is the start of a level: the last's (``post``)
    and the first's (``pre``) of length 0."""
    if step not in STEPS:
        raise ValueError(f"step must be one of {STEPS} or None, got {step!r}")
    a, b = pairs, pairs + 1
    xa, ya, xb, yb = xs[a], ys[a], xs[b], ys[b]
    ra, rb = rows[a], rows[b]
    pieces: list[tuple[np.ndarray, ...]] = []  # (point, x0, y0, x1, y1, row, row_end)
    if step == "post":
        pieces += [(a, xa, ya, xb, ya, ra, ra), (b, xb, yb, xb, ya, rb, ra)]
        last = np.setdiff1d(b, a)  # a series' last point: a level of length 0
        pieces.append((last, xs[last], ys[last], xs[last], ys[last], rows[last], rows[last]))
    elif step == "pre":
        pieces += [(a, xa, ya, xa, yb, ra, rb), (b, xb, yb, xa, yb, rb, rb)]
        first = np.setdiff1d(a, b)
        pieces.append((first, xs[first], ys[first], xs[first], ys[first], rows[first],
                       rows[first]))  # fmt: skip
    else:
        xm = (xa + xb) / 2
        pieces += [(a, xa, ya, xm, ya, ra, ra), (a, xm, ya, xm, yb, ra, rb),
                   (b, xb, yb, xm, yb, rb, rb)]  # fmt: skip
    pieces.append((dots, xs[dots], ys[dots], xs[dots], ys[dots], rows[dots], rows[dots]))
    point, x0, y0, x1, y1, r0, r1 = (np.concatenate([p[i] for p in pieces]) for i in range(7))
    geom = Geometry(panel[point], x0, y0, x1, y1, r0, rows_end=r1)
    # in order along each series, as the points are
    return geom.take(np.lexsort((np.arange(len(point)), point)))


def area_geometry(
    rows: np.ndarray, panel: np.ndarray, x: np.ndarray, y: np.ndarray, series: np.ndarray,
    *, stack: bool, fill: bool = False,
) -> Geometry:  # fmt: skip
    """Areas from each series' line down to 0, or (``stack``) stacked on the series before
    it at the same x (positives up, negatives down; ``fill``: as shares of the total there):
    a trapezoid per segment, split where the line crosses its base."""
    xs, ys, ss = x[rows], y[rows], series[rows]
    keep = np.isfinite(xs) & np.isfinite(ys)
    rows, panel, xs, ys, ss = rows[keep], panel[keep], xs[keep], ys[keep], ss[keep]
    base = np.zeros(len(ys))
    top = ys.copy()
    if stack and len(ys):
        order = np.lexsort((ss, xs, panel))
        rows, panel, xs, ys, ss = rows[order], panel[order], xs[order], ys[order], ss[order]
        base, top = _stack(panel, xs, ys, fill=fill)
    return _trapezoids(rows, panel, xs, ss, top, base)


def band_geometry(
    rows: np.ndarray, panel: np.ndarray, x: np.ndarray, lower: np.ndarray, upper: np.ndarray,
    series: np.ndarray,
) -> Geometry:  # fmt: skip
    """A band between two lines per series: a trapezoid per segment from the upper line
    down to the lower (its base), split where they cross."""
    xs, lo, hi, ss = x[rows], lower[rows], upper[rows], series[rows]
    keep = np.isfinite(xs) & np.isfinite(lo) & np.isfinite(hi)
    return _trapezoids(rows[keep], panel[keep], xs[keep], ss[keep], hi[keep], lo[keep])


def _trapezoids(
    rows: np.ndarray, panel: np.ndarray, xs: np.ndarray, ss: np.ndarray, top: np.ndarray,
    base: np.ndarray,
) -> Geometry:  # fmt: skip
    """Between consecutive points of each series (in x): a trapezoid from its top down to
    its base, as two where they cross."""
    order = np.lexsort((xs, ss, panel))
    rows, panel, xs, ss, base, top = (a[order] for a in (rows, panel, xs, ss, base, top))
    pair = np.flatnonzero((panel[1:] == panel[:-1]) & (ss[1:] == ss[:-1]))
    a, b = pair, pair + 1
    x0, x1 = xs[a], xs[b]
    t0, t1, b0, b1 = top[a], top[b], base[a], base[b]
    r0, r1, pn = rows[a], rows[b], panel[a]
    # where the top crosses its base, two trapezoids meeting there
    d0, d1 = t0 - b0, t1 - b1
    cross = (d0 * d1) < 0
    if cross.any():
        f = d0[cross] / (d0[cross] - d1[cross])
        xm = x0[cross] + f * (x1[cross] - x0[cross])
        ym = b0[cross] + f * (b1[cross] - b0[cross])
        keep_ = ~cross
        x0 = np.concatenate([x0[keep_], x0[cross], xm])
        x1 = np.concatenate([x1[keep_], xm, x1[cross]])
        t0 = np.concatenate([t0[keep_], t0[cross], ym])
        t1 = np.concatenate([t1[keep_], ym, t1[cross]])
        nb0 = np.concatenate([b0[keep_], b0[cross], ym])
        nb1 = np.concatenate([b1[keep_], ym, b1[cross]])
        b0, b1 = nb0, nb1
        r0 = np.concatenate([r0[keep_], r0[cross], r0[cross]])
        r1 = np.concatenate([r1[keep_], r1[cross], r1[cross]])
        pn = np.concatenate([pn[keep_], pn[cross], pn[cross]])
    geom = Geometry(pn, x0, t0, x1, t1, r0, rows_end=r1, base0=b0, base1=b1)
    return geom.take(np.lexsort((geom.x0, pn)))


def rect_geometry(
    rows: np.ndarray, panel: np.ndarray, x: np.ndarray, y: np.ndarray,
    x2: np.ndarray | None, y2: np.ndarray | None,
    *, x_step: float, y_step: float, width: float, height: float,
) -> Geometry:  # fmt: skip
    """Tiles: from (x, y) to (x2, y2) where given, else centred on x (y), ``width``
    (``height``) of the step between values wide (high): a heatmap's cells."""
    xs, ys = x[rows], y[rows]
    xe = x2[rows] if x2 is not None else None
    ye = y2[rows] if y2 is not None else None
    keep = np.isfinite(xs) & np.isfinite(ys)
    if xe is not None:
        keep &= np.isfinite(xe)
    if ye is not None:
        keep &= np.isfinite(ye)
    rows, panel, xs, ys = rows[keep], panel[keep], xs[keep], ys[keep]
    if xe is not None:
        x0, x1 = xs, xe[keep]
    else:
        x0, x1 = xs - width * x_step / 2, xs + width * x_step / 2
    if ye is not None:
        y0, y1 = ys, ye[keep]
    else:
        y0, y1 = ys - height * y_step / 2, ys + height * y_step / 2
    geom = Geometry(panel, x0, y0, x1, y1, rows)
    return geom.take(np.argsort(geom.panel, kind="stable"))


def point_geometry(rows: np.ndarray, panel: np.ndarray, x: np.ndarray, y: np.ndarray) -> Geometry:
    xs, ys = x[rows], y[rows]
    keep = np.isfinite(xs) & np.isfinite(ys)
    rows, panel, xs, ys = rows[keep], panel[keep], xs[keep], ys[keep]
    order = np.argsort(panel, kind="stable")
    rows, panel, xs, ys = rows[order], panel[order], xs[order], ys[order]
    return Geometry(panel, xs, ys, xs.copy(), ys.copy(), rows)


def pinned(layer: Layer) -> str | None:
    """The axis whose coordinates are pixels from the panel's edge, not data: a rug's of x
    values, ``"y"`` (its ticks up from the bottom); of y values, ``"x"``."""
    if layer.mark != "rug":
        return None
    return "y" if layer.x is not None else "x"


def segment_geometry(rows: np.ndarray, panel: np.ndarray, x: np.ndarray, y: np.ndarray,
                     x2: np.ndarray, y2: np.ndarray) -> Geometry:  # fmt: skip
    """A segment a row, from (x, y) to (x2, y2): drawn as a line's segment, both its ends
    the row's."""
    x0, y0, x1, y1 = x[rows], y[rows], x2[rows], y2[rows]
    keep = np.isfinite(x0) & np.isfinite(y0) & np.isfinite(x1) & np.isfinite(y1)
    order = np.argsort(panel[keep], kind="stable")
    rows = rows[keep][order]
    g = Geometry(panel[keep][order], x0[keep][order], y0[keep][order], x1[keep][order],
                 y1[keep][order], rows)  # fmt: skip
    g.rows_end = rows.copy()
    return g


def bar_geometry(
    rows: np.ndarray,
    panel: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
    *,
    step: float,
    width: float,
    codes: np.ndarray | None,
    ncodes: int,
    position: Position,
    horizontal: bool = False,
) -> Geometry:
    """Bars from 0 to y at x, ``width`` of the step between x values wide; with a category
    colour, stacked (positive up, negative down; ``"fill"``: as shares of each stack's
    total, so it reaches 1) or dodged side by side. ``horizontal``: x is the value and y the
    position (from 0 to x at y), as given."""
    if horizontal:
        g = bar_geometry(rows, panel, y, x, step=step, width=width, codes=codes, ncodes=ncodes,
                         position=position)  # fmt: skip
        return Geometry(g.panel, g.y0, g.x0, g.y1, g.x1, g.rows)
    xs, ys = x[rows], y[rows]
    keep = np.isfinite(xs) & np.isfinite(ys)
    rows, panel, xs, ys = rows[keep], panel[keep], xs[keep], ys[keep]
    code = codes[rows] if codes is not None else np.zeros(len(rows), dtype=np.int64)
    w = width * step
    x0, x1 = xs - w / 2, xs + w / 2
    y0, y1 = np.zeros_like(ys), ys.copy()
    if codes is not None and position == "dodge" and ncodes > 1:
        slot = w / ncodes
        x0 = xs - w / 2 + code * slot
        x1 = x0 + slot
    elif position == "fill" or (codes is not None and position == "stack"):
        order = np.lexsort((code, xs, panel))
        rows, panel, xs, ys, code = rows[order], panel[order], xs[order], ys[order], code[order]
        x0, x1 = xs - w / 2, xs + w / 2
        y0, y1 = _stack(panel, xs, ys, fill=position == "fill")
    geom = Geometry(panel, x0, y0, x1, y1, rows)
    return geom.take(np.argsort(geom.panel, kind="stable"))


def hidden_bars(geom: Geometry, owner: np.ndarray | None,
                horizontal: bool = False) -> list[np.ndarray]:  # fmt: skip
    """The bars from 0 that share a place, where the longest hides the others: each such
    place's bars (their indices in ``geom``). One up and one down hide nothing, nor does one
    of 0. ``owner``: each bar's own panel, where a panel draws those of several on purpose
    (``facet="all"``)."""
    at, end = (geom.y0, geom.x1) if horizontal else (geom.x0, geom.y1)
    drawn = np.flatnonzero(end != 0)
    keys = [end[drawn] > 0, at[drawn], geom.panel[drawn]]
    if owner is not None:
        keys.append(owner[drawn])
    order = np.lexsort(keys)
    if len(order) < 2:
        return []
    same = np.logical_and.reduce([k[order][1:] == k[order][:-1] for k in keys])
    if not same.any():
        return []
    groups = np.split(drawn[order], np.flatnonzero(~same) + 1)
    return [g for g in groups if len(g) > 1]


def _stack(panel: np.ndarray, xs: np.ndarray, ys: np.ndarray,
           fill: bool = False) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """Cumulative bases within each (panel, x), sorted by both: positives up, negatives
    down; ``fill``: each side as shares of its total (positives up to 1, negatives down to
    −1)."""
    n = len(ys)
    y0, y1 = np.zeros(n), np.zeros(n)
    if not n:
        return y0, y1
    start = np.flatnonzero(np.r_[True, (panel[1:] != panel[:-1]) | (xs[1:] != xs[:-1])])
    group = np.repeat(np.arange(len(start)), np.diff(np.r_[start, n]))
    for sign in (1.0, -1.0):
        part = np.where(np.sign(ys) == sign, ys, 0.0)
        cum = np.cumsum(part)
        base = np.r_[0.0, cum][start][group]
        top = cum - base
        pick = np.sign(ys) == sign
        bottom = np.r_[0.0, cum][:-1] - base  # the sum before it: 0 exactly at a stack's start
        if fill:
            sums = np.r_[0.0, cum]
            total = np.abs(sums[np.r_[start[1:], n]] - sums[start])[group]
            total = np.where(total > 0, total, 1.0)
            top, bottom = top / total, bottom / total
        y1[pick] = top[pick]
        y0[pick] = bottom[pick]
    return y0, y1


def jittered(values: np.ndarray, rows: np.ndarray, amount: float, salt: int) -> np.ndarray:
    """Values on a category axis moved within their band by up to ``amount`` of its width,
    by each row's own fixed offset (from its index: the same each time it is drawn)."""
    h = (rows.astype(np.uint64) + np.uint64(salt)) * np.uint64(0x9E3779B97F4A7C15)
    h ^= h >> np.uint64(29)
    h *= np.uint64(0xBF58476D1CE4E5B9)
    h ^= h >> np.uint64(32)
    u = (h >> np.uint64(11)).astype(np.float64) / float(1 << 53)
    return values + (u - 0.5) * amount


SAME = 1e-9
"""Values this close, as a share of all the values' span, are one position: 0.1 + 0.2 and
0.3 differ by rounding, not by a step."""


def step_of(values: list[np.ndarray]) -> float:
    """The smallest step between distinct positions (the width of a bar, a tile): gaps of
    rounding alone (``SAME``, or a few of the last digits of numbers this large) are none."""
    uniq = np.unique(np.concatenate([v[np.isfinite(v)] for v in values]) if values else [])
    if len(uniq) < 2:
        return 1.0
    lo, hi = float(uniq[0]), float(uniq[-1])
    rounding = max(SAME * (hi - lo), 8 * float(np.spacing(max(abs(lo), abs(hi)))))
    steps = np.diff(uniq)
    steps = steps[steps > rounding]
    return float(steps.min()) if len(steps) else 1.0


def series_codes(table: Table, names: list[str]) -> np.ndarray:
    """One integer per row for the combination of ``names`` (line series)."""
    if not names:
        return np.zeros(table.n, dtype=np.int64)
    out = np.zeros(table.n, dtype=np.int64)
    for name in names:
        col = table.named(name)
        if col.kind == "category":  # its levels' order (-1: none of them)
            codes = col.level_codes().astype(np.int64) + 1
            out = out * (len(col.levels) + 1) + codes
            continue
        _, inverse = np.unique(col.values, return_inverse=True)
        out = out * (int(inverse.max(initial=0)) + 1) + inverse.ravel()
    return out
