"""Summary marks of a lazy table computed by its database (``load="pages"``): a histogram's
counts, a box's quartiles and whiskers (and the values beyond them), an error bar's means
and spreads, a line's sums of squares, and the values of a density, a violin or a loess
fit counted in fine bins, whose curves come from the bins. Every panel's at once, in a
query or two, so the axes are those of every panel's summary and the pages turn without
asking again; only the summaries are read, not the rows. They are drawn as ``stats`` draws
those of rows read.

``parts`` returns None for what it doesn't compute: a violin's points, error bars of given
ends, or a query the backend can't run (an Ibis table's times as numbers); the caller then
summarises the rows, read.

``selected`` turns the summaries a brush selects into a query of the rows they stand for.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from anytrellis.data import Column, Table
from anytrellis.facets import Grid
from anytrellis.layers import Layer
from anytrellis.query import _finite, always, among_labels, within
from anytrellis.stats import (
    COUNT,
    ECDF_BINS,
    HEX_SHAPE,
    Binned,
    Bins2,
    Fit,
    HexCells,
    HexGrid,
    Keys,
    Labels,
    Members,
    Part,
    Range,
    Steps,
    Where,
    _called,
    _codes,
    _color_codes,
    _kde_binned,
    barstat_parts,
    bin_edges,
    box_parts,
    contour_parts,
    density_grids,
    density_parts,
    ecdf_parts,
    errorbar_parts,
    hexbin_parts,
    hist_parts,
    linear_fit,
    loess_binned,
    no_members,
    smooth_parts,
    violin_parts,
)
from anytrellis.steps import count_expr, step_expr
from anytrellis.transforms import expr, forward, on_scale_expr

VALUE = "__anytrellis_v"
X = "__anytrellis_x"
Y = "__anytrellis_y"
BIN = "__anytrellis_bin"
_FEW = 64
"""Up to this many bins of any edges, a query compares each value with every edge."""
N = "__anytrellis_n"
LO = "__anytrellis_lo"
HI = "__anytrellis_hi"
SD = "__anytrellis_sd"
MEAN = "__anytrellis_mean"
Q1 = "__anytrellis_q1"
MED = "__anytrellis_med"
Q3 = "__anytrellis_q3"
INSIDE = "__anytrellis_in"
SXX = "__anytrellis_sxx"
SXY = "__anytrellis_sxy"
SYY = "__anytrellis_syy"
DX = "__anytrellis_dx"
DY = "__anytrellis_dy"
XBAR = "__anytrellis_xbar"
YBAR = "__anytrellis_ybar"
XLO = "__anytrellis_xlo"
XHI = "__anytrellis_xhi"

FINE = 8
"""A density's bins: this many to a bandwidth (from 64 to 8192 over a group's values, as
``stats._kde`` bins many values)."""

LOESS_BINS = 1024
"""A loess fit's bins of x, over each group's range."""


class _Unable(Exception):
    """The backend can't run a query (an operation it lacks)."""


def parts(layer: Layer, whole: Table, grid: Grid,
          scales: Mapping[str, str]) -> list[Part] | None:  # fmt: skip
    """A summary layer's parts, of every panel, from the database (None: not computed
    there; the caller summarises the rows)."""
    ask = _Ask(layer, whole, grid, scales)
    mark, args = layer.mark, layer.stat_args
    try:
        if mark == "hist":
            return ask.hist()
        if mark == "box":
            return ask.box()
        if mark == "violin" and args["inner"] != "points":
            return ask.violin()
        if mark == "density":
            return ask.density()
        if mark == "smooth":
            return ask.smooth()
        if mark == "errorbar" and args.get("lo") is None:
            return ask.errorbar()
        if mark == "barstat":
            return ask.barstat()
        if mark == "ecdf":
            return ask.ecdf()
        if mark == "hexbin":
            return ask.hexbin()
        if mark == "contour" and args.get("z") is None:  # (values: a grid of every row)
            return ask.contour()
    except _Unable:
        return None
    return None


