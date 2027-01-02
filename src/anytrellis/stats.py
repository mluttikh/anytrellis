"""Summary marks: histograms, box plots, densities and smooth fits, computed from a
layer's rows in each panel (and for each colour), and drawn as the plain marks: bars,
rects, line segments, areas, bands and points. So they zoom, hover and brush like any
other layer, and a brush over them selects the rows they summarise (``Trellis.selected``).

Every panel's summary uses the same bins (a histogram) or the same grid of x values (a
density), set from all the rows, so the panels compare at a glance.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

import numpy as np

from anytrellis.data import Column, Table
from anytrellis.difference import Difference, filled, resampled
from anytrellis.layers import Geometry, Layer, _stack, axis_values, expand, step_of
from anytrellis.steps import count_over, rounded, steps_over
from anytrellis.styling import round_steps
from anytrellis.transforms import DOMAIN, forward, inverse

if TYPE_CHECKING:
    from anytrellis.facets import Also

PANEL = "__panel__"
"""A summary table's panel column: its rows are already in their panels."""

FILL = 0.35
"""A box's body (and a filled density) is drawn at this much of the layer's opacity."""

Levels = list[str] | None
ColorLevels = dict[str, list[str]]
Build = Callable[[Levels, Levels, ColorLevels], Geometry]
"""A part's geometry, once the axes' and colours' categories are known."""


@dataclass
class Members:
    """The source rows each summary row stands for: ``rows[starts[i]:starts[i + 1]]``."""

    starts: np.ndarray
    rows: np.ndarray

    def of(self, mask: np.ndarray) -> np.ndarray:
        """The source rows of the summary rows in ``mask``, sorted, once each."""
        picked = np.repeat(mask, np.diff(self.starts))
        return np.unique(self.rows[picked])

    @staticmethod
    def each(rows: np.ndarray) -> Members:
        """One source row per summary row (outliers)."""
        return Members(np.arange(len(rows) + 1), rows)

    @staticmethod
    def grouped(inverse: np.ndarray, rows: np.ndarray, groups: int) -> Members:
        """Source row ``rows[k]`` stands in summary row ``inverse[k]``."""
        order = np.argsort(inverse, kind="stable")
        counts = np.bincount(inverse, minlength=groups)
        return Members(np.r_[0, np.cumsum(counts)], rows[order])


@dataclass
class Extents:
    """Ranges of x and y (axis units), each of a panel."""

    panel: np.ndarray
    x0: np.ndarray
    y0: np.ndarray
    x1: np.ndarray
    y1: np.ndarray


@dataclass
class Part:
    """One drawn layer of a summary mark."""

    layer: Layer
    """What is drawn: the mark's layer as a plain mark (bars, rect, line, area, points)."""
    table: Table
    """One row per summary: a bin, a box, a density sample, an outlier."""
    build: Build
    members: Members
    hide: tuple[str, ...] = ()
    """Axes the tooltip leaves out (a box's values are in its own rows instead)."""
    family: bool = False
    """Drawn from the same table as the mark's other family parts (a box's body and its
    lines): what selects one of its rows selects the row in all of them."""
    extent: Extents | None = None
    """What the panels' ranges hold besides the marks (a contour's whole grid)."""
    where: Where | None = None
    """The rows each summary row stands for, as a query's tests (``load="pages"``)."""


@dataclass
class Range:
    """Values of a number or time column from ``lo`` to ``hi`` (axis units: a transformed
    axis's in its units, ``scale``; times in milliseconds), each row's; ``open``: below
    ``hi``, not at it; ``lo == hi``: that value."""

    name: str
    kind: str
    lo: np.ndarray
    hi: np.ndarray
    scale: str = ""
    open: np.ndarray | None = None


@dataclass
class Labels:
    """A category column's label, each row's."""

    name: str
    labels: np.ndarray


@dataclass
class Where:
    """The rows of the data each summary row stands for, as tests a query makes: its
    panel, its colour's label, ranges or labels of its columns, and the columns it needs
    finite (``load="pages"``: the rows are in the database, not read)."""

    panel: np.ndarray
    color: Labels | None
    tests: list[Range | Labels]
    finite: tuple[tuple[str, str], ...] = ()
    """(name, its axis's scale: "" or a transform) of each column the rows need a finite
    value of."""

    def take(self, rows: np.ndarray) -> Where:
        tests = [_take_test(t, rows) for t in self.tests]
        color = None if self.color is None else Labels(self.color.name, self.color.labels[rows])
        return Where(self.panel[rows], color, tests, self.finite)


def _take_test(test: Range | Labels, rows: np.ndarray) -> Range | Labels:
    if isinstance(test, HexCells):
        return HexCells(test.name, test.kind, test.lo[rows], test.hi[rows], grid=test.grid,
                        x=test.x, y=test.y)  # fmt: skip
    if isinstance(test, Labels):
        return Labels(test.name, test.labels[rows])
    return Range(test.name, test.kind, test.lo[rows], test.hi[rows], test.scale,
                 None if test.open is None else test.open[rows])  # fmt: skip


def _color_where(color: Column | None, labels: np.ndarray, ci: np.ndarray) -> Labels | None:
    """Each summary row's colour (None: not split by colour)."""
    return None if color is None or not color.levels else Labels(color.name, labels[ci])


def no_members(n: int) -> Members:
    """Summary rows standing for no rows read (the database's)."""
    return Members(np.zeros(n + 1, dtype=np.int64), np.zeros(0, dtype=np.int64))


def parts(
    layer: Layer,
    table: Table,
    panel_of: np.ndarray | None,
    npanels: int,
    also: Also | None = None,
) -> list[Part]:
    """A summary layer's drawn parts. ``also``: each panel's margin panels (``Grid.also``),
    which summarise its rows too."""
    if layer.mark == "hist":
        return hist(layer, table, panel_of, npanels, also)
    if layer.mark == "box":
        return box(layer, table, panel_of, npanels, also)
    if layer.mark == "density":
        return density(layer, table, panel_of, npanels, also)
    if layer.mark == "smooth":
        return smooth(layer, table, panel_of, npanels, also)
    if layer.mark == "violin":
        return violin(layer, table, panel_of, npanels, also)
    if layer.mark == "errorbar":
        return errorbar(layer, table, panel_of, npanels, also)
    if layer.mark == "horizon":
        return horizon(layer, table, panel_of, npanels, also)
    if layer.mark == "barstat":
        return barstat(layer, table, panel_of, npanels, also)
    if layer.mark == "ecdf":
        return ecdf(layer, table, panel_of, npanels, also)
    if layer.mark == "hexbin":
        return hexbin(layer, table, panel_of, npanels, also)
    if layer.mark == "contour":
        return contour(layer, table, panel_of, npanels, also)
    raise ValueError(f"{layer.mark!r} is not a summary mark")


# ---- histograms ---------------------------------------------------------------------------


def hist(
    layer: Layer,
    table: Table,
    panel_of: np.ndarray | None,
    npanels: int,
    also: Also | None = None,
) -> list[Part]:
    """Counts in bins shared by every panel, a bar per (panel, colour, bin): stacked by
    colour, or overlapping (``position="identity"``). A category x counts its categories."""
    assert layer.x is not None
    args = layer.stat_args
    col = table.column(layer.x)
    color = _color(layer, table)
    rows, panel = expand(panel_of, table.n, npanels, layer.facet, also)
    edges: np.ndarray | None = None
    if col.kind == "category":
        bin_of = col.level_codes()
        nbins = len(col.levels)
    else:
        edges = bin_edges(col, args["bins"], args["binwidth"])
        nbins = len(edges) - 1
        v = col.values
        bin_of = np.searchsorted(edges, v, side="right") - 1
        bin_of[v == edges[-1]] = nbins - 1  # the last bin holds its right edge
        bin_of[~np.isfinite(v) | (v < edges[0]) | (v > edges[-1])] = -1
    b = bin_of[rows]
    keep = b >= 0
    rows, panel, b = rows[keep], panel[keep], b[keep]
    labels, c = _color_codes(color, rows)
    key = (panel * len(labels) + c) * nbins + b
    uniq, inverse, counts = np.unique(key, return_inverse=True, return_counts=True)
    members = Members.grouped(inverse.ravel(), rows, len(uniq))
    return hist_parts(layer, col, color, edges, uniq, counts, npanels, members)


