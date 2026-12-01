"""``axis(minor=)``: unlabelled ticks between the ticks, with fainter gridlines, on number
and time axes (a log axis has its own); as the browser places them (ticks.ts: minorTicks,
checked on the shared cases in test_ticks.py)."""

from __future__ import annotations

import datetime as dt
import itertools
import re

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
    with pytest.raises(TypeError, match="True, False or a number of parts"):
        t.axis("y", minor=2.5)  # ty: ignore[invalid-argument-type]
    with pytest.raises(ValueError, match="holds categories"):
        Trellis(NUMS.with_columns(c=pl.col("x").cast(str))).points(x="c", y="y") \
            .axis("x", minor=True)._scene()  # fmt: skip
    with pytest.raises(ValueError, match="give True or False"):
        Trellis(NUMS).points(x="x", y="y").axis("y", scale="log", minor=4)._scene()
    assert t._axis_given("y") == {}