@dataclass
class _Ask:
    """A summary layer's queries of the plot's lazy table."""

    layer: Layer
    whole: Table
    grid: Grid
    scales: Mapping[str, str]
    """The transformed axes' scales, ``{"x": "log"}``."""

    # ---- the marks ---------------------------------------------------------------------

    def hist(self) -> list[Part]:
        layer, whole = self.layer, self.whole
        assert layer.x is not None
        x, args = layer.x, layer.stat_args
        color = self._color()
        groups = self._by(color)
        kind = whole.kind(x)
        scale = self.scales.get("x", "")
        edges: np.ndarray | None = None
        if kind == "category":
            col = Column(x, "category", np.zeros(0, dtype=object), whole.levels(x))
            by = list(dict.fromkeys([*groups, x]))
            found = self._read(lambda q: q.group_by(*by).agg(_len()))
            nbins = len(col.levels)
            b = found.column(x).level_codes()
        else:
            col = Column(x, kind, self._span(x, scale), scale=scale)
            edges = bin_edges(col, args["bins"], args["binwidth"])
            nbins = len(edges) - 1
            v = self._value(x, scale)
            bins = args["bins"]
            given = isinstance(bins, Sequence | np.ndarray) and not isinstance(bins, str)
            bin_of = None if given else step_expr(v, edges)
            if bin_of is None and (given or nbins <= _FEW):
                bin_of = count_expr(v, edges)
            elif bin_of is None:  # many equal bins: from the first edge, a width at a time
                width = float(edges[1] - edges[0])
                bin_of = ((v - float(edges[0])) / width).floor().clip(0, nbins - 1)
            ok = self._ok(x, scale) & (v >= float(edges[0])) & (v <= float(edges[-1]))
            found = self._read(lambda q: q.filter(ok).with_columns(bin_of.alias(BIN))
                               .group_by(*groups, BIN).agg(_len()))  # fmt: skip
            b = np.nan_to_num(found.column(BIN).values, nan=-1).astype(np.int64)
        p = self._panels(found)
        c = self._color_codes(color, found)
        keep = (p >= 0) & (b >= 0) & (b < nbins)
        nc = max(len(color.levels), 1) if color is not None else 1
        key = ((p * nc + c) * nbins + b)[keep]
        uniq, inverse = np.unique(key, return_inverse=True)
        counts = np.bincount(inverse.ravel(), weights=found.column(N).values[keep],
                             minlength=len(uniq)).astype(np.int64)  # fmt: skip
        return hist_parts(layer, col, color, edges, uniq, counts, len(self.grid.panels),
                          no_members(len(uniq)))  # fmt: skip

    def hexbin(self) -> list[Part]:
        layer, whole = self.layer, self.whole
        assert layer.x is not None
        assert layer.y is not None
        x, y, args = layer.x, layer.y, layer.stat_args
        xs, ys = self.scales.get("x", ""), self.scales.get("y", "")
        cols = []
        for name, scale in ((x, xs), (y, ys)):
            kind = whole.kind(name)
            if kind == "category":
                raise ValueError(f"hexbin(): x and y must be numbers or times; {name!r} holds "
                                 "categories")  # fmt: skip
            cols.append(Column(name, kind, self._span(name, scale), scale=scale))
        xc, yc = cols
        grid = HexGrid.over(xc.values, yc.values, args["bins"], args.get("shape") or HEX_SHAPE)
        code = grid.code_expr(self._value(x, xs), self._value(y, ys))
        ok = self._ok(x, xs) & self._ok(y, ys)
        groups = self._by(None)
        found = self._read(lambda q: q.filter(ok).with_columns(code.alias(BIN))
                           .group_by(*groups, BIN).agg(_len()))  # fmt: skip
        p = self._panels(found)
        cells = found.column(BIN).values.astype(np.int64)
        keep = p >= 0
        m = int(cells.max(initial=0)) + 1
        key = (p * m + cells)[keep]
        uniq, inverse = np.unique(key, return_inverse=True)
        counts = np.bincount(inverse.ravel(), weights=found.column(N).values[keep],
                             minlength=len(uniq)).astype(np.int64)  # fmt: skip
        return hexbin_parts(layer, xc, yc, grid, uniq // m, uniq % m, counts,
                            len(self.grid.panels), no_members(len(uniq)))  # fmt: skip

    def contour(self) -> list[Part]:
        layer, whole = self.layer, self.whole
        assert layer.x is not None
        assert layer.y is not None
        x, y = layer.x, layer.y
        xs, ys = self.scales.get("x", ""), self.scales.get("y", "")
        cols = []
        for name, scale in ((x, xs), (y, ys)):
            kind = whole.kind(name)
            if kind == "category":
                raise ValueError(f"contour(): x and y must be numbers or times; {name!r} "
                                 "holds categories")  # fmt: skip
            cols.append(Column(name, kind, self._span(name, scale), scale=scale))
        xc, yc = cols
        color = self._color()
        groups = self._by(color)
        bins = Bins2.over(xc.values, yc.values, layer.stat_args["gridsize"])
        last = float(bins.size - 1)
        bx = ((self._value(x, xs) - bins.x0) / bins.wx).floor().clip(0, last)
        by = ((self._value(y, ys) - bins.y0) / bins.wy).floor().clip(0, last)
        ok = self._ok(x, xs) & self._ok(y, ys)
        found = self._read(lambda q: q.filter(ok).with_columns(bx.alias(X), by.alias(Y))
                           .group_by(*groups, X, Y).agg(_len()))  # fmt: skip
        p = self._panels(found)
        keep = p >= 0
        labels = np.array(color.levels, dtype=object) if color is not None and color.levels \
            else np.array([""], dtype=object)  # fmt: skip
        binned = Binned(p[keep], self._color_codes(color, found)[keep],
                        found.column(X).values[keep].astype(np.int64),
                        found.column(Y).values[keep].astype(np.int64),
                        found.column(N).values[keep].astype(np.float64))  # fmt: skip
        return contour_parts(layer, xc, yc, color, labels, bins, binned)

    def box(self) -> list[Part]:
        import narwhals as nw

        c = nw.col
        args = self.layer.stat_args
        g, groups, ok, v = self._positions()
        whis = float(args["whis"])

        def quartile(f: float) -> Any:
            return c(VALUE).quantile(f, interpolation="linear").over(*groups)

        iqr = c(Q3) - c(Q1)
        inside = (c(VALUE) >= c(Q1) - whis * iqr) & (c(VALUE) <= c(Q3) + whis * iqr)

        def marked(q: Any) -> Any:
            return (q.filter(ok).select(*groups, v.alias(VALUE))
                    .with_columns(quartile(0.25).alias(Q1), quartile(0.75).alias(Q3))
                    .with_columns(inside.alias(INSIDE)))  # fmt: skip

        found = self._read(lambda q: marked(q).group_by(*groups).agg(
            _len(), c(Q1).min().alias(Q1), c(Q3).min().alias(Q3),
            c(VALUE).quantile(0.5, interpolation="linear").alias(MED),
            nw.when(c(INSIDE)).then(c(VALUE)).min().alias(LO),
            nw.when(c(INSIDE)).then(c(VALUE)).max().alias(HI)))  # fmt: skip
        keys, at = self._keys(g, found)
        q1, med, q3, lo, hi = (found.column(k).values[at] for k in (Q1, MED, Q3, LO, HI))
        tips = list(dict.fromkeys(n for n in self.layer.tooltip if n not in groups))
        og, ov = np.zeros(0, dtype=np.int64), np.zeros(0)
        user: dict[str, np.ndarray] = {n: np.zeros(0) for n in self.layer.tooltip}
        if args["outliers"]:
            beyond = self._read(lambda q: q.filter(ok).select(*groups, v.alias(VALUE), *tips)
                                .with_columns(quartile(0.25).alias(Q1),
                                              quartile(0.75).alias(Q3))
                                .filter(~inside).select(*groups, VALUE, *tips))  # fmt: skip
            og = self._group_of(keys, g, beyond)
            values = beyond.column(VALUE).values
            shown = np.flatnonzero(og >= 0)
            shown = shown[np.lexsort((values[shown], og[shown]))]  # by group, then value
            og, ov = og[shown], values[shown]
            user = {n: beyond.raw(n)[shown] for n in self.layer.tooltip}
        return box_parts(keys, q1, med, q3, np.nan_to_num(lo, nan=np.inf),
                         np.nan_to_num(hi, nan=-np.inf), (og, ov, user),
                         no_members(len(keys.guniq)), no_members(len(og)))  # fmt: skip

    def violin(self) -> list[Part]:
        import narwhals as nw

        c = nw.col
        args = self.layer.stat_args
        g, groups, ok, v = self._positions()
        found = self._read(lambda q: q.filter(ok).select(*groups, v.alias(VALUE))
                           .group_by(*groups).agg(
            _len(), c(VALUE).std(ddof=1).alias(SD), c(VALUE).min().alias(LO),
            c(VALUE).max().alias(HI),
            *(c(VALUE).quantile(f, interpolation="linear").alias(name)
              for f, name in ((0.25, Q1), (0.5, MED), (0.75, Q3)))))  # fmt: skip
        keys, at = self._keys(g, found)
        q1, med, q3 = (found.column(k).values[at] for k in (Q1, MED, Q3))
        n, sd, lo, hi = (found.column(k).values[at] for k in (N, SD, LO, HI))
        adjust, cut, gridsize = (float(args["bw_adjust"]), float(args["cut"]),
                                 int(args["gridsize"]))  # fmt: skip
        bws = _bandwidths(n, sd, lo, hi, adjust)
        bins = self._fine_bins(groups, ok, v, adjust)
        of = _Slices(self._group_of(keys, g, bins), len(keys.guniq))
        curves = []
        for k in np.flatnonzero(bws > 0):
            grid = np.linspace(lo[k] - cut * bws[k], hi[k] + cut * bws[k], gridsize)
            mine = of[int(k)]
            centres, weights = bins.column(MEAN).values[mine], bins.column(N).values[mine]
            curves.append((int(k), grid, _kde_binned(centres, weights, grid, bws[k], n[k])))
        return violin_parts(keys, q1, med, q3, curves, no_members(len(keys.guniq)))

    def density(self) -> list[Part]:
        layer, whole = self.layer, self.whole
        assert layer.x is not None
        x, args = layer.x, layer.stat_args
        kind = whole.kind(x)
        if kind == "category":
            raise ValueError(f"density(): x must be numbers or times; {x!r} holds categories")
        scale = self.scales.get("x", "")
        color = self._color()
        groups = self._by(color)
        adjust = float(args["bw_adjust"])
        bins = self._fine_bins(groups, self._ok(x, scale), self._value(x, scale), adjust,
                               totals=True)  # fmt: skip
        p = self._panels(bins)
        cc = self._color_codes(color, bins)
        nc = max(len(color.levels), 1) if color is not None else 1
        gkey = np.where(p >= 0, p * nc + cc, -1)
        guniq, of = _grouped(gkey)
        first = of.first()  # each group's first bin: its totals
        n, sd, lo, hi = (bins.column(k).values[first] for k in (N + "_all", SD, LO, HI))
        bws = _bandwidths(n, sd, lo, hi, adjust)
        curves = []
        at = 0
        for g, xs in density_grids(bws, lo, hi, float(args["cut"]), int(args["gridsize"])):
            mine = of[g]
            centres, weights = bins.column(MEAN).values[mine], bins.column(N).values[mine]
            curves.append((g, xs, _kde_binned(centres, weights, xs, bws[g], n[g])))
            at += len(xs)
        col = Column(x, kind, np.zeros(0), scale=scale)
        return density_parts(layer, col, color, guniq, curves, no_members(at))

    def smooth(self) -> list[Part]:
        import narwhals as nw

        c = nw.col
        layer, whole = self.layer, self.whole
        assert layer.x is not None
        assert layer.y is not None
        args = layer.stat_args
        for name in (layer.x, layer.y):
            if whole.kind(name) == "category":
                raise ValueError(
                    f"smooth(): x and y must be numbers or times; {name!r} holds categories"
                )
        xscale, yscale = self.scales.get("x", ""), self.scales.get("y", "")
        color = self._color()
        groups = self._by(color)
        ok = self._ok(layer.x, xscale) & self._ok(layer.y, yscale)
        xc = Column(layer.x, whole.kind(layer.x), np.zeros(0), scale=xscale)
        yc = Column(layer.y, "number", np.zeros(0), scale=yscale)
        if args["method"] == "loess":
            return self._loess(xc, yc, color, groups, ok)
        dx, dy = c(X) - c(X).mean().over(*groups), c(Y) - c(Y).mean().over(*groups)
        xv, yv = self._value(layer.x, xscale), self._value(layer.y, yscale)
        found = self._read(lambda q: q.filter(ok).select(*groups, xv.alias(X), yv.alias(Y))
                           .with_columns(dx.alias(DX), dy.alias(DY)).group_by(*groups).agg(
            _len(), c(X).mean().alias(XBAR), c(Y).mean().alias(YBAR),
            (c(DX) * c(DX)).sum().alias(SXX), (c(DX) * c(DY)).sum().alias(SXY),
            (c(DY) * c(DY)).sum().alias(SYY), c(X).min().alias(XLO),
            c(X).max().alias(XHI)))  # fmt: skip
        p = self._panels(found)
        cc = self._color_codes(color, found)
        nc = max(len(color.levels), 1) if color is not None else 1
        gkey = np.where(p >= 0, p * nc + cc, -1)
        order = np.argsort(gkey, kind="stable")
        order = order[gkey[order] >= 0]
        n, xbar, ybar, sxx, sxy, syy, lo, hi = (
            found.column(k).values[order] for k in (N, XBAR, YBAR, SXX, SXY, SYY, XLO, XHI)
        )
        full = (float(lo.min()), float(hi.max())) if args["fullrange"] and len(lo) else None
        fits = []
        for k in range(len(order)):
            if not hi[k] > lo[k]:  # fewer than two distinct x
                continue
            grid = np.linspace(*(full or (lo[k], hi[k])), int(args["n"]))
            fit, se, df = linear_fit(n[k], xbar[k], ybar[k], sxx[k], sxy[k], syy[k], grid)
            fits.append(Fit(int(gkey[order[k]]), grid, fit, se, df))
        return smooth_parts(layer, xc, yc, color, fits, no_members(len(fits) * int(args["n"])))

    def _loess(self, xc: Column, yc: Column, color: Column | None, groups: list[str],
               ok: Any) -> list[Part]:  # fmt: skip
        """Loess fits from each group's values in fine bins of x (``stats.loess_binned``)."""
        import narwhals as nw

        c = nw.col
        layer = self.layer
        args = layer.stat_args
        xv, yv = self._value(xc.name, xc.scale), self._value(yc.name, yc.scale)
        bin_of = ((c(X) - c(XLO)) / (c(XHI) - c(XLO)) * LOESS_BINS).floor()
        found = self._read(lambda q: q.filter(ok).select(*groups, xv.alias(X), yv.alias(Y))
                           .with_columns(c(X).min().over(*groups).alias(XLO),
                                         c(X).max().over(*groups).alias(XHI),
                                         c(Y).mean().over(*groups).alias(YBAR))
                           .filter(c(XHI) > c(XLO))
                           .with_columns(bin_of.clip(0, LOESS_BINS - 1).alias(BIN),
                                         (c(Y) - c(YBAR)).alias(DY))
                           .group_by(*groups, BIN).agg(
            _len(), c(X).mean().alias(XBAR), c(DY).sum().alias(SXY),
            (c(DY) * c(DY)).sum().alias(SYY), c(XLO).min().alias(XLO),
            c(XHI).min().alias(XHI), c(YBAR).min().alias(YBAR)))  # fmt: skip
        p = self._panels(found)
        cc = self._color_codes(color, found)
        nc = max(len(color.levels), 1) if color is not None else 1
        gkey = np.where(p >= 0, p * nc + cc, -1)
        guniq, of = _grouped(gkey, found.column(XBAR).values)
        rows = np.flatnonzero(gkey >= 0)
        lo, hi = found.column(XLO).values, found.column(XHI).values
        full = (float(lo[rows].min()), float(hi[rows].max())) \
            if args["fullrange"] and len(rows) else None  # fmt: skip
        fits = []
        for g in range(len(guniq)):
            mine = of[g]  # (by x)
            first = mine[0]
            grid = np.linspace(*(full or (lo[first], hi[first])), int(args["n"]))
            n, xbar, sy, syy = (found.column(k).values[mine] for k in (N, XBAR, SXY, SYY))
            fit, se, df = loess_binned(xbar, n, sy, syy, grid, float(args["span"]))
            fits.append(Fit(int(guniq[g]), grid, fit + found.column(YBAR).values[first], se,
                            df))  # fmt: skip
        return smooth_parts(layer, xc, yc, color, fits, no_members(len(fits) * int(args["n"])))

    def errorbar(self) -> list[Part]:
        import narwhals as nw

        c = nw.col
        g, groups, ok, v = self._positions()
        found = self._read(lambda q: q.filter(ok).select(*groups, v.alias(VALUE))
                           .group_by(*groups).agg(
            _len(), c(VALUE).mean().alias(MEAN), c(VALUE).std(ddof=1).alias(SD),
            c(VALUE).min().alias(LO), c(VALUE).max().alias(HI)))  # fmt: skip
        keys, at = self._keys(g, found)
        mean, sd, lo, hi = (found.column(k).values[at] for k in (MEAN, SD, LO, HI))
        return errorbar_parts(keys, mean, sd, lo, hi, no_members(len(keys.guniq)))

    def barstat(self) -> list[Part]:
        import narwhals as nw

        c = nw.col
        stat = self.layer.stat_args["stat"]
        if stat == "count":
            g, groups, ok = self._counted()
            found = self._read(lambda q: q.filter(ok).group_by(*groups).agg(_len()))
            keys, _ = self._keys(g, found)
            return barstat_parts(keys, keys.counts.astype(np.float64),
                                 no_members(len(keys.guniq)))  # fmt: skip
        g, groups, ok, v = self._positions()
        summary = {"sum": c(VALUE).sum(), "mean": c(VALUE).mean(),
                   "median": c(VALUE).quantile(0.5, interpolation="linear")}[stat]  # fmt: skip
        found = self._read(lambda q: q.filter(ok).select(*groups, v.alias(VALUE))
                           .group_by(*groups).agg(_len(), summary.alias(MEAN)))  # fmt: skip
        keys, at = self._keys(g, found)
        return barstat_parts(keys, found.column(MEAN).values[at], no_members(len(keys.guniq)))

    def ecdf(self) -> list[Part]:
        """The rows counted in ``ECDF_BINS`` bins over x's range (every panel's), each
        group's steps at the ends of its bins."""
        layer, whole = self.layer, self.whole
        assert layer.x is not None
        x = layer.x
        kind = whole.kind(x)
        if kind == "category":
            raise ValueError(f"ecdf(): x must be numbers or times; {x!r} holds categories")
        scale = self.scales.get("x", "")
        col = Column(x, kind, np.zeros(0), scale=scale)
        color = self._color()
        groups = self._by(color)
        span = self._span(x, scale)
        lo, hi = (float(span[0]), float(span[-1])) if len(span) else (0.0, 1.0)
        width = (hi - lo) / ECDF_BINS if hi > lo else 1.0
        v = self._value(x, scale)
        bin_of = ((v - lo) / width).floor().clip(0, ECDF_BINS - 1)
        ok = self._ok(x, scale)
        found = self._read(lambda q: q.filter(ok).with_columns(bin_of.alias(BIN))
                           .group_by(*groups, BIN).agg(_len()))  # fmt: skip
        p = self._panels(found)
        cc = self._color_codes(color, found)
        b = np.nan_to_num(found.column(BIN).values, nan=-1).astype(np.int64)
        keep = (p >= 0) & (b >= 0)
        nc = max(len(color.levels), 1) if color is not None else 1
        group = (p * nc + cc)[keep]
        order = np.lexsort((b[keep], group))
        group, b, n = group[order], b[keep][order], found.column(N).values[keep][order]
        first = np.r_[True, group[1:] != group[:-1]]
        starts = np.flatnonzero(first)
        size = np.diff(np.r_[starts, len(group)])
        cum = np.cumsum(n)
        below = cum - np.repeat(np.r_[0.0, cum][starts], size)
        total = np.repeat(below[np.r_[starts[1:] - 1, len(group) - 1]] if len(group) else
                          np.zeros(0), size)  # fmt: skip
        edge_lo = lo + b * width
        edge_hi = np.where(b == ECDF_BINS - 1, hi, lo + (b + 1) * width)
        labels, _ = _color_codes(color, np.zeros(0, dtype=np.int64))
        steps = Steps(group // nc, group % nc, edge_hi, below.astype(np.float64),
                      total.astype(np.float64), edge_lo, edge_hi, b < ECDF_BINS - 1)  # fmt: skip
        return ecdf_parts(layer, col, color, labels, steps, no_members(len(group)))

    def _counted(self) -> tuple[_Shape, list[str], Any]:
        """A count's positions: their shape (the values: a 1 a row), the columns grouped
        by and the rows counted."""
        layer, whole = self.layer, self.whole
        horizontal = layer.x is None
        pos = layer.y if horizontal else layer.x
        assert pos is not None
        scale = self.scales.get("y" if horizontal else "x", "")
        kind = whole.kind(pos)
        levels = whole.levels(pos) if kind == "category" else ()
        color = self._color()
        shape = _Shape(horizontal, Column(pos, kind, np.zeros(0), levels, scale=scale),
                       Column(COUNT, "number", np.zeros(0)), color)  # fmt: skip
        return shape, self._by(color, pos), self._ok(pos, scale)

    # ---- groups --------------------------------------------------------------------------

    def _color(self) -> Column | None:
        """The category column the summary is split by (a colour), as ``stats._color``."""
        layer, whole = self.layer, self.whole
        if layer.color is None or layer.color not in whole:
            return None
        if whole.named_kind(layer.color) != "category":
            raise ValueError(
                f"{_called(layer)} with color={layer.color!r}: a summary is split by a "
                f"category column, and this one holds {whole.named_kind(layer.color)}s "
                "(as_category() reads it as categories)"
            )
        return Column(layer.color, "category", np.zeros(0, dtype=object),
                      whole.levels(layer.color))  # fmt: skip

    def _by(self, color: Column | None, *more: str) -> list[str]:
        """The columns a query groups by: the facets', more, and the colour's."""
        extra = [] if color is None else [color.name]
        return list(dict.fromkeys([*self.grid.columns, *more, *extra]))

    def _positions(self) -> tuple[_Shape, list[str], Any, Any]:
        """A box's, a violin's or an error bar's positions and values: their shape, the
        columns grouped by, the rows summarised and their values (axis units)."""
        layer, whole = self.layer, self.whole
        assert layer.x is not None
        assert layer.y is not None
        horizontal = whole.kind(layer.y) == "category" and whole.kind(layer.x) != "category"
        pos, val = (layer.y, layer.x) if horizontal else (layer.x, layer.y)
        pos_scale = self.scales.get("y" if horizontal else "x", "")
        val_scale = self.scales.get("x" if horizontal else "y", "")
        if whole.kind(val) != "number":
            raise ValueError(
                f"{layer.mark}(): the values must be numbers; {val!r} holds "
                f"{whole.kind(val)}s (one of x and y gives the positions, the other the "
                "numbers)"
            )
        color = self._color()
        kind = whole.kind(pos)
        levels = whole.levels(pos) if kind == "category" else ()
        shape = _Shape(horizontal, Column(pos, kind, np.zeros(0), levels, scale=pos_scale),
                       Column(val, "number", np.zeros(0), scale=val_scale), color)  # fmt: skip
        ok = self._ok(val, val_scale)
        if kind != "category":
            ok = ok & self._ok(pos, pos_scale)
        return shape, self._by(color, pos), ok, self._value(val, val_scale)

    def _keys(self, shape: _Shape, found: Table) -> tuple[Keys, np.ndarray]:
        """The groups of a query's rows (one each), and the rows in the groups' order."""
        gkey, puniq = self._group_keys(shape, found)
        order = np.argsort(gkey, kind="stable")
        order = order[gkey[order] >= 0]
        labels, _ = _color_codes(shape.color, np.zeros(0, dtype=np.int64))
        counts = found.column(N).values[order].astype(np.int64)
        keys = Keys(self.layer, shape.horizontal, shape.pos, shape.val, shape.color, puniq,
                    labels, gkey[order], counts)  # fmt: skip
        shape.puniq = puniq
        return keys, order

    def _group_of(self, keys: Keys, shape: _Shape, found: Table) -> np.ndarray:
        """The group (an index in ``keys``) of each of a query's rows (−1: none)."""
        gkey, _ = self._group_keys(shape, found)
        at = np.clip(np.searchsorted(keys.guniq, gkey), 0, max(len(keys.guniq) - 1, 0))
        if not len(keys.guniq):
            return np.full(len(gkey), -1)
        return np.where((gkey >= 0) & (keys.guniq[at] == gkey), at, -1)

    def _group_keys(self, shape: _Shape, found: Table) -> tuple[np.ndarray, np.ndarray]:
        """Each row's ``(panel * positions + position) * colours + colour`` (−1: none),
        and the positions."""
        p = self._panels(found)
        pos = shape.pos
        if pos.kind == "category":
            puniq = np.array(pos.levels, dtype=object)
            pi = found.column(pos.name).level_codes()
        else:
            values = found.column(pos.name).values
            if pos.scale:
                values = forward(pos.scale, values)
            if shape.puniq is not None:  # the groups' positions: a row's among them
                puniq = shape.puniq
                pi = np.full(len(values), -1, dtype=np.int64)
                if len(puniq):
                    at = np.clip(np.searchsorted(puniq, values), 0, len(puniq) - 1)
                    pi = np.where(puniq[at] == values, at, -1)
            else:
                puniq, pi = _codes(values)
        cc = self._color_codes(shape.color, found)
        npos = max(len(puniq), 1)
        nc = max(len(shape.color.levels), 1) if shape.color is not None else 1
        gkey = (p * npos + pi) * nc + cc
        return np.where((p >= 0) & (pi >= 0), gkey, -1), puniq

    def _panels(self, found: Table) -> np.ndarray:
        at = self.grid.assign(found)
        assert at is not None  # (the queries group by the facet columns)
        return at

    def _color_codes(self, color: Column | None, found: Table) -> np.ndarray:
        if color is None or not color.levels:
            return np.zeros(found.n, dtype=np.int64)
        return np.maximum(found.named(color.name).level_codes(), 0)

    # ---- queries -------------------------------------------------------------------------

    def _read(self, query: Callable[[Any], Any]) -> Table:
        """A query of the lazy table, read (a table in memory, its categories with the
        whole table's levels)."""
        import narwhals as nw

        try:
            frame = query(self.whole.lazy).collect()
        except Exception as e:  # the backend lacks an operation: from the rows instead
            raise _Unable from e
        out = Table(nw.to_native(frame))
        out.whole = self.whole
        return out

    def _span(self, name: str, scale: str) -> np.ndarray:
        """The finite range of a column (on a transformed axis: of its values on the scale,
        in its units), or none."""
        from anytrellis.query import span

        whole = self.whole
        found = whole.memo(("span", name, scale), lambda: span(whole, name, scale))
        if found is None:
            return np.zeros(0)
        return forward(scale, np.array(found)) if scale else np.array(found)

    def _value(self, name: str, scale: str) -> Any:
        """A number or time column as numbers on its axis (``_value_expr``)."""
        return _value_expr(self.whole, name, scale, self.layer.mark)

    def _test_value(self, test: Range) -> Any:
        """The value a test of a summary row tests, of each row: a column's, or its
        hexagon's code."""
        if isinstance(test, HexCells):
            assert test.grid is not None
            return test.grid.code_expr(self._value(*test.x), self._value(*test.y))
        return self._value(test.name, test.scale)

    def _ok(self, name: str, scale: str) -> Any:
        """Rows with a value drawn: finite, and on a transformed axis's scale."""
        import narwhals as nw

        if self.whole.kind(name) == "category":
            return always(name)
        if scale and self.whole.kind(name) != "number":
            raise ValueError(f"a {scale} scale needs numbers; {name!r} holds "
                             f"{self.whole.kind(name)}s")  # fmt: skip
        ok = _finite(self.whole, name)
        domain = on_scale_expr(scale, nw.col(name)) if scale else None
        return ok if domain is None else ok & domain

    def _fine_bins(self, groups: list[str], ok: Any, v: Any, adjust: float,
                   totals: bool = False) -> Table:  # fmt: skip
        """Each group's values in fine bins, a ``1 / FINE`` of its bandwidth wide: their
        count and mean (``totals``: and each group's count, sd, lowest and highest)."""
        import narwhals as nw

        c = nw.col
        span = c(HI) - c(LO)
        bw = adjust * c(SD) * c(N) ** -0.2
        width = nw.max_horizontal(nw.min_horizontal(bw / FINE, span / 64), span / 8192)
        bin_of = ((c(VALUE) - c(LO)) / width).floor()
        extra = [c(N).min().alias(N + "_all"), c(SD).min().alias(SD), c(LO).min().alias(LO),
                 c(HI).min().alias(HI)] if totals else []  # fmt: skip
        return self._read(lambda q: q.filter(ok).select(*groups, v.alias(VALUE))
                          .with_columns(c(VALUE).min().over(*groups).alias(LO),
                                        c(VALUE).max().over(*groups).alias(HI),
                                        c(VALUE).std(ddof=1).over(*groups).alias(SD),
                                        c(VALUE).count().over(*groups).alias(N))
                          .filter((c(N) >= 2) & (c(HI) > c(LO)) & (c(SD) > 0))
                          .with_columns(bin_of.alias(BIN))
                          .group_by(*groups, BIN)
                          .agg(c(VALUE).count().alias(N), c(VALUE).mean().alias(MEAN),
                               *extra))  # fmt: skip


