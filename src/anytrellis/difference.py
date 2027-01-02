"""Each panel less the panel it is compared with (``compare(show="difference")``, or
``"percent"``): every value less the one at the same place, in the same colour and group.

A plain layer's values are subtracted in its table, before anything is drawn (``subtract``).
A summary's are once it is made, in memory or in the database (``stats.py``'s ``*_parts``
call ``match``, ``filled`` and the functions here), so an error bar or a fit gets the
interval of the difference, which is not the difference of two intervals.

Nothing is made up: a value without a counterpart isn't drawn, and the plot says how many
(``note``). Only counts are filled in: no rows is a count of 0.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, get_args

import numpy as np

from anytrellis.data import Column, Table
from anytrellis.layers import Layer
from anytrellis.pages import Stat, short

Show = Literal["marks", "difference", "percent"]
SHOWS: tuple[str, ...] = get_args(Show)
"""The reference's marks in grey, each value less the reference's, or that in percent."""


class NoDifferenceError(ValueError):
    """Why a layer has no difference."""


@dataclass
class Difference:
    """What is subtracted from what."""

    refs: np.ndarray
    """The panel each panel is compared with (``references``)."""
    percent: bool
    name: str
    """The reference in an axis title: ``"1931"``."""
    words: str
    """... and in a sentence: ``"1931 in each column"``."""
    facets: tuple[str, ...] = ()
    """The facet columns: a colour or a group by one is the panel's, and matches any."""
    axis: str | None = None
    """What holds the values: ``"x"``, ``"y"`` or ``"color"``."""
    names: set[str] = field(default_factory=set)
    """The columns of differences."""
    alone: int = 0
    """The values without a counterpart."""
    left: list[tuple[str, str]] = field(default_factory=list)
    """The layers not drawn, each with why."""
    intervals: bool = False

    def value(self, a: np.ndarray, b: np.ndarray) -> np.ndarray:
        """``a`` less ``b``, or that in percent of ``b`` (0: no answer)."""
        out = np.asarray(a, dtype=np.float64) - b
        if not self.percent:
            return out
        size = np.abs(b)
        return 100 * np.divide(out, size, out=np.full(out.shape, np.nan), where=size > 0)

    def match(self, panel: np.ndarray, key: np.ndarray) -> np.ndarray:
        """Each entry's counterpart (its index; −1: none): the one with its ``key`` in the
        panel its own is compared with."""
        panel = np.asarray(panel, dtype=np.int64)
        n = len(panel)
        if not n:
            return np.zeros(0, dtype=np.int64)
        used = np.zeros(len(self.refs), dtype=bool)
        used[self.refs[self.refs >= 0]] = True
        size = int(key.max()) + 1
        there = np.flatnonzero(used[panel])
        code = panel[there] * size + key[there]
        order = np.argsort(code, kind="stable")
        there, code = there[order], code[order]
        if (code[1:] == code[:-1]).any():
            raise NoDifferenceError("several rows at one place")
        want = self.refs[panel]
        out = np.full(n, -1, dtype=np.int64)
        if not len(code):
            return out
        asked = want * size + key
        at = np.minimum(np.searchsorted(code, asked), len(code) - 1)
        found = (want >= 0) & (code[at] == asked)
        out[found] = there[at[found]]
        return out

    def unmatched(self, panel: np.ndarray, key: np.ndarray, found: np.ndarray) -> int:
        """The values on either side without one on the other."""
        others = self.refs[panel] != panel
        here = others & (self.refs[panel] >= 0)
        alone = int((here & (found < 0)).sum())
        size = int(key.max(initial=0)) + 1
        met = np.unique((panel * size + key)[here & (found >= 0)])
        met_in = np.bincount(met // size, minlength=len(self.refs))
        has = np.bincount(panel, minlength=len(self.refs))
        drawn = (self.refs >= 0) & (self.refs != np.arange(len(self.refs))) & (has > 0)
        return alone + int((has[self.refs[drawn]] - met_in[drawn]).sum())

    def against(self, panel: np.ndarray, key: np.ndarray, *values: np.ndarray
                ) -> tuple[np.ndarray, ...]:  # fmt: skip
        """Each entry's counterpart's values (NaN: none), counting those without one."""
        found = self.match(panel, key)
        self.alone += self.unmatched(np.asarray(panel, dtype=np.int64), key, found)
        out = []
        for v in values:
            there = np.full(len(v), np.nan)
            there[found >= 0] = np.asarray(v, dtype=np.float64)[found[found >= 0]]
            out.append(there)
        return tuple(out)

    def interval(self, a: np.ndarray, b: np.ndarray, sea: np.ndarray, seb: np.ndarray,
                 dfa: np.ndarray, dfb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
        """The standard error of ``value(a, b)`` and its degrees of freedom (Welch), of two
        independent estimates with theirs. In percent: of their ratio (the delta method)."""
        self.intervals = True
        va, vb = np.square(sea), np.square(seb)
        scale: np.ndarray | float = 1.0
        if self.percent:
            size = np.where(np.abs(b) > 0, np.abs(b), np.nan)
            vb = vb * np.square(a / size)
            scale = 100 / size
        total = va + vb
        with np.errstate(divide="ignore", invalid="ignore"):
            df = np.square(total) / (np.square(va) / dfa + np.square(vb) / dfb)
        df = np.where(total > 0, df, dfa + dfb)  # no spread at all: any will do
        bad = ~(np.isfinite(total) & (dfa >= 1) & (dfb >= 1))
        return np.where(bad, np.nan, np.sqrt(total) * scale), np.where(bad, np.nan, df)

    def key(self) -> tuple[Any, ...]:
        """What makes two differences the same (for a summary kept from an earlier build)."""
        return (tuple(self.refs.tolist()), self.percent, self.name)

    def label(self, name: str) -> str:
        """An axis title or a legend's: ``"yield minus 1931"``."""
        if not name:
            return name
        return f"{name}, % from {self.name}" if self.percent else f"{name} minus {self.name}"

    def note(self, missing: int) -> str:
        """What the plot says; ``missing``: the panels with no panel to subtract."""
        said = (f"Each panel's difference from {self.words}, in percent" if self.percent
                else f"Each panel minus {self.words}")  # fmt: skip
        if self.intervals:
            said += ", with the interval of the difference"
        if self.left:
            # each reason once, with the layers it holds for
            why: dict[str, list[str]] = {}
            for layer, reason in self.left:
                why.setdefault(reason, []).append(layer)
            said += "; not shown: " + ", ".join(
                f"{' and '.join(names)} ({reason})" for reason, names in why.items())  # fmt: skip
        if self.alone:
            what = "value has no match" if self.alone == 1 else "values have no match"
            said += f"; {self.alone:,} {what}"
        if missing:
            said += f"; nothing to subtract in {missing} {'panel' if missing == 1 else 'panels'}"
        return said


SIZE, SIGNED = "difference", "mean difference"
"""The statistics of a panel's differences (``stats``)."""


def stats(minus: Difference, npanels: int, panel: np.ndarray, values: np.ndarray) -> list[Stat]:
    """Each panel's differences, to sort the panels by: their mean size, and their mean."""
    ok = (panel >= 0) & np.isfinite(values)
    n = np.bincount(panel[ok], minlength=npanels)
    unit = "%" if minus.percent else ""
    out = []
    for name, v, label in ((SIZE, np.abs(values[ok]), f"difference from {minus.name}"),
                           (SIGNED, values[ok], f"mean difference from {minus.name}")):  # fmt: skip
        total = np.bincount(panel[ok], v, npanels)
        mean = np.divide(total, n, out=np.full(npanels, np.nan), where=n > 0).tolist()
        text = [f"{short(m)}{unit}" if m == m else "" for m in mean]
        out.append(Stat(name, "number", mean, text, label))
    return out


SUMMARIES = {
    "box": "a box is not one value",
    "violin": "a violin is not one value",
    "density": "densities are not subtracted",
    "ecdf": "shares are not subtracted",
    "hexbin": "its hexagons are not subtracted",
    "contour": "its contours are not subtracted",
    "horizon": "its bands are not subtracted",
}
PLAIN = ("line", "points", "bars", "rect")


def refusal(layer: Layer, paged: bool = False) -> str | None:
    """Why a layer has no difference, as far as its settings say (None: it may have).
    ``paged``: it draws rows read a page at a time."""
    mark, args = layer.mark, layer.stat_args
    if mark in SUMMARIES:
        return SUMMARIES[mark]
    if layer.facet in ("all", "exclude"):
        return "it is in every panel"
    if layer.position == "fill":
        return "its values are shares"
    if mark == "errorbar":
        if args.get("lo") is not None:
            return "its ends are given"
        if args["extent"] in ("sd", "range"):
            return f"extent={args['extent']!r} is a spread, not an interval of the mean"
        return None
    if mark in ("hist", "barstat", "smooth"):
        return None
    if mark not in PLAIN:
        return f"{mark} layers are not subtracted"
    return "load='pages' reads a page of its rows at a time" if paged else None


def value_axis(layer: Layer, table: Table) -> tuple[str, str]:
    """What holds a plain layer's values (``"x"``, ``"y"`` or ``"color"``), and the
    column: y, or x along categories; a tile's colour."""
    if layer.mark == "rect":
        name = layer.color
        if name is None or name not in table or table.named(name).kind != "number":
            raise NoDifferenceError("its tiles have no number for a colour")
        return "color", name
    assert layer.x is not None
    assert layer.y is not None
    along = table.kind(layer.y) == "category" and table.kind(layer.x) != "category"
    axis, name = ("x", layer.x) if along else ("y", layer.y)
    if table.kind(name) != "number":
        raise NoDifferenceError(
            f"{name} holds {'times' if table.kind(name) == 'time' else 'categories'}"
        )
    return axis, name


def subtract(layer: Layer, table: Table, panel: np.ndarray | None, minus: Difference,
             label: Callable[[str], str]) -> tuple[Layer, Table]:  # fmt: skip
    """A plain layer and its rows with each value less its counterpart's (missing: none),
    row for row; the values themselves are in the tooltip. ``panel``: each row's."""
    if panel is None:
        raise NoDifferenceError("its data has no facet column")
    axis, name = value_axis(layer, table)
    if minus.axis not in (None, axis):
        raise NoDifferenceError("its values are on another axis")
    values = table.column(name).values
    rows = np.flatnonzero((panel >= 0) & np.isfinite(values))
    places = [n for n in (layer.x, layer.x2, layer.y, layer.y2) if n is not None and n != name]
    groups = [n for n in (*layer.group, layer.color, layer.shape, layer.dash_by)
              if n is not None and n != name and n in table and n not in minus.facets
              and table.named(n).kind == "category"]  # fmt: skip
    key = np.zeros(len(rows), dtype=np.int64)
    for col in [*(table.column(n) for n in places), *(table.named(n) for n in groups)]:
        codes = col.level_codes()[rows] if col.kind == "category" else \
            np.unique(col.values[rows], return_inverse=True)[1].reshape(-1)  # fmt: skip
        codes = codes.astype(np.int64) + 1  # (−1: missing)
        key = key * (int(codes.max(initial=0)) + 1) + codes
        if len(places) + len(groups) > 2:  # small again: several columns' codes multiply
            key = np.unique(key, return_inverse=True)[1].reshape(-1)
    (there,) = minus.against(panel[rows], key, values[rows])
    other, out = np.full(len(values), np.nan), np.full(len(values), np.nan)
    other[rows] = there
    out[rows] = minus.value(values[rows], there)
    if not np.isfinite(out).any():
        raise NoDifferenceError("none of its values has a match")
    said = label(name)
    mine, theirs = f"{said}, this panel", f"{said}, {minus.name}"
    made = table.replaced({name: Column(name, "number", out),
                           mine: Column(mine, "number", values),
                           theirs: Column(theirs, "number", other)})  # fmt: skip
    minus.axis = axis
    minus.names.add(name)
    formats = layer.tooltip_formats
    if name in formats:
        formats = {**formats, mine: formats[name], theirs: formats[name]}
    from dataclasses import replace

    tips = [n for n in layer.tooltip if n != name]
    return replace(layer, tooltip=[*tips, mine, theirs], tooltip_formats=formats), made


def filled(minus: Difference, panel: np.ndarray, place: np.ndarray, color: np.ndarray,
           own: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:  # fmt: skip
    """Counts' groups (panel, place, colour) with those only the reference has, and each
    one's index among those given (−1: a count of 0). ``own``: the colour is the panel's."""
    made: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    of = [np.flatnonzero(panel == p) for p in range(len(minus.refs))]
    for p, r in enumerate(minus.refs.tolist()):
        if r < 0 or r == p or not len(of[p]):
            continue
        here = of[p]
        there = of[r]
        mine = np.full(len(there), color[here[0]]) if own else color[there]
        size = int(max(color.max(), 0)) + 1
        new = ~np.isin(place[there] * size + mine, place[here] * size + color[here])
        made.append((np.full(int(new.sum()), p), place[there][new], mine[new]))
    if not made:
        return panel, place, color, np.arange(len(panel))
    added = [np.concatenate([m[i] for m in made]) for i in range(3)]
    return (np.r_[panel, added[0]].astype(np.int64), np.r_[place, added[1]].astype(np.int64),
            np.r_[color, added[2]].astype(np.int64),
            np.r_[np.arange(len(panel)), np.full(len(added[0]), -1)].astype(np.int64))  # fmt: skip


def resampled(x: np.ndarray, at: np.ndarray, *values: np.ndarray) -> Sequence[np.ndarray]:
    """A fitted curve's values at ``at``, between its samples (none past its ends)."""
    return [np.interp(at, x, v, left=np.nan, right=np.nan) for v in values]
