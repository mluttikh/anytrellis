"""The first minutes: clear errors for what isn't a column's name, plots without rows, and
facet levels without rows."""

from __future__ import annotations

import warnings
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import polars as pl
import pytest

from anytrellis import Trellis, pairs
from anytrellis.figure import figure_svg

DF = pl.DataFrame({"x": [1.0, 2.0], "y": [1.0, 2.0], "g": ["a", "b"]})
NONE = DF.head(0)
ENUM = DF.with_columns(pl.col("g").cast(pl.Enum(["z", "b", "c", "a"])))
XY: dict[str, Any] = {"x": "x", "y": "y"}


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ({"x": DF["x"]}, "not its values: x='x'"),
        ({"x": DF.to_pandas()["x"]}, "not its values: x='x'"),
        ({"x": pl.col("x")}, "not an expression: x='x'"),
        ({"x": pl.col("x").log()}, "not an expression: add it to the table first"),
        ({"x": [1, 2]}, "not its values: put them in the plot's table"),
        ({"x": np.arange(2)}, "not its values: put them in the plot's table"),
        ({"color": DF["g"]}, "not its values: color='g'"),
        ({"group": pl.col("g")}, "not an expression: group='g'"),
        ({"tooltip": ["g", DF["x"]]}, "not its values: tooltip='x'"),
    ],
)
def test_a_marks_columns_are_names(given: Any, said: str) -> None:
    key = next(iter(given))
    with pytest.raises(TypeError) as e:
        Trellis(DF).points(**{**XY, **given})
    assert str(e.value).startswith(f"points({key}=...) takes a column's name, ")
    assert said in str(e.value)


@pytest.mark.parametrize("key", ["wrap", "row", "col", "page", "link"])
def test_a_plots_columns_are_names(key: str) -> None:
    for value in (DF["g"], DF.to_pandas()["g"], pl.col("g")):
        given: dict[str, Any] = {key: value}
        with pytest.raises(TypeError, match=rf"Trellis\({key}=\.\.\.\).*{key}='g'"):
            Trellis(DF, **given)


def test_a_database_expression_is_named_too() -> None:
    with pytest.raises(TypeError, match="not an expression"):
        Trellis(DF).points(x=duckdb.ColumnExpression("x"), y="y")  # ty: ignore[invalid-argument-type]


def test_names_in_an_array_and_values_of_rules_still_work() -> None:
    frame = DF.to_pandas()
    names: Any = frame.columns[:2]
    assert Trellis(frame, repeat=names).points(x="g", y="value").panels() == ["x", "y"]
    assert Trellis(DF, wrap=np.array(["g"])).points(**XY).panels() == ["a", "b"]  # ty: ignore[invalid-argument-type]
    Trellis(DF).points(**XY).rule(x=DF["x"]).rule(y=[1, 2])._scene()


MARKS = ["points", "line", "bars", "area", "rect", "smooth", "hexbin", "contour", "errorbar",
         "horizon", "box", "violin", "hist", "density", "ecdf", "rug"]  # fmt: skip


@pytest.mark.parametrize("mark", MARKS)
@pytest.mark.parametrize("facets", [{}, {"wrap": "g"}, {"row": "g"}, {"page": "g"}])
def test_every_mark_without_rows(mark: str, facets: Any) -> None:
    by: dict[str, Any] = (
        {"x": "x"} if mark in ("hist", "density", "ecdf", "rug")
        else {"x": "g", "y": "y"} if mark in ("box", "violin") else XY
    )  # fmt: skip
    t = getattr(Trellis(NONE, **facets), mark)(**by)
    spec = t._scene()[0]
    assert spec["empty"] == "No rows to show"
    assert len(spec["panels"]) == 1
    assert t.description.endswith("No rows to show.")
    assert ">No rows to show<" in figure_svg(t, width=500)


def test_a_colour_without_rows() -> None:
    t = Trellis(NONE, wrap="g").points(**XY, color="g", shape="g", size="x")
    assert t._scene()[0]["empty"]