@dataclass
class _Shape:
    """A box's, a violin's or an error bar's orientation, positions, values and colour."""

    horizontal: bool
    pos: Column
    val: Column
    color: Column | None
    puniq: np.ndarray | None = None
    """The groups' positions, once known."""


class _Slices:
    """Rows by group: ``of[g]``, group ``g``'s (−1: none), in order (or ``within``'s)."""

    def __init__(self, group: np.ndarray, groups: int, within: np.ndarray | None = None) -> None:
        keys = (group,) if within is None else (within, group)
        order = np.lexsort(keys)
        order = order[group[order] >= 0]
        self.order = order
        self.starts = np.searchsorted(group[order], np.arange(groups + 1))

    def __getitem__(self, g: int) -> np.ndarray:
        return self.order[self.starts[g] : self.starts[g + 1]]

    def first(self) -> np.ndarray:
        return self.order[self.starts[:-1]]


def _grouped(key: np.ndarray, within: np.ndarray | None = None) -> tuple[np.ndarray, _Slices]:
    """The distinct keys (−1: none) and their rows."""
    guniq, inverse = np.unique(key[key >= 0], return_inverse=True)
    group = np.full(len(key), -1, dtype=np.int64)
    group[key >= 0] = inverse.ravel()
    return guniq, _Slices(group, len(guniq), within)


