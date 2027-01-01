"""Colours: one colour for a layer, or a column mapped to colours (categories to a palette,
numbers to a colormap), decided in Python and sent as RGBA bytes."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

import numpy as np

from anytrellis.formats import number_format
from anytrellis.steps import rounded, steps_between, steps_from

TAB10 = [
    "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
    "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
]  # fmt: skip
"""matplotlib's tab10: the categorical colours, in order."""

PETROFF10 = [
    "#3f90da", "#ffa90e", "#bd1f01", "#94a4a2", "#832db6",
    "#a96b59", "#e76300", "#b9ac70", "#717581", "#92dadd",
]  # fmt: skip
"""Petroff's ten colours (arXiv 2107.02270), chosen for colour-vision deficiency and ranked
by a survey of preference; matplotlib's ``petroff10``. The minimal theme's palette."""

PALETTES: dict[str, list[str]] = {
    "petroff10": PETROFF10,
    "petroff8": [
        "#1845fb", "#ff5e02", "#c91f16", "#c849a9", "#adad7d", "#86c8dd", "#578dff", "#656364",
    ],
    "petroff6": ["#5790fc", "#f89c20", "#e42536", "#964a8b", "#9c9ca1", "#7a21dd"],
    "tab10": TAB10,
    "observable10": [
        "#4269d0", "#efb118", "#ff725c", "#6cc5b0", "#3ca951",
        "#ff8ab7", "#a463f2", "#97bbf5", "#9c6b4e", "#9498a0",
    ],
    "okabe-ito": [
        "#e69f00", "#56b4e9", "#009e73", "#f0e442", "#0072b2", "#d55e00", "#cc79a7", "#000000",
    ],
}  # fmt: skip
"""Named category palettes (``palette="tab10"``). observable10 is d3's ``schemeObservable10``,
Observable Plot's default (the framed theme's). okabe-ito: Okabe and Ito's eight colours for
colour-vision deficiency (Color Universal Design), black last."""


def palette_of(palette: str | Sequence[str]) -> list[str]:
    """A palette's colours: a name in ``PALETTES``, or a list of colours (each checked)."""
    if isinstance(palette, str):
        if palette not in PALETTES:
            raise ValueError(f"unknown palette {palette!r}; built in: {sorted(PALETTES)}, "
                             "or give a list of colours")  # fmt: skip
        return list(PALETTES[palette])
    colors = list(palette)
    for c in colors:
        rgba(c)  # an unknown colour raises here, not when it is drawn
    return colors


CONTEXT_COLOR = "#b8bec6"
"""The colour of context layers (``facet="exclude"``): the other panels' data, in grey."""

MISSING_COLOR = "#a8adb3"
"""Rows without a colour value: of a number column, and the category ``(missing)``."""


def built_in(palette: Sequence[str]) -> bool:
    """Whether a palette is one of ``PALETTES``, not colours chosen one by one."""
    return list(palette) in PALETTES.values()


def _is_grey(color: str) -> bool:
    """A near-neutral colour that could be read as ``MISSING_COLOR`` (black can't)."""
    r, g, b, _ = rgba(color)
    return max(r, g, b) - min(r, g, b) <= 16 and max(r, g, b) >= 90


def beside_missing(palette: Sequence[str]) -> list[str]:
    """A palette for categories drawn beside missing ones: a built-in one's greys last, so
    that no category looks missing while there are others."""
    if not built_in(palette):
        return list(palette)
    return sorted(palette, key=_is_grey)


COLORMAPS: dict[str, list[str]] = {
    "viridis": [
        "#440154", "#472d7b", "#3b528b", "#2c728e", "#21918c",
        "#28ae80", "#5ec962", "#addc30", "#fde725",
    ],
    "cividis": [
        "#00204d", "#00336f", "#39486b", "#575c6d", "#707173",
        "#8a8779", "#a69d75", "#c4b56c", "#e4cf5b", "#ffea46",
    ],
    "magma": [
        "#000004", "#1c1044", "#4f127b", "#812581", "#b5367a",
        "#e55064", "#fb8761", "#fec287", "#fcfdbf",
    ],
    "Blues": [
        "#f7fbff", "#deebf7", "#c6dbef", "#9dcae1", "#6aaed6",
        "#4191c6", "#2070b4", "#08509b", "#08306b",
    ],
    "RdBu": [
        "#67001f", "#b2182b", "#d6604d", "#f4a582", "#fddbc7", "#f7f7f7",
        "#d1e5f0", "#92c5de", "#4393c3", "#2166ac", "#053061",
    ],
    "PuOr": [
        "#7f3b08", "#b35806", "#e08214", "#fdb863", "#fee0b6", "#f7f7f7",
        "#d8daeb", "#b2abd2", "#8073ac", "#542788", "#2d004b",
    ],
}  # fmt: skip
COLORMAPS.update({f"{name}_r": colors[::-1] for name, colors in list(COLORMAPS.items())})
"""Colormaps for numbers, low to high, as matplotlib's: viridis, cividis (for colour-vision
deficiency) and magma run dark to light; Blues is one hue; RdBu and PuOr diverge from a light
middle (red and orange low). ``_r``: reversed."""