def hist_parts(layer: Layer, col: Column, color: Column | None, edges: np.ndarray | None,
               uniq: np.ndarray, counts: np.ndarray, npanels: int,
               members: Members) -> list[Part]:  # fmt: skip
    """A histogram's bars: ``counts`` of the bins ``uniq`` (sorted, each ``(panel *
    colours + colour) * bins + bin``), of ``edges`` (a category ``col``: its levels)."""
    args = layer.stat_args
    labels, _ = _color_codes(color, np.zeros(0, dtype=np.int64))
    nc = len(labels)
    nbins = len(col.levels) if edges is None else len(edges) - 1
    p = uniq // (nc * nbins)
    ci = (uniq // nbins) % nc
    bi = uniq % nbins
    stat = args["stat"]
    minus: Difference | None = args.get("minus")
    own = minus is not None and color is not None and color.name in minus.facets
    if minus is not None:
        p, bi, ci, index = filled(minus, p, bi, ci, own)
        counts, members = _with_none(counts, members, index)
    total = np.bincount(p, weights=counts, minlength=npanels)[p]
    if stat == "count":
        value = counts.astype(np.float64)
    elif stat == "percent":
        value = 100.0 * counts / total
    else:  # density: each panel's bars cover an area of 1
        widths = np.ones(len(bi)) if edges is None else edges[bi + 1] - edges[bi]
        value = counts / total / widths
    compared: dict[str, np.ndarray] = {}
    if minus is not None:
        value, compared = _less(minus, p, bi if own else ci * nbins + bi, stat, value, none=0.0)
    cols = [Column(PANEL, "number", p.astype(np.float64))]
    extra: dict[str, np.ndarray] = {}
    if edges is None:
        names = np.array(col.levels, dtype=object)[bi]
        cols.append(Column(col.name, "category", names, col.levels))
        extra["bin"] = names
        test: Range | Labels = Labels(col.name, names)
    else:
        lo, hi = edges[bi], edges[bi + 1]
        cols.append(Column(col.name, col.kind, lo))
        if col.kind == "time":
            extra[col.name] = _times(lo)
        shown_lo, shown_hi = _shown(col, lo, hi)
        extra["bin"] = _ranges(shown_lo, shown_hi, col.kind)
        test = Range(col.name, col.kind, lo, hi, col.scale, bi < nbins - 1)
    cols.append(Column(stat, "number", value))
    if color is not None:
        cols.append(Column(color.name, "category", labels[ci], color.levels))
    if stat != "count":
        extra["count"] = counts
    out = _table(cols, {**extra, **compared})
    width = args["width"] if args["width"] is not None else (0.8 if edges is None else 1.0)

    def build(x_levels: Levels, _y: Any, color_levels: ColorLevels) -> Geometry:
        if edges is None:
            centre = axis_values(out.column(col.name), x_levels)
            x0, x1 = centre - width / 2, centre + width / 2
        else:
            mid = (edges[bi] + edges[bi + 1]) / 2
            half = (edges[bi + 1] - edges[bi]) * width / 2
            x0, x1 = mid - half, mid + half
        y0, y1 = np.zeros(len(value)), np.nan_to_num(value)
        if color is not None and layer.position in ("stack", "fill") and len(value):
            code = axis_values(out.column(color.name), color_levels[color.name])
            order = np.lexsort((code, bi, p))
            s0, s1 = _stack(p[order], bi[order].astype(np.float64), y1[order],
                            fill=layer.position == "fill")  # fmt: skip
            y0[order], y1[order] = s0, s1
        drawn = _sorted(Geometry(p, x0, y0, x1, y1, np.arange(len(value))))
        if minus is None:
            return drawn
        return drawn.take(np.flatnonzero(np.isfinite(value)[drawn.rows]))

    # the bin's range rather than its middle, and a count as a whole number
    tooltip = ["bin", stat] if stat == "count" else ["bin", stat, "count"]
    drawn = replace(layer, mark="bars", y=stat, tooltip=[*tooltip, *compared])
    where = Where(p, _color_where(color, labels, ci), [test])
    return [Part(drawn, out, build, members, hide=("x", "y"), where=where)]


def bin_edges(col: Column, bins: Any, binwidth: Any) -> np.ndarray:
    """Bin edges over a column's values: ``bins`` edges as given, or ``binwidth`` wide
    (aligned to multiples of it), or ``bins`` equal bins over the values' range."""
    if isinstance(bins, Sequence | np.ndarray) and not isinstance(bins, str):
        edges = np.array([_value(b, col.kind) for b in bins], dtype=np.float64)
        if col.scale:  # edges as values: on the axis, in its units
            edges = forward(col.scale, edges)
            if not np.isfinite(edges).all():
                raise ValueError(f"bins= edges on a {col.scale} axis must be "
                                 f"{DOMAIN[col.scale]}")  # fmt: skip
        if len(edges) < 2 or not np.all(np.diff(edges) > 0):
            raise ValueError("bins= edges must be at least two values, increasing")
        return edges
    v = col.values[np.isfinite(col.values)]
    if not len(v):
        return np.array([0.0, 1.0])
    lo, hi = float(v.min()), float(v.max())
    if binwidth is not None:
        width = _width(binwidth, col.kind)
        if not width > 0:
            raise ValueError(f"binwidth must be positive, got {binwidth!r}")
        _, n = count_over(lo, hi, width)
        if n > 100_000:
            raise ValueError(f"binwidth={binwidth!r} makes {n} bins; give a wider one")
        return steps_over(lo, hi, width)
    if isinstance(bins, bool) or not isinstance(bins, int) or bins < 1:
        raise ValueError(f"bins must be a number of bins or a list of edges, got {bins!r}")
    if col.kind == "number" and hi > lo:
        # about that many bins, of a round width (1, 2, 2.5 or 5 times a power of ten) on
        # round edges, so a bin reads "180 – 185"
        return steps_over(lo, hi, _round_width((hi - lo) / bins))
    return np.histogram_bin_edges(v, bins=bins)


def _round_width(raw: float) -> float:
    """The round width nearest ``raw`` (on a log scale)."""
    power = 10.0 ** np.floor(np.log10(raw))
    steps = np.array([1.0, 2.0, 2.5, 5.0, 10.0]) * power
    return rounded(float(steps[np.argmin(np.abs(np.log(steps / raw)))]))


# ---- values by position: box plots, violins, error bars ------------------------------------


@dataclass
class Keys:
    """Groups of a layer's values, one per (panel, position, colour): what a box, a violin
    or an error bar summarises. Vertical, or horizontal when y is the category and x the
    numbers."""

    layer: Layer
    horizontal: bool
    pos: Column
    """The positions (x, or y when horizontal)."""
    val: Column
    """The values (y, or x when horizontal)."""
    color: Column | None
    puniq: np.ndarray
    labels: np.ndarray
    guniq: np.ndarray
    """Each group's ``(panel * positions + position) * colours + colour``, sorted."""
    counts: np.ndarray

    @property
    def npos(self) -> int:
        return max(len(self.puniq), 1)

    @property
    def nc(self) -> int:
        return len(self.labels)

    @property
    def gp(self) -> np.ndarray:
        """Each group's panel."""
        return self.guniq // (self.npos * self.nc)

    @property
    def gpos(self) -> np.ndarray:
        """Each group's position (index in ``puniq``)."""
        return (self.guniq // self.nc) % self.npos

    @property
    def gc(self) -> np.ndarray:
        """Each group's colour (index in ``labels``)."""
        return self.guniq % self.nc

    def position_column(self, index: np.ndarray) -> Column:
        values = self.puniq[index]
        if self.pos.kind == "category":
            return Column(self.pos.name, "category", values.astype(object), self.pos.levels)
        return Column(self.pos.name, self.pos.kind, values.astype(np.float64))

    def raw_position(self, index: np.ndarray) -> np.ndarray:
        values = self.puniq[index]
        if self.pos.scale:
            return inverse(self.pos.scale, values.astype(np.float64))
        return _times(values) if self.pos.kind == "time" else values

    def columns(self, index: np.ndarray, value: np.ndarray) -> list[Column]:
        """A summary table's columns for groups ``index``: panel, position, ``value`` (on
        the values' axis) and colour."""
        cols = [Column(PANEL, "number", self.gp[index].astype(np.float64)),
                self.position_column(self.gpos[index]),
                Column(self.val.name, "number", value)]  # fmt: skip
        if self.color is not None:
            cols.append(Column(self.color.name, "category", self.labels[self.gc[index]],
                               self.color.levels))  # fmt: skip
        return cols

    def slots(self, width: float) -> _Slots:
        step = 1.0 if self.pos.kind == "category" else step_of([self.puniq.astype(np.float64)])
        color = self.color
        dodge = color is not None and color.name != self.pos.name and \
            self.layer.position == "dodge"  # fmt: skip
        return _Slots(self.pos.name, color.name if dodge and color else None, self.horizontal,
                      width * step)  # fmt: skip

    def where(self, index: np.ndarray, value: Range | None = None) -> Where:
        """The rows of groups ``index`` (and of ``value``'s range of the values)."""
        pos = self.pos
        at = self.puniq[self.gpos[index]]
        if pos.kind == "category":
            test: Range | Labels = Labels(pos.name, at.astype(object))
        else:
            at = at.astype(np.float64)
            test = Range(pos.name, pos.kind, at, at.copy(), pos.scale)
        tests = [test] if value is None else [test, value]
        counted = self.layer.stat_args.get("stat") == "count"  # rows, not values: none needed
        finite = () if counted else ((self.val.name, self.val.scale),)
        return Where(self.gp[index], _color_where(self.color, self.labels, self.gc[index]),
                     tests, finite)  # fmt: skip


@dataclass
class _Groups(Keys):
    """Groups' values, sorted by group and within it."""

    sv: np.ndarray
    sg: np.ndarray
    srows: np.ndarray
    starts: np.ndarray

    @property
    def first(self) -> np.ndarray:
        return self.starts[:-1]

    def quantile(self, f: float) -> np.ndarray:
        """Each group's ``f`` quantile (linear between values)."""
        h = (self.counts - 1) * f
        lo = np.floor(h).astype(np.int64)
        hi = np.ceil(h).astype(np.int64)
        sv, first = self.sv, self.first
        return sv[first + lo] + (h - lo) * (sv[first + hi] - sv[first + lo])


def _grouped(
    layer: Layer,
    table: Table,
    panel_of: np.ndarray | None,
    npanels: int,
    also: Also | None = None,
) -> _Groups:
    """The layer's values grouped by panel, position (x, or a category y) and colour."""
    horizontal, pos, val = _oriented(layer, table)
    color = _color(layer, table)
    rows, panel = expand(panel_of, table.n, npanels, layer.facet, also)
    v = val.values[rows]
    keep = np.isfinite(v)
    if pos.kind != "category":
        keep &= np.isfinite(pos.values[rows])
    else:
        keep &= pos.level_codes()[rows] >= 0
    rows, panel, v = rows[keep], panel[keep], v[keep]
    if pos.kind == "category":  # by code: a million strings don't sort fast
        puniq, pi_ = np.array(pos.levels, dtype=object), pos.level_codes()[rows]
    else:
        puniq, pi_ = _codes(pos.values[rows])
    labels, c = _color_codes(color, rows)
    npos, nc = max(len(puniq), 1), len(labels)
    guniq, ginv = _codes((panel * npos + pi_) * nc + c)
    order = np.lexsort((v, ginv))
    counts = np.bincount(ginv[order], minlength=len(guniq))
    # intp: reduceat takes only the platform's index type (int32 in WebAssembly)
    starts = np.r_[0, np.cumsum(counts)].astype(np.intp)
    return _Groups(layer, horizontal, pos, val, color, puniq, labels, guniq, counts, v[order],
                   ginv[order], rows[order], starts)  # fmt: skip


COUNT = "count"
"""A count's column (``bars(stat="count")``): its rows counted, one each."""


def _oriented(layer: Layer, table: Table) -> tuple[bool, Column, Column]:
    """Whether the groups are horizontal (y the category, x the numbers), their positions
    and their values (a count: a 1 a row)."""
    if layer.stat_args.get("stat") == "count":  # one of x and y: the positions
        horizontal = layer.x is None
        name = layer.y if horizontal else layer.x
        assert name is not None
        return horizontal, table.column(name), Column(COUNT, "number", np.ones(table.n))
    assert layer.x is not None
    assert layer.y is not None
    xc, yc = table.column(layer.x), table.column(layer.y)
    horizontal = yc.kind == "category" and xc.kind != "category"
    pos, val = (yc, xc) if horizontal else (xc, yc)
    if val.kind != "number":
        raise ValueError(
            f"{_called(layer)}: the values must be numbers; {val.name!r} holds {val.kind}s "
            "(one of x and y gives the positions, the other the numbers)"
        )
    return horizontal, pos, val


def _called(layer: Layer) -> str:
    """The method a layer came from, as the user wrote it."""
    return f"bars(stat={layer.stat_args['stat']!r})" if layer.mark == "barstat" else \
        f"{layer.mark}()"  # fmt: skip


@dataclass
class _Slots:
    """Where each group sits across its axis: centred on its position, ``span`` wide, or
    (``dodge``: a colour column's name) side by side by colour."""

    pos: str
    dodge: str | None
    horizontal: bool
    span: float

    def centres(self, tbl: Table, x_levels: Levels, y_levels: Levels,
                color_levels: ColorLevels) -> tuple[np.ndarray, float]:  # fmt: skip
        """Each row's centre (on the positions' axis) and its half width."""
        centre = axis_values(tbl.column(self.pos), y_levels if self.horizontal else x_levels)
        if self.dodge is None:
            return centre, self.span / 2
        k = max(len(color_levels[self.dodge]), 1)
        code = axis_values(tbl.column(self.dodge), color_levels[self.dodge])
        slot = self.span / k
        return centre - self.span / 2 + (code + 0.5) * slot, slot * 0.9 / 2

    def oriented(self, panel: np.ndarray, a0: np.ndarray, v0: np.ndarray, a1: np.ndarray,
                 v1: np.ndarray, rows: np.ndarray, line: bool = False) -> Geometry:  # fmt: skip
        """Geometry from (position, value) corners, turned for horizontal groups."""
        if self.horizontal:
            g = Geometry(panel, v0, a0, v1, a1, rows)
        else:
            g = Geometry(panel, a0, v0, a1, v1, rows)
        if line:
            g.rows_end = rows.copy()
        return _sorted(g)


def box(
    layer: Layer,
    table: Table,
    panel_of: np.ndarray | None,
    npanels: int,
    also: Also | None = None,
) -> list[Part]:
    """A box per (panel, position, colour): the quartiles, a line at the median, whiskers
    to the furthest values within ``whis`` IQRs of the box, and the values beyond as
    points. Vertical, or horizontal when y is the category and x the numbers."""
    args = layer.stat_args
    g = _grouped(layer, table, panel_of, npanels, also)
    sv, sg, srows, first = g.sv, g.sg, g.srows, g.first
    q1, med, q3 = g.quantile(0.25), g.quantile(0.5), g.quantile(0.75)
    iqr = q3 - q1
    whis = float(args["whis"])
    inside = (sv >= (q1 - whis * iqr)[sg]) & (sv <= (q3 + whis * iqr)[sg])
    if len(sv):
        wlo = np.minimum.reduceat(np.where(inside, sv, np.inf), first)
        whi = np.maximum.reduceat(np.where(inside, sv, -np.inf), first)
    else:
        wlo = whi = np.zeros(0)
    og = sg[~inside]
    orows, ov = srows[~inside], sv[~inside]
    if not args["outliers"]:
        orows, og, ov = orows[:0], og[:0], ov[:0]
    tips = {name: table.raw(name)[orows] for name in layer.tooltip}
    return box_parts(g, q1, med, q3, wlo, whi, (og, ov, tips), Members(g.starts, srows),
                     Members.each(orows))  # fmt: skip


def box_parts(g: Keys, q1: np.ndarray, med: np.ndarray, q3: np.ndarray, wlo: np.ndarray,
              whi: np.ndarray, outlying: tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]],
              members: Members, outlier_members: Members) -> list[Part]:  # fmt: skip
    """Box plots of groups ``g``: their quartiles and whiskers' ends (each the furthest
    value within ``whis`` IQRs: infinite, none), and the values beyond (``outlying``: each
    one's group, value and tooltip columns)."""
    layer = g.layer
    args = layer.stat_args
    og, ov, user_tips = outlying
    wlo = np.where(np.isfinite(wlo), np.minimum(wlo, q1), q1)
    whi = np.where(np.isfinite(whi), np.maximum(whi, q3), q3)
    groups = np.arange(len(g.guniq))
    shown_med, shown_q1, shown_q3, shown_lo, shown_hi = _shown(g.val, med, q1, q3, wlo, whi)
    stats_text = {
        g.pos.name: g.raw_position(g.gpos),
        "n": g.counts,
        "median": shown_med,
        "q1": shown_q1,
        "q3": shown_q3,
        "whiskers": _ranges(shown_lo, shown_hi, "number"),
    }
    boxes = _table(g.columns(groups, med), stats_text)
    outliers = _table(g.columns(og, ov), {g.pos.name: g.raw_position(g.gpos[og]), **user_tips})
    slots = g.slots(float(args["width"]))
    gp = g.gp

    def build_body(xl: Levels, yl: Levels, cl: ColorLevels) -> Geometry:
        c_, h = slots.centres(boxes, xl, yl, cl)
        return slots.oriented(gp, c_ - h, q1, c_ + h, q3, groups)

    def build_lines(xl: Levels, yl: Levels, cl: ColorLevels) -> Geometry:
        c_, h = slots.centres(boxes, xl, yl, cl)
        left, right = c_ - h, c_ + h
        segments = [  # the outline, the median, the whiskers
            (left, q1, right, q1), (right, q1, right, q3), (right, q3, left, q3),
            (left, q3, left, q1), (left, med, right, med), (c_, q1, c_, wlo), (c_, q3, c_, whi),
        ]  # fmt: skip
        a0, v0, a1, v1 = (np.concatenate([s[i] for s in segments]) for i in range(4))
        return slots.oriented(np.tile(gp, 7), a0, v0, a1, v1, np.tile(groups, 7), line=True)

    def build_points(xl: Levels, yl: Levels, cl: ColorLevels) -> Geometry:
        c_, _ = slots.centres(outliers, xl, yl, cl)
        return slots.oriented(gp[og], c_, ov, c_.copy(), ov.copy(), np.arange(len(og)))

    tips = [g.pos.name, "n", "median", "q1", "q3", "whiskers"]
    body = replace(layer, mark="rect", opacity=layer.opacity * FILL, tooltip=tips)
    lines = replace(layer, mark="line", tooltip=tips)
    points = replace(layer, mark="points", tooltip=list(layer.tooltip))
    where = g.where(groups)
    val = g.val
    outlier_where = g.where(og, Range(val.name, val.kind, ov, ov.copy(), val.scale))
    return [
        Part(body, boxes, build_body, members, hide=("x", "y"), family=True, where=where),
        Part(lines, boxes, build_lines, members, hide=("x", "y"), family=True, where=where),
        Part(points, outliers, build_points, outlier_members, where=outlier_where),
    ]


# ---- violins -------------------------------------------------------------------------------

VIOLIN_SCALES = ("area", "count", "width")
VIOLIN_INNER = ("quartiles", "points", None)


def violin(
    layer: Layer,
    table: Table,
    panel_of: np.ndarray | None,
    npanels: int,
    also: Also | None = None,
) -> list[Part]:
    """A violin per (panel, position, colour): the values' density (a Gaussian kernel
    estimate, ``cut`` bandwidths past them) mirrored around the position, as wide as
    ``scale`` says: ``"area"``, every violin the same area; ``"count"``, areas as the
    counts; ``"width"``, every violin the same width. Inside it: its median and quartiles
    (``inner="quartiles"``), or its values (``"points"``)."""
    args = layer.stat_args
    g = _grouped(layer, table, panel_of, npanels, also)
    q1, med, q3 = g.quantile(0.25), g.quantile(0.5), g.quantile(0.75)
    cut, gridsize, adjust = float(args["cut"]), int(args["gridsize"]), float(args["bw_adjust"])
    curves: list[tuple[int, np.ndarray, np.ndarray]] = []
    for k in range(len(g.guniq)):
        s = g.sv[g.starts[k] : g.starts[k + 1]]
        if len(s) < 2 or s[-1] <= s[0]:
            continue
        bw = adjust * float(np.std(s, ddof=1)) * len(s) ** -0.2
        grid = np.linspace(s[0] - cut * bw, s[-1] + cut * bw, gridsize)
        curves.append((k, grid, _kde(s, grid, bw)))
    out = violin_parts(g, q1, med, q3, curves, Members(g.starts, g.srows))
    if args["inner"] == "points":
        slots = g.slots(float(args["width"]))
        gp = g.gp
        user_tips = {name: table.raw(name)[g.srows] for name in layer.tooltip}
        values = _table(g.columns(g.sg, g.sv), {g.pos.name: g.raw_position(g.gpos[g.sg]),
                                               **user_tips})  # fmt: skip

        def build_points(xl: Levels, yl: Levels, cl: ColorLevels) -> Geometry:
            c_, _ = slots.centres(values, xl, yl, cl)
            return slots.oriented(gp[g.sg], c_, g.sv, c_.copy(), g.sv.copy(),
                                  np.arange(len(g.sv)))  # fmt: skip

        dots = replace(layer, mark="points", tooltip=list(layer.tooltip))
        val = g.val
        where = g.where(g.sg, Range(val.name, val.kind, g.sv, g.sv.copy(), val.scale))
        out.append(Part(dots, values, build_points, Members.each(g.srows), where=where))
    return out


def violin_parts(g: Keys, q1: np.ndarray, med: np.ndarray, q3: np.ndarray,
                 curves: list[tuple[int, np.ndarray, np.ndarray]],
                 members: Members) -> list[Part]:  # fmt: skip
    """Violins of groups ``g``: each group's density ``curves`` (its index, the values
    along it, the density at each), its quartiles across it."""
    layer = g.layer
    args = layer.stat_args
    groups = np.arange(len(g.guniq))
    grids = [grid for _, grid, _ in curves]
    dens = [d for _, _, d in curves]
    owner = [np.full(len(grid), k) for k, grid, _ in curves]
    ys = np.concatenate(grids) if grids else np.zeros(0)
    d = np.concatenate(dens) if dens else np.zeros(0)
    k_of = np.concatenate(owner) if owner else np.zeros(0, np.int64)
    # each sample's half width, as a share of the slot's half width
    peak = np.zeros(len(groups))
    if len(d):
        np.maximum.at(peak, k_of, d)
    scale = args["scale"]
    if scale == "width":
        w = d / np.where(peak > 0, peak, 1)[k_of]
    elif scale == "count":
        weight = g.counts.astype(np.float64)
        top = float((peak * weight).max()) if len(d) else 1.0
        w = d * weight[k_of] / (top or 1.0)
    else:
        w = d / (float(peak.max()) if len(d) else 1.0)
    # each group's width at its median and quartiles (a group of one value: half)
    at_q = np.full((3, len(groups)), 0.5)
    at = 0
    for k, grid, _ in curves:
        sl = slice(at, at + len(grid))
        at_q[:, k] = np.interp([q1[k], med[k], q3[k]], ys[sl], w[sl])
        at += len(grid)
    pair = np.flatnonzero(k_of[1:] == k_of[:-1]) if len(k_of) else np.zeros(0, np.int64)
    a, b = pair, pair + 1
    kp = k_of[a]
    shown_med, shown_q1, shown_q3 = _shown(g.val, med, q1, q3)
    violins = _table(g.columns(groups, med), {g.pos.name: g.raw_position(g.gpos), "n": g.counts,
                                              "median": shown_med, "q1": shown_q1,
                                              "q3": shown_q3})  # fmt: skip
    slots = g.slots(float(args["width"]))
    gp = g.gp

    def build_fill(xl: Levels, yl: Levels, cl: ColorLevels) -> Geometry:
        c_, h = slots.centres(violins, xl, yl, cl)
        c, ya, yb = c_[kp], ys[a], ys[b]
        wa, wb = w[a] * h, w[b] * h
        if slots.horizontal:  # a band along x: its upper edge, its lower as the base
            geom = Geometry(gp[kp], ya, c + wa, yb, c + wb, kp, rows_end=kp.copy(),
                            base0=c - wa, base1=c - wb)  # fmt: skip
            return _sorted(geom)
        # vertical: each slice between two samples as trapezoids with vertical sides: a
        # rectangle as wide as its narrower end, and a triangle on each side
        m, big = np.minimum(wa, wb), np.maximum(wa, wb)
        ym, yb_ = np.where(wa <= wb, ya, yb), np.where(wa <= wb, yb, ya)
        x0 = np.concatenate([c - m, c + m, c - big])
        y0 = np.concatenate([ya, ym, yb_])
        x1 = np.concatenate([c + m, c + big, c - m])
        y1 = np.concatenate([ya, yb_, ym])
        base = np.concatenate([yb, yb_, yb_])
        rows = np.tile(kp, 3)
        geom = Geometry(np.tile(gp[kp], 3), x0, y0, x1, y1, rows, rows_end=rows.copy(),
                        base0=base, base1=base.copy())  # fmt: skip
        return _sorted(geom)

    def build_lines(xl: Levels, yl: Levels, cl: ColorLevels) -> Geometry:
        c_, h = slots.centres(violins, xl, yl, cl)
        c, wa, wb = c_[kp], w[a] * h, w[b] * h
        segs = [(c + wa, ys[a], c + wb, ys[b]), (c - wa, ys[a], c - wb, ys[b])]  # its sides
        owners = [kp, kp]
        if args["inner"] == "quartiles":  # the median across it, the quartiles half way
            for q, f, row in ((med, 1.0, 1), (q1, 0.5, 0), (q3, 0.5, 2)):
                half = at_q[row] * h * f
                segs.append((c_ - half, q, c_ + half, q))
                owners.append(groups)
        a0, v0, a1, v1 = (np.concatenate([s[i] for s in segs]) for i in range(4))
        rows = np.concatenate(owners)
        return slots.oriented(gp[rows], a0, v0, a1, v1, rows, line=True)

    tips = [g.pos.name, "n", "median", "q1", "q3"]
    fill = replace(layer, mark="band", opacity=layer.opacity * FILL, tooltip=tips)
    lines = replace(layer, mark="line", tooltip=tips)
    where = g.where(groups)
    return [
        Part(fill, violins, build_fill, members, hide=("x", "y"), family=True, where=where),
        Part(lines, violins, build_lines, members, hide=("x", "y"), family=True, where=where),
    ]