def _len() -> Any:
    import narwhals as nw

    return nw.len().alias(N)


def _bandwidths(n: np.ndarray, sd: np.ndarray, lo: np.ndarray, hi: np.ndarray,
                adjust: float) -> np.ndarray:  # fmt: skip
    """Scott's rule times ``adjust`` (0: fewer than two values, or all the same)."""
    with np.errstate(invalid="ignore", divide="ignore"):
        bw = adjust * sd * np.asarray(n, dtype=np.float64) ** -0.2
    ok = (n >= 2) & (hi > lo) & np.isfinite(bw) & (bw > 0)
    return np.where(ok, bw, 0.0)


# ---- selecting -------------------------------------------------------------------------


def selected(whole: Table, wheres: list[Where], panels: Callable[[list[int]], Any]) -> Any:
    """A condition of the rows that summary rows stand for (``wheres``: those selected),
    each panel's (``panels``: the condition of a panel's rows): the ranges of touching
    bins or curve pieces joined, so a brush over many asks a few tests."""
    from anytrellis.query import never

    terms: dict[tuple[Any, ...], list[tuple[float, float, bool]]] = {}
    for w in wheres:
        tests = list(w.tests)
        end = tests[-1] if tests else None
        last = end if isinstance(end, Range) else None  # its ranges joined, where they touch
        if last is not None:
            tests.pop()
        for r in range(len(w.panel)):
            color = None if w.color is None else (w.color.name, w.color.labels[r])
            head = (int(w.panel[r]), w.finite, color, *(_test_key(t, r) for t in tests))
            if last is None:
                terms.setdefault(head, [])
                continue
            if isinstance(last, HexCells):  # hexagons: their codes, tested at once
                head = (*head, ("hex", last.grid, last.x, last.y))
                terms.setdefault(head, []).append((float(last.lo[r]), float(last.lo[r]), False))
                continue
            head = (*head, ("range", last.name, last.kind, last.scale))
            is_open = bool(last.open[r]) if last.open is not None else False
            terms.setdefault(head, []).append((float(last.lo[r]), float(last.hi[r]), is_open))
    by_panel: dict[int, list[Any]] = {}  # a panel's tests (None: all its rows)
    for head, ranges in terms.items():
        panel, finite, color, *keys = head
        cond = None
        for name, scale in finite:
            cond = _and(cond, _drawn(whole, name, scale))
        if color is not None:
            cond = _and(cond, among_labels(whole, color[0], [color[1]]))
        joined = keys.pop() if keys and keys[-1][0] in ("range", "hex") else None
        for key in keys:
            cond = _and(cond, _test(whole, key))
        if joined is not None and joined[0] == "hex":
            _, grid, (xn, xs), (yn, ys) = joined
            code = grid.code_expr(_value_expr(whole, xn, xs), _value_expr(whole, yn, ys))
            cond = _and(cond, code.is_in(sorted({float(lo) for lo, _, _ in ranges})))
        elif joined is not None:
            _, name, kind, scale = joined
            either = None
            for lo, hi, is_open in _joined(ranges):
                either = _or(either, _range(whole, name, kind, scale, lo, hi, is_open))
            cond = _and(cond, either)
        by_panel.setdefault(panel, []).append(cond)
    out = None
    for panel, conds in sorted(by_panel.items()):
        either = None
        if all(cond is not None for cond in conds):
            for cond in conds:
                either = _or(either, cond)
        out = _or(out, _and(panels([panel]), either))
    return never(whole.names[0]) if out is None else out


