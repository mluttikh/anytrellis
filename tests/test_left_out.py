"""Rows a plot can't draw: counted, and said in the description, the spec and images."""

from __future__ import annotations

import math
from typing import Any

import duckdb
import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis, concat, pairs
from anytrellis.datasets import load
from anytrellis.figure import figure_svg

DATA: dict[str, Any] = {
    "x": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
    "y": [1.0, 2.0, math.nan, math.inf, -1.0, 0.0],
    "z": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
    "size": [1.0, 2.0, 3.0, math.nan, 0.0, 9.0],
    "g": ["a", "b", None, "a", "b", "a"],
}


def test_each_reason_is_counted_and_matches_what_is_drawn() -> None:
    linear = {("y", "missing"): 1, ("y", "infinite"): 1}
    for scale, more in (("linear", {}), ("log", {("y", "0 or less"): 2}),
                        ("sqrt", {("y", "below 0"): 1}), ("symlog", {})):  # fmt: skip
        t = Trellis(DATA).points(x="x", y="y").axis("y", scale=scale)
        assert t.left_out == {**linear, **more}
        assert t._scene()[0]["layers"][0]["count"] == 6 - sum(t.left_out.values())


@pytest.mark.parametrize("mark", ["line", "points", "bars", "area", "rug", "hist", "density"])
def test_every_kind_of_mark(mark: str) -> None:
    one = mark in ("rug", "hist", "density")
    t = getattr(Trellis(DATA), mark)(**({"x": "y"} if one else {"x": "x", "y": "y"}))
    assert t.left_out == {("y", "missing"): 1, ("y", "infinite"): 1}


def test_a_row_counts_once_at_its_first_reason() -> None:
    data = {"x": [math.nan, 0.0, 1.0], "y": [math.nan, 1.0, 1.0]}
    t = Trellis(data).points(x="x", y="y").axis("x", scale="log")
    assert t.left_out == {("x", "missing"): 1, ("x", "0 or less"): 1}


def test_nothing_left_out_says_nothing() -> None:
    t = Trellis(DATA, wrap="g").points(x="g", y="z")  # a missing g: a category
    assert t.left_out == {}
    assert "left_out" not in t._scene()[0]
    assert "not shown" not in t.description
    near = Trellis(DATA).points(x="x", y="z").axis("x", limits=(2, 3))
    assert near.left_out == {}  # out of view, not left out


def test_a_point_without_a_size_is_not_drawn() -> None:
    assert Trellis(DATA).points(x="x", y="z", size="size").left_out == {("size", "missing"): 1}


def test_the_words() -> None:
    t = Trellis(DATA, labels={"y": "Dose"}).points(x="x", y="y").axis("y", scale="log")
    said = ("4 of 6 rows not shown: Dose is missing (1), Dose is infinite (1), "
            "Dose is 0 or less on a log axis (2)")  # fmt: skip
    assert t._scene()[0]["left_out"] == {"short": "4 rows not shown", "text": said}
    assert f"6 rows. {said}." in t.description
    assert "Dose is missing (1)" in figure_svg(t, width=900)


def test_rows_that_another_layer_draws() -> None:
    t = Trellis(DATA).line(x="x", y="y").line(x="x", y="z")
    left = t._scene()[0]["left_out"]
    assert left["short"] == "2 rows not fully shown"
    assert left["text"].startswith("2 of 6 rows not fully shown: y is missing (1)")
    same = Trellis(DATA).line(x="x", y="y").points(x="x", y="y")
    assert same._scene()[0]["left_out"]["short"] == "2 rows not shown"


def test_a_layers_own_table_is_named() -> None:
    fit = {"x": [1.0, 2.0, 3.0], "y": [1.0, math.nan, 2.0]}
    t = Trellis(DATA).points(x="x", y="z").line(fit, x="x", y="y", name="fit")
    assert t._scene()[0]["left_out"]["text"] == "1 of 3 rows not shown in fit: y is missing (1)"


def test_repeated_columns_count_values_and_pairs_rows() -> None:
    cars = load("cars")
    t = Trellis(cars, repeat=["mpg", "horsepower"]).points(x="weight", y="value")
    values = t._tables[id(t._layers[0])].column("value").values
    missing = int(np.isnan(values).sum())
    assert t._scene()[0]["left_out"]["short"] == f"{missing} values not shown"
    p = pairs({"a": [1.0, 2.0, math.nan], "b": [1.0, 2.0, 3.0], "c": [3.0, 2.0, 1.0]})
    assert p.left_out == {("a", "missing"): 1}
    assert p._scene()[0]["left_out"]["short"] == "1 row not fully shown"
    assert " 3 rows. 1 of 3 rows not fully shown: a is missing (1)." in p.description


@pytest.mark.parametrize("scale", ["linear", "log", "sqrt"])
def test_a_database_counts_the_same_without_reading_the_rows(scale: str) -> None:
    frame = pl.DataFrame({**DATA, "i": [1, None, 3, 0, -5, 6], "n": [None, 1.0, *DATA["x"][2:]]})
    said = []
    for data, load_ in ((frame, "all"), (duckdb.sql("select * from frame"), "pages")):
        t = Trellis(data, wrap="g", load=load_).points(x="x", y="y").line(x="i", y="n")
        t.axis("y", scale=scale).axis("x", scale=scale)
        said.append((t.left_out, t._scene()[0]["left_out"]))
        if load_ == "pages":
            assert t._data is not None
            assert t._data._n is None
    assert said[0] == said[1]


def test_the_note_can_be_left_out_of_the_header_and_images() -> None:
    t = Trellis(DATA, left_out_note=False).points(x="x", y="y")
    assert "left_out" not in t._scene()[0]
    assert "2 of 6 rows not shown" in t.description
    assert ">2 of 6 rows not shown" not in figure_svg(t, width=900)
    assert t.left_out
    assert "left_out_note=False" in t.code()


def test_each_plot_of_a_figure_says_its_own(tmp_path: Any) -> None:
    fig = concat(Trellis(DATA).points(x="x", y="y"), Trellis(DATA).points(x="x", y="z"))
    svg = fig.save_svg(tmp_path / "f.svg", width=1000).read_text()
    assert svg.count(">2 of 6 rows not shown") == 1


def test_a_scale_set_later_is_counted_again() -> None:
    t = Trellis(DATA).points(x="x", y="y")
    assert len(t.left_out) == 2
    assert ("y", "0 or less") in t.axis("y", scale="log").left_out
