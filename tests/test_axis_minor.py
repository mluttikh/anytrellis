"""``axis(minor=)``: unlabelled ticks between the ticks, with fainter gridlines, on number
and time axes (a log axis has its own); as the browser places them (ticks.ts: minorTicks,
checked on the shared cases in test_ticks.py)."""

from __future__ import annotations

import datetime as dt
import itertools
import re

import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis
from anytrellis.figure import DAY, HOUR, figure_svg, minor_ticks, number_parts, ticks

NUMS = pl.DataFrame({"x": [0.0, 25, 50, 75, 100], "y": [3.0, 1, 4, 1, 5]})


def ms(*date: int) -> float:
    return dt.datetime(*date, tzinfo=dt.UTC).timestamp() * 1000


def minors(kind: str, lo: float, hi: float, every: object, minor: int | bool,
           pixels: float = 800) -> list[float]:  # fmt: skip
    major = ticks(kind, lo, hi, 0, 10, pixels=pixels, every=every)
    return minor_ticks(kind, lo, hi, 0, major, pixels, minor)


def test_each_step_cuts_into_the_parts_that_suit_it() -> None:
    assert [number_parts(s) for s in (1, 2, 2.5, 3, 4, 5, 10, 0.2, 7)] == [
        5,
        4,
        5,
        3,
        4,
        5,
        5,
        4,
        2,
    ]
    assert minors("number", 0, 10, 2, True)[:4] == [0.5, 1, 1.5, 2.5]  # 2 into 4
    assert minors("number", 0, 10, 2, 2)[:3] == [1, 3, 5]  # or as many as given


def test_none_where_a_tick_is_or_closer_than_5_px() -> None:
    values = minors("number", 0, 100, 10, True)
    assert len(values) == 40
    assert not any(v % 10 == 0 for v in values)
    assert minors("number", 0, 100, 10, True, pixels=150) == []  # 3 px apart: none
    assert len(minors("number", 0, 100, 10, 2, pixels=150)) == 10  # 7.5 px: these


def test_time_steps_cut_into_round_times() -> None:
    week = minors("time", ms(2024, 1, 1), ms(2024, 2, 1), ["fixed", 7 * DAY], True)
    assert {(b - a) for a, b in itertools.pairwise(week)} >= {DAY}  # days
    day = minors("time", ms(2024, 1, 1), ms(2024, 1, 5), ["fixed", DAY], True)
    assert day[1] - day[0] == 6 * HOUR
    years = minors("time", ms(2010, 1, 1), ms(2016, 1, 1), ["years", 1], True)
    assert {dt.datetime.fromtimestamp(t / 1000, dt.UTC).month for t in years} == {4, 7, 10}
    halves = minors("time", ms(2010, 1, 1), ms(2016, 1, 1), ["years", 1], 2)
    assert {dt.datetime.fromtimestamp(t / 1000, dt.UTC).month for t in halves} == {7}
    assert minors("time", ms(2024, 1, 1), ms(2025, 1, 1), ["months", 3], 4) == []  # uneven


def test_ticks_given_unevenly_are_each_cut_alike() -> None:
    major = [(0.0, "a"), (10.0, "b"), (40.0, "c")]
    assert minor_ticks("number", 0, 40, 0, major, 800, 2) == [5, 25]


def test_minor_ticks_draw_marks_and_fainter_gridlines() -> None:
    faint = 'stroke-opacity="0.05"'  # 0.45 times the gridlines' 0.1, rounded
    plain = figure_svg(Trellis(NUMS).points(x="x", y="y"))
    svg = figure_svg(Trellis(NUMS).points(x="x", y="y").axis("both", minor=True))
    assert faint in svg
    assert faint not in plain
    marks = re.findall(r"V(\d+(?:\.\d+)?)", svg)  # x marks: 2 px below the panel
    assert len(marks) > len(re.findall(r"V(\d+(?:\.\d+)?)", plain))
    decades = pl.DataFrame({"x": [1.0, 2, 3, 4, 5], "y": [1.0, 3, 10, 30, 100]})
    assert faint in figure_svg(Trellis(decades).points(x="x", y="y").axis("y", scale="log"))
    off = Trellis(decades).points(x="x", y="y").axis("y", scale="log", minor=False)
    assert faint not in figure_svg(off)  # a log axis's own: off


def test_code_and_reset() -> None:
    t = Trellis(NUMS).points(x="x", y="y").axis("y", minor=4)
    assert t._scene()[0]["y"]["minor"] == 4
    assert t.code().endswith('    .axis("y", minor=4)\n)')
    t.axis("y", minor="auto")
    assert t._axis_given("y") == {}
    assert "minor" not in t._scene()[0]["y"]


def test_bad_minor_ticks_are_refused() -> None:
    t = Trellis(NUMS).points(x="x", y="y")
    with pytest.raises(ValueError, match="2 to 20 parts"):
        t.axis("y", minor=1)
    with pytest.raises(TypeError, match="a number of parts or a list"):
        t.axis("y", minor=2.5)  # ty: ignore[invalid-argument-type]
    with pytest.raises(ValueError, match="holds categories"):
        Trellis(NUMS.with_columns(c=pl.col("x").cast(str))).points(x="c", y="y") \
            .axis("x", minor=True)._scene()  # fmt: skip
    with pytest.raises(ValueError, match="give True, False or the positions"):
        Trellis(NUMS).points(x="x", y="y").axis("y", scale="log", minor=4)._scene()
    assert t._axis_given("y") == {}


GRID = [-18.383, -14.2, -9.7, -5.1, -2.3, 0, 2.3, 5.1, 9.7, 14.2, 18.383]