def _test_key(test: Range | Labels, r: int) -> tuple[Any, ...]:
    if isinstance(test, Labels):
        return ("labels", test.name, test.labels[r])
    is_open = bool(test.open[r]) if test.open is not None else False
    return ("value", test.name, test.kind, test.scale, float(test.lo[r]), float(test.hi[r]),
            is_open)  # fmt: skip


def _test(whole: Table, key: tuple[Any, ...]) -> Any:
    if key[0] == "labels":
        return among_labels(whole, key[1], [key[2]])
    _, name, kind, scale, lo, hi, is_open = key
    return _range(whole, name, kind, scale, lo, hi, is_open)


def _range(whole: Table, name: str, kind: str, scale: str, lo: float, hi: float,
           is_open: bool) -> Any:  # fmt: skip
    """Values from ``lo`` to ``hi`` (axis units); ``lo == hi``: that value (as read: within
    a hair of it)."""
    if lo == hi:
        hair = 1e-3 if kind == "time" else 1e-10 if scale else 1e-12 * max(abs(lo), 1e-300)
        lo, hi, is_open = lo - hair, hi + hair, False
    return within(whole, name, lo, hi, kind, open_hi=is_open, scale=scale)


def _drawn(whole: Table, name: str, scale: str) -> Any:
    import narwhals as nw

    ok = _finite(whole, name)
    domain = on_scale_expr(scale, nw.col(name)) if scale else None
    return ok if domain is None else ok & domain


