"""``axis(min_span=)``: the least width of a range (decision 0045)."""

from __future__ import annotations

import datetime as dt
from typing import Any

import numpy as np
import pytest

from anytrellis import Trellis, concat


def plot(panels: dict[str, Any], mark: str = "line", **kw: Any) -> Trellis:
    """A panel each, free in y."""
    y = np.concatenate([np.asarray(v, dtype=float) for v in panels.values()])
    g = np.repeat(list(panels), [len(v) for v in panels.values()])
    x = np.concatenate([np.arange(float(len(v))) for v in panels.values()])
    t = Trellis({"x": x, "y": y, "g": g}, wrap="g", **kw)
    t.order("g", list(panels))
    return getattr(t, mark)(x="x", y="y").axis("y", share=False)


def ranges(t: Trellis, axis: str = "y") -> list[tuple[float, float]]:
    spec, _ = t._scene()
    return [(p[axis][0] + spec[axis]["origin"], p[axis][1] + spec[axis]["origin"])
            for p in spec["panels"]]  # fmt: skip


def same(got: list[tuple[float, float]], *want: tuple[float, float]) -> bool:
    return np.allclose(got, want, rtol=0, atol=1e-9)


NOISE = [-1e-12, 1e-12, 0.0]


def test_noise_gets_the_least_span_and_signals_keep_theirs() -> None:
    t = plot({"noise": NOISE, "signal": [-0.5, 0.5], "high": [500 - 1e-12, 500 + 1e-12],
              "constant": [500, 500]})  # fmt: skip
    before = ranges(t)
    assert before[3] == (475, 525)
    t.axis("y", min_span=0.02)
    assert same(ranges(t), (-0.01, 0.01), before[1], (499.99, 500.01), (499.99, 500.01))
    t.axis("y", min_span="auto")
    assert ranges(t) == before


def test_the_margin_counts() -> None:
    t = plot({"a": [0.0, 1.0]}).axis("y", min_span=1.08)
    assert same(ranges(t), (-0.04, 1.04))  # as wide already


def test_a_bar_keeps_its_base() -> None:
    t = plot({"up": [1e-9, 2e-9], "down": [-1e-9, -2e-9], "none": [0, 0], "big": [1, 3]}, "bars")
    t.axis("y", min_span=0.5)
    assert same(ranges(t), (0, 0.5), (-0.5, 0), (0, 0.5), (0, 3.12))


def test_limits_stay_and_the_other_end_moves() -> None:
    t = plot({"noise": NOISE, "signal": [-0.5, 0.5]}).axis("y", min_span=0.02)
    assert same(ranges(t.axis("y", limits=(0, None))), (0, 0.02), (0, 0.54))
    assert same(ranges(t.axis("y", limits=(None, 0))), (-0.02, 0), (-0.54, 0))
    assert same(ranges(t.axis("y", limits=(0, 0.001))), (0, 0.001), (0, 0.001))


def test_shared_and_sliced_axes() -> None:
    t = plot({"a": NOISE, "b": [5 - 1e-12, 5 + 1e-12]}).axis("y", share="sliced", min_span=0.02)
    assert same(ranges(t), (-0.01, 0.01), (4.99, 5.01))
    one = plot({"a": NOISE, "b": NOISE}).axis("y", share=True, min_span=0.02)
    assert same(ranges(one), (-0.01, 0.01), (-0.01, 0.01))
    other = plot({"a": NOISE})
    concat(one, other, share_y=True)._svg(600, "light")
    assert same(ranges(one), (-0.01, 0.01), (-0.01, 0.01))


@pytest.mark.parametrize(("span", "days"), [
    ("1 day", 1), ("2 weeks", 14), ("1 year", 365.25), (dt.timedelta(hours=12), 0.5),
    (np.timedelta64(3, "D"), 3),
])  # fmt: skip
def test_times_take_a_length_of_time(span: Any, days: float) -> None:
    when = [dt.datetime(2026, 3, 1, 12), dt.datetime(2026, 3, 1, 12, 1)]  # noqa: DTZ001
    t = Trellis({"t": when, "y": [1.0, 2.0]}).points(x="t", y="y").axis("x", min_span=span)
    ((lo, hi),) = ranges(t, "x")
    assert (hi - lo) / 86_400_000 == pytest.approx(days)
    assert (lo + hi) / 2 == pytest.approx(np.datetime64(when[0], "ms").astype(int) + 30_000)


def test_code_writes_it_and_reset_takes_it_away() -> None:
    t = plot({"a": NOISE}).axis("y", min_span=0.02)
    assert "min_span=0.02" in t.code()
    assert t._scene()[0]["y"]["min_span"] == 0.02  # for y fitted in the browser
    t.axis("y", reset=True)
    assert "min_span" not in t.code()
    assert "min_span" not in t._scene()[0]["y"]


@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf"), dt.timedelta(0), "a while"])
def test_spans_that_are_none(bad: Any) -> None:
    with pytest.raises(ValueError, match="min_span="):
        plot({"a": NOISE}).axis("y", min_span=bad)
    with pytest.raises(TypeError, match=r"min_span=\.\.\."):
        plot({"a": NOISE}).axis("y", min_span=True)


def test_axes_it_has_no_meaning_on() -> None:
    t = plot({"a": [1, 2]}).axis("y", min_span=0.02)
    for scale in ("log", "sqrt", "symlog"):
        with pytest.raises(ValueError, match=f"{scale} axis"):
            t.axis("y", scale=scale)
    assert t._scales["y"] == "linear"  # refused whole
    t.axis("y", scale="reverse")._scene()
    t.axis("y", scale="log", min_span="auto")._scene()
    with pytest.raises(ValueError, match="holds numbers; give a number"):
        plot({"a": [1, 2]}).axis("y", min_span="1 day")._scene()
    cats = Trellis({"c": ["a", "b"], "y": [1, 2]}).points(x="c", y="y").axis("x", min_span=1)
    with pytest.raises(ValueError, match="holds categories"):
        cats._scene()
