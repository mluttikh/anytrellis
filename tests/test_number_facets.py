"""Number columns as facets: split into ranges by ``cut()``, or by the plot itself when they
hold amounts; in memory and in a database alike."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import polars as pl
import pytest

import anytrellis as at
from anytrellis import Trellis
from anytrellis.figure import figure_svg
from anytrellis.ranges import is_quantity, range_labels, rounded

XY: dict[str, Any] = {"x": "x", "y": "y"}
N = 400


def frame(**more: Any) -> pl.DataFrame:
    rng = np.random.default_rng(3)
    z = rng.gamma(2.0, 30.0, N).round(3)
    return pl.DataFrame({"x": np.arange(N), "y": rng.random(N), "z": z,
                         "w": z.astype(int) + 1000, "few": rng.choice([0.1, 0.2, 0.5], N),
                         "lot": np.repeat(np.arange(20), N // 20),
                         "g": rng.choice(["a", "b"], N), **more})  # fmt: skip


def in_duckdb(df: pl.DataFrame) -> Any:
    con = duckdb.connect()
    con.register("df_arrow", df.to_arrow())
    return con.sql("select * from df_arrow")


SOURCES: dict[str, Callable[[pl.DataFrame], Any]] = {
    "polars": lambda d: d,
    "pandas": lambda d: d.to_pandas(),
    "dict": lambda d: {c: d[c].to_numpy() for c in d.columns},
    "lazy": lambda d: d.lazy(),
    "duckdb": in_duckdb,
}


def note(t: Trellis) -> Any:
    return t._scene()[0].get("ranges")


@pytest.mark.parametrize(
    ("column", "split"), [("z", True), ("w", True), ("few", False), ("lot", False), ("g", False)]
)
@pytest.mark.parametrize("source", SOURCES)
def test_amounts_are_split_and_names_are_not(source: str, column: str, split: bool) -> None:
    t = Trellis(SOURCES[source](frame()), wrap=column).points(**XY)
    assert (note(t) is not None) is split
    if split:
        assert len(t.panels()) == 4
        assert note(t)["short"] == f"4 ranges of {column}"
        assert f"as_category('{column}')" in note(t)["text"]
        counts = t.stats()["rows"]
        assert sum(counts) == N
        assert min(counts) > 0.8 * N / 4
    else:
        assert len(t.panels()) == frame()[column].n_unique()


@pytest.mark.parametrize(
    ("rows", "distinct", "whole", "spread", "split"),
    [(400, 12, False, 0.0, False), (400, 13, False, 0.0, True), (26, 13, True, 0.0, False),
     (25, 13, True, 0.3, True), (100_000, 300, True, 0.5, False),
     (100_000, 300, True, 0.7, True), (100_000, 12, True, 0.7, False),
     (0, 0, True, 0.0, False)],
)  # fmt: skip
def test_the_rule(rows: int, distinct: int, whole: bool, spread: float, split: bool) -> None:
    assert is_quantity(rows, distinct, whole, spread) is split


def column(z: Any) -> pl.DataFrame:
    return pl.DataFrame({"z": z, "x": np.arange(len(z)), "y": np.arange(len(z))})


@pytest.mark.parametrize("rows", [300, 30_000])
@pytest.mark.parametrize("source", [lambda d: d, in_duckdb])
def test_more_rows_change_nothing(rows: int, source: Callable[[pl.DataFrame], Any]) -> None:
    rng = np.random.default_rng(1)
    price = Trellis(source(column(rng.lognormal(5, 1, rows).round())), wrap="z").points(**XY)
    assert len(price.panels()) == 4
    hour = Trellis(source(column(np.arange(rows) % 24)), wrap="z").points(**XY)
    assert len(hour.panels()) == 24
    assert note(hour) is None


def test_many_panels_are_said() -> None:
    t = Trellis(column(np.arange(600) % 60), wrap="z").points(**XY)
    assert note(t)["short"] == "a panel for each z"
    assert "60 different whole numbers" in note(t)["text"]
    assert note(t.as_category("z")) is None


RAIN = [0.0] * 60 + [round(0.2 * i, 1) for i in range(1, 41)]


@pytest.mark.parametrize("source", SOURCES)
def test_a_frequent_value_has_its_own_range(source: str) -> None:
    t = Trellis(SOURCES[source](column(RAIN)), wrap="z").points(**XY)
    assert t.panels()[0] == "0"
    assert t.panels()[1].startswith("over 0 to ")
    assert len(t.panels()) == 4
    assert note(t)["short"] == "4 ranges of z"
    assert t.stats()["rows"][0] == 60
    assert min(t.stats()["rows"][1:]) >= 12
    whole = Trellis(SOURCES[source](column([0] * 60 + [*range(1, 41)])), wrap="z").points(**XY)
    assert whole.panels()[:2] == ["0", "1 to 14"]
    assert note(whole)["short"] == "4 ranges of z"
    for plot in (t, whole):  # no word of numbers under 0: there are none
        assert "levels_absent" not in plot._scene()[0]


@pytest.mark.parametrize(
    ("z", "into", "panels"),
    [
        ([0.5, 0.5, 0.5, 1.5, 2.5], 2, ["0.5", "over 0.5"]),
        ([1, 2, 5, 5, 5, 5, 5, 7, 9], 3, ["under 5", "5", "6 or more"]),
        ([1.5, 5, 5, 5, 5, 5, 7, 9], 3, ["under 5", "5", "over 5"]),
        ([0.1, 0.2, 0.5] * 4, 4, ["0.1", "0.2", "0.5"]),
        ([0, 1] * 4 + [2], 3, ["0", "1", "2 or more"]),
        ([3, 3, 3], 4, ["3"]),
        ([1, 3, 3, 3], 2, ["under 3", "3"]),
    ],
)
def test_frequent_values_between_others(z: Any, into: int, panels: list[str]) -> None:
    for source in (pl.DataFrame, in_duckdb):
        t = Trellis(source(column(z)), wrap=at.cut("z", into)).points(**XY)
        assert t.panels() == panels
        assert "levels_absent" not in t._scene()[0]


def test_a_frequent_value_is_that_value_in_every_table() -> None:
    t = Trellis(column(RAIN), wrap="z").points(**XY)
    t.points({"z": [-1.0, 0.0, 0.05], "x": [0, 0, 0], "y": [0, 0, 0]}, name="own", **XY)
    t._scene()
    assert t.panels()[:2] == ["under 0", "0"]
    own = next(g for lr, _, g in t._geometry if g and lr.name == "own")
    assert own.panel.tolist() == [0, 1, 2]


def test_ranges_of_a_width() -> None:
    df = column([12, 49, 50, 149, 260])
    for source in (pl.DataFrame, in_duckdb, pl.DataFrame.lazy):
        t = Trellis(source(df), wrap=at.cut("z", width=50)).points(**XY)
        assert t.panels() == ["0 to 49", "50 to 99", "100 to 149", "250 to 299"]
        assert t.stats()["rows"] == [2, 1, 1, 1]
        assert note(t) is None
        assert 'wrap=cut("z", width=50)' in t.code()
        assert "150 to 199, 200 to 249." in t._scene()[0]["levels_absent"]["text"]
    tenths = Trellis(column([-0.25, 0.3, 0.65]), wrap=at.cut("z", width=0.1)).points(**XY)
    assert tenths.panels() == ["-0.3 to -0.2", "0.3 to 0.4", "0.6 to 0.7"]
    most = Trellis(in_duckdb(column(np.arange(200))), wrap=at.cut("z", width=1)).points(**XY)
    assert most.panels() == [str(i) for i in range(200)]
    with pytest.raises(ValueError, match="greater width"):
        Trellis(df, wrap=at.cut("z", width=0.01)).points(**XY).panels()


@pytest.mark.parametrize("load", ["all", "pages"])
@pytest.mark.parametrize("into", [3, [20, 50, 90], [20.5, 90]])
def test_a_database_splits_as_memory_does(into: Any, load: str) -> None:
    values = frame()["z"].to_list()
    df = frame(z=[None if i % 50 == 0 else v for i, v in enumerate(values)])
    facet = at.cut("z", into)
    here = Trellis(df, wrap=facet, rows=1, cols=2).points(**XY)
    there = Trellis(in_duckdb(df), wrap=facet, rows=1, cols=2, load=load).points(**XY)
    assert there.panels() == here.panels()
    assert here.panels()[-1] == "(missing)"
    assert there.stats()["rows"] == here.stats()["rows"]
    for t in (here, there):
        t.select(y=(0, 0.5), panel=t.panels()[1])
    got: Any = there.selected()
    got = got.pl() if hasattr(got, "pl") else pl.DataFrame(got)
    assert got.columns == df.columns  # no column of ranges among them
    assert sorted(got["x"]) == sorted(here.selected()["x"])
    assert there.show_page(2).panels() == here.panels()


def test_ranges_start_at_their_first_number() -> None:
    df = {"z": [1, 9, 10, 11, 20, 99], "x": range(6), "y": range(6)}
    t = Trellis({k: np.array(v) for k, v in df.items()}, wrap=at.cut("z", [10, 20])).points(**XY)
    assert t.panels() == ["under 10", "10 to 19", "20 or more"]
    assert t.stats()["rows"] == [2, 2, 2]
    assert note(t) is None  # asked for


def test_labels() -> None:
    assert range_labels((75, 95), True) == ("under 75", "75 to 94", "95 or more")
    assert range_labels((75, 76), True) == ("under 75", "75", "76 or more")
    assert range_labels((0.5, 1.0), False) == ("under 0.5", "0.5 to 1", "1 or more")
    assert range_labels((7.5, 9.0), True) == ("under 7.5", "7.5 to 9", "9 or more")
    assert range_labels((0, 1, 5), True) == ("under 0", "0", "1 to 4", "5 or more")
    assert range_labels((0, 0, 2), False) == ("under 0", "0", "over 0 to 2", "2 or more")


def test_labels_of_large_numbers() -> None:
    assert range_labels((5e6, 1.1e9), True) == ("under 5M", "5M to 1.1G", "1.1G or more")
    assert range_labels((8e5, 1.2e6), False) == ("under 800000", "800000 to 1.2M", "1.2M or more")
    assert range_labels((5e6, 12345678), True)[1] == "5000000 to 12345677"  # no short form


def test_breaks_are_round_and_part_something() -> None:
    assert rounded([0.2517, 0.499, 0.741], 0.0, 1.0, False) == (0.25, 0.5, 0.75)
    assert rounded([75.5, 95, 129], 46, 230, True) == (75, 95, 130)
    assert rounded([0, 0, 3], 0, 9, True) == (3,)  # most of them 0: that isn't parted
    assert rounded([5, 5, 5], 5, 5, True) == ()


def test_infinite_and_missing_values() -> None:
    z = [-np.inf, 1.5, 2.5, np.inf, np.nan, None]
    df = pl.DataFrame({"z": z, "x": range(6), "y": range(6)}, strict=False)
    for data in (df, in_duckdb(df)):
        t = Trellis(data, wrap=at.cut("z", [2])).points(**XY)
        assert t.panels() == ["under 2", "2 or more", "(missing)"]
        assert t.stats()["rows"] == [2, 2, 2]


def test_nothing_to_split() -> None:
    for z in ([], [None, None], [3.0, 3.0]):
        df = pl.DataFrame({"z": z, "x": [1.0] * len(z), "y": [1.0] * len(z)},
                          schema_overrides={"z": pl.Float64})  # fmt: skip
        for data in (df, in_duckdb(df)):
            assert len(Trellis(data, wrap=at.cut("z")).points(**XY).panels()) == 1


def test_integers_and_decimals_of_a_database() -> None:
    con = duckdb.connect()
    con.execute("create table t as select i as x, i as y, i as n, (i / 7)::decimal(9, 3) as d "
                "from range(200) r(i)")  # fmt: skip
    for column in ("n", "d"):
        t = Trellis(con.table("t"), wrap=column, load="pages").points(**XY)
        here = Trellis(con.table("t").pl(), wrap=column).points(**XY)
        assert t.panels() == here.panels()
        assert t.stats()["rows"] == here.stats()["rows"]
        assert min(here.stats()["rows"]) > 40


def test_a_single_page_from_a_database_has_statistics() -> None:
    t = Trellis(in_duckdb(frame()), wrap="g", load="pages").points(**XY)
    here = Trellis(frame(), wrap="g").points(**XY)
    assert t.stats()["rows"] == here.stats()["rows"]
    assert "anytrellis-embed" in t._embed_html()


def test_rows_columns_and_pages() -> None:
    t = Trellis(frame(), row=at.cut("z", 2), col="g", page=at.cut("w", 3)).points(**XY)
    spec = t._scene()[0]
    assert len(spec["panels"]) == 2 * 2 * 3
    assert spec["grid"]["row_title"] == "z"
    assert "__range_of" not in str(spec)
    assert "panels by range of z (2 rows) and g (2 columns), a page per range of w" in t.description


def test_what_says_that_each_value_is_meant() -> None:
    df = frame()
    values = df["w"].n_unique()
    cats = Trellis(df, wrap="w").points(**XY).as_category("w")
    listed = Trellis(df, wrap="w").points(**XY).order("w", [1100, 1050])
    named = Trellis(df.with_columns(name=pl.format("w {}", "w")), wrap="w", strip_label="name")
    given = Trellis(df, wrap="w").points(**XY)
    given.panel_stats(df.group_by("w").agg(pl.len().alias("n")))
    for t in (cats, listed, named.points(**XY), given):
        assert len(t.panels()) == values
        assert note(t) is None


def test_ordered_and_taken_back() -> None:
    t = Trellis(frame(), wrap="z").points(**XY)
    up = t.panels()
    assert t.order("z", descending=True, by="mean", of="z").panels() == up[::-1]
    each = Trellis(frame(), wrap="z").points(**XY)
    assert len(each.panels()) == 4
    assert len(each.as_category("z").panels()) > 100
    cut = Trellis(frame(), wrap=at.cut("z", [20, 50])).points(**XY)
    assert cut.order("z", ["50 or more"]).panels() == ["50 or more", "under 20", "20 to 50"]


def test_a_layers_own_table_goes_by_the_same_ranges() -> None:
    t = Trellis(frame(), wrap=at.cut("z", [20, 50])).points(**XY)
    t.points({"z": [5.0, 60.0], "x": [0, 0], "y": [0, 0]}, name="numbers", **XY)
    t.points({"z": ["20 to 50"], "x": [0], "y": [0]}, name="ranges", **XY)
    t._scene()
    assert t.panels() == ["under 20", "20 to 50", "50 or more"]
    panels = {lr.name: g.panel.tolist() for lr, _, g in t._geometry if g}
    assert panels["numbers"] == [0, 2]
    assert panels["ranges"] == [1]


def test_statistics_per_range() -> None:
    t = Trellis(frame(), wrap=at.cut("z", [20, 50]), rows=1).points(**XY)
    t.panel_stats({"z": ["under 20", "20 to 50", "50 or more"], "risk": [1, 2, 3]})
    assert t.stats()["risk"] == [1, 2, 3]
    assert "z" not in t.stats()


def test_the_column_keeps_its_numbers_elsewhere() -> None:
    t = Trellis(frame(), wrap="z", strip_label="z: {z}").points(x="z", y="y", color="z")
    spec = t._scene()[0]
    assert spec["x"]["kind"] != "band"
    assert spec["legends"][0]["kind"] != "category"
    assert spec["panels"][0]["strip"] == f"z: {t.panels()[0]}"
    assert t._table_view()["panels"]["rows"][0][0] == t.panels()[0]


def test_repeat_counts_each_row_once() -> None:
    t = Trellis(frame(), repeat=["x", "y"], col="w").points(x="z", y="value")
    assert note(t)["short"] == "4 ranges of w"


def test_code_images_and_saved_pages() -> None:
    t = Trellis(frame(), wrap=at.cut("z", [20, 50])).points(**XY)
    assert 'wrap=cut("z", [20, 50])' in t.code()
    assert 'wrap=cut("z")' in Trellis(frame(), wrap=at.cut("z")).points(**XY).code()
    assert "20 to 50" in figure_svg(t, width=600)
    assert "__range_of" not in t._embed_html()
    two = at.link(t, Trellis(in_duckdb(frame()), wrap="z", load="pages").points(**XY), on="g")
    assert "__range_of" not in two.to_html()


def test_labels_name_the_column() -> None:
    t = Trellis(frame(), wrap="z", labels={"z": "Dose"}).points(**XY)
    assert note(t)["short"] == "4 ranges of Dose"
    assert "one panel per range of Dose (4)" in t.description


@pytest.mark.parametrize(
    ("make", "said"),
    [
        (lambda: at.cut("z", 1), "at least 2"),
        (lambda: at.cut("z", []), "at least one"),
        (lambda: at.cut("z", [2, 1]), "higher than the last"),
        (lambda: at.cut("z", [1, float("nan")]), "finite"),
        (lambda: at.cut("z", 3, width=5), "not both"),
        (lambda: at.cut("z", width=0), "above 0"),
        (lambda: Trellis(frame(), wrap=at.cut("g")), "holds categories"),
        (lambda: Trellis(frame(), row=at.cut("z"), col=at.cut("z", 2)), "already"),
    ],
)
def test_what_cut_refuses(make: Callable[[], Any], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        make()


@pytest.mark.parametrize("into", [True, 2.5, "3", ["a"]])
def test_cut_takes_a_count_or_numbers(into: Any) -> None:
    with pytest.raises(TypeError, match="cut"):
        at.cut("z", into)
    with pytest.raises(TypeError, match="width"):
        at.cut("z", width="5")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="name"):
        at.cut(pd.Series([1, 2]))  # ty: ignore[invalid-argument-type]


def test_times_are_not_split() -> None:
    days = pd.date_range("2024-01-01", periods=N)
    df = frame().to_pandas().assign(day=days)
    with pytest.raises(ValueError, match="holds times"):
        Trellis(df, wrap=at.cut("day"))