# ---- error bars ----------------------------------------------------------------------------

EXTENTS = ("ci", "se", "sd", "range")


def errorbar(layer: Layer, table: Table, panel_of: np.ndarray | None,
             npanels: int, also: Also | None = None) -> list[Part]:  # fmt: skip
    """Error bars: from given lows to highs (``ymin`` and ``ymax``, or ``xmin`` and
    ``xmax``), or, from the values, around each group's mean: ``extent="ci"`` (its
    ``level`` confidence interval, Student's t), ``"se"`` (one standard error), ``"sd"``
    (one standard deviation) or ``"range"`` (the lowest value to the highest). Each with
    caps ``cap`` of a position's step wide, and its centre (the mean, or ``y``/``x``) as a
    point."""
    args = layer.stat_args
    if args.get("lo") is None:
        return _errorbar_summary(layer, table, panel_of, npanels, also)
    return _errorbar_given(layer, table, panel_of, npanels, also)


def _errorbar_summary(layer: Layer, table: Table, panel_of: np.ndarray | None,
                      npanels: int, also: Also | None = None) -> list[Part]:  # fmt: skip
    g = _grouped(layer, table, panel_of, npanels, also)
    n = g.counts.astype(np.float64)
    first = g.first
    if len(g.sv):
        mean = np.add.reduceat(g.sv, first) / n
        dev = g.sv - mean[g.sg]
        sd = np.sqrt(np.add.reduceat(dev * dev, first) / np.maximum(n - 1, 1))
        least, most = np.minimum.reduceat(g.sv, first), np.maximum.reduceat(g.sv, first)
    else:
        mean = sd = least = most = np.zeros(0)
    return errorbar_parts(g, mean, sd, least, most, Members(g.starts, g.srows))


def errorbar_parts(g: Keys, mean: np.ndarray, sd: np.ndarray, least: np.ndarray,
                   most: np.ndarray, members: Members) -> list[Part]:  # fmt: skip
    """Error bars of groups ``g``, from their values' means, standard deviations (ddof
    1), lowest and highest: one interval each, or one a level (``extent="ci"``)."""
    layer = g.layer
    args = layer.stat_args
    groups = np.arange(len(g.guniq))
    n = g.counts.astype(np.float64)
    sd = np.where(n >= 2, sd, np.nan)
    extent = args["extent"]
    ends: list[tuple[np.ndarray, np.ndarray]] = []
    labels: list[str] = []
    minus: Difference | None = args.get("minus")
    compared: dict[str, np.ndarray] = {}
    if minus is not None:
        key = _key(g, minus)
        other, n2, sd2 = minus.against(g.gp, key, mean, n, sd)
        se, df = minus.interval(mean, other, sd / np.sqrt(n), sd2 / np.sqrt(n2), n - 1, n2 - 1)
        se = np.where(minus.refs[g.gp] == g.gp, np.nan, se)  # itself: no difference, for sure
        compared = {"mean, this panel": mean, f"mean, {minus.name}": other}
        mean = minus.value(mean, other)
        for level in args["levels"] if extent == "ci" else (None,):
            p_hi = None if level is None else 1 - (1 - float(level)) / 2
            t = np.array([1.0 if p_hi is None else _t_quantile(p_hi, k) if k >= 1 else np.nan
                          for k in df])  # fmt: skip
            ends.append((mean - t * se, mean + t * se))
            labels.append("± SE" if level is None else f"{float(level):.0%} CI")
    elif extent == "range":
        ends.append((least, most))
        labels.append("range")
    elif extent == "ci":
        for level in args["levels"]:
            p_hi = 1 - (1 - float(level)) / 2
            t = np.array([_t_quantile(p_hi, k - 1) if k >= 2 else np.nan for k in n])
            half = t * sd / np.sqrt(n)
            ends.append((mean - half, mean + half))
            labels.append(f"{float(level):.0%} CI")
    else:
        half = sd / np.sqrt(n) if extent == "se" else sd
        ends.append((mean - half, mean + half))
        labels.append("mean ± SE" if extent == "se" else "mean ± SD")
    extra: dict[str, np.ndarray] = {g.pos.name: g.raw_position(g.gpos), "n": g.counts,
                                    "mean": _shown(g.val, mean)[0], **compared}  # fmt: skip
    for label, (lo, hi) in zip(labels, ends, strict=True):
        shown_lo, shown_hi = _shown(g.val, lo, hi)
        text = _ranges(shown_lo, shown_hi, "number", digits=4)
        text[~np.isfinite(lo)] = ""
        extra[label] = text
    bars = _table(g.columns(groups, mean), extra)
    tips = (
        [g.pos.name, "n", "mean", *labels]
        if minus is None
        else [g.pos.name, *labels, *compared, "n"]
    )
    return _errorbar_parts(layer, bars, g.gp, g.slots(float(args["width"])), mean, ends,
                           members, tips, g.where(groups))  # fmt: skip


def _errorbar_given(layer: Layer, table: Table, panel_of: np.ndarray | None,
                    npanels: int, also: Also | None = None) -> list[Part]:  # fmt: skip
    args = layer.stat_args
    horizontal = bool(args["horizontal"])
    pos_name = layer.y if horizontal else layer.x
    centre_name = layer.x if horizontal else layer.y
    assert pos_name is not None
    pos = table.column(pos_name)
    pairs = [(table.column(a), table.column(b)) for a, b in zip(args["lo"], args["hi"],
                                                                  strict=True)]  # fmt: skip
    values = [*(c for pair in pairs for c in pair),
              *([table.column(centre_name)] if centre_name else [])]  # fmt: skip
    for col in values:
        if col.kind == "category":
            raise ValueError(f"errorbar(): {col.name!r} holds categories; the ends (and the "
                             "centre) must be numbers or times")  # fmt: skip
    rows, panel = expand(panel_of, table.n, npanels, layer.facet, also)
    widest = pairs[-1]  # a row is drawn when its widest interval is
    keep = np.isfinite(widest[0].values[rows]) & np.isfinite(widest[1].values[rows])
    keep &= (pos.level_codes()[rows] >= 0) if pos.kind == "category" else \
        np.isfinite(pos.values[rows])  # fmt: skip
    rows, panel = rows[keep], panel[keep]
    ends = [(a.values[rows], b.values[rows]) for a, b in pairs]
    centre = table.column(centre_name).values[rows] if centre_name else None
    color = _color(layer, table)
    value_name = centre_name or widest[0].name
    value_col = values[-1]
    cols = [Column(PANEL, "number", panel.astype(np.float64)), _take(pos, rows),
            Column(value_name, value_col.kind, centre if centre is not None else ends[-1][0],
                   scale=value_col.scale)]  # fmt: skip
    if color is not None:
        cols.append(_take(color, rows))
    names = [pos_name, *([centre_name] if centre_name else []),
             *(c.name for pair in pairs for c in pair)]  # fmt: skip
    raw = {name: table.raw(name)[rows] for name in dict.fromkeys([*names, *layer.tooltip])}
    bars = _table(cols, raw)
    positions = pos.values[rows] if pos.kind != "category" else np.zeros(0)
    step = 1.0 if pos.kind == "category" else step_of([positions])
    dodge = color is not None and color.name != pos_name and layer.position == "dodge"
    slots = _Slots(pos_name, color.name if dodge and color else None, horizontal,
                   float(args["width"]) * step)  # fmt: skip
    tips = list(dict.fromkeys([*names, *layer.tooltip]))
    # the drawn parts' x and y: the table's position and value columns
    axes = {"x": value_name, "y": pos_name} if horizontal else {"x": pos_name, "y": value_name}
    if pos.kind == "category":
        test: Range | Labels = Labels(pos_name, pos.values[rows])
    else:
        at = pos.values[rows]
        test = Range(pos_name, pos.kind, at, at.copy(), pos.scale)
    labels, ci = _color_codes(color, rows)
    finite = tuple((e.name, e.scale) for e in widest)
    where = Where(panel, _color_where(color, labels, ci), [test], finite)
    return _errorbar_parts(replace(layer, **axes), bars, panel, slots, centre, ends,
                           Members.each(rows), tips, where)  # fmt: skip


INNER_WIDTH = 2.5
"""Several intervals: the narrowest one's line width, as a multiple of ``linewidth`` (the
widest one's); those between, in between."""


def interval_widths(width: float, n: int) -> list[float]:
    """The line widths of ``n`` intervals, from the narrowest to the widest."""
    if n == 1:
        return [width]
    return [width * (1 + (INNER_WIDTH - 1) * (n - 1 - k) / (n - 1)) for k in range(n)]


def _errorbar_parts(layer: Layer, bars: Table, panel: np.ndarray, slots: _Slots,
                    centre: np.ndarray | None, ends: list[tuple[np.ndarray, np.ndarray]],
                    members: Members, tips: list[str], where: Where) -> list[Part]:  # fmt: skip
    """An error bar per row of ``bars``, for each interval of ``ends`` (from the narrowest
    to the widest): a line from its low to its high end, the widest with caps (the
    narrower drawn thicker, over it); and its centre as a point."""
    args = layer.stat_args
    rows = np.arange(len(bars.column(PANEL).values))
    cap = float(args["cap"])
    width = float(args["width"])

    def build_lines(lo: np.ndarray, hi: np.ndarray, caps: bool) -> Build:
        drawn = np.isfinite(lo) & np.isfinite(hi)

        def build(xl: Levels, yl: Levels, cl: ColorLevels) -> Geometry:
            c_, h = slots.centres(bars, xl, yl, cl)
            r = rows[drawn]
            c, a, b = c_[r], lo[r], hi[r]
            segs = [(c, a, c, b)]
            if caps and cap > 0:
                half = h * cap / width  # a share of the step; dodged, of each one's slot
                segs += [(c - half, a, c + half, a), (c - half, b, c + half, b)]
            a0, v0, a1, v1 = (np.concatenate([s[i] for s in segs]) for i in range(4))
            owners = np.tile(r, len(segs))
            return slots.oriented(panel[owners], a0, v0, a1, v1, owners, line=True)

        return build

    widths = interval_widths(float(layer.width), len(ends))
    parts = []
    for k in reversed(range(len(ends))):  # the widest first, under the others
        line = replace(layer, mark="line", tooltip=tips, width=widths[k])
        build = build_lines(*ends[k], caps=k == len(ends) - 1)
        parts.append(Part(line, bars, build, members, hide=("x", "y"), family=True,
                          where=where))  # fmt: skip
    if centre is None or not args["points"]:
        if len(parts) == 1:
            parts[0].family = False
        return parts
    mid = np.asarray(centre)
    shown = np.isfinite(mid)

    def build_points(xl: Levels, yl: Levels, cl: ColorLevels) -> Geometry:
        c_, _ = slots.centres(bars, xl, yl, cl)
        r = rows[shown]
        return slots.oriented(panel[r], c_[r], mid[r], c_[r].copy(), mid[r].copy(), r)

    points = replace(layer, mark="points", tooltip=tips)
    return [
        *parts,
        Part(points, bars, build_points, members, hide=("x", "y"), family=True, where=where),
    ]


# ---- less another panel's (compare(show="difference")) -------------------------------------


def _key(g: Keys, minus: Difference) -> np.ndarray:
    """Each group's place and colour (a facet's colour is its panel's: any)."""
    if g.color is not None and g.color.name in minus.facets:
        return g.gpos
    return g.guniq % (g.npos * g.nc)


def _less(minus: Difference, panel: np.ndarray, key: np.ndarray, name: str, value: np.ndarray,
          none: float | None = None) -> tuple[np.ndarray, dict[str, np.ndarray]]:  # fmt: skip
    """Summaries less their counterparts', and both for the tooltip. ``none``: what one
    without a counterpart is compared with (a count: 0)."""
    if none is None:
        (other,) = minus.against(panel, key, value)
    else:
        found = minus.match(panel, key)
        other = np.full(len(value), none)
        other[found >= 0] = value[found[found >= 0]]
        other[minus.refs[panel] < 0] = np.nan
    return minus.value(value, other), {f"{name}, this panel": np.asarray(value),
                                       f"{name}, {minus.name}": other}  # fmt: skip


def _with_none(counts: np.ndarray, members: Members,
               index: np.ndarray) -> tuple[np.ndarray, Members]:  # fmt: skip
    """Groups' counts and rows in another order, with groups of none (an index of −1)."""
    n = np.where(index >= 0, np.diff(members.starts)[index], 0)
    starts = np.r_[0, np.cumsum(n)]
    first = np.where(index >= 0, members.starts[:-1][index], 0)
    at = np.arange(starts[-1]) - np.repeat(starts[:-1] - first, n)
    return np.where(index >= 0, counts[index], 0), Members(starts, members.rows[at])


