"""The edges of even steps (``steps.py``): values on them are in the step above, in colours,
histograms, a database's queries and selections (decision 0044)."""

from __future__ import annotations

from typing import Any

import narwhals as nw
import numpy as np
import polars as pl
import pytest
from test_query import LAZY

from anytrellis import Trellis, figure
from anytrellis.steps import count_expr, step_expr, steps_between, steps_from, steps_over
from anytrellis.styling import NumberScale
from anytrellis.summaries import Range, linked_counts

TENTHS = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]


def test_edges_are_the_decimals_they_read_as() -> None:
    assert steps_from(0, 0.1, 0, 10).tolist() == TENTHS
    assert steps_between(-3, 3, 10).tolist() == [-3, -2.4, -1.8, -1.2, -0.6, 0, 0.6, 1.2, 1.8,
                                                 2.4, 3]  # fmt: skip
    assert steps_over(0.3, 0.7, 0.1).tolist() == [0.3, 0.4, 0.5, 0.6, 0.7]  # no empty bin
    assert steps_over(0.3, 0.3, 0.1).tolist() == [0.3, 0.4]
    # data a rounding past an edge ends there, and is inside
    assert steps_over(0.1, 0.1 + 0.2, 0.1).tolist() == [0.1, 0.2, 0.1 + 0.2]
    assert steps_over(1 - 0.9, 0.3, 0.1).tolist() == [1 - 0.9, 0.2, 0.3]


@pytest.mark.parametrize("width", [0.1, 0.2, 0.25, 0.5, 0.05, 0.001, 2e-7, 1.0, 50.0, 2e6, 1 / 3])
@pytest.mark.parametrize("first", [-40, 0, 12345])
def test_every_edge_is_in_the_step_above_it_in_a_query_too(width: float, first: int) -> None:
    edges = steps_from(0, width, first, first + 60)
    v = np.concatenate([edges, np.nextafter(edges, -np.inf)[1:], np.nextafter(edges, np.inf)[:-1],
                        (edges[1:] + edges[:-1]) / 2])  # fmt: skip
    want = np.clip(np.searchsorted(edges, v, side="right") - 1, 0, 59)
    frame = nw.from_native(pl.DataFrame({"v": v}))
    for made in (step_expr, count_expr):
        expr = made(nw.col("v"), edges)
        if expr is None:
            assert width == 1 / 3  # not a width of few digits
            continue
        assert np.array_equal(frame.select(expr.alias("v"))["v"].to_numpy(), want)


@pytest.mark.parametrize("kw", [{}, {"limits": (0, 1)}, {"limits": (0, None)}, {"midpoint": 0.5}])
def test_a_binned_scale_colours_values_on_an_edge_by_the_step_above(kw: dict[str, Any]) -> None:
    scale = NumberScale(scale="binned", bins=10, **kw)
    breaks = scale.breaks(0, 1, None)
    assert breaks == TENTHS
    places = scale.positions(np.array(TENTHS), 0, 1, breaks)
    assert len(np.unique(places)) == 10  # the last step holds its edge


def counts(t: Trellis) -> list[int]:
    t._scene()
    return next(geom for _, _, geom in t._geometry if geom is not None).y1.astype(int).tolist()


@pytest.mark.parametrize("kind", list(LAZY))
@pytest.mark.parametrize("bins", [{"bins": 10}, {"binwidth": 0.1}, {"bins": TENTHS}])
def test_a_histogram_counts_values_on_an_edge_above_it(kind: str, bins: dict[str, Any]) -> None:
    df = pl.DataFrame({"g": ["a"] * 55, "v": TENTHS * 5})
    want = [5] * 9 + [10]
    assert counts(Trellis(df, wrap="g").hist(x="v", **bins)) == want
    assert counts(Trellis(LAZY[kind](df), wrap="g", load="pages").hist(x="v", **bins)) == want


@pytest.mark.parametrize("scale", ["binned", "quantile"])
def test_a_step_chosen_holds_the_values_of_its_colour(scale: str, tmp_path, monkeypatch) -> None:
    drawn: list[int] = []
    real = figure.select

    def spy(*args: Any) -> Any:
        masks = real(*args)
        drawn.append(sum(int(m.sum()) for m in masks if m is not None))
        return masks

    monkeypatch.setattr(figure, "select", spy)
    df = pl.DataFrame({"g": ["a"] * 11, "x": TENTHS, "v": TENTHS})

    def plot(data: Any, **kw: Any) -> Trellis:
        t = Trellis(data, **kw).points(x="x", y="x", color="v")
        return t.colormap(scale=scale, bins=10)

    t = plot(df)
    spec, _ = t._scene()
    breaks = spec["legends"][0]["breaks"]
    for i in range(len(breaks) - 1):
        last = i == len(breaks) - 2
        want = [v for v in TENTHS if breaks[i] <= v and (v < breaks[i + 1] or last)]
        t.select(color=(breaks[i], breaks[i + 1]))
        assert t.selected()["v"].to_list() == want
        t.save_svg(tmp_path / "plot.svg")
        assert drawn[-1] == len(want)  # the image shows the same marks
    t.select(color=(breaks[2], breaks[2]))
    assert t.selected()["v"].to_list() == [breaks[2]]
    if scale == "binned":
        lazy = plot(df.lazy(), wrap="g", load="pages")
        lazy.select(color=(0.2, 0.3))
        found = lazy.selected()
        assert (found.collect() if hasattr(found, "collect") else found)["v"].to_list() == [0.2]


def test_a_gradient_range_holds_both_ends() -> None:
    t = Trellis(pl.DataFrame({"v": TENTHS})).points(x="v", y="v", color="v")
    t.select(color=(0.2, 0.3))
    assert t.selected()["v"].to_list() == [0.2, 0.3]


@pytest.mark.parametrize("kind", list(LAZY))
@pytest.mark.parametrize("width", [0.1, 0.01])
def test_a_linked_histogram_finds_the_bins_of_the_rows_chosen(kind: str, width: float) -> None:
    df = pl.DataFrame({"g": ["a"] * 101, "id": range(101), "v": [k / 100 for k in range(101)]})
    bars = Trellis(LAZY[kind](df), wrap="g", load="pages").hist(x="v", binwidth=width)
    bars._scene()
    part = bars._drawn[0].part
    assert part is not None
    assert part.where is not None
    bins = part.where.tests[-1]
    assert isinstance(bins, Range)
    whole = bars._data
    assert whole is not None
    for k in (0, 7, 29, 30, 57, 60, 70, 99):  # values on an edge, for either width or one
        found = linked_counts(part, whole, bars._grid, nw.col("id") == k)
        assert found is not None
        assert found.tolist() == ((bins.lo <= k / 100) & (k / 100 < bins.hi)).astype(int).tolist()
