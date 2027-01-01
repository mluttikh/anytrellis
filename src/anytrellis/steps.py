"""Steps of even width (a histogram's bins, a binned colour scale's): their edges as the
decimals they stand for, so that a value read as ``0.3`` is at or above the edge 0.3.

``3 * 0.1`` is 0.30000000000000004 in binary, above 0.3: edges made by multiplying floats put
the values on some of them one step too low. Made in decimal and then rounded once, an edge
is the very float its decimal reads as, and everything may compare with it exactly: NumPy,
the browser, a database."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import numpy as np

_SLACK = Decimal("1e-9")
"""Data that ends this share of a step past an edge ends at it (``0.1 + 0.2`` at 0.3)."""


def _decimal(value: float) -> Decimal:
    """A float as the decimal it is written as."""
    return Decimal(repr(float(value)))


def rounded(width: float) -> float:
    """A round width computed in floats (``5 * 10.0 ** -3``) as the decimal meant."""
    return float(f"{width:.12g}")


def steps_from(start: float, width: float, first: int, last: int) -> np.ndarray:
    """The edges ``start + k * width``, k from ``first`` to ``last``."""
    zero, step = _decimal(start), _decimal(width)
    return np.array([float(zero + k * step) for k in range(first, last + 1)])


def steps_between(lo: float, hi: float, n: int) -> np.ndarray:
    """The edges of ``n`` even steps from ``lo`` to ``hi``."""
    a, b = _decimal(lo), _decimal(hi)
    return np.array([lo, *(float(a + (b - a) * k / n) for k in range(1, n)), hi])


def count_over(lo: float, hi: float, width: float) -> tuple[int, int]:
    """The steps at multiples of ``width`` that hold ``lo`` to ``hi``: the first edge's
    multiple, and how many (at least one). The last step holds its edge."""
    step = _decimal(width)
    first = int((_decimal(lo) / step + _SLACK).to_integral_value("ROUND_FLOOR"))
    last = int((_decimal(hi) / step - _SLACK).to_integral_value("ROUND_CEILING"))
    return first, max(last - first, 1)


def steps_over(lo: float, hi: float, width: float) -> np.ndarray:
    """The edges at multiples of ``width`` around ``lo`` to ``hi``, both of them inside."""
    first, n = count_over(lo, hi, width)
    edges = steps_from(0.0, width, first, first + n)
    edges[0], edges[-1] = min(edges[0], lo), max(edges[-1], hi)
    return edges


def step_expr(v: Any, edges: np.ndarray) -> Any:
    """The step each value of a query (``v``, from the first edge to the last) is in, for
    edges at multiples of a width: exactly as ``np.searchsorted`` finds it. None: they are
    at no such multiples."""
    import narwhals as nw

    n = len(edges) - 1
    if n < 2:
        return v * 0
    width = Decimal(f"{(edges[-1] - edges[0]) / n:.8g}")
    if not width > 0:
        return None
    first = round(_decimal(edges[1]) / width) - 1
    over, under = (float(part) for part in width.as_integer_ratio())
    # k * over is a whole number, so the division rounds once: the edge itself
    if not np.array_equal(np.arange(first + 1, first + n) * over / under, edges[1:-1]):
        return None
    near = (v / float(width) + 0.5).floor()  # the multiple nearest: the edge below, or above
    # Polars divides by a constant as times its reciprocal, which rounds twice: by a column
    above = (v < near * over / (near * 0 + under)).cast(nw.Int64)
    return (near - above - first).clip(0, n - 1)


def count_expr(v: Any, edges: np.ndarray) -> Any:
    """The step each value of a query is in, for any edges: how many are at or below it."""
    import narwhals as nw

    return sum(((v >= float(e)).cast(nw.Int64) for e in edges[1:-1]), v * 0)