def at(given: list[float], lo: float, hi: float, pixels: float = 320,
       major: tuple[float, ...] = ()) -> list[float]:  # fmt: skip
    return minor_ticks("number", lo, hi, 0, [(m, "") for m in major], pixels, given)


def test_positions_given_are_drawn_but_where_a_tick_is() -> None:
    assert at(GRID, -20, 20) == GRID
    assert at(GRID, -20, 20, major=(-18.383, 0, 18.38)) == [  # 18.38: within half a px
        v for v in GRID if v not in (-18.383, 0, 18.383)
    ]
    assert at(GRID, 0, 10) == [0, 2.3, 5.1, 9.7]  # those in view


def test_positions_cover_at_most_a_fifth_of_the_axis() -> None:
    even = [float(v) for v in range(101)]
    assert at(even, 0, 100, pixels=500) == even  # 5 px apart, as minor=5 would be
    assert at(even, 0, 100, pixels=490) == []
    assert at(even, 0, 50, pixels=490) == even[:51]  # zoomed in
    cluster = sorted([50 + i * 0.03 for i in range(40)] + [i * 5.2 for i in range(20)])
    assert at(cluster, 0, 100) == cluster  # a cluster is one band: the others stay
    assert at([*GRID, 18.4], -20, 20) == [*GRID, 18.4]  # as one close pair


def test_positions_on_each_kind_of_axis() -> None:
    def spec(minor: object, scale: str = "linear", x: object = "x") -> object:
        t = Trellis(NUMS.with_columns(d=pl.date_range(dt.date(2024, 1, 1), dt.date(2024, 1, 5))))
        t.points(x=x, y="y").axis("x", scale=scale, minor=minor)  # ty: ignore[invalid-argument-type]
        axis = t._scene()[0]["x"]
        figure_svg(t)
        return [v + axis["origin"] for v in axis["minor"]]

    for given in ([5, 2, 2], np.array([2, 5]), np.array([2, 5], "f4"), pl.Series([5.0, 2.0])):
        assert spec(given) == pytest.approx([2, 5])
    assert spec([]) == []
    assert spec([9, 99], "symlog") == pytest.approx([1, 2])
    assert spec([4, 9], "sqrt") == pytest.approx([2, 3])
    assert spec([dt.date(2024, 1, 2), "2024-01-04"], x="d") == [ms(2024, 1, 2), ms(2024, 1, 4)]
    log = Trellis(pl.DataFrame({"x": [1.0, 1000], "y": [1, 2]})).points(x="x", y="y")
    log.axis("x", scale="log", minor=[31.5, 125])
    assert log._scene()[0]["x"]["minor"] == pytest.approx(np.log10([31.5, 125]))


def test_positions_keep_the_range_and_come_back_in_code() -> None:
    plain = Trellis(NUMS).points(x="x", y="y")
    t = Trellis(NUMS).points(x="x", y="y").axis("x", minor=np.array([-500, 30]))
    assert t._scene()[0]["panels"] == plain._scene()[0]["panels"]
    assert t.code().endswith('    .axis("x", minor=[-500, 30])\n)')


def test_bad_positions_are_refused() -> None:
    t = Trellis(NUMS).points(x="x", y="y")
    with pytest.raises(TypeError, match="have no labels"):
        t.axis("x", minor={1: "one"})  # ty: ignore[invalid-argument-type]
    for bad in ([1, None], [float("nan")], np.array([1, np.inf]), [np.datetime64("NaT", "D")]):
        with pytest.raises(ValueError, match="is not a position"):
            t.axis("x", minor=bad)
    with pytest.raises(ValueError, match="2 dimensions"):
        t.axis("x", minor=np.ones((2, 2)))
    with pytest.raises(ValueError, match=r"minor=\.\.\.\): the x axis holds numbers"):
        Trellis(NUMS).points(x="x", y="y").axis("x", minor=["a"])._scene()
    with pytest.raises(ValueError, match="holds categories"):
        Trellis(NUMS.with_columns(c=pl.col("x").cast(str))).points(x="c", y="y") \
            .axis("x", minor=["0.0"])._scene()  # fmt: skip
    with pytest.raises(ValueError, match="give the positions"):
        Trellis(NUMS).points(x="x", y="y").axis("x", scale="sqrt", minor=True)._scene()
    assert t._axis_given("x") == {}


def test_ticks_take_numpy_numbers_of_any_width() -> None:
    for given in (np.arange(3), np.arange(3, dtype="f4"), np.arange(3, dtype="u1")):
        t = Trellis(NUMS).points(x="x", y="y").axis("x", ticks=given)
        assert [label for _, label in t._scene()[0]["x"]["ticks"]] == ["0", "1", "2"]
    named = Trellis(NUMS).points(x="x", y="y").axis("x", ticks={np.int64(50): "half"})
    assert named._scene()[0]["x"]["ticks"][0][1] == "half"


def test_numpy_dates_come_back_in_code() -> None:
    days = np.array(["2024-01-02T06", "2024-01-03"], "datetime64[ns]")
    data = pl.DataFrame({"d": [dt.date(2024, 1, 1), dt.date(2024, 1, 5)], "y": [1, 2]})
    t = Trellis(data).points(x="d", y="y").axis("x", ticks=days, minor=days)
    axis = t._scene()[0]["x"]
    want = [ms(2024, 1, 2, 6), ms(2024, 1, 3)]
    assert [v + axis["origin"] for v in axis["minor"]] == want
    assert [v + axis["origin"] for v, _ in axis["ticks"]] == want
    assert t.code().count("datetime.datetime(2024, 1, 2, 6, 0)") == 2
