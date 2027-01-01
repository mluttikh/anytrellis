"""``axis(midpoint=)``: a value in the middle of each range (decision 0046)."""

from __future__ import annotations

import datetime as dt
from typing import Any

import numpy as np
import pytest
from test_min_span import NOISE, plot, ranges, same

from anytrellis import Trellis, concat


def grid() -> Trellis:
    """Three rows of very different sizes, two columns."""
    lo, hi = np.repeat([-3, -0.4, 0.01], 20), np.repeat([1, 0.1, 0.05], 20)
    x = np.tile(np.arange(10.0), 6)
    data = {"n": np.repeat([1, 2, 3], 20), "m": np.tile(np.repeat([0, 1], 10), 3), "x": x,
            "y": lo + (hi - lo) * x / 9}  # fmt: skip
    return Trellis(data, row="n", col="m").line(x="x", y="y")


def test_each_sharing_group_is_centred_whatever_came_first() -> None:
    rows = [(-3.24, 3.24)] * 2 + [(-0.432, 0.432)] * 2 + [(-0.054, 0.054)] * 2
    t = grid().axis("y", midpoint=0)
    assert same(ranges(t), *[(-3.24, 3.24)] * 6)
    assert same(ranges(t.axis("y", share="row")), *rows)
    assert same(ranges(grid().axis("y", share="row").axis("y", midpoint=0)), *rows)
    assert same(ranges(t.axis("y", share=True)), *[(-3.24, 3.24)] * 6)
    assert ranges(t.axis("y", midpoint="auto")) == ranges(grid())


def test_about_another_value() -> None:
    t = plot({"a": [0, 3], "b": [1, 1]}).axis("y", midpoint=1)
    assert same(ranges(t), (1 - 2.16, 1 + 2.16), (0.95, 1.05))
    assert same(ranges(plot({"a": [0, 0]}).axis("y", midpoint=0)), (-0.5, 0.5))


def test_with_a_least_span() -> None:
    t = plot({"noise": NOISE, "signal": [0, 1]}).axis("y", midpoint=0, min_span=0.02)
    assert same(ranges(t), (-0.01, 0.01), (-1.08, 1.08))


def test_a_limit_is_mirrored_and_two_decide() -> None:
    t = plot({"a": [0, 1], "b": [0, 9]}).axis("y", midpoint=0, min_span=50)
    assert same(ranges(t.axis("y", limits=(None, 2))), (-2, 2), (-2, 2))
    assert same(ranges(t.axis("y", limits=(-3, None))), (-3, 3), (-3, 3))
    assert same(ranges(t.axis("y", limits=(-1, 5))), (-1, 5), (-1, 5))
    with pytest.raises(ValueError, match="low must be under the midpoint"):
        ranges(t.axis("y", limits=(1, None)))
    with pytest.raises(ValueError, match="high must be over the midpoint"):
        ranges(t.axis("y", limits=(None, 0)))


def test_bars_sliced_panels_and_figures() -> None:
    bars = plot({"up": [1, 2], "down": [-1, -4]}, "bars").axis("y", midpoint=0)
    assert same(ranges(bars), (-2.16, 2.16), (-4.32, 4.32))
    assert same(ranges(bars.axis("y", share="sliced")), (-4.32, 4.32), (-4.32, 4.32))
    one, two = (plot({"a": v}).axis("y", midpoint=0) for v in ([0, 1], [-5, 0]))
    concat(one, two, share_y=True)._svg(600, "light")
    assert same(ranges(one), (-5.4, 5.4))


def test_ratios_on_a_log_axis() -> None:
    t = plot({"a": [0.5, 8]}).axis("y", scale="log", midpoint=1)
    ((lo, hi),) = ranges(t)  # in decades
    assert lo == pytest.approx(-hi)
    assert hi == pytest.approx(np.log10(8) * 1.08)
    with pytest.raises(ValueError, match="values above 0"):
        t.axis("y", midpoint=0)
    assert t._midpoint["y"] == 1  # refused whole


def test_times() -> None:
    when = [dt.datetime(2026, 3, 1), dt.datetime(2026, 3, 11)]  # noqa: DTZ001
    for middle in ("2026-03-03", dt.date(2026, 3, 3), np.datetime64("2026-03-03")):
        t = Trellis({"t": when, "y": [1, 2]}).points(x="t", y="y").axis("x", midpoint=middle)
        ((lo, hi),) = ranges(t, "x")
        assert (lo + hi) / 2 == np.datetime64("2026-03-03", "ms").astype(int)
        assert (hi - lo) / 86_400_000 == pytest.approx(16 * 1.08)
    with pytest.raises(ValueError, match="holds times"):
        ranges(t.axis("x", midpoint=0), "x")


def test_names_at_the_lines_ends_keep_the_middle() -> None:
    t = Trellis({"x": [-1, 1], "y": [0, 1], "s": ["a", "a"]}).line(
        x="x", y="y", color="s", label="end").axis("x", midpoint=0)  # fmt: skip
    ((lo, hi),) = ranges(t, "x")
    assert lo == pytest.approx(-hi)
    assert hi > 1.08


def test_code_writes_it_and_the_browser_gets_it() -> None:
    t = plot({"a": [0, 1]}).axis("y", midpoint=0)
    assert "midpoint=0" in t.code()
    assert t._scene()[0]["y"]["midpoint"] == 0
    t.axis("y", reset=True)
    assert "midpoint" not in t.code()
    assert "midpoint" not in t._scene()[0]["y"]


def test_what_it_refuses() -> None:
    t = plot({"a": [0, 1]})
    with pytest.raises(TypeError, match="such as midpoint=0"):
        t.axis("y", midpoint=True)
    with pytest.raises(ValueError, match="finite"):
        t.axis("y", midpoint=float("nan"))
    with pytest.raises(TypeError, match="is a number"):
        t.axis("y", midpoint=[0])
    with pytest.raises(ValueError, match="nothing below 0"):
        t.axis("y", midpoint=0, scale="sqrt")
    with pytest.raises(ValueError, match="holds numbers"):
        t.axis("y", midpoint="2026-03-03")._scene()
    cats: Any = Trellis({"c": ["a", "b"], "y": [1, 2]}).points(x="c", y="y")
    with pytest.raises(ValueError, match="holds categories"):
        cats.axis("x", midpoint=0)._scene()
    with pytest.raises(ValueError, match="horizon"):
        Trellis({"x": [0, 1, 2], "y": [1, -2, 3]}).horizon(x="x", y="y").axis(
            "y", midpoint=0)._scene()  # fmt: skip
