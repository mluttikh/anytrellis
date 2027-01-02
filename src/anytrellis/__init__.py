"""anytrellis: GPU-accelerated trellis, facet and small-multiple plots for notebooks."""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version

from anytrellis.bundle import save_bundle
from anytrellis.compose import Concat, concat
from anytrellis.linking import Link, link
from anytrellis.pairs import Pairs, pairs
from anytrellis.periods import period
from anytrellis.plot import Trellis
from anytrellis.ranges import cut
from anytrellis.shortcuts import area, bars, box, density, ecdf, hexbin, hist, line, points, violin
from anytrellis.theme import Theme, get_theme, set_theme

__all__ = [
    "Concat",
    "Link",
    "Pairs",
    "Theme",
    "Trellis",
    "area",
    "bars",
    "box",
    "concat",
    "cut",
    "density",
    "ecdf",
    "get_theme",
    "hexbin",
    "hist",
    "line",
    "link",
    "pairs",
    "period",
    "points",
    "save_bundle",
    "set_theme",
    "violin",
]
try:
    __version__ = _version("anytrellis")
except PackageNotFoundError:  # run from a source tree that is not installed
    __version__ = "0.0.0"