def _joined(ranges: list[tuple[float, float, bool]]) -> list[tuple[float, float, bool]]:
    """Ranges that touch or overlap, joined."""
    out: list[tuple[float, float, bool]] = []
    for lo, hi, is_open in sorted(ranges):
        if out and lo <= out[-1][1]:
            a, b, was_open = out[-1]
            if hi > b or (hi == b and not is_open):
                out[-1] = (a, hi, is_open)
            else:
                out[-1] = (a, b, was_open)
            continue
        out.append((lo, hi, is_open))
    return out


def _and(a: Any, b: Any) -> Any:
    return b if a is None else a if b is None else a & b


def _or(a: Any, b: Any) -> Any:
    return b if a is None else a if b is None else a | b


# ---- linked plots ------------------------------------------------------------------------


def counts(where: Where, rows: Table, panel_of: np.ndarray) -> np.ndarray:
    """How many of ``rows`` (in panels ``panel_of``; rows read, of the plot's data) each
    summary row stands for: the share of a bin, the group of a box, the stretch of a curve
    another plot's selection holds."""
    n = len(where.panel)
    if not n or not rows.n:
        return np.zeros(n, dtype=np.int64)
    ok = panel_of >= 0
    for name, scale in where.finite:
        ok &= np.isfinite(_axis_values(rows, name, scale))
    tests, span = _span_of(where)
    value = None if span is None else _axis_values(rows, span.name, span.scale)
    return _counted(where, tests, span, panel_of, ok, lambda name: _labels(rows, name),
                    lambda _, t: _test_values(rows, t), value)  # fmt: skip


def linked_counts(part: Part, whole: Table, grid: Grid, keep: Any) -> np.ndarray | None:
    """How many rows of the plot's lazy table that ``keep`` holds (a filter: the rows of
    the keys another plot of a link selects) each of a summary's rows stands for, counted
    by the database. The rows are grouped by what the summary rows test (panel, colour,
    labels, values), and by a bucket of the value whose range they cover: a histogram's
    bins themselves (the counts are exact), or buckets narrower than any range, each with
    its least and greatest value (every range holding a row is found). None: the backend
    can't run the query (the caller reads the rows)."""
    import narwhals as nw

    where = part.where
    assert where is not None
    n = len(where.panel)
    if not n:
        return np.zeros(0, dtype=np.int64)
    ask = _Ask(part.layer, whole, grid, {})
    tests, span = _span_of(where)
    try:
        ok = keep
        for name, scale in where.finite:
            ok = ok & ask._ok(name, scale)
        names: list[str] = [*grid.columns]
        if where.color is not None:
            names.append(where.color.name)
        values: dict[int, str] = {}
        extra: list[Any] = []
        for i, t in enumerate(tests):
            if isinstance(t, Labels):
                names.append(t.name)
                continue
            v = ask._test_value(t)
            alias = f"{VALUE}{i}"
            values[i] = alias
            extra.append(v.alias(alias))
            chosen = np.unique(t.lo)
            if len(chosen) <= _AMONG:  # the values of the summary rows only (outliers)
                ok = ok & v.is_in(chosen.tolist())
        groups = [*dict.fromkeys(n for n in names if n in whole), *values.values()]
        aggs = [_len()]
        mids: np.ndarray | None = None
        if span is not None:
            v = ask._value(span.name, span.scale)
            bucket, mids, lo, hi = _buckets(span, v)
            if np.isfinite(lo):
                ok = ok & (v >= lo)
            if np.isfinite(hi):
                ok = ok & (v <= hi)
            extra += [v.alias(VALUE), bucket.alias(BIN)]
            groups.append(BIN)
            if mids is None:  # fine buckets: where in them the rows are
                c = nw.col(VALUE)
                aggs += [c.min().alias(LO), c.max().alias(HI)]
        found = ask._read(lambda q: q.filter(ok).with_columns(*extra).group_by(*groups)
                          .agg(*aggs))  # fmt: skip
    except _Unable:
        return None
    if not found.n:
        return np.zeros(n, dtype=np.int64)
    count = found.column(N).values.astype(np.int64)
    pick = np.arange(found.n)
    weights = count
    value = None
    if span is not None and mids is not None:  # a bin: its middle stands for its rows
        value = mids[found.column(BIN).values.astype(np.int64)]
    elif span is not None:  # its least value and its greatest, the rows split between them
        pick = np.concatenate([pick, pick])
        value = np.concatenate([found.column(LO).values, found.column(HI).values])
        weights = np.concatenate([np.where(count > 1, count - 1, count),
                                  (count > 1).astype(np.int64)])  # fmt: skip
    panel_of = grid.assign(found)
    assert panel_of is not None
    return _counted(where, tests, span, panel_of[pick], panel_of[pick] >= 0,
                    lambda name: _labels(found, name)[pick],
                    lambda i, _: found.column(values[i]).values.astype(np.float64)[pick],
                    value, weights)  # fmt: skip