def _fits_less(minus: Difference, fits: list[Fit], nc: int, color: Column | None,
               se: bool) -> tuple[list[Fit], dict[str, np.ndarray]]:  # fmt: skip
    """Fits less those of the panels compared with, where both have one."""
    own = color is not None and color.name in minus.facets
    panel = np.array([f.group // nc for f in fits], dtype=np.int64)
    key = np.array([0 if own else f.group % nc for f in fits], dtype=np.int64)
    found = minus.match(panel, key)
    minus.alone += minus.unmatched(panel, key, found) if len(fits) else 0
    out, mine, theirs = [], [], []
    for k, f in enumerate(fits):
        none = np.full(len(f.grid), np.nan)
        other, other_se, df2 = none, none, 0.0
        if found[k] >= 0:
            o = fits[found[k]]
            other, other_se = resampled(o.grid, f.grid, o.fit, o.se)
            df2 = float(o.df)
        err, df = none, none
        if se and found[k] not in (-1, k):
            err, df = minus.interval(f.fit, other, f.se, other_se, np.full(len(none), float(f.df)),
                                     np.full(len(none), df2))  # fmt: skip
        out.append(Fit(f.group, f.grid, minus.value(f.fit, other), err, df))
        mine.append(f.fit)
        theirs.append(other)
    both = {"fit, this panel": mine, f"fit, {minus.name}": theirs}
    return out, {k: np.concatenate(v) if v else np.zeros(0) for k, v in both.items()}


# ---- summarising bars ---------------------------------------------------------------------


def barstat(layer: Layer, table: Table, panel_of: np.ndarray | None,
            npanels: int, also: Also | None = None) -> list[Part]:  # fmt: skip
    """A bar per (panel, position, colour): its rows counted, or its values' sum, mean or
    median (``bars(stat=...)``)."""
    g = _grouped(layer, table, panel_of, npanels, also)
    stat = layer.stat_args["stat"]
    if not len(g.sv):
        value = np.zeros(0)
    elif stat == "count":
        value = g.counts.astype(np.float64)
    elif stat == "sum":
        value = np.add.reduceat(g.sv, g.first)
    elif stat == "mean":
        value = np.add.reduceat(g.sv, g.first) / g.counts
    else:
        value = g.quantile(0.5)
    return barstat_parts(g, value, Members(g.starts, g.srows))


def barstat_parts(g: Keys, value: np.ndarray, members: Members) -> list[Part]:
    """Bars of groups ``g`` from 0 to ``value`` (on the values' axis): centred on their
    position, side by side by colour (``"dodge"``), or stacked (``"stack"``, ``"fill"``)."""
    layer = g.layer
    args = layer.stat_args
    stat = args["stat"]
    minus: Difference | None = args.get("minus")
    compared: dict[str, np.ndarray] = {}
    if minus is not None:
        if stat == "count":
            own = g.color is not None and g.color.name in minus.facets
            p, pos, c, index = filled(minus, g.gp, g.gpos, g.gc, own)
            order = np.argsort((p * g.npos + pos) * g.nc + c, kind="stable")
            counts, members = _with_none(g.counts, members, index[order])
            g = replace(g, guniq=((p * g.npos + pos) * g.nc + c)[order], counts=counts)
            value = counts.astype(np.float64)
        value, compared = _less(minus, g.gp, _key(g, minus), stat, value,
                                none=0.0 if stat == "count" else None)  # fmt: skip
    groups = np.arange(len(g.guniq))
    extra: dict[str, np.ndarray] = {g.pos.name: g.raw_position(g.gpos), **compared}
    if stat != "count":
        extra[stat] = value
        extra["n"] = g.counts
    out = _table(g.columns(groups, value), extra)
    tips = [g.pos.name, COUNT] if stat == "count" else [g.pos.name, stat, "n"]
    tips += compared
    there = np.isfinite(value)
    slots = g.slots(float(args["width"]))
    gp, gpos = g.gp, g.gpos
    color = g.color
    stacked = color is not None and color.name != g.pos.name and \
        layer.position in ("stack", "fill")  # fmt: skip

    def build(x_levels: Levels, y_levels: Levels, color_levels: ColorLevels) -> Geometry:
        centre, half = slots.centres(out, x_levels, y_levels, color_levels)
        v0, v1 = np.zeros(len(value)), np.nan_to_num(value.astype(np.float64))
        if stacked and color is not None and len(value):
            code = axis_values(out.column(color.name), color_levels[color.name])
            order = np.lexsort((code, gpos, gp))
            s0, s1 = _stack(gp[order], gpos[order].astype(np.float64), v1[order],
                            fill=layer.position == "fill")  # fmt: skip
            v0[order], v1[order] = s0, s1
        drawn = slots.oriented(gp, centre - half, v0, centre + half, v1, groups)
        return drawn if there.all() else drawn.take(np.flatnonzero(there[drawn.rows]))

    axes = {"x": g.val.name, "y": g.pos.name} if g.horizontal else \
        {"x": g.pos.name, "y": g.val.name}  # fmt: skip
    drawn = replace(layer, mark="bars", tooltip=tips, **axes)
    return [Part(drawn, out, build, members, hide=("x", "y"), where=g.where(groups))]


# ---- hexagonal bins -----------------------------------------------------------------------

HEX_SHAPE = 0.62
"""A panel's height over its width when the plot doesn't say (``aspect=``): its hexagons
are regular in a panel of this shape."""

SQRT3 = 3**0.5

HEX_OVERLAP = 0.02
"""Hexagons are drawn this much larger than the tiling, so they overlap a hair."""


@dataclass(frozen=True)
class HexGrid:
    """Hexagons, pointed at the top, that tile x and y: their centres on two lattices,
    ``(x0 + i sx, y0 + j sy)`` and the same moved by half a step each way, and each value
    in the hexagon of the nearer centre. A hexagon is ``sx`` wide and ``2 sy / 3`` high:
    regular on screen when ``sy / sx`` is ``√3`` times the panel's width per height in
    data units. Each hexagon has a code (``cells``); a database computes the same codes
    (``code_expr``), so it counts the hexagons and finds their rows."""

    x0: float
    sx: float
    y0: float
    sy: float
    ny: int

    @staticmethod
    def over(x: np.ndarray, y: np.ndarray, bins: int | tuple[int, int],
             shape: float | str) -> HexGrid:  # fmt: skip
        """Hexagons over the values' ranges: ``bins`` across x (and ``(nx, ny)``: rows
        of them up y), regular in a panel ``shape`` high a unit wide, or (``"equal"``) where
        x and y have equal units."""
        if shape == "equal" and isinstance(bins, int):
            (x0, x1), (y0, y1) = _extent(x), _extent(y)
            sx = _step(x0, x1, bins) if x1 > x0 or y1 <= y0 else (y1 - y0) / bins
            sy = sx * SQRT3
            return HexGrid(x0, sx, y0, sy, max(1, math.ceil((y1 - y0) / sy)))
        shape = HEX_SHAPE if isinstance(shape, str) else shape
        nx, ny = (bins, max(1, round(bins * shape / SQRT3))) if isinstance(bins, int) \
            else bins  # fmt: skip
        (x0, x1), (y0, y1) = _extent(x), _extent(y)
        return HexGrid(x0, _step(x0, x1, nx), y0, _step(y0, y1, ny), int(ny))

    @property
    def wrap(self) -> int:
        """Codes of a column of hexagons apart: more than its rows."""
        return self.ny + 3

    def cells(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Each value's hexagon (int64; values not finite: -1)."""
        with np.errstate(invalid="ignore"):  # values not finite: -1
            ix, iy = (x - self.x0) / self.sx, (y - self.y0) / self.sy
            i1, j1 = np.floor(ix + 0.5), np.floor(iy + 0.5)
            i2, j2 = np.floor(ix), np.floor(iy)
            first = (ix - i1) ** 2 + 3 * (iy - j1) ** 2 <= \
                (ix - i2 - 0.5) ** 2 + 3 * (iy - j2 - 0.5) ** 2  # fmt: skip
            i, j = np.where(first, i1, i2), np.where(first, j1, j2)
            code = ((i + 1) * self.wrap + (j + 1)) * 2 + np.where(first, 0, 1)
            return np.where(np.isfinite(code), code, -1).astype(np.int64)

    def code_expr(self, vx: Any, vy: Any) -> Any:
        """``cells`` as a query's expression of the values' expressions: a float (whole
        numbers), so a row not finite makes one too, not an error."""
        import narwhals as nw

        ix, iy = (vx - self.x0) / self.sx, (vy - self.y0) / self.sy
        i1, j1 = (ix + 0.5).floor(), (iy + 0.5).floor()
        i2, j2 = ix.floor(), iy.floor()
        near = (ix - i1) ** 2 + (iy - j1) ** 2 * 3
        first = near <= (ix - i2 - 0.5) ** 2 + (iy - j2 - 0.5) ** 2 * 3
        a = ((i1 + 1) * self.wrap + (j1 + 1)) * 2
        b = ((i2 + 1) * self.wrap + (j2 + 1)) * 2 + 1
        return nw.when(first).then(a).otherwise(b)

    def centres(self, codes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The hexagons' centres."""
        k = codes % 2
        rest = codes // 2
        i, j = rest // self.wrap - 1, rest % self.wrap - 1
        return self.x0 + (i + 0.5 * k) * self.sx, self.y0 + (j + 0.5 * k) * self.sy


def _extent(v: np.ndarray) -> tuple[float, float]:
    v = v[np.isfinite(v)]
    return (float(v.min()), float(v.max())) if len(v) else (0.0, 1.0)


def _step(lo: float, hi: float, n: int) -> float:
    """``n`` steps over lo to hi (none: a unit, or a tenth of the value)."""
    if hi > lo:
        return (hi - lo) / n
    return abs(lo) / 10 if lo else 1.0


@dataclass
class HexCells(Range):
    """The rows in hexagons: each summary row's code (``lo``, ``hi`` alike) of ``grid``
    over columns ``x`` and ``y`` (each its name and its axis's scale)."""

    grid: HexGrid | None = None
    x: tuple[str, str] = ("", "")
    y: tuple[str, str] = ("", "")

    def codes_of(self, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
        """Values' codes, as the rows' (float, as ``lo``)."""
        assert self.grid is not None
        return self.grid.cells(xs, ys).astype(np.float64)


def hexbin(layer: Layer, table: Table, panel_of: np.ndarray | None,
           npanels: int, also: Also | None = None) -> list[Part]:  # fmt: skip
    """The rows counted in hexagons that every panel shares, a hexagon per (panel, cell)
    holding rows, coloured by its count."""
    assert layer.x is not None
    assert layer.y is not None
    xc, yc = table.column(layer.x), table.column(layer.y)
    for col in (xc, yc):
        if col.kind == "category":
            raise ValueError(f"hexbin(): x and y must be numbers or times; {col.name!r} holds "
                             "categories")  # fmt: skip
    args = layer.stat_args
    grid = HexGrid.over(xc.values, yc.values, args["bins"], args.get("shape") or HEX_SHAPE)
    rows, panel = expand(panel_of, table.n, npanels, layer.facet, also)
    code = grid.cells(xc.values, yc.values)[rows]
    keep = code >= 0
    rows, panel, code = rows[keep], panel[keep], code[keep]
    m = int(code.max(initial=0)) + 1
    uniq, inverse = _codes(panel * m + code)
    counts = np.bincount(inverse, minlength=len(uniq))
    return hexbin_parts(layer, xc, yc, grid, uniq // m, uniq % m, counts, npanels,
                        Members.grouped(inverse, rows, len(uniq)))  # fmt: skip


def hexbin_parts(layer: Layer, xc: Column, yc: Column, grid: HexGrid, panel: np.ndarray,
                 cells: np.ndarray, counts: np.ndarray, npanels: int,
                 members: Members) -> list[Part]:  # fmt: skip
    """Hexagons ``cells`` of panels ``panel`` holding ``counts`` rows: each two trapezoids
    (its halves, either side of its middle), coloured by its count (or its share of the
    panel's rows)."""
    stat = layer.stat_args["stat"]
    value = counts.astype(np.float64)
    if stat == "percent":
        total = np.bincount(panel, weights=value, minlength=npanels)[panel]
        value = 100.0 * value / np.maximum(total, 1)
    cx, cy = grid.centres(cells)
    cols = [Column(PANEL, "number", panel.astype(np.float64)),
            Column(xc.name, xc.kind, cx, scale=xc.scale),
            Column(yc.name, yc.kind, cy, scale=yc.scale),
            Column(stat, "number", value)]  # fmt: skip
    extra: dict[str, np.ndarray] = {}
    for col, centre in ((xc, cx), (yc, cy)):
        (shown,) = _shown(col, centre)
        extra[col.name] = _times(shown) if col.kind == "time" else shown
    if stat != "count":
        extra["count"] = counts
    out = _table(cols, extra)
    n = len(cells)
    tips = [xc.name, yc.name, stat] + (["count"] if stat != "count" else [])

    def build(_x: Levels, _y: Levels, _c: ColorLevels) -> Geometry:
        # a hair larger than the tiling (and the halves past the middle), so no seam of
        # the background shows between hexagons where their edges are smoothed
        grow = 1 + HEX_OVERLAP
        half, top, side = grid.sx / 2 * grow, grid.sy / 3 * grow, grid.sy / 6 * grow
        mid = grid.sx * HEX_OVERLAP / 2
        owners = np.r_[np.arange(n), np.arange(n)]
        left = np.r_[np.ones(n, dtype=bool), np.zeros(n, dtype=bool)]
        x, y = cx[owners], cy[owners]
        x0 = np.where(left, x - half, x - mid)
        x1 = np.where(left, x + mid, x + half)
        y0 = np.where(left, y + side, y + top)
        y1 = np.where(left, y + top, y + side)
        g = Geometry(panel[owners], x0, y0, x1, y1, owners)
        g.base0 = np.where(left, y - side, y - top)
        g.base1 = np.where(left, y - top, y - side)
        return _sorted(g)

    test = HexCells(f"{xc.name}, {yc.name}", "number", cells.astype(np.float64),
                    cells.astype(np.float64), grid=grid, x=(xc.name, xc.scale),
                    y=(yc.name, yc.scale))  # fmt: skip
    where = Where(panel, None, [test], ((xc.name, xc.scale), (yc.name, yc.scale)))
    drawn = replace(layer, mark="band", color=stat, tooltip=tips)
    return [Part(drawn, out, build, members, hide=("x", "y"), where=where)]


# ---- density contours ---------------------------------------------------------------------

CONTOUR_PAD = 0.2
"""A contour grid reaches this share of the values' range past them, so the outer lines
close around the data."""


@dataclass
class Binned:
    """Rows counted in a grid of bins over x and y: each group's (panel, colour) count in
    each bin holding rows."""

    panel: np.ndarray
    color: np.ndarray
    bx: np.ndarray
    by: np.ndarray
    n: np.ndarray


@dataclass(frozen=True)
class Bins2:
    """``size`` equal bins each way over x from ``x0`` (``wx`` wide) and y from ``y0``."""

    x0: float
    wx: float
    y0: float
    wy: float
    size: int

    @staticmethod
    def over(x: np.ndarray, y: np.ndarray, size: int) -> Bins2:
        """Bins over the values' ranges, and past them by ``CONTOUR_PAD`` of each."""
        (xa, xb), (ya, yb) = _extent(x), _extent(y)
        xr, yr = (xb - xa) or abs(xa) or 1.0, (yb - ya) or abs(ya) or 1.0
        xa, ya = xa - CONTOUR_PAD * xr, ya - CONTOUR_PAD * yr
        return Bins2(xa, xr * (1 + 2 * CONTOUR_PAD) / size, ya, yr * (1 + 2 * CONTOUR_PAD) / size,
                     size)  # fmt: skip

    def of(self, v: np.ndarray, x: bool) -> np.ndarray:
        """Values' bins along x (``x``) or y."""
        lo, w = (self.x0, self.wx) if x else (self.y0, self.wy)
        with np.errstate(invalid="ignore"):
            return np.clip(np.floor((v - lo) / w), 0, self.size - 1).astype(np.int64)

    def centres(self, x: bool) -> np.ndarray:
        lo, w = (self.x0, self.wx) if x else (self.y0, self.wy)
        return lo + (np.arange(self.size) + 0.5) * w


def contour(layer: Layer, table: Table, panel_of: np.ndarray | None,
            npanels: int, also: Also | None = None) -> list[Part]:  # fmt: skip
    """Lines of equal density in each panel (and of each colour): the rows binned, the
    bins smoothed by a Gaussian kernel, and the lines found where the density crosses
    levels every panel shares. With ``z``: lines of its values (``value_contour``)."""
    if layer.stat_args.get("z") is not None:
        return value_contour(layer, table, panel_of, npanels, also)
    assert layer.x is not None
    assert layer.y is not None
    xc, yc = table.column(layer.x), table.column(layer.y)
    for col in (xc, yc):
        if col.kind == "category":
            raise ValueError(f"contour(): x and y must be numbers or times; {col.name!r} holds "
                             "categories")  # fmt: skip
    color = _color(layer, table)
    bins = Bins2.over(xc.values, yc.values, layer.stat_args["gridsize"])
    rows, panel = expand(panel_of, table.n, npanels, layer.facet, also)
    x, y = xc.values[rows], yc.values[rows]
    keep = np.isfinite(x) & np.isfinite(y)
    rows, panel, x, y = rows[keep], panel[keep], x[keep], y[keep]
    labels, c = _color_codes(color, rows)
    size = bins.size
    key = ((panel * len(labels) + c) * size + bins.of(x, True)) * size + bins.of(y, False)
    uniq, counts = np.unique(key, return_counts=True)
    group, cell = uniq // (size * size), uniq % (size * size)
    binned = Binned(group // len(labels), group % len(labels), cell // size, cell % size,
                    counts.astype(np.float64))  # fmt: skip
    return contour_parts(layer, xc, yc, color, labels, bins, binned)


def contour_parts(layer: Layer, xc: Column, yc: Column, color: Column | None,
                  labels: np.ndarray, bins: Bins2, binned: Binned) -> list[Part]:  # fmt: skip
    """The contour lines of each group's binned rows: each line segment a summary row, of
    its group, at its level."""
    args = layer.stat_args
    size, nc = bins.size, len(labels)
    cx, cy = bins.centres(True), bins.centres(False)
    group = binned.panel * nc + binned.color
    groups, at = _codes(group)
    densities = []
    for k in range(len(groups)):
        mine = at == k
        grid = np.zeros((size, size))
        np.add.at(grid, (binned.bx[mine], binned.by[mine]), binned.n[mine])
        densities.append(_smoothed(grid, cx, cy, float(args["bw_adjust"])))
    top = max((float(d.max()) for d in densities), default=0.0)
    count = int(args["levels"])
    levels = top * np.arange(1, count + 1) / (count + 1)
    if args.get("fill") and top > 0:
        return _filled_parts(layer, xc, yc, color, labels, groups, densities, cx, cy, levels)
    seg_group, seg_level, ends = [], [], []
    for k, d in enumerate(densities):
        for i, level in enumerate(levels):
            s = _isolines(d, cx, cy, float(level))
            seg_group.append(np.full(len(s), k))
            seg_level.append(np.full(len(s), i))
            ends.append(s)
    seg = np.concatenate(ends) if ends else np.zeros((0, 4))
    g = np.concatenate(seg_group).astype(np.int64) if seg_group else np.zeros(0, np.int64)
    li = np.concatenate(seg_level).astype(np.int64) if seg_level else np.zeros(0, np.int64)
    panel, ci = groups[g] // nc, groups[g] % nc
    n = len(seg)
    level_value = levels[li] if len(levels) else np.zeros(0)
    cols = [Column(PANEL, "number", panel.astype(np.float64)),
            Column(xc.name, xc.kind, seg[:, 0], scale=xc.scale),
            Column(yc.name, yc.kind, seg[:, 1], scale=yc.scale),
            Column("density", "number", level_value),
            Column("level", "number", (li + 1).astype(np.float64))]  # fmt: skip
    if color is not None:
        cols.append(Column(color.name, "category", labels[ci], color.levels))
    out = _table(cols, {})
    tips = ["level", "density"] + ([color.name] if color is not None else [])

    def build(_x: Levels, _y: Levels, _c: ColorLevels) -> Geometry:
        k = np.arange(n)
        geom = Geometry(panel, seg[:, 0], seg[:, 1], seg[:, 2], seg[:, 3], k)
        geom.rows_end = k.copy()
        return _sorted(geom)

    drawn = replace(layer, mark="line", tooltip=tips)
    return [Part(drawn, out, build, no_members(n), hide=("x", "y"))]


def _filled_parts(layer: Layer, xc: Column, yc: Column, color: Column | None,
                  labels: np.ndarray, groups: np.ndarray, densities: list[np.ndarray],
                  cx: np.ndarray, cy: np.ndarray, levels: np.ndarray) -> list[Part]:  # fmt: skip
    """Filled contours: each group's bands between the levels as trapezoids, each a
    summary row at its band's lowest density. Without a colour column the bands take the
    plot's colour scale by density; with one (or one colour), each group's colour, fainter
    in the lower bands."""
    nc = len(labels)
    pieces, piece_group, piece_band = [], [], []
    for k, d in enumerate(densities):
        p, band = _isobands(d, cx, cy, levels)
        pieces.append(p)
        piece_group.append(np.full(len(p), k))
        piece_band.append(band)
    p = np.concatenate(pieces) if pieces else np.zeros((0, 6))
    g = np.concatenate(piece_group).astype(np.int64) if pieces else np.zeros(0, np.int64)
    band = np.concatenate(piece_band) if pieces else np.zeros(0, np.int64)
    panel, ci = groups[g] // nc, groups[g] % nc
    n = len(p)
    cols = [Column(PANEL, "number", panel.astype(np.float64)),
            Column(xc.name, xc.kind, (p[:, 0] + p[:, 2]) / 2, scale=xc.scale),
            Column(yc.name, yc.kind, (p[:, 1] + p[:, 4]) / 2, scale=yc.scale),
            Column("density", "number", levels[band] if n else np.zeros(0)),
            Column("level", "number", (band + 1).astype(np.float64))]  # fmt: skip
    if color is not None:
        cols.append(Column(color.name, "category", labels[ci], color.levels))
    out = _table(cols, {})
    tips = ["level", "density"] + ([color.name] if color is not None else [])

    def build(_x: Levels, _y: Levels, _c: ColorLevels) -> Geometry:
        k = np.arange(n)
        geom = Geometry(panel, p[:, 0], p[:, 1], p[:, 2], p[:, 3], k)
        geom.base0, geom.base1 = p[:, 4], p[:, 5]
        return _sorted(geom)

    if layer.color is None:  # the plot's colour scale, by density, with a colour bar
        drawn = replace(layer, mark="band", color="density", tooltip=tips)
    else:  # the group's colour, fainter in the lower bands
        drawn = replace(layer, mark="band", tooltip=tips, opacity_by="density",
                        opacity_range=FILL_OPACITY)  # fmt: skip
    return [Part(drawn, out, build, no_members(n), hide=("x", "y"))]


FILL_OPACITY = (0.2, 0.85)
"""Filled contours of a colour: the lowest band's opacity and the highest's."""

CONTOUR_BLEED = 0.02
"""A filled band reaches this share of the step between levels into the band above it,
which is drawn over it: no seam of the background shows where their smoothed edges meet."""


def _isobands(d: np.ndarray, cx: np.ndarray, cy: np.ndarray,
              levels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """Filled contours of ``d`` (over x, y centres ``cx``, ``cy``): trapezoids with vertical
    sides (x0, top0, x1, top1, base0, base1 a row) covering where ``d`` is in each band, at
    or above ``levels[k]`` and below the next (the last band unbounded), and each one's
    ``k``, in order of band. A cell of the grid wholly in one band is a rectangle (a
    column's run of them, one); any other is cut along its diagonal into two triangles,
    over which the density is linear, and a band's part of each is cut where its corners
    are into trapezoids."""
    nl = len(levels)
    if nl == 0 or len(cx) < 2 or len(cy) < 2:
        return np.zeros((0, 6)), np.zeros(0, np.int64)
    bleed = CONTOUR_BLEED * (float(levels[1] - levels[0]) if nl > 1 else float(levels[0]))
    band = np.searchsorted(levels, d, side="right")  # 0: below the first level
    a, b, c, e = d[:-1, :-1], d[1:, :-1], d[1:, 1:], d[:-1, 1:]
    ba, bb, bc, be = band[:-1, :-1], band[1:, :-1], band[1:, 1:], band[:-1, 1:]
    full = (ba == bb) & (bb == bc) & (bc == be) & (ba > 0)
    xs, ys = np.diff(cx), np.diff(cy)
    out, out_band = [], []

    # whole cells, a column's run of them in one band as one rectangle
    same = np.zeros_like(full)
    same[:, 1:] = full[:, 1:] & full[:, :-1] & (ba[:, 1:] == ba[:, :-1])
    ends = np.zeros_like(full)
    ends[:, :-1] = same[:, 1:]
    (i0, j0), (_, j1) = np.nonzero(full & ~same), np.nonzero(full & ~ends)
    if len(i0):
        x0, x1 = cx[i0], cx[i0 + 1]
        lo, hi = cy[j0], cy[j1 + 1]
        out.append(np.stack([x0, hi, x1, hi, lo, lo], axis=1))
        out_band.append(ba[i0, j0] - 1)

    # the others: two triangles each, over which the density is linear
    mixed = ~full & (np.maximum(np.maximum(ba, bb), np.maximum(bc, be)) > 0)
    mi, mj = np.nonzero(mixed)
    if len(mi):
        pieces, which = _cut_cells(a[mi, mj], b[mi, mj], c[mi, mj], e[mi, mj],
                                   (ba[mi, mj], bb[mi, mj], bc[mi, mj], be[mi, mj]),
                                   levels, bleed)  # fmt: skip
        cell, u0, t0, u1, t1, b0, b1 = pieces
        ci, cj = mi[cell], mj[cell]

        # a cell's sides are the grid's own x and y, so pieces either side meet exactly
        def x(u: np.ndarray) -> np.ndarray:
            return np.where(u >= 1, cx[ci + 1], cx[ci] + u * xs[ci])

        def y(v: np.ndarray) -> np.ndarray:
            return np.where(v >= 1, cy[cj + 1], cy[cj] + v * ys[cj])

        out.append(np.stack([x(u0), y(t0), x(u1), y(t1), y(b0), y(b1)], axis=1))
        out_band.append(which)
    if not out:
        return np.zeros((0, 6)), np.zeros(0, np.int64)
    pieces, which = np.concatenate(out), np.concatenate(out_band).astype(np.int64)
    order = np.argsort(which, kind="stable")
    return pieces[order], which[order]


type _Line = tuple[np.ndarray, np.ndarray]
"""A line ``v = alpha + beta u`` in a cell's own units, per row: (alpha, beta)."""


def _cut_cells(a: np.ndarray, b: np.ndarray, c: np.ndarray, e: np.ndarray,
               bands: tuple[np.ndarray, ...], levels: np.ndarray,
               bleed: float) -> tuple[tuple[np.ndarray, ...], np.ndarray]:  # fmt: skip
    """The bands' parts of grid cells with corners ``a`` (x, y), ``b`` (x+1, y), ``c``
    (x+1, y+1), ``e`` (x, y+1) and these corners' bands: (cell, u0, top0, u1, top1, base0,
    base1) per piece, in the cell's own units (0 to 1), and each piece's band (0-based).

    In units u, v, the lower right triangle (a, b, c) lies over 0 <= v <= u, its density
    a + (b - a) u + (c - b) v; the upper left (a, c, e) over u <= v <= 1, a + (c - e) u +
    (e - a) v. Every piece of a cell is cut at the same u: wherever a level's line (or a
    band's top, ``bleed`` past the next level) meets either triangle's sides. So the
    pieces either side of the diagonal, or of a band's edge, share their corners: no
    rounding opens a gap between them where one meets two."""
    nl, m = len(levels), len(a)
    above = float(max(np.max(a), np.max(b), np.max(c), np.max(e)))
    above += abs(above) + 1.0  # past every value: the last band's top
    tiny = 1e-12 * max(float(np.max(np.abs(levels))), 1e-300)
    zero, one = np.zeros(m), np.ones(m)
    # each triangle's density A + B u + C v, and its bottom p and top q
    tris = [(a, b - a, c - b, (zero, zero), (zero, one)),
            (a, c - e, e - a, (zero, one), (one, zero))]  # fmt: skip
    tris = [(A, B, np.where(np.abs(C) < tiny, tiny, C), p, q) for A, B, C, p, q in tris]

    def line(A: np.ndarray, B: np.ndarray, C: np.ndarray, value: np.ndarray) -> _Line:
        """Where the density is ``value``."""
        return (value - A) / C, -B / C

    def meet(f: _Line, g: _Line) -> np.ndarray:
        slope = f[1] - g[1]
        with np.errstate(invalid="ignore", divide="ignore"):
            u = np.where(slope != 0, (g[0] - f[0]) / np.where(slope != 0, slope, 1), 0.0)
        return np.clip(np.nan_to_num(u, nan=0.0), 0.0, 1.0)

    def at(f: _Line, u: np.ndarray) -> np.ndarray:
        return f[0][:, None] + f[1][:, None] * u

    # the cuts: each line a level (or a band's top) draws across the cell, where it meets
    # the triangles' sides
    kmin = np.minimum(np.minimum(bands[0], bands[1]), np.minimum(bands[2], bands[3]))
    kmax = np.maximum(np.maximum(bands[0], bands[1]), np.maximum(bands[2], bands[3]))
    first = np.maximum(kmin - 1, 0)
    count = np.minimum(kmax, nl - 1) - first + 1
    cell = np.repeat(np.arange(m), count)
    li = first[cell] + (np.arange(len(cell)) - np.repeat(np.cumsum(count) - count, count))
    values = np.r_[levels[li], levels[li] + bleed]
    cell = np.r_[cell, cell]
    found = []
    for A, B, C, p, q in tris:
        g = line(A[cell], B[cell], C[cell], values)
        found.extend(meet((side[0][cell], side[1][cell]), g) for side in (p, q))
    cut_cell = np.tile(cell, 4)
    cut_u = np.concatenate(found)
    width = int(np.bincount(cut_cell, minlength=m).max()) + 2
    order = np.argsort(cut_cell, kind="stable")
    cut_cell, cut_u = cut_cell[order], cut_u[order]
    slot = np.arange(len(cut_cell)) - np.searchsorted(cut_cell, cut_cell)
    cuts = np.ones((m, width))
    cuts[:, 0] = 0.0
    cuts[cut_cell, slot + 1] = cut_u
    cuts.sort(axis=1)
    for k in range(1, width):  # cuts a hair apart, one: no sliver between them
        near = cuts[:, k] - cuts[:, k - 1] < 1e-9
        cuts[near, k] = cuts[near, k - 1]

    out: list[np.ndarray] = []
    out_band: list[np.ndarray] = []
    for lower, (A, B, C, p, q) in zip((True, False), tris, strict=True):
        corners = (bands[0], bands[1], bands[2]) if lower else (bands[0], bands[2], bands[3])
        lo_k = np.maximum(np.minimum(np.minimum(*corners[:2]), corners[2]), 1)
        hi_k = np.maximum(np.maximum(*corners[:2]), corners[2])
        n = np.maximum(hi_k - lo_k + 1, 0)
        t = np.repeat(np.arange(m), n)
        k = lo_k[t] + (np.arange(len(t)) - np.repeat(np.cumsum(n) - n, n))
        lo = levels[k - 1]
        hi = np.where(k < nl, levels[np.minimum(k, nl - 1)] + bleed, above)
        At, Bt, Ct = A[t], B[t], C[t]
        lo_line, hi_line = line(At, Bt, Ct, lo), line(At, Bt, Ct, hi)
        up = Ct > 0
        gl = (np.where(up, lo_line[0], hi_line[0]), lo_line[1])  # the band's bottom
        gu = (np.where(up, hi_line[0], lo_line[0]), lo_line[1])  # and its top
        pt, qt = (p[0][t], p[1][t]), (q[0][t], q[1][t])
        ua, ub = cuts[t, :-1], cuts[t, 1:]

        def bottom(u: np.ndarray, pt: _Line = pt, gl: _Line = gl) -> np.ndarray:
            return np.maximum(at(pt, u), at(gl, u))

        def top(u: np.ndarray, qt: _Line = qt, gu: _Line = gu) -> np.ndarray:
            return np.minimum(at(qt, u), at(gu, u))

        mid = (ua + ub) / 2
        keep = (ub > ua) & (top(mid) > bottom(mid))
        r, s = np.nonzero(keep)
        b0, b1 = bottom(ua)[r, s], bottom(ub)[r, s]
        t0, t1 = np.maximum(top(ua)[r, s], b0), np.maximum(top(ub)[r, s], b1)
        out.append(np.stack([t[r], ua[r, s], t0, ub[r, s], t1, b0, b1]))
        out_band.append(k[r] - 1)
    got = np.concatenate(out, axis=1)
    pieces = (got[0].astype(np.int64), *got[1:])
    return pieces, np.concatenate(out_band)


def _smoothed(counts: np.ndarray, cx: np.ndarray, cy: np.ndarray, adjust: float) -> np.ndarray:
    """A group's density over the grid, from its rows counted in its bins: a Gaussian
    kernel's, each way Scott's rule's bandwidth (``adjust`` times), from the binned
    values' spread; over the grid it sums to 1 (times the bins' area)."""
    n = counts.sum()
    if n <= 0:
        return counts
    wx, wy = counts.sum(axis=1), counts.sum(axis=0)

    def bandwidth(w: np.ndarray, c: np.ndarray) -> float:
        mean = float((w * c).sum() / n)
        sd = float(np.sqrt((w * (c - mean) ** 2).sum() / n))
        step = float(c[1] - c[0]) if len(c) > 1 else 1.0
        return max(sd, step) * n ** (-1 / 6) * adjust

    hx, hy = bandwidth(wx, cx), bandwidth(wy, cy)
    kx = np.exp(-0.5 * ((cx[:, None] - cx[None, :]) / hx) ** 2) / (hx * np.sqrt(2 * np.pi))
    ky = np.exp(-0.5 * ((cy[:, None] - cy[None, :]) / hy) ** 2) / (hy * np.sqrt(2 * np.pi))
    return kx @ counts @ ky.T / n


# marching squares: per case (the corners at or above the level, bits a b c d: (x, y),
# (x+1, y), (x+1, y+1), (x, y+1)), the edges each segment joins (0 bottom, 1 right, 2 top,
# 3 left); a saddle's (5, 10) by its centre: above, then below
_CASES: dict[int, list[tuple[int, int]]] = {
    1: [(3, 0)], 2: [(0, 1)], 3: [(3, 1)], 4: [(1, 2)], 6: [(0, 2)], 7: [(2, 3)],
    8: [(2, 3)], 9: [(0, 2)], 11: [(1, 2)], 12: [(1, 3)], 13: [(0, 1)], 14: [(3, 0)],
}  # fmt: skip
_SADDLES: dict[int, tuple[list[tuple[int, int]], list[tuple[int, int]]]] = {
    5: ([(0, 1), (2, 3)], [(3, 0), (1, 2)]),
    10: ([(3, 0), (1, 2)], [(0, 1), (2, 3)]),
}


def _isolines(d: np.ndarray, cx: np.ndarray, cy: np.ndarray, level: float) -> np.ndarray:
    """Marching squares: the segments (x0, y0, x1, y1 per row) where ``d`` (over x, y
    centres ``cx``, ``cy``) crosses ``level``."""
    a, b, c, e = d[:-1, :-1], d[1:, :-1], d[1:, 1:], d[:-1, 1:]
    case = (a >= level) * 1 + (b >= level) * 2 + (c >= level) * 4 + (e >= level) * 8
    case[~np.isfinite(a + b + c + e)] = 0  # a corner missing: no line (``_corner_lines``)
    xi, yi = np.meshgrid(np.arange(len(cx) - 1), np.arange(len(cy) - 1), indexing="ij")

    def point(edge: int, m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        i, j = xi[m], yi[m]
        p, q = {0: (a, b), 1: (b, c), 2: (e, c), 3: (a, e)}[edge]
        u, v = p[m], q[m]
        with np.errstate(invalid="ignore", divide="ignore"):
            t = np.clip(np.where(v != u, (level - u) / (v - u), 0.5), 0, 1)
        if edge in (0, 2):  # along x, at the cell's bottom or top
            return cx[i] + t * (cx[i + 1] - cx[i]), cy[j + (edge == 2)]
        return cx[i + (edge == 1)], cy[j] + t * (cy[j + 1] - cy[j])

    out = []

    def add(m: np.ndarray, pairs: list[tuple[int, int]]) -> None:
        if not m.any():
            return
        for e0, e1 in pairs:
            x0, y0 = point(e0, m)
            x1, y1 = point(e1, m)
            out.append(np.stack([x0, y0, x1, y1], axis=1))

    for k, pairs in _CASES.items():
        add(case == k, pairs)
    centre = (a + b + c + e) / 4 >= level
    for k, (above, below) in _SADDLES.items():
        add((case == k) & centre, above)
        add((case == k) & ~centre, below)
    return np.concatenate(out) if out else np.zeros((0, 4))


def _corner_lines(d: np.ndarray, cx: np.ndarray, cy: np.ndarray, level: float) -> np.ndarray:
    """As ``_isolines``, in the cells with one corner missing: over the triangle of the
    other three."""
    nx, ny = d.shape
    i, j = np.meshgrid(np.arange(nx - 1), np.arange(ny - 1), indexing="ij")
    corners = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
    there = [np.isfinite(d[c]) for c in corners]
    out = []
    for lost in range(4):
        m = ~there[lost] & there[lost - 1] & there[lost - 2] & there[lost - 3]
        if not m.any():
            continue
        tri = [(corners[k][0][m], corners[k][1][m]) for k in range(4) if k != lost]
        v = [d[c] for c in tri]
        up = [u >= level for u in v]
        for k in range(3):  # the corner alone on its side of the level
            p, q = (k + 1) % 3, (k + 2) % 3
            alone = (up[k] != up[p]) & (up[p] == up[q])
            if not alone.any():
                continue
            ends = []
            for o in (p, q):  # from the lower corner, as ``_isolines``: the very same point
                before = tri[k][0][0] + tri[k][1][0] < tri[o][0][0] + tri[o][1][0]
                lo, hi = (k, o) if before else (o, k)
                u, w = v[lo][alone], v[hi][alone]
                t = (level - u) / (w - u)
                for axis, at in ((0, cx), (1, cy)):
                    a, b = at[tri[lo][axis][alone]], at[tri[hi][axis][alone]]
                    ends.append(a + t * (b - a))
            out.append(np.stack(ends, axis=1))
    return np.concatenate(out) if out else np.zeros((0, 4))


# ---- contours of a column's values ---------------------------------------------------------


def _chained(s: np.ndarray) -> np.ndarray:
    """A level's segments in order along its lines, each from where the one before it ends."""
    n = len(s)
    if n < 2:
        return s
    ends = s.reshape(-1, 2)  # 2i: segment i's start, 2i + 1: its end
    _, node = np.unique(ends[:, 0] + 1j * ends[:, 1], return_inverse=True)
    node = node.ravel()
    order = np.argsort(node, kind="stable")
    at = node[order]
    first = np.searchsorted(at, at)
    pairs = np.flatnonzero((np.arange(2 * n) - first) % 2 == 0)
    pairs = pairs[pairs + 1 < 2 * n]
    pairs = pairs[at[pairs] == at[pairs + 1]]  # the two ends that meet at a point
    mate = np.full(2 * n, -1, dtype=np.int64)
    mate[order[pairs]], mate[order[pairs + 1]] = order[pairs + 1], order[pairs]
    meets = mate.tolist()
    used = bytearray(n)
    out: list[int] = []  # the end each segment is entered at
    for e in [*np.flatnonzero(mate < 0).tolist(), *range(0, 2 * n, 2)]:  # open lines, then closed
        while e >= 0 and not used[e >> 1]:
            used[e >> 1] = 1
            out.append(e)
            e = meets[e ^ 1]  # noqa: PLW2901
    entered = np.array(out)
    return np.concatenate([ends[entered], ends[entered ^ 1]], axis=1)


VALUE_LEVELS = 10
"""About how many levels contours of a column's values have."""

GRID_FILLED = 0.25
"""The least share of a grid's places (each x with each y) that hold a value: with fewer,
the points are scattered, not on a grid."""


def value_levels(levels: int | Sequence[float] | None, z: np.ndarray) -> np.ndarray:
    """The levels of ``z``'s contour lines: those given, or about so many at round values
    within its range, the edges a binned colour scale of as many steps has."""
    if levels is not None and not isinstance(levels, int):
        return np.array(levels, dtype=np.float64)
    if not len(z) or not z.max() > z.min():
        return np.zeros(0)
    lo, hi = float(z.min()), float(z.max())
    found = round_steps(lo, hi, VALUE_LEVELS if levels is None else levels)
    return found[(found > lo) & (found < hi)]  # (at an end: no line, or a dot at a peak)


def _places(v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The distinct coordinates of a grid, and each value's index among them: those that
    differ by rounding alone (0.3 and 0.1 + 0.2) are one."""
    uniq, at = _codes(v)
    if len(uniq) < 2:
        return uniq, at
    new = np.r_[True, np.diff(uniq) > 1e-9 * (uniq[-1] - uniq[0])]
    return uniq[new], (np.cumsum(new) - 1)[at]


def value_contour(layer: Layer, table: Table, panel_of: np.ndarray | None,
                  npanels: int, also: Also | None = None) -> list[Part]:  # fmt: skip
    """Lines where a column's values, on a grid of x and y, cross levels every panel shares.
    Each panel's grid (and each colour's) is traced once, and its lines drawn in the panels
    that show its rows. A place without a value is left open: nothing is guessed there."""
    assert layer.x is not None
    assert layer.y is not None
    z = layer.stat_args["z"]
    xc, yc, zc = table.column(layer.x), table.column(layer.y), table.column(z)
    for col in (xc, yc):
        if col.kind == "category":
            raise ValueError(f"contour(): x and y must be numbers or times; {col.name!r} holds "
                             "categories")  # fmt: skip
    if zc.kind != "number":
        raise ValueError(f"contour(z={z!r}): the values must be numbers; {z!r} holds "
                         f"{'categories' if zc.kind == 'category' else 'times'}")  # fmt: skip
    color = None if layer.color == z else _color(layer, table)
    source = np.zeros(table.n, dtype=np.int64) if panel_of is None else panel_of
    keep = np.isfinite(xc.values) & np.isfinite(yc.values)
    if layer.facet != "all":
        keep &= source >= 0
    rows = np.flatnonzero(keep)
    x, y, v = xc.values[rows], yc.values[rows], zc.values[rows].astype(np.float64)
    levels = value_levels(layer.stat_args["levels"], v[np.isfinite(v)])
    labels, c = _color_codes(color, rows)
    nc = len(labels)
    groups, at = _codes(source[rows] * nc + c)
    order = np.argsort(at, kind="stable")
    bounds = np.searchsorted(at[order], np.arange(len(groups) + 1))
    filled = places = 0
    ends, seg_group, seg_level = [np.zeros((0, 4))], [], []
    box = np.zeros((len(groups), 4))
    for k in range(len(groups)):
        mine = order[bounds[k] : bounds[k + 1]]
        cx, xi = _places(x[mine])
        cy, yi = _places(y[mine])
        box[k] = cx[0], cy[0], cx[-1], cy[-1]
        filled += len(mine)
        places += len(cx) * len(cy)
        if len(mine) < GRID_FILLED * len(cx) * len(cy):
            continue  # (scattered: a grid of it may be huge)
        cell = xi * len(cy) + yi
        if len(np.unique(cell)) < len(cell):
            raise ValueError(
                f"contour(z={z!r}): a panel has several values at one {layer.x!r} and "
                f"{layer.y!r}. Facet or colour by the column that tells them apart, or take "
                "their mean first"
            )
        d = np.full((len(cx), len(cy)), np.nan)
        d[xi, yi] = v[mine]
        d[~np.isfinite(d)] = np.nan
        for i, level in enumerate(levels):
            s = np.concatenate([_isolines(d, cx, cy, float(level)),
                                _corner_lines(d, cx, cy, float(level))])  # fmt: skip
            s = s[(s[:, 0] != s[:, 2]) | (s[:, 1] != s[:, 3])]  # (a point at the level)
            if layer.stat_args["label"]:
                s = _chained(s)
            ends.append(s)
            seg_group.append(np.full(len(s), k))
            seg_level.append(np.full(len(s), i))
    if filled < GRID_FILLED * places:
        raise ValueError(
            f"contour(z={z!r}) needs values on a grid: every {layer.x!r} with every "
            f"{layer.y!r}. These are at {filled:,} of the {places:,} places of their grid; "
            "interpolate scattered points onto a grid first (scipy.interpolate.griddata)"
        )
    seg = np.concatenate(ends)
    g = np.concatenate([np.zeros(0, np.int64), *seg_group]).astype(np.int64)
    li = np.concatenate([np.zeros(0, np.int64), *seg_level]).astype(np.int64)

    def shown(of: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The panels that show these groups' lines, as ``expand``'s rows and panels."""
        own = None if panel_of is None else groups[of] // nc
        return expand(own, len(of), npanels, layer.facet, also)

    pick, panel = shown(g)
    seg, g, li = seg[pick], g[pick], li[pick]
    n = len(seg)
    cols = [Column(PANEL, "number", panel.astype(np.float64)),
            Column(xc.name, xc.kind, seg[:, 0], scale=xc.scale),
            Column(yc.name, yc.kind, seg[:, 1], scale=yc.scale),
            Column(z, "number", levels[li])]  # fmt: skip
    if color is not None:
        cols.append(Column(color.name, "category", labels[groups[g] % nc], color.levels))
    tips = [z] + ([color.name] if color is not None else [])

    def build(_x: Levels, _y: Levels, _c: ColorLevels) -> Geometry:
        k = np.arange(n)
        geom = Geometry(panel, seg[:, 0], seg[:, 1], seg[:, 2], seg[:, 3], k)
        geom.rows_end = k.copy()
        return _sorted(geom)

    pick, panels = shown(np.arange(len(groups)))
    extent = Extents(panels, *box[pick].T)
    drawn = replace(layer, mark="line", tooltip=tips)
    return [Part(drawn, _table(cols, {}), build, no_members(n), hide=("x", "y"), extent=extent)]


# ---- empirical cumulative distributions ---------------------------------------------------

ECDF_STEPS = 1000
"""The most steps an ECDF draws (of a group with more distinct values: these many, at
evenly spaced ranks, each exact)."""

ECDF_BINS = 1024
"""``load="pages"``: an ECDF's steps, at the ends of these many bins over the values."""


@dataclass
class Steps:
    """An ECDF's steps, each group's in order: its panel, colour, x (axis units), the rows
    at or below it, the group's rows, and the range of values each step stands for."""

    panel: np.ndarray
    color: np.ndarray
    x: np.ndarray
    below: np.ndarray
    total: np.ndarray
    lo: np.ndarray
    hi: np.ndarray
    open: np.ndarray | None = None
    """A step's range is below its ``hi``, not at it (binned steps: but the last)."""


def ecdf(layer: Layer, table: Table, panel_of: np.ndarray | None,
         npanels: int, also: Also | None = None) -> list[Part]:  # fmt: skip
    """A step line per (panel, colour): the share of its values at or below each x, rising
    at each value (at most ``ECDF_STEPS`` steps)."""
    assert layer.x is not None
    col = table.column(layer.x)
    if col.kind == "category":
        raise ValueError(f"ecdf(): x must be numbers or times; {col.name!r} holds categories")
    color = _color(layer, table)
    rows, panel = expand(panel_of, table.n, npanels, layer.facet, also)
    v = col.values[rows]
    keep = np.isfinite(v)
    rows, panel, v = rows[keep], panel[keep], v[keep]
    labels, c = _color_codes(color, rows)
    guniq, ginv = _codes(panel * len(labels) + c)
    order = np.lexsort((v, ginv))
    sv, srows = v[order], rows[order]
    counts = np.bincount(ginv[order], minlength=len(guniq))
    starts = np.r_[0, np.cumsum(counts)].astype(np.int64)
    parts: list[tuple[int, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    member_starts, member_rows = [0], []
    for k in range(len(guniq)):
        s = sv[starts[k] : starts[k + 1]]
        uniq = np.unique(s)
        if len(uniq) > ECDF_STEPS:  # steps at evenly spaced ranks of the distinct values
            uniq = uniq[np.unique(np.round(np.linspace(0, len(uniq) - 1, ECDF_STEPS))
                                  .astype(np.int64))]  # fmt: skip
        below = np.searchsorted(s, uniq, side="right")
        first = np.r_[0, below[:-1]]
        parts.append((k, uniq, below, s[first], s[below - 1]))
        for a, b in zip(first, below, strict=True):
            member_rows.append(srows[starts[k] + a : starts[k] + b])
            member_starts.append(member_starts[-1] + b - a)
    nc = len(labels)
    group = np.concatenate([np.full(len(p[1]), p[0]) for p in parts]) if parts else \
        np.zeros(0, dtype=np.int64)  # fmt: skip

    def joined(i: int) -> np.ndarray:
        return np.concatenate([p[i] for p in parts]) if parts else np.zeros(0)

    steps = Steps((guniq // nc)[group], (guniq % nc)[group], joined(1),
                  joined(2).astype(np.float64), counts[group].astype(np.float64), joined(3),
                  joined(4))  # fmt: skip
    members = Members(
        np.array(member_starts, dtype=np.int64),
        np.concatenate(member_rows) if member_rows else np.zeros(0, np.int64),
    )
    return ecdf_parts(layer, col, color, labels, steps, members)


def ecdf_parts(layer: Layer, col: Column, color: Column | None, labels: np.ndarray,
               steps: Steps, members: Members) -> list[Part]:  # fmt: skip
    """An ECDF's step lines: a riser at each step's x, from the step before to its share
    of the group's rows, then along to the next step's x."""
    args = layer.stat_args
    stat = args["stat"]
    below, total = steps.below, steps.total
    if args["complementary"]:
        below = total - below
    value = below / np.maximum(total, 1) * (100.0 if stat == "percent" else 1.0) \
        if stat != "count" else below  # fmt: skip
    n = len(value)
    k = np.arange(n)
    same = np.r_[
        False, (steps.panel[1:] == steps.panel[:-1]) & (steps.color[1:] == steps.color[:-1])
    ][:n]  # a step after another of its group
    full = steps.total if stat == "count" else np.full(n, 100.0 if stat == "percent" else 1.0)
    start = full if args["complementary"] else np.zeros(n)  # below the first value
    before = np.where(same, np.r_[0.0, value[:-1]], start)
    has_next = np.r_[same[1:], False][:n]
    after = np.where(has_next, np.r_[steps.x[1:], 0.0], steps.x)
    cols = [Column(PANEL, "number", steps.panel.astype(np.float64)),
            Column(col.name, col.kind, steps.x, scale=col.scale),
            Column(stat, "number", value)]  # fmt: skip
    if color is not None:
        cols.append(Column(color.name, "category", labels[steps.color], color.levels))
    (shown,) = _shown(col, steps.x)
    out = _table(cols, {col.name: _times(shown) if col.kind == "time" else shown})

    def build(_x: Levels, _y: Levels, _c: ColorLevels) -> Geometry:
        run = k[has_next]
        x0 = np.r_[steps.x, steps.x[run]]
        x1 = np.r_[steps.x, after[run]]
        y0 = np.r_[before, value[run]]
        y1 = np.r_[value, value[run]]
        owners = np.r_[k, run]
        g = Geometry(steps.panel[owners], x0, y0, x1, y1, owners)
        g.rows_end = owners.copy()
        return _sorted(g)

    test = Range(col.name, col.kind, steps.lo, steps.hi, col.scale, steps.open)
    where = Where(steps.panel, _color_where(color, labels, steps.color), [test])
    drawn = replace(layer, mark="line", y=stat, tooltip=[col.name, stat])
    return [Part(drawn, out, build, members, hide=("x", "y"), where=where)]


# ---- densities ----------------------------------------------------------------------------


def density(
    layer: Layer,
    table: Table,
    panel_of: np.ndarray | None,
    npanels: int,
    also: Also | None = None,
) -> list[Part]:
    """A Gaussian kernel density estimate per (panel, colour), each covering an area of 1,
    on an x grid shared by every panel, ``cut`` bandwidths past the data; the bandwidth
    is Scott's rule times ``bw_adjust``. ``fill``: the area under it too."""
    assert layer.x is not None
    args = layer.stat_args
    col = table.column(layer.x)
    if col.kind == "category":
        raise ValueError(f"density(): x must be numbers or times; {col.name!r} holds categories")
    color = _color(layer, table)
    rows, panel = expand(panel_of, table.n, npanels, layer.facet, also)
    v = col.values[rows]
    keep = np.isfinite(v)
    rows, panel, v = rows[keep], panel[keep], v[keep]
    labels, c = _color_codes(color, rows)
    guniq, ginv = _codes(panel * len(labels) + c)
    order = np.lexsort((v, ginv))
    sv, sg, srows = v[order], ginv[order], rows[order]
    counts = np.bincount(sg, minlength=len(guniq))
    starts = np.r_[0, np.cumsum(counts)].astype(np.int64)
    bws = np.zeros(len(guniq))
    for g in range(len(guniq)):
        s = sv[starts[g] : starts[g + 1]]
        if len(s) >= 2 and s[-1] > s[0]:
            bws[g] = float(args["bw_adjust"]) * float(np.std(s, ddof=1)) * len(s) ** -0.2
    ends = (sv[starts[:-1]], sv[np.maximum(starts[1:] - 1, 0)]) if len(sv) else (bws, bws)
    curves: list[tuple[int, np.ndarray, np.ndarray]] = []
    sample_of = np.full(len(sv), -1, dtype=np.int64)
    at = 0
    for g, xs in density_grids(bws, *ends, float(args["cut"]), int(args["gridsize"])):
        s = sv[starts[g] : starts[g + 1]]
        curves.append((g, xs, _kde(s, xs, bws[g])))
        # each value stands in the sample at or before it (a segment's start)
        idx = np.clip(np.searchsorted(xs, s, side="right") - 1, 0, len(xs) - 1)
        sample_of[starts[g] : starts[g + 1]] = at + idx
        at += len(xs)
    counted = sample_of >= 0
    members = Members.grouped(sample_of[counted], srows[counted], at)
    return density_parts(layer, col, color, guniq, curves, members)


def density_grids(bws: np.ndarray, lows: np.ndarray, highs: np.ndarray, cut: float,
                  gridsize: int) -> list[tuple[int, np.ndarray]]:  # fmt: skip
    """Each group's x values for its density (those with a bandwidth: two values or more):
    the part of a grid shared by every group ``cut`` bandwidths past its lowest and
    highest values."""
    valid = np.flatnonzero(bws > 0)
    lo = min((lows[g] - cut * bws[g] for g in valid), default=0.0)
    hi = max((highs[g] + cut * bws[g] for g in valid), default=1.0)
    grid = np.linspace(lo, hi, gridsize)
    out = []
    for g in valid:
        xs = grid[(grid >= lows[g] - cut * bws[g]) & (grid <= highs[g] + cut * bws[g])]
        if len(xs) >= 2:
            out.append((int(g), xs))
    return out


def density_parts(layer: Layer, col: Column, color: Column | None, guniq: np.ndarray,
                  curves: list[tuple[int, np.ndarray, np.ndarray]],
                  members: Members) -> list[Part]:  # fmt: skip
    """Densities of groups ``guniq`` (each ``panel * colours + colour``): ``curves`` of
    a group's index, the x values along it and the density at each."""
    args = layer.stat_args
    labels, _ = _color_codes(color, np.zeros(0, dtype=np.int64))
    nc = len(labels)
    cat = lambda parts, dtype: np.concatenate(parts) if parts else np.zeros(0, dtype)  # noqa: E731
    x = cat([xs for _, xs, _ in curves], np.float64)
    d = cat([ds for _, _, ds in curves], np.float64)
    p = cat([np.full(len(xs), guniq[g] // nc) for g, xs, _ in curves], np.int64)
    ci = cat([np.full(len(xs), guniq[g] % nc) for g, xs, _ in curves], np.int64)
    curve = cat([np.full(len(xs), k) for k, (_, xs, _) in enumerate(curves)], np.int64)
    cols = [Column(PANEL, "number", p.astype(np.float64)), Column(col.name, col.kind, x),
            Column("density", "number", d)]  # fmt: skip
    if color is not None:
        cols.append(Column(color.name, "category", labels[ci], color.levels))
    out = _table(cols, {col.name: _times(x)} if col.kind == "time" else {})
    pair = np.flatnonzero(curve[1:] == curve[:-1]) if len(curve) else np.zeros(0, np.int64)
    where = Where(p, _color_where(color, labels, ci), [_pieces(col, x, curve)],
                  ((col.name, col.scale),))  # fmt: skip

    def build(_x: Any, _y: Any, _c: Any, area: bool = False) -> Geometry:
        a, b = pair, pair + 1
        g = Geometry(p[a], x[a], d[a], x[b], d[b], a, rows_end=b)
        if area:
            g.base0, g.base1 = np.zeros(len(a)), np.zeros(len(a))
        return _sorted(g)

    line = replace(layer, mark="line", y="density", tooltip=[])
    if not args["fill"]:
        return [Part(line, out, build, members, where=where)]
    filled = replace(layer, mark="area", y="density", tooltip=[], opacity=layer.opacity * FILL)

    def build_area(xl: Any, yl: Any, cl: Any) -> Geometry:
        return build(xl, yl, cl, area=True)

    return [
        Part(filled, out, build_area, members, family=True, where=where),
        Part(line, out, build, members, family=True, where=where),
    ]


def _pieces(col: Column, x: np.ndarray, curve: np.ndarray) -> Range:
    """The values each sample along a curve stands for: from it to the next (the last:
    from it on)."""
    lo, hi = x.copy(), np.full(len(x), np.inf)
    if len(x):
        same = curve[1:] == curve[:-1]
        hi[:-1] = np.where(same, x[1:], np.inf)
        lo[1:] = np.where(same, x[1:], -np.inf)
        lo[0] = -np.inf
    return Range(col.name, col.kind, lo, hi, col.scale, np.ones(len(x), dtype=bool))


# ---- horizon charts ------------------------------------------------------------------------

HORIZON_UP = ("#c6dbef", "#08306b")
"""The lightest and darkest band above the origin (blues)."""
HORIZON_DOWN = ("#fcbba1", "#67000d")
"""... and below it (reds)."""


def horizon(
    layer: Layer,
    table: Table,
    panel_of: np.ndarray | None,
    npanels: int,
    also: Also | None = None,
) -> list[Part]:
    """A horizon chart in each panel: the series' distance from ``origin`` cut into bands
    ``step`` high (default: a round number, so ``bands`` of them reach the farthest value of
    any panel), the bands laid over each other in the panel's height, darker the farther,
    blues above the origin and reds below it (folded up). A part per band and side, each an
    area from 0 to the band's share of the value; points are added where the series crosses
    a band's edge, so the bands meet there exactly. Not in margins (``also`` is without
    them, see ``Grid.also_of``): a margin has several panels' series, and a horizon draws
    one."""
    assert layer.x is not None
    assert layer.y is not None
    args = layer.stat_args
    bands, origin = int(args["bands"]), float(args["origin"])
    xcol, ycol = table.column(layer.x), table.column(layer.y)
    for col, axis in ((xcol, "x"), (ycol, "y")):
        if col.kind == "category":
            raise ValueError(f"horizon(): {axis} must be numbers or times; {col.name!r} holds "
                             "categories")  # fmt: skip
    if ycol.scale:
        raise ValueError(f"horizon(): not on a {ycol.scale} y (its bands are distances from "
                         "the origin)")  # fmt: skip
    rows, panel = expand(panel_of, table.n, npanels, layer.facet, also)
    x, v = xcol.values[rows], ycol.values[rows]
    keep = np.isfinite(x) & np.isfinite(v)
    rows, panel, x, v = rows[keep], panel[keep], x[keep], v[keep]
    order = np.lexsort((x, panel))
    rows, panel, x, v = rows[order], panel[order], x[order], v[order]
    far = float(np.max(np.abs(v - origin))) if len(v) else 0.0
    step = float(args["step"]) if args["step"] is not None else nice_step(far / bands)
    rows, panel, x, v = _crossings(rows, panel, x, v, origin + step * np.arange(-bands, bands + 1))
    labels = band_labels(bands, origin, step)
    up = ramp(*HORIZON_UP, bands)
    down = ramp(*HORIZON_DOWN, bands)
    name = f"{ycol.name} band"
    members = Members.each(rows)
    pair = np.flatnonzero(panel[1:] == panel[:-1])
    extra = {xcol.name: _times(x)} if xcol.kind == "time" else {}
    out: list[Part] = []
    # the legend's order: the top band above the origin first, the bottom band below last
    sides = [(1, k, bands - 1 - k) for k in range(bands)]
    sides += [(-1, k, bands + k) for k in range(bands)]
    colors = tuple(reversed(up)) + tuple(down)
    for sign, k, at in sides:
        height = np.clip(sign * (v - origin) - k * step, 0.0, step)
        segs = pair[(height[pair] > 0) | (height[pair + 1] > 0)]
        if not len(segs):
            continue
        band = np.full(len(v), labels[at], dtype=object)
        cols = [
            Column(PANEL, "number", panel.astype(np.float64)),
            Column(xcol.name, xcol.kind, x),
            Column(ycol.name, "number", v),
            Column(name, "category", band, tuple(labels)),
        ]
        part = replace(layer, mark="area", color=name, colors=colors, tooltip=[])

        def build(_x: Any, _y: Any, _c: Any, h: np.ndarray = height,
                  a: np.ndarray = segs) -> Geometry:  # fmt: skip
            g = Geometry(panel[a], x[a], h[a], x[a + 1], h[a + 1], a, rows_end=a + 1)
            g.base0, g.base1 = np.zeros(len(a)), np.zeros(len(a))
            return _sorted(g)

        out.append(Part(part, _table(cols, extra), build, members, family=True))
    return out


def _crossings(rows: np.ndarray, panel: np.ndarray, x: np.ndarray, v: np.ndarray,
               edges: np.ndarray) -> tuple[np.ndarray, ...]:  # fmt: skip
    """The points of each panel's series (sorted by panel, then x) with a point added where
    a segment crosses one of ``edges``, at the crossing (its row: the segment's first)."""
    if len(v) < 2:
        return rows, panel, x, v
    a, b = v[:-1, None], v[1:, None]
    same = (panel[1:] == panel[:-1])[:, None]
    seg, edge = np.nonzero(same & (edges > np.minimum(a, b)) & (edges < np.maximum(a, b)))
    t = (edges[edge] - v[seg]) / (v[seg + 1] - v[seg])
    at = np.concatenate([np.arange(len(v), dtype=np.float64), seg + t])
    order = np.argsort(at, kind="stable")
    cx = x[seg] + t * (x[seg + 1] - x[seg])
    return (np.concatenate([rows, rows[seg]])[order], np.concatenate([panel, panel[seg]])[order],
            np.concatenate([x, cx])[order], np.concatenate([v, edges[edge]])[order])  # fmt: skip


def nice_step(span: float) -> float:
    """The smallest round number (1, 2, 2.5 or 5 times a power of ten) at least ``span``."""
    if not span > 0:
        return 1.0
    power = 10.0 ** np.floor(np.log10(span))
    for m in (1.0, 2.0, 2.5, 5.0, 10.0):
        if m * power >= span * (1 - 1e-12):
            return float(m * power)
    return float(10 * power)


def band_labels(bands: int, origin: float, step: float) -> list[str]:
    """The bands' names, the top band above the origin first: ``"≥ 10"``, ``"5 to 10"``,
    ``"0 to 5"``, ``"-5 to 0"``, ``"-10 to -5"``, ``"≤ -10"`` (3 bands of 5 about 0; the
    outermost bands hold every value past their inner edge), rounded to two digits finer
    than the step."""
    from anytrellis.data import number_label

    digits = max(0, 2 - int(np.floor(np.log10(step))))  # two digits finer than the step

    def at(k: int) -> str:
        return number_label(round(origin + k * step, digits) + 0.0)  # + 0.0: no "-0"

    above = [f"≥ {at(k)}" if k == bands - 1 else f"{at(k)} to {at(k + 1)}"
             for k in reversed(range(bands))]  # fmt: skip
    below = [f"≤ {at(-k + 1)}" if k == bands else f"{at(-k)} to {at(-k + 1)}"
             for k in range(1, bands + 1)]  # fmt: skip
    return above + below


def ramp(light: str, dark: str, n: int) -> list[str]:
    """``n`` colours from ``light`` to ``dark`` (one: between them)."""
    a = np.array([int(light[i : i + 2], 16) for i in (1, 3, 5)], dtype=np.float64)
    b = np.array([int(dark[i : i + 2], 16) for i in (1, 3, 5)], dtype=np.float64)
    ts = np.linspace(0.0, 1.0, n) if n > 1 else np.array([0.6])
    return ["#" + "".join(f"{round(c):02x}" for c in a + (b - a) * t) for t in ts]


# ---- smooth fits ---------------------------------------------------------------------------


def smooth(
    layer: Layer,
    table: Table,
    panel_of: np.ndarray | None,
    npanels: int,
    also: Also | None = None,
) -> list[Part]:
    """A fit of y on x per (panel, colour), at ``n`` points over its x range (or every
    panel's, ``fullrange``), with a confidence band for the mean: least squares, or loess
    (local linear fits with tricube weights over a ``span`` share of the points)."""
    assert layer.x is not None
    assert layer.y is not None
    args = layer.stat_args
    xc, yc = table.column(layer.x), table.column(layer.y)
    for c in (xc, yc):
        if c.kind == "category":
            raise ValueError(
                f"smooth(): x and y must be numbers or times; {c.name!r} holds categories"
            )
    color = _color(layer, table)
    rows, panel = expand(panel_of, table.n, npanels, layer.facet, also)
    xv, yv = xc.values[rows], yc.values[rows]
    keep = np.isfinite(xv) & np.isfinite(yv)
    rows, panel, xv, yv = rows[keep], panel[keep], xv[keep], yv[keep]
    labels, c = _color_codes(color, rows)
    nc = len(labels)
    guniq, ginv = _codes(panel * nc + c)
    order = np.lexsort((xv, ginv))
    sx, sy, sg, srows = xv[order], yv[order], ginv[order], rows[order]
    starts = np.r_[0, np.cumsum(np.bincount(sg, minlength=len(guniq)))].astype(np.int64)
    full = (float(sx.min()), float(sx.max())) if args["fullrange"] and len(sx) else None
    n = int(args["n"])
    fits: list[Fit] = []
    sample_of = np.full(len(sx), -1, dtype=np.int64)
    at = 0
    for k in range(len(guniq)):
        a, b = starts[k], starts[k + 1]
        gx, gy = sx[a:b], sy[a:b]
        if gx[-1] <= gx[0]:  # fewer than two distinct x
            continue
        lo, hi = full or (float(gx[0]), float(gx[-1]))
        grid = np.linspace(lo, hi, n)
        mid, scale = float(gx.mean()), float(gx.std()) or 1.0
        u, u0 = (gx - mid) / scale, (grid - mid) / scale
        if args["method"] == "linear":
            fit, se, df = _linear(u, gy, u0)
        else:
            fit, se, df = _loess(u, gy, u0, float(args["span"]))
        fits.append(Fit(int(guniq[k]), grid, fit, se, df))
        idx = np.clip(np.searchsorted(grid, gx, side="right") - 1, 0, n - 1)
        sample_of[a:b] = at + idx
        at += n
    counted = sample_of >= 0
    members = Members.grouped(sample_of[counted], srows[counted], at)
    return smooth_parts(layer, xc, yc, color, fits, members)


@dataclass
class Fit:
    """A smooth fit of one group (``panel * colours + colour``): at x values ``grid``, the
    fit, its standard error and its residual degrees of freedom."""

    group: int
    grid: np.ndarray
    fit: np.ndarray
    se: np.ndarray
    df: float | np.ndarray


def smooth_parts(layer: Layer, xc: Column, yc: Column, color: Column | None,
                 fits: list[Fit], members: Members) -> list[Part]:  # fmt: skip
    """Smooth lines of ``fits``, and the confidence bands of their means."""
    args = layer.stat_args
    labels, _ = _color_codes(color, np.zeros(0, dtype=np.int64))
    nc = len(labels)
    minus: Difference | None = args.get("minus")
    compared: dict[str, np.ndarray] = {}
    if minus is not None:
        fits, compared = _fits_less(minus, fits, nc, color, bool(args["se"]))
    p_hi = 1 - (1 - float(args["level"])) / 2
    pieces: dict[str, list[np.ndarray]] = {k: [] for k in ("x", "fit", "lo", "hi", "p", "c", "k")}
    for k, f in enumerate(fits):
        m = len(f.grid)
        if isinstance(f.df, np.ndarray):  # (a difference's: at each x)
            half = np.array([_t_quantile(p_hi, d) if d >= 1 else np.nan for d in f.df]) * f.se
        else:
            half = _t_quantile(p_hi, f.df) * f.se if args["se"] and f.df >= 1 \
                else np.full(m, np.nan)  # fmt: skip
        pieces["x"].append(f.grid)
        pieces["fit"].append(f.fit)
        pieces["lo"].append(f.fit - half)
        pieces["hi"].append(f.fit + half)
        pieces["p"].append(np.full(m, f.group // nc))
        pieces["c"].append(np.full(m, f.group % nc))
        pieces["k"].append(np.full(m, k))
    cat = {k: np.concatenate(v) if v else np.zeros(0) for k, v in pieces.items()}
    x, fit, lower, upper = cat["x"], cat["fit"], cat["lo"], cat["hi"]
    p, ci, curve = (cat[k].astype(np.int64) for k in ("p", "c", "k"))
    interval = f"{float(args['level']):.0%} interval"
    shown_lo, shown_hi = _shown(yc, lower, upper)
    text = _ranges(shown_lo, shown_hi, "number", digits=4)
    text[~np.isfinite(lower)] = ""
    cols = [Column(PANEL, "number", p.astype(np.float64)), Column(xc.name, xc.kind, x),
            Column(yc.name, "number", fit)]  # fmt: skip
    if color is not None:
        cols.append(Column(color.name, "category", labels[ci], color.levels))
    extra: dict[str, np.ndarray] = {interval: text, **compared}
    if xc.kind == "time":
        extra[xc.name] = _times(x)
    out = _table(cols, extra)
    pair = np.flatnonzero(curve[1:] == curve[:-1]) if len(curve) else np.zeros(0, np.int64)
    if minus is not None:
        pair = pair[np.isfinite(fit[pair]) & np.isfinite(fit[pair + 1])]
    where = Where(p, _color_where(color, labels, ci), [_pieces(xc, x, curve)],
                  ((xc.name, xc.scale), (yc.name, yc.scale)))  # fmt: skip

    def build_line(_x: Any, _y: Any, _c: Any) -> Geometry:
        a, b = pair, pair + 1
        return _sorted(Geometry(p[a], x[a], fit[a], x[b], fit[b], a, rows_end=b))

    def build_band(_x: Any, _y: Any, _c: Any) -> Geometry:
        a = pair[np.isfinite(lower[pair]) & np.isfinite(lower[pair + 1])]
        b = a + 1
        g = Geometry(p[a], x[a], upper[a], x[b], upper[b], a, rows_end=b)
        g.base0, g.base1 = lower[a], lower[b]
        return _sorted(g)

    has_band = bool(args["se"]) and bool(np.isfinite(lower).any())
    line = replace(layer, mark="line", tooltip=[*([interval] if has_band else []), *compared])
    if not has_band:
        return [Part(line, out, build_line, members, where=where)]
    band = replace(layer, mark="band", opacity=layer.opacity * 0.25, tooltip=[interval])
    return [
        Part(band, out, build_band, members, hide=("y",), family=True, where=where),
        Part(line, out, build_line, members, family=True, where=where),
    ]


def linear_fit(n: float, xbar: float, ybar: float, sxx: float, sxy: float, syy: float,
               at: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:  # fmt: skip
    """Least squares from the sums of the values' squares and products about their means:
    the fit at ``at``, its standard error and the residual degrees of freedom (as
    ``_linear``, without the values)."""
    slope = sxy / sxx
    fit = ybar + slope * (at - xbar)
    df = n - 2
    if df < 1:
        return fit, np.full(len(at), np.nan), float(df)
    sigma = np.sqrt(max(syy - slope * sxy, 0.0) / df)
    return fit, sigma * np.sqrt(1 / n + (at - xbar) ** 2 / sxx), float(df)


def _linear(u: np.ndarray, y: np.ndarray, at: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Least squares: the fit at ``at``, its standard error, and the residual degrees of
    freedom."""
    n = len(u)
    ub, yb = u.mean(), y.mean()
    suu = float(((u - ub) ** 2).sum())
    slope = float(((u - ub) * (y - yb)).sum()) / suu
    fit = yb + slope * (at - ub)
    df = n - 2
    if df < 1:
        return fit, np.full(len(at), np.nan), float(df)
    sigma = np.sqrt(float(((y - (yb + slope * (u - ub))) ** 2).sum()) / df)
    return fit, sigma * np.sqrt(1 / n + (at - ub) ** 2 / suu), float(df)


def _loess(u: np.ndarray, y: np.ndarray, at: np.ndarray, span: float
           ) -> tuple[np.ndarray, np.ndarray, float]:  # fmt: skip
    """Loess (degree 1): at each point, a line fitted by weighted least squares to the
    ``span`` share of the points nearest it, weighted by the tricube of their distance.
    The fit is linear in y (``l @ y``), so its standard error is sigma * |l|; sigma from
    the residuals, its degrees of freedom n minus the fit's (the leverages' sum, from the
    leverage of the point nearest each place along the line)."""
    n = len(u)
    q = min(n, max(int(np.ceil(span * n)), 3))
    fit, norm, leverage = np.zeros(len(at)), np.zeros(len(at)), np.zeros(len(at))
    for i, x0 in enumerate(at):
        du = u - x0
        d = np.abs(du)
        reach = np.partition(d, q - 1)[q - 1] * max(span, 1.0)
        reach = max(reach, 1e-12)
        w = np.clip(1 - (d / reach) ** 3, 0, None) ** 3
        s0, s1, s2 = w.sum(), (w * du).sum(), (w * du * du).sum()
        det = s0 * s2 - s1 * s1
        # (the points all at one x: their weighted mean)
        line = det > 1e-12 * max(s0 * s2, 1e-300)
        weights = w * (s2 - s1 * du) / det if line else w / s0
        fit[i] = weights @ y
        norm[i] = np.sqrt((weights * weights).sum())
        leverage[i] = weights[int(np.argmin(d))]
    trace = float(np.clip(leverage.mean() * n, 1.0, n - 1.0)) if n > 2 else float(n)
    df = n - trace
    if df < 1:
        return fit, np.full(len(at), np.nan), df
    resid = y - np.interp(u, at, fit)
    sigma = np.sqrt(float((resid**2).sum()) / df)
    return fit, sigma * norm, df


def loess_binned(x: np.ndarray, counts: np.ndarray, sum_y: np.ndarray, sum_y2: np.ndarray,
                 at: np.ndarray, span: float) -> tuple[np.ndarray, np.ndarray, float]:  # fmt: skip
    """``_loess`` of values counted in fine bins of x (sorted: each bin's count, the mean of
    its x, the sum of its y and of their squares): each bin's values as at its mean x, so a
    fit costs a bin's work rather than a value's."""
    n = float(counts.sum())
    mid = float((counts * x).sum()) / n
    scale = float(np.sqrt((counts * (x - mid) ** 2).sum() / n)) or 1.0
    u, u0 = (x - mid) / scale, (at - mid) / scale
    q = min(n, max(float(np.ceil(span * n)), 3.0))
    du = u[None, :] - u0[:, None]  # a row per place along the line, a column per bin
    d = np.abs(du)
    reach = _reach(u, counts, u0, q)[:, None]
    reach = np.maximum(reach * max(span, 1.0), 1e-12)
    w = np.clip(1 - (d / reach) ** 3, 0, None) ** 3
    cw = counts[None, :] * w
    s0, s1, s2 = cw.sum(axis=1), (cw * du).sum(axis=1), (cw * du * du).sum(axis=1)
    det = s0 * s2 - s1 * s1
    line = det > 1e-12 * np.maximum(s0 * s2, 1e-300)
    with np.errstate(divide="ignore", invalid="ignore"):
        weights = np.where(
            line[:, None], w * (s2[:, None] - s1[:, None] * du) / det[:, None], w / s0[:, None]
        )  # each value's, in its bin
    fit = weights @ sum_y
    norm = np.sqrt((counts[None, :] * weights * weights).sum(axis=1))
    leverage = np.take_along_axis(weights, np.argmin(d, axis=1)[:, None], axis=1)[:, 0]
    trace = float(np.clip(leverage.mean() * n, 1.0, n - 1.0)) if n > 2 else n
    df = n - trace
    if df < 1:
        return fit, np.full(len(at), np.nan), df
    f = np.interp(u, u0, fit)
    resid = float((sum_y2 - 2 * f * sum_y + counts * f * f).sum())
    return fit, np.sqrt(max(resid, 0.0) / df) * norm, df


def _reach(u: np.ndarray, counts: np.ndarray, at: np.ndarray, q: float) -> np.ndarray:
    """How far from each of ``at`` its ``q`` nearest values reach: the distance of the bin
    (``u``, sorted, holding ``counts`` values) in which the count within it reaches ``q``
    (the least distance holding as many, found by halving)."""
    total = np.r_[0.0, np.cumsum(counts)]
    lo = np.zeros(len(at))
    hi = np.maximum(np.abs(u[0] - at), np.abs(u[-1] - at))
    for _ in range(60):
        mid = (lo + hi) / 2
        held = total[np.searchsorted(u, at + mid, side="right")] - \
            total[np.searchsorted(u, at - mid, side="left")]  # fmt: skip
        enough = held >= q
        hi = np.where(enough, mid, hi)
        lo = np.where(enough, lo, mid)
    return hi


def _t_quantile(p: float, df: float) -> float:
    """Student's t quantile: exact for 1 and 2 degrees of freedom, else the Cornish-Fisher
    expansion around the normal quantile (within 0.2% from 3 on)."""
    if df <= 1:
        return float(np.tan(np.pi * (p - 0.5)))
    if df <= 2:
        return float((2 * p - 1) / np.sqrt(2 * p * (1 - p)))
    z = _normal_quantile(p)
    g1 = (z**3 + z) / 4
    g2 = (5 * z**5 + 16 * z**3 + 3 * z) / 96
    g3 = (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / 384
    g4 = (79 * z**9 + 776 * z**7 + 1482 * z**5 - 1920 * z**3 - 945 * z) / 92160
    return float(z + g1 / df + g2 / df**2 + g3 / df**3 + g4 / df**4)


def _normal_quantile(p: float) -> float:
    """The standard normal quantile (Acklam's rational approximation, to about 1e-9)."""
    a = (-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00)  # fmt: skip
    b = (-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01)  # fmt: skip
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00)  # fmt: skip
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
         3.754408661907416e00)  # fmt: skip
    if p < 0.02425 or p > 1 - 0.02425:
        q = np.sqrt(-2 * np.log(min(p, 1 - p)))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1
        )
        return float(x if p < 0.5 else -x)
    q = p - 0.5
    r = q * q
    num = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
    return float(num / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1))


def _kde(values: np.ndarray, at: np.ndarray, bw: float) -> np.ndarray:
    """A Gaussian KDE of ``values`` at ``at``: exact, or, for many values, from their
    counts in fine bins (each bin a small fraction of the bandwidth)."""
    norm = 1.0 / (len(values) * bw * np.sqrt(2 * np.pi))
    if len(values) * len(at) <= 500_000:
        z = (at[:, None] - values[None, :]) / bw
        return np.exp(-0.5 * z * z).sum(axis=1) * norm
    nbins = int(min(max(8 * (values[-1] - values[0]) / bw, 64), 8192))
    weights, edges = np.histogram(values, bins=nbins)
    centres = (edges[:-1] + edges[1:]) / 2
    return _kde_binned(centres, weights, at, bw, len(values))


def _kde_binned(centres: np.ndarray, weights: np.ndarray, at: np.ndarray, bw: float,
                n: float) -> np.ndarray:  # fmt: skip
    """A Gaussian KDE of ``n`` values at ``at``, from their counts (``weights``) in bins
    centred at ``centres``."""
    norm = 1.0 / (n * bw * np.sqrt(2 * np.pi))
    z = (at[:, None] - centres[None, :]) / bw
    return (np.exp(-0.5 * z * z) * weights[None, :]).sum(axis=1) * norm


# ---- helpers ------------------------------------------------------------------------------


def _color(layer: Layer, table: Table) -> Column | None:
    """The category column a summary is split by (a colour), or None."""
    if layer.color is None or layer.color not in table:
        return None
    col = table.named(layer.color)
    if col.kind != "category":
        raise ValueError(
            f"{_called(layer)} with color={layer.color!r}: a summary is split by a category "
            f"column, and this one holds {col.kind}s (as_category() reads it as categories)"
        )
    return col


def _codes(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The distinct values, and each value's index among them."""
    uniq, inverse = np.unique(values, return_inverse=True)
    return uniq, inverse.ravel().astype(np.int64)


def _color_codes(color: Column | None, rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The colour labels and each row's index among them (one label: no colour)."""
    if color is None or not color.levels:
        return np.array([""], dtype=object), np.zeros(len(rows), dtype=np.int64)
    return np.array(color.levels, dtype=object), color.level_codes()[rows]


def _table(columns: list[Column], extra: dict[str, np.ndarray]) -> Table:
    """A summary table, its columns already read; ``extra``: more columns (or the raw
    values of one, for tooltips)."""
    data: dict[str, np.ndarray] = {c.name: c.values for c in columns}
    data.update(extra)
    out = Table(data)
    out._cache.update({c.name: c for c in columns})
    return out


def _take(col: Column, rows: np.ndarray) -> Column:
    """These rows of a column."""
    codes = col.level_codes()[rows] if col.kind == "category" else None
    return Column(col.name, col.kind, col.values[rows], col.levels, codes, col.scale)


def _sorted(g: Geometry) -> Geometry:
    return g.take(np.argsort(g.panel, kind="stable"))


def _times(ms: np.ndarray) -> np.ndarray:
    return np.round(ms).astype(np.int64).astype("datetime64[ms]")


def _shown(col: Column, *values: np.ndarray) -> tuple[np.ndarray, ...]:
    """Values on ``col``'s axis as the data's own (a transformed axis: ``inverse``)."""
    return tuple(inverse(col.scale, v) if col.scale else v for v in values)


def _ranges(lo: np.ndarray, hi: np.ndarray, kind: str, digits: int = 6) -> np.ndarray:
    """``"lo – hi"`` labels."""
    if kind == "time":
        a = np.datetime_as_string(_times(np.r_[lo, hi]), unit="auto")
        return np.array([f"{x} – {y}" for x, y in zip(a[: len(lo)], a[len(lo) :], strict=True)],
                        dtype=object)  # fmt: skip
    return np.array([f"{x:.{digits}g} – {y:.{digits}g}" for x, y in zip(lo, hi, strict=True)],
                    dtype=object)  # fmt: skip


def _value(value: Any, kind: str) -> float:
    if kind == "time" and not isinstance(value, int | float):
        return float(np.datetime64(value, "ms").astype(np.int64))
    return float(value)


def _width(value: Any, kind: str) -> float:
    if isinstance(value, dt.timedelta):
        return value.total_seconds() * 1000.0
    if isinstance(value, np.timedelta64):
        return float(value / np.timedelta64(1, "ms"))
    if kind == "time" and isinstance(value, str):
        return _duration(value)
    return float(value)


def _duration(text: str) -> float:
    """``"7D"``, ``"6h"``, ``"30m"``, ``"10s"`` (or ``W``) in milliseconds."""
    import re

    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([WDhms])\s*", text)
    if not m:
        raise ValueError(f"binwidth {text!r}: give a timedelta or a duration like '7D' or '6h'")
    unit = {"W": 604_800_000, "D": 86_400_000, "h": 3_600_000, "m": 60_000, "s": 1000}
    return float(m.group(1)) * unit[m.group(2)]
