"""``axis(labels=, angle=, period=)``: how an axis's labels are set (flat, on two lines,
angled, none, every nth), at what angle, and a time axis's labels in their periods; the
layout and the image Python draws (figure.py), as the browser does (layout.mjs)."""

from __future__ import annotations

import datetime as dt
import re

import polars as pl
import pytest

from anytrellis import Trellis
from anytrellis.figure import DAY, figure_svg, layout, period_ticks, ticks

CATS = pl.DataFrame({"c": ["a rather long category", "another long one", "short", "x"] * 3,
                     "v": list(range(12)), "g": ["p", "q", "r"] * 4})  # fmt: skip
NUMS = pl.DataFrame({"x": [1.0, 25, 50, 75, 100], "y": [3.0, 1, 4, 1, 5]})
DAYS = pl.DataFrame({"d": pl.date_range(dt.date(2024, 1, 1), dt.date(2024, 12, 31), eager=True)}) \
    .with_row_index("v")  # fmt: skip


LABEL = r'<text x="([\d.]+)"[^>]*anchor="middle"[^>]*>([A-Z][a-z]{2}|2024)<'


def drawn(svg: str) -> list[str]:
    """The texts an image draws (not its title, read by screen readers)."""
    return re.findall(r"<text[^>]*>([^<]*)<", svg)


def axis_h(t: Trellis, width: float = 800) -> float:
    spec, _ = t._scene()
    return layout(spec, width).x_axis_h


def test_labels_choose_how_categories_are_set() -> None:
    def plot() -> Trellis:
        return Trellis(CATS).points(x="c", y="v")

    flat = axis_h(plot().axis("x", labels="flat"))
    wrapped = axis_h(plot().axis("x", labels="wrap"))
    angled = axis_h(plot().axis("x", labels="angle"))
    assert flat < wrapped < angled
    assert axis_h(plot().axis("x", labels="none")) < flat
    svg = figure_svg(plot().axis("x", labels="none"))
    assert not any("rather" in s for s in drawn(svg))


def test_an_angle_angles_the_labels() -> None:
    t = Trellis(CATS).points(x="c", y="v").axis("x", angle=90)
    spec, _ = t._scene()
    assert (spec["x"]["labels"], spec["x"]["angle"]) == ("angle", 90.0)
    assert "rotate(-90)" in figure_svg(t)
    assert axis_h(t) > axis_h(Trellis(CATS).points(x="c", y="v").axis("x", angle=30))
    numbers = Trellis(NUMS).points(x="x", y="y").axis("x", labels="angle")
    assert "rotate(-45)" in figure_svg(numbers)  # numbers angle too


def test_no_labels_give_their_room_to_the_panels() -> None:
    t = Trellis(NUMS).points(x="x", y="y")
    a = layout(t._scene()[0], 600)
    b = layout(t.axis("y", labels="none")._scene()[0], 600)
    assert b.panels[0].rect.w > a.panels[0].rect.w
    assert "5" not in drawn(figure_svg(t))


def test_every_nth_label_counts_from_a_fixed_point() -> None:
    every = ticks("number", 0, 100, 0, 10, pixels=800, nth=2)
    shown = [s for _, s in every if s]
    assert shown == ["0", "20", "40", "60", "80", "100"]
    panned = ticks("number", 10, 110, 0, 10, pixels=800, nth=2)
    assert [s for _, s in panned if s] == ["20", "40", "60", "80", "100"]  # the same ones
    assert len(panned) > len([s for _, s in panned if s])  # the others' ticks stay


def test_period_puts_a_time_axis_labels_in_their_periods() -> None:
    t = Trellis(DAYS).line(x="d", y="v").axis("x", period=True)
    spec, _ = t._scene()
    assert spec["x"]["period"] is True
    svg = figure_svg(t)
    at = {m[1]: float(m[0]) for m in re.findall(LABEL, svg)}
    plain = figure_svg(Trellis(DAYS).line(x="d", y="v"))
    first = {m[1]: float(m[0]) for m in re.findall(LABEL, plain)}
    common = set(at) & set(first) - {"2024"}
    assert common
    assert all(at[k] > first[k] for k in common)  # moved right, into the period


def test_code_and_reset() -> None:
    t = Trellis(CATS).points(x="c", y="v").axis("x", labels="every 2", angle=60)
    t.axis("y", labels="none")
    assert t._axis_given("x") == {"labels": "every 2", "angle": 60}
    assert t.code().endswith('    .axis("x", labels="every 2", angle=60)\n'
                             '    .axis("y", labels="none")\n)')  # fmt: skip
    t.axis("x", labels="auto", angle="auto").axis("y", reset=True)
    assert t._axis_given("x") == t._axis_given("y") == {}
    days = Trellis(DAYS).line(x="d", y="v").axis("x", period=True)
    days.axis("x", period=False)
    assert days._axis_given("x") == {}


def test_bad_labels_are_refused() -> None:
    t = Trellis(NUMS).points(x="x", y="y")
    with pytest.raises(ValueError, match="'every n'"):
        t.axis("x", labels="sideways")
    with pytest.raises(ValueError, match="lie flat"):
        t.axis("y", labels="angle")
    with pytest.raises(ValueError, match="lie flat"):
        t.axis("y", angle=30)
    with pytest.raises(ValueError, match="at most 90"):
        t.axis("x", angle=0)
    with pytest.raises(TypeError, match="True or False"):
        t.axis("x", period="yes")
    with pytest.raises(ValueError, match="wrapping is for categories"):
        Trellis(NUMS).points(x="x", y="y").axis("x", labels="wrap")._scene()
    with pytest.raises(ValueError, match="for a time axis"):
        Trellis(NUMS).points(x="x", y="y").axis("x", period=True)._scene()
    assert t._axis_given("x") == t._axis_given("y") == {}


def test_a_period_runs_to_the_next_labelled_tick() -> None:
    lo = dt.datetime(2012, 1, 1, tzinfo=dt.UTC).timestamp() * 1000
    hi = dt.datetime(2016, 1, 1, tzinfo=dt.UTC).timestamp() * 1000
    mids = period_ticks("time", lo, hi, 0, 8, pixels=800, every=["months", 6], nth=2)
    assert [s for _, s in mids] == ["2012", "2013", "2014", "2015"]
    for t, s in mids:  # each in the middle of its year: about 1 July
        middle = dt.datetime(int(s), 7, 2, tzinfo=dt.UTC).timestamp() * 1000
        assert abs(t - middle) < 2 * DAY