def saved_members(part: Part, whole: Table, grid: Grid, on: tuple[str, ...],
                  rows: bool) -> tuple[Table, Members] | None:  # fmt: skip
    """The values of the ``on`` columns of the rows each of a summary's rows stands for,
    found by the database: a saved page's link (``linking.saved_links``) keys them as a
    summary's members in memory are keyed. The rows are grouped by what the summary rows
    test (as ``linked_counts``), by their value in the range each covers (a histogram's
    bin, else the value itself) and by ``on``. ``rows``: each value as often as its rows
    (a histogram's bar fills to the share of its rows chosen), else once. Returns the
    groups read (a table with the ``on`` columns) and the members, rows of it; None: the
    backend can't run the query."""
    import narwhals as nw

    where = part.where
    assert where is not None
    n = len(where.panel)
    ask = _Ask(part.layer, whole, grid, {})
    tests, span = _span_of(where)
    try:
        ok = nw.lit(True)
        for name, scale in where.finite:
            ok = ok & ask._ok(name, scale)
        names: list[str] = [*grid.columns]
        if where.color is not None:
            names.append(where.color.name)
        values: dict[int, str] = {}
        extra: list[Any] = []
        for i, t in enumerate(tests):
            if isinstance(t, Labels):
                names.append(t.name)
                continue
            v = ask._test_value(t)
            alias = f"{VALUE}{i}"
            values[i] = alias
            extra.append(v.alias(alias))
            chosen = np.unique(t.lo)
            if len(chosen) <= _AMONG:  # the values of the summary rows only (outliers)
                ok = ok & v.is_in(chosen.tolist())
        groups = [*dict.fromkeys(n for n in names if n in whole), *values.values()]
        mids: np.ndarray | None = None
        if span is not None:
            v = ask._value(span.name, span.scale)
            bucket, mids, lo, hi = _buckets(span, v)
            if np.isfinite(lo):
                ok = ok & (v >= lo)
            if np.isfinite(hi):
                ok = ok & (v <= hi)
            if mids is not None:  # a histogram's bins: the bin is the value
                extra.append(bucket.alias(BIN))
                groups.append(BIN)
            else:
                extra.append(v.alias(VALUE))
                groups.append(VALUE)
        groups += [name for name in on if name not in groups]
        found = ask._read(lambda q: q.filter(ok).with_columns(*extra).group_by(*groups)
                          .agg(_len()))  # fmt: skip
    except _Unable:
        return None
    if not found.n:
        return found, Members(np.zeros(n + 1, dtype=np.int64), np.zeros(0, dtype=np.int64))
    value = None
    if span is not None:
        value = (found.column(VALUE).values.astype(np.float64) if mids is None
                 else mids[found.column(BIN).values.astype(np.int64)])  # fmt: skip
    # the groups' places (all but ``on``): each found once, its mark given to its groups
    first, inverse = _distinct(found, [g for g in groups if g not in on])
    heads = Table(found.take(first))
    panel_of = grid.assign(heads)
    assert panel_of is not None
    hit = _hits(where, tests, span, panel_of, panel_of >= 0,
                lambda name: _labels(heads, name),
                lambda i, _: heads.column(values[i]).values.astype(np.float64),
                None if value is None else value[first])[inverse]  # fmt: skip
    count = found.column(N).values.astype(np.int64) if rows else np.ones(found.n, np.int64)
    mine = np.flatnonzero(hit >= 0)
    mine = mine[np.argsort(hit[mine], kind="stable")]
    per = np.bincount(hit[mine], weights=count[mine], minlength=n).astype(np.int64)
    return found, Members(np.r_[0, np.cumsum(per)], np.repeat(mine, count[mine]))


