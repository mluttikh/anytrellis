"""Position scales: each axis's kind, and each panel's domain after scale sharing.

``share`` per axis: ``"all"`` (every panel the same domain: the default, so panels compare),
``"row"`` / ``"col"`` (the same within a grid row / column), ``"page"`` (the same within a
page of ``page=``), ``"none"`` (each panel its own), or ``"sliced"`` (each panel its own
range, all as wide as the widest: a change of 5 looks the same size in every panel, as
lattice's ``relation="sliced"``). Panels with the same domain form a group, zoomed together
in the browser; sliced panels zoom to the same width, each about its own centre.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, NamedTuple

import numpy as np

from anytrellis.facets import Grid

AxisKind = Literal["number", "time", "band", "log", "sqrt", "symlog"]
"""``log``, ``sqrt``, ``symlog``: numbers in a transformed scale's units (``transforms``);
padded and zoomed like numbers."""
Share = Literal["all", "row", "col", "page", "none", "sliced"]
"""How the panels share an axis."""


class Range(NamedTuple):
    """An axis's range over all of a plot's panels: what a figure's plots share
    (``compose.Shared``)."""

    kind: AxisKind
    levels: tuple[str, ...]
    """Its categories, a band axis's (else empty)."""
    lo: float
    hi: float


PAD = 0.04
"""Room on each side of a continuous domain, as a fraction of its span."""


def share_mode(value: bool | str) -> Share:
    """``True``/``"all"``, ``False``/``"none"``/``"free"``, ``"row"``, ``"col"``, ``"page"``
    or ``"sliced"``."""
    if value is True or value == "all":
        return "all"
    if value is False or value in ("none", "free"):
        return "none"
    if value in ("row", "col", "page", "sliced"):
        return value
    raise ValueError(
        f"share: expected True, False, 'row', 'col', 'page' or 'sliced', got {value!r}"
    )


@dataclass
class Extent:
    """The data range in each panel along one axis (NaN where a panel has none)."""

    lo: np.ndarray
    hi: np.ndarray
    hard_lo: np.ndarray
    """True where the low end is a bar's base at 0, kept without padding."""

    @classmethod
    def empty(cls, panels: int) -> Extent:
        return cls(np.full(panels, np.nan), np.full(panels, np.nan), np.zeros(panels, bool))

    def add(self, panel: np.ndarray, values: np.ndarray) -> None:
        ok = np.isfinite(values)
        if not ok.any():
            return
        p, v = panel[ok], values[ok]
        lo = np.full(len(self.lo), np.inf)
        hi = np.full(len(self.hi), -np.inf)
        np.minimum.at(lo, p, v)
        np.maximum.at(hi, p, v)
        self.lo = np.fmin(self.lo, np.where(np.isinf(lo), np.nan, lo))
        self.hi = np.fmax(self.hi, np.where(np.isinf(hi), np.nan, hi))

    def add_everywhere(self, values: list[float]) -> None:
        finite = [v for v in values if np.isfinite(v)]
        if finite:
            self.lo = np.fmin(self.lo, min(finite))
            self.hi = np.fmax(self.hi, max(finite))


def group_ids(grid: Grid, share: Share) -> list[int]:
    """The group of each panel: panels in one group share a domain."""
    if share == "all":
        return [0] * len(grid.panels)
    if share == "row":
        return [p.row for p in grid.panels]
    if share == "col":
        return [p.col for p in grid.panels]
    if share == "page":
        if grid.page_of is None:
            raise ValueError("share 'page' shares a scale within each page: give page=")
        return grid.page_of.tolist()
    return [p.index for p in grid.panels]


def domains(
    extent: Extent,
    groups: list[int],
    kind: AxisKind,
    *,
    band_size: int = 0,
    zero_base: bool = False,
    sliced: bool = False,
    min_span: float | None = None,
    midpoint: float | None = None,
) -> list[tuple[float, float]]:
    """Each panel's domain: the union of its group's extents, padded, and at least
    ``min_span`` wide; with a ``midpoint``, that in its middle. ``sliced``: each group's own,
    widened to the widest (see ``slice_domains``)."""
    out: list[tuple[float, float]] = []
    cache: dict[int, tuple[float, float]] = {}
    groups_arr = np.asarray(groups)
    for g in groups:
        if g not in cache:
            cache[g] = _padded(
                extent, groups_arr == g, kind, band_size, zero_base, min_span, midpoint
            )
        out.append(cache[g])
    if sliced:
        data = [bool(np.isfinite(extent.lo[groups_arr == g]).any()) for g in groups]
        out = slice_domains(out, data, zero_base=zero_base)
    return out


def slice_domains(
    domains: list[tuple[float, float]], data: list[bool], *, zero_base: bool = False
) -> list[tuple[float, float]]:
    """Domains widened to the widest of those with ``data``, each about its centre; an end at
    0 of a ``zero_base`` axis (a bar's base) stays, the other end taking the whole width."""
    widths = [hi - lo for (lo, hi), d in zip(domains, data, strict=True) if d]
    if not widths:
        return domains
    width = max(widths)
    out: list[tuple[float, float]] = []
    for lo, hi in domains:
        if zero_base and lo == 0:
            out.append((lo, lo + width))
        elif zero_base and hi == 0:
            out.append((hi - width, hi))
        else:
            mid = (lo + hi) / 2
            out.append((float(mid - width / 2), float(mid + width / 2)))
    return out


def _padded(
    extent: Extent,
    members: np.ndarray,
    kind: AxisKind,
    band_size: int,
    zero_base: bool,
    min_span: float | None = None,
    midpoint: float | None = None,
) -> tuple[float, float]:
    lo = np.nanmin(extent.lo[members]) if np.isfinite(extent.lo[members]).any() else np.nan
    hi = np.nanmax(extent.hi[members]) if np.isfinite(extent.hi[members]).any() else np.nan
    if kind == "band":
        if not np.isfinite(lo):
            return (-0.5, max(band_size, 1) - 0.5)
        return (float(np.floor(lo + 0.5)) - 0.5, float(np.ceil(hi - 0.5)) + 0.5)
    if midpoint is not None:  # fit.ts: as far to both sides as the data go to one
        reach = float(max(abs(lo - midpoint), abs(hi - midpoint))) if np.isfinite(lo) else 0.0
        half = max(reach * (1 + 2 * PAD), (min_span or 0.0) / 2)
        half = half or abs(midpoint) * 0.05 or (3_600_000.0 if kind == "time" else 0.5)
        return (float(midpoint - half), float(midpoint + half))
    if not np.isfinite(lo):
        return (0.0, 1.0)
    keep_lo = zero_base and lo == 0
    keep_hi = zero_base and hi == 0
    if min_span is not None and (hi - lo) * (1 + PAD * (2 - keep_lo - keep_hi)) < min_span:
        # fit.ts: about the data's centre, a bar's base at 0 kept
        if keep_lo:
            return (0.0, min_span)
        if keep_hi:
            return (-min_span, 0.0)
        mid = (lo + hi) / 2
        return (float(mid - min_span / 2), float(mid + min_span / 2))
    if hi == lo:
        half = abs(lo) * 0.05 or (3_600_000.0 if kind == "time" else 0.5)
        return (float(lo - half), float(hi + half))
    span = hi - lo
    return (float(lo if keep_lo else lo - PAD * span), float(hi if keep_hi else hi + PAD * span))