def test_no_rows_from_a_database_or_left_out_or_in_pairs() -> None:
    con = duckdb.connect()
    con.register("t", NONE)
    for load in ("all", "pages"):
        t = Trellis(con.table("t"), wrap="g", load=load).points(**XY)
        assert t._scene()[0]["empty"]
    gone = Trellis({"x": [1.0, 2.0], "y": [0.0, -1.0]}).points(**XY).axis("y", scale="log")
    assert gone._scene()[0]["empty"]
    assert gone._scene()[0]["left_out"]
    assert pairs(NONE.select("x", "y"))._scene()[0]["empty"]


def test_some_rows_are_not_none() -> None:
    assert "empty" not in Trellis(DF).points(**XY)._scene()[0]
    assert "empty" not in Trellis(DF).points(**XY).line(NONE, **XY)._scene()[0]
    assert "empty" not in Trellis(NONE).points(**XY).line(DF, **XY)._scene()[0]
    assert "empty" not in Trellis(DF).rule(y=0)._scene()[0]


@pytest.mark.parametrize("facet", ["wrap", "row", "col", "page"])
def test_levels_without_rows_are_said(facet: str) -> None:
    by: dict[str, Any] = {facet: "g"}
    t = Trellis(ENUM, **by).points(**XY)
    note = t._scene()[0]["levels_absent"]
    assert note["short"] == "2 of 4 levels have no rows"
    assert note["text"].startswith("No rows, so no panel, for g: z, c.")
    assert "2 of 4 levels have no rows" in t.description


def test_the_note_lists_five_and_can_be_left_out() -> None:
    many = pl.Enum([f"s{i}" for i in range(50)])
    df = DF.with_columns(g=pl.Series(["s1", "s2"]).cast(many))
    text = Trellis(df, wrap="g").points(**XY)._scene()[0]["levels_absent"]["text"]
    assert "s0, s3, s4, s5, s6 and 43 more" in text
    quiet = Trellis(df, wrap="g", left_out_note=False).points(**XY)
    assert "levels_absent" not in quiet._scene()[0]
    assert "levels_absent" not in Trellis(DF, wrap="g").points(**XY)._scene()[0]


@pytest.mark.parametrize("facet", ["wrap", "row", "col", "page"])
def test_a_panel_for_every_level(facet: str) -> None:
    by: dict[str, Any] = {facet: "g", "empty": "levels"}
    for data in (ENUM, ENUM.to_pandas()):
        t = Trellis(data, **by).points(**XY)
        assert t.panels() == ["z", "b", "c", "a"]
        assert "levels_absent" not in t._scene()[0]
        figure_svg(t, width=700)


def test_a_panel_for_every_level_listed_in_order() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        t = Trellis(DF, wrap="g", empty="levels").order("g", ["c", "b"]).points(**XY)
        assert t.panels() == ["c", "b", "a"]
        two = Trellis(ENUM.with_columns(h=pl.lit("h")), wrap=["g", "h"], empty="levels")
        assert len(two.points(**XY).panels()) == 4


@pytest.mark.parametrize("load", ["all", "pages"])
def test_a_duckdb_enum_keeps_its_order(load: Any) -> None:
    con = duckdb.connect()
    con.register("f", DF)
    con.execute("create type z as enum('z', 'b', 'c', 'a')")
    con.execute("create table t as select x, y, g::z as g from f")
    t = Trellis(con.table("t"), wrap="g", load=load).points(**XY, color="g")
    assert t.panels() == ["b", "a"]
    spec = t._scene()[0]
    assert spec["legends"][0]["labels"] == ["b", "a"]
    assert spec["levels_absent"]["short"] == "2 of 4 levels have no rows"
    every = Trellis(con.table("t"), wrap="g", load=load, empty="levels").points(**XY)
    assert every.panels() == ["z", "b", "c", "a"]
    assert [p.index for p in every._grid.panels] == [0, 1, 2, 3]


def test_a_pandas_categorical_filtered() -> None:
    df = pd.DataFrame({"x": [1.0], "y": [1.0], "g": pd.Categorical(["a"], ["a", "b"])})
    assert Trellis(df, wrap="g").points(**XY)._scene()[0]["levels_absent"]
    df["g"] = df["g"].cat.remove_unused_categories()
    assert "levels_absent" not in Trellis(df, wrap="g").points(**XY)._scene()[0]