DIVERGING = ("RdBu", "RdBu_r", "PuOr", "PuOr_r")
COLOR_SCALES = ("linear", "diverging", "binned", "quantile")

_NAMED = {
    "black": "#000000", "white": "#ffffff", "gray": "#808080", "grey": "#808080",
    "red": "#d62728", "green": "#2ca02c", "blue": "#1f77b4", "orange": "#ff7f0e",
    "purple": "#9467bd", "brown": "#8c564b", "pink": "#e377c2", "olive": "#bcbd22",
    "cyan": "#17becf", "yellow": "#ffd43b", "teal": "#0ca678", "navy": "#1c3d78",
    "lightgray": "#c8cdd3", "lightgrey": "#c8cdd3",
}  # fmt: skip
_NAMED.update({f"tab:{n}": c for n, c in zip(
    ("blue", "orange", "green", "red", "purple", "brown", "pink", "gray", "olive", "cyan"),
    TAB10, strict=True,
)})  # fmt: skip
_HEX = re.compile(r"^#([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def rgba(color: str) -> tuple[int, int, int, int]:
    """A CSS hex colour or a basic name as RGBA bytes."""
    text = _NAMED.get(color.strip().lower(), color.strip())
    m = _HEX.match(text)
    if not m:
        raise ValueError(
            f"unknown colour {color!r}; use a hex colour such as '#1f77b4' or a basic name"
        )
    h = m.group(1)
    if len(h) in (3, 4):
        h = "".join(c * 2 for c in h)
    if len(h) == 6:
        h += "ff"
    r, g, b, a = (int(h[i : i + 2], 16) for i in range(0, 8, 2))
    return r, g, b, a


def is_color(text: str) -> bool:
    try:
        rgba(text)
    except ValueError:
        return False
    return True


def hex_of(color: Sequence[int]) -> str:
    return "#" + "".join(f"{int(c):02x}" for c in color[:3])


def palette_colors(palette: Sequence[str] | None, n: int) -> list[str]:
    """``n`` categorical colours, cycling the palette (tab10 by default)."""
    colors = list(palette) if palette else TAB10
    return [colors[i % len(colors)] for i in range(n)]


def colormap_of(colormap: str | Sequence[str]) -> list[str]:
    """A colormap's colours, low to high: a name in ``COLORMAPS``, or a list of colours (at
    least two, each checked)."""
    if isinstance(colormap, str):
        if colormap not in COLORMAPS:
            names = sorted(n for n in COLORMAPS if not n.endswith("_r"))
            raise ValueError(f"unknown colormap {colormap!r}; built in: {names} (and each "
                             "reversed, '_r'), or give a list of colours")  # fmt: skip
        return list(COLORMAPS[colormap])
    colors = list(colormap)
    if len(colors) < 2:
        raise ValueError("a colormap of your own needs at least two colours")
    for c in colors:
        rgba(c)
    return colors


def ramp_rgba(t: np.ndarray, colormap: str | Sequence[str]) -> np.ndarray:
    """Positions 0..1 along a colormap as RGBA bytes (between its colours: mixed); NaN in
    grey."""
    anchors = np.array([rgba(c)[:3] for c in colormap_of(colormap)], dtype=np.float64)
    t = np.asarray(t, dtype=np.float64)
    pos = np.nan_to_num(np.clip(t, 0.0, 1.0), nan=0.0) * (len(anchors) - 1)
    i = np.minimum(pos.astype(np.int64), len(anchors) - 2)
    f = (pos - i)[:, None]
    rgb = anchors[i] * (1 - f) + anchors[i + 1] * f
    out = np.empty((len(t), 4), dtype=np.uint8)
    out[:, :3] = np.round(rgb).astype(np.uint8)
    out[:, 3] = 255
    out[np.isnan(t)] = rgba(MISSING_COLOR)
    return out


def colormap_rgba(values: np.ndarray, name: str | Sequence[str], lo: float,
                  hi: float) -> np.ndarray:  # fmt: skip
    """Numbers as RGBA bytes along a colormap, ``lo``..``hi`` spanning it; NaN in grey."""
    span = hi - lo if hi > lo else 1.0
    return ramp_rgba((np.asarray(values, dtype=np.float64) - lo) / span, name)


def _nice_step(span: float, count: float) -> float:
    """A 1, 2 or 5 times a power of ten step giving about ``count`` steps (ticks.ts)."""
    raw = span / count
    power = 10.0 ** np.floor(np.log10(raw))
    f = raw / power
    return rounded(float((1 if f < 1.5 else 2 if f < 3.5 else 5 if f < 7.5 else 10) * power))


def round_steps(lo: float, hi: float, count: int, zero: float = 0.0) -> np.ndarray:
    """The edges of about ``count`` steps of round width around ``lo`` to ``hi``, at
    multiples of it from ``zero``: a binned colour scale's, and contour levels."""
    step = _nice_step(hi - lo, count) if hi > lo else 1.0
    first = np.floor((lo - zero) / step + 1e-9)
    last = np.ceil((hi - zero) / step - 1e-9)
    return steps_from(zero, step, int(first), int(max(last, first + 1)))


@dataclass(frozen=True)
class NumberScale:
    """How a number colour column takes its colours (``Trellis.colormap``).

    ``linear``: lowest to highest along the colormap. ``diverging``: both sides of
    ``midpoint`` equally deep, the middle colour at it. ``binned``: about ``bins`` steps of
    round width, a colour each; with a ``midpoint``, steps from it, coloured as a diverging
    scale's. ``quantile``: ``bins`` steps holding as many values each.
    ``limits``: the scale's ends in place of the data's (either None: the data's); values
    outside take the end colours."""

    colormap: str | tuple[str, ...] | None = None
    scale: str = "linear"
    midpoint: float | None = None
    bins: int = 5
    limits: tuple[float | None, float | None] | None = None

    def __post_init__(self) -> None:
        if self.scale not in COLOR_SCALES:
            raise ValueError(f"a colour scale is one of {COLOR_SCALES}, got {self.scale!r}")
        if (
            not isinstance(self.bins, int)
            or isinstance(self.bins, bool)
            or not 2 <= self.bins <= 20
        ):
            raise ValueError(f"bins must be a whole number from 2 to 20, got {self.bins!r}")
        if self.midpoint is not None and not np.isfinite(self.midpoint):
            raise ValueError(f"midpoint must be a number, got {self.midpoint!r}")
        if self.limits is not None and self.scale == "quantile":
            raise ValueError("a quantile scale's steps come from the values, so it takes no "
                             "limits: use scale='binned', or limits='auto'")  # fmt: skip
        if self.colormap is not None:
            colormap_of(self.colormap)

    @property
    def colors(self) -> list[str]:
        """The colormap's colours (default: viridis; around a midpoint, RdBu reversed: red
        high)."""
        if self.colormap is None:
            return colormap_of("viridis" if self.center is None else "RdBu_r")
        return colormap_of(self.colormap)

    @property
    def center(self) -> float | None:
        """The value the colormap's middle is at: a diverging scale's midpoint (default 0),
        a binned one's if given; None: the colormap runs from end to end."""
        if self.scale == "diverging":
            return self.midpoint or 0.0
        return self.midpoint if self.scale == "binned" else None

    @property
    def open(self) -> tuple[bool, bool]:
        """Whether the scale's low and high end also stand for the values beyond them."""
        lo, hi = self.limits or (None, None)
        return lo is not None, hi is not None

    def span(self, lo: float, hi: float) -> tuple[float, float]:
        """The scale's ends: ``limits``, else the data's ``lo`` and ``hi``. Data all beyond
        the one end given: a scale 1 long from it."""
        low, high = self.limits or (None, None)
        if low is not None and high is not None:
            return low, high
        if low is not None:
            return low, hi if hi > low else low + 1.0
        if high is not None:
            return lo if lo < high else high - 1.0, high
        return lo, hi

    def breaks(self, lo: float, hi: float, values: np.ndarray | None) -> list[float] | None:
        """A stepped scale's bin edges, lowest first (others: None), over its ``span``. With
        limits its end is an edge: both given, ``bins`` even steps between them; one, steps
        of round width from it. With a midpoint and no limits, round steps from the midpoint:
        each bin on one side of it."""
        if self.scale == "binned" and self.limits is not None:
            below, above = self.open
            if below and above:
                return steps_between(lo, hi, self.bins).tolist()
            step = _nice_step(hi - lo, self.bins)
            n = max(int(np.ceil((hi - lo) / step - 1e-9)), 2)
            return (steps_from(lo, step, 0, n) if below else steps_from(hi, step, -n, 0)).tolist()
        if self.scale == "binned":
            if not hi > lo and self.center is None:
                return [lo, lo + 1.0]
            return round_steps(lo, hi, self.bins, self.center or 0.0).tolist()
        if self.scale == "quantile":
            finite = np.asarray(values if values is not None else [], dtype=np.float64)
            finite = finite[np.isfinite(finite)]
            if len(finite) == 0:
                return [lo, hi if hi > lo else lo + 1.0]
            edges = np.unique(np.quantile(finite, np.linspace(0, 1, self.bins + 1)))
            return edges.tolist() if len(edges) > 1 else [float(edges[0]), float(edges[0]) + 1.0]
        return None

    def positions(self, values: np.ndarray, lo: float, hi: float,
                  breaks: list[float] | None) -> np.ndarray:  # fmt: skip
        """Each value's place along the colormap, 0 to 1 (NaN: NaN)."""
        v = np.asarray(values, dtype=np.float64)
        if breaks is not None:
            k = len(breaks) - 1
            i = np.clip(np.searchsorted(np.asarray(breaks[1:-1]), v, side="right"), 0, k - 1)
            t = (i + 0.5) / k if self.center is None else self._around(breaks, self.center)[i]
        elif self.center is not None:
            reach = max(abs(hi - self.center), abs(lo - self.center)) or 1.0
            t = 0.5 + 0.5 * (v - self.center) / reach
        else:
            t = (v - lo) / (hi - lo if hi > lo else 1.0)
        return np.where(np.isnan(v), np.nan, t)

    @staticmethod
    def _around(breaks: list[float], center: float) -> np.ndarray:
        """Each bin's place along the colormap, its middle at ``center`` and both sides
        equally deep; a bin with ``center`` inside it (limits can make one): the middle."""
        edges = np.asarray(breaks, dtype=np.float64)
        low, high = edges[:-1], edges[1:]
        reach = max(abs(edges[0] - center), abs(edges[-1] - center))
        t = 0.5 + 0.5 * ((low + high) / 2 - center) / reach
        slack = (high - low) * 1e-9
        return np.where((low < center - slack) & (high > center + slack), 0.5, t)

    def rgba(self, values: np.ndarray, lo: float, hi: float,
             breaks: list[float] | None) -> np.ndarray:  # fmt: skip
        return ramp_rgba(self.positions(values, lo, hi, breaks), self.colors)

    def legend(self, lo: float, hi: float, breaks: list[float] | None,
               fmt: Callable[[float], str] | None) -> dict[str, Any]:  # fmt: skip
        """A legend's look: a gradient over lo..hi, or a stepped scale's bins as entries;
        ``open``: its ends that also stand for the values beyond them."""
        ends = {"open": list(self.open)} if any(self.open) else {}
        if breaks is None:
            if self.scale == "diverging":  # the gradient as the values take it
                stops = np.linspace(lo, hi, 17)
                return {
                    **ends,
                    "kind": "number",
                    "colors": [hex_of(c) for c in self.rgba(stops, lo, hi, None)],
                }
            return {**ends, "kind": "number", "colors": self.colors}
        if fmt is None:
            if self.scale == "binned":
                fmt = number_format(f",.{_digits(breaks)}f")
            else:
                fmt = number_format(",.3~r")
        mids = [(a + b) / 2 for a, b in pairwise(breaks)]
        colors = [hex_of(c) for c in self.rgba(np.array(mids), lo, hi, breaks)]
        labels = [_span(fmt(a), fmt(b)) for a, b in pairwise(breaks)]
        if self.open[0]:
            labels[0] = f"< {fmt(breaks[1])}"
        if self.open[1]:
            labels[-1] = f"≥ {fmt(breaks[-2])}"
        return {
            **ends,
            "kind": "bins",
            "labels": labels,
            "colors": colors,
            "breaks": [float(b) for b in breaks],
        }


def _digits(breaks: list[float]) -> int:
    """The decimals that write a binned scale's edges: those of its step, up to three more
    where the edges need them (steps between limits need not be round)."""
    step = breaks[1] - breaks[0]
    least = max(0, -int(np.floor(np.log10(step) + 1e-9)))
    for digits in range(least, least + 3):
        if all(abs(round(b, digits) - b) < step * 1e-6 for b in breaks):
            return digits
    return least + 3


def _span(a: str, b: str) -> str:
    """A bin's label: ``10–20``; with a minus in it, spaced: ``−5 – 0``."""
    return f"{a} – {b}" if "−" in a + b else f"{a}–{b}"