def _distinct(rows: Table, names: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """The rows with distinct values of ``names``: the first of each, and each row's place
    among them. Each column's values as small integers (a category's codes, a whole number
    less the least), joined into one number a row, sorted once."""
    code = np.zeros(rows.n, dtype=np.int64)
    span = 1
    for name in names:
        column = rows.column(name)
        if column.kind == "category":
            part = column.level_codes().astype(np.int64) + 1
        else:
            v = np.asarray(column.values, dtype=np.float64)
            finite = np.isfinite(v)
            lo = float(v[finite].min()) if finite.any() else 0.0
            whole = bool(np.all(v[finite] == np.round(v[finite]))) and \
                float(v[finite].max(initial=lo)) - lo < 2**31  # fmt: skip
            if whole:
                part = np.where(finite, v - lo + 1, 0).astype(np.int64)
            else:
                _, part = np.unique(v, return_inverse=True)
                part = part.ravel().astype(np.int64)
        size = int(part.max(initial=0)) + 1
        if span * size >= 2**62:  # too large to join: renumbered first
            _, code = np.unique(code, return_inverse=True)
            code = code.ravel().astype(np.int64)
            span = int(code.max(initial=0)) + 1
        code = code * size + part
        span *= size
    _, first, inverse = np.unique(code, return_index=True, return_inverse=True)
    return first, inverse.ravel()


_AMONG = 1_000
"""Up to this many values tested (a box's outliers): only rows of those values are read."""
_FINE = 1 << 16
"""The most buckets of a value a range of a summary's rows is looked up in."""


def _span_of(where: Where) -> tuple[list[Range | Labels], Range | None]:
    """A summary's tests of one value or label each, and the range of the value each row
    covers (a bin, the stretch of a curve), if any."""
    tests = list(where.tests)
    end = tests[-1] if tests else None
    if isinstance(end, Range) and bool((end.lo != end.hi).any()):
        tests.pop()
        return tests, end
    return tests, None


def _buckets(span: Range, v: Any) -> tuple[Any, np.ndarray | None, float, float]:
    """A bucket of value ``v`` (a query) for each row, the middles of the buckets if each
    lies within one summary row's range (None: finer buckets than any range), and the
    least and greatest value of any range."""
    every = np.unique(np.concatenate([span.lo, span.hi]))
    ends = every[np.isfinite(every)]
    lo, hi = float(ends[0]), float(ends[-1])
    steps = np.diff(ends)
    nb = len(steps)
    if nb == 0:
        return v * 0, None, float(every[0]), float(every[-1])
    if len(ends) < len(every):  # a range without an end (a curve's first or last stretch)
        k = _fine(span, hi - lo)
        return ((v - lo) / (hi - lo) * k).floor().clip(0, k - 1), None, float(every[0]), \
            float(every[-1])  # fmt: skip
    bucket = step_expr(v, ends)  # a histogram's bins, next to each other
    if bucket is None and nb <= _FEW:
        bucket = count_expr(v, ends)
    if bucket is not None:
        return bucket, (ends[:-1] + ends[1:]) / 2, lo, hi
    if np.allclose(steps, steps[0], rtol=1e-9, atol=0):  # many equal bins
        width = float(steps[0])
        bucket = ((v - lo) / width).floor().clip(0, nb - 1)
        return bucket, (ends[:-1] + ends[1:]) / 2, lo, hi
    k = _fine(span, hi - lo)
    return ((v - lo) / (hi - lo) * k).floor().clip(0, k - 1), None, lo, hi


def _fine(span: Range, extent: float) -> int:
    """How many buckets of ``extent`` make each narrower than any range (a quarter of the
    narrowest), up to ``_FINE``."""
    widths = span.hi - span.lo
    widths = widths[np.isfinite(widths) & (widths > 0)]
    if not len(widths):
        return 1
    return int(min(_FINE, max(1, np.ceil(4 * extent / float(widths.min())))))


def _counted(where: Where, tests: list[Range | Labels], span: Range | None,
             panel_of: np.ndarray, ok: np.ndarray, labels: Callable[[str], np.ndarray],
             values: Callable[[int, Range], np.ndarray], value: np.ndarray | None,
             weights: np.ndarray | None = None) -> np.ndarray:  # fmt: skip
    """``counts`` of rows (or of groups of rows, ``weights`` each): their panels, those
    with the values tested (``ok``), their labels and values of each test, and their value
    in the ``span`` (a range per summary row)."""
    n = len(where.panel)
    hit = _hits(where, tests, span, panel_of, ok, labels, values, value)
    keep = hit >= 0
    if weights is None:
        return np.bincount(hit[keep], minlength=n)
    return np.bincount(hit[keep], weights=weights[keep], minlength=n).round().astype(np.int64)


def _hits(where: Where, tests: list[Range | Labels], span: Range | None,
          panel_of: np.ndarray, ok: np.ndarray, labels: Callable[[str], np.ndarray],
          values: Callable[[int, Range], np.ndarray],
          value: np.ndarray | None) -> np.ndarray:  # fmt: skip
    """The summary row each row (or group of rows) is one of, or -1: none (``_counted``)."""
    n = len(where.panel)
    heads = [(where.panel.astype(str), panel_of.astype(str))]
    if where.color is not None:
        heads.append((where.color.labels.astype(str), labels(where.color.name)))
    for i, t in enumerate(tests):
        if isinstance(t, Labels):
            heads.append((t.labels.astype(str), labels(t.name)))
        else:  # a value: as written to 12 digits (the database's log10 and numpy's alike)
            heads.append((np.char.mod("%.12g", t.lo), np.char.mod("%.12g", values(i, t))))
    head_s, head_r = _head_codes(heads)
    hit = np.full(len(panel_of), -1, dtype=np.int64)
    if span is None or value is None:
        first = np.full(int(max(head_s.max(initial=-1), head_r.max(initial=-1))) + 1, -1,
                        dtype=np.int64)  # fmt: skip
        first[head_s[::-1]] = np.arange(n)[::-1]  # each head's first summary row
        hit = first[head_r]
    else:  # the range holding the value, among those of the row's head
        is_open = span.open if span.open is not None else np.zeros(n, dtype=bool)
        order = np.lexsort((span.lo, head_s))
        hs = head_s[order]
        mine_all = np.flatnonzero(ok)
        mine_all = mine_all[np.argsort(head_r[mine_all], kind="stable")]
        hr = head_r[mine_all]
        heads_r, starts = np.unique(hr, return_index=True)
        ends = np.r_[starts[1:], len(hr)]
        for h, a, b in zip(heads_r.tolist(), starts.tolist(), ends.tolist(), strict=True):
            block = order[np.searchsorted(hs, h, "left") : np.searchsorted(hs, h, "right")]
            if not len(block):
                continue
            mine = mine_all[a:b]
            v = value[mine]
            at = np.clip(np.searchsorted(span.lo[block], v, side="right") - 1, 0, len(block) - 1)
            s = block[at]
            inside = (v >= span.lo[s]) & np.where(is_open[s], v < span.hi[s], v <= span.hi[s])
            hit[mine[inside]] = s[inside]
    hit[~ok] = -1
    return hit


def _value_expr(whole: Table, name: str, scale: str, mark: str = "") -> Any:
    """A number or time column as numbers on its axis: a transformed axis's units, times
    in milliseconds of wall-clock time."""
    import narwhals as nw

    c = nw.col(name)
    if whole.kind(name) == "time":
        dtype = whole.dtype(name)
        if isinstance(dtype, nw.Date):
            c = c.cast(nw.Datetime("us"))
        elif getattr(dtype, "time_zone", None) is not None:
            c = c.dt.replace_time_zone(None)
        epoch = dt.datetime(1970, 1, 1)  # noqa: DTZ001 - wall-clock time
        return (c - nw.lit(epoch)).dt.total_milliseconds().cast(nw.Float64)
    if whole.kind(name) != "number":
        raise ValueError(f"{mark}(): {name!r} holds categories")
    value = c.cast(nw.Float64)
    return expr(scale, value) if scale else value


def _test_values(rows: Table, test: Range) -> np.ndarray:
    """``_Ask._test_value`` of rows read."""
    if isinstance(test, HexCells):
        return test.codes_of(_axis_values(rows, *test.x), _axis_values(rows, *test.y))
    return _axis_values(rows, test.name, test.scale)


def _axis_values(rows: Table, name: str, scale: str) -> np.ndarray:
    """A column's values on its axis: numbers (a transformed axis's in its units), times
    in ms."""
    values = rows.column(name).values
    if scale:
        return forward(scale, values)
    return values.astype(np.float64)


def _labels(rows: Table, name: str) -> np.ndarray:
    return np.asarray(rows.named(name).values).astype(str)


def _head_codes(heads: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    """One integer per summary row and per row for their values of the ``heads``, the same
    for the same values."""
    code_s = np.zeros(len(heads[0][0]), dtype=np.int64)
    code_r = np.zeros(len(heads[0][1]), dtype=np.int64)
    for s, r in heads:
        _, inverse = np.unique(np.concatenate([s, r]), return_inverse=True)
        inverse = inverse.ravel().astype(np.int64)
        size = int(inverse.max(initial=0)) + 1
        both = np.concatenate([code_s, code_r]) * size + inverse
        _, both = np.unique(both, return_inverse=True)  # (kept small: renumbered)
        both = both.ravel().astype(np.int64)
        code_s, code_r = both[: len(s)], both[len(s) :]
    return code_s, code_r
