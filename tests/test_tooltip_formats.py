"""``tooltip=`` as a dict: each column with its format (a d3-format or strftime string, or
None for as it is), its title from ``labels=``; on hover, in a summary's inline tooltips
and from a database page alike."""

from __future__ import annotations

import duckdb
import polars as pl
import pytest

from anytrellis import Trellis
from anytrellis.datasets import load

GAP = load("gapminder")
WEATHER = load("seattle_weather")


def test_a_dict_formats_each_column() -> None:
    t = Trellis(GAP, labels={"pop": "Population"}).points(
        x="fertility", y="life_expect", tooltip={"country": None, "pop": ".3s", "year": "d"}
    )
    rows = t._tooltip(0, 0)
    assert [name for name, _ in rows] == ["country", "Population", "year"]  # in order
    assert rows[1][1].endswith("M")  # 18.9M, not 18939000
    assert rows[2][1] == "1955"


def test_a_list_is_as_before() -> None:
    t = Trellis(GAP).points(x="fertility", y="life_expect", tooltip=["pop"])
    assert t._tooltip(0, 0)[0][1].isdigit()  # as it is: 8891209


def test_times_take_a_strftime_string() -> None:
    t = Trellis(WEATHER).line(x="date", y="temp_max", tooltip={"date": "%a %-d %b"})
    assert t._tooltip(0, 3) == [["date", "Wed 4 Jan"]]


def test_code_writes_the_dict() -> None:
    t = Trellis(GAP).points(x="fertility", y="life_expect", tooltip={"pop": ".2s"})
    assert 'tooltip={"pop": ".2s"}' in t.code()


def test_a_summarys_inline_tooltips_are_formatted() -> None:
    t = Trellis(GAP).box(x="region", y="life_expect", tooltip={"pop": ",.0f"})
    tips = [lr["tips"] for lr in t._scene()[0]["layers"] if lr.get("tips")]
    outliers = next(tp for tp in tips if "pop" in tp["names"])
    at = outliers["names"].index("pop")
    assert all("," in row[at] or len(row[at]) <= 3 for row in outliers["values"])
    assert any("," in row[at] for row in outliers["values"])


def test_from_a_database_page() -> None:
    con = duckdb.from_arrow(GAP.to_arrow())
    t = Trellis(con, wrap="region", load="pages").points(
        x="fertility", y="life_expect", tooltip={"pop": ".3s"}
    )
    t._scene()
    assert t._tooltip(0, 0)[0][1][-1] in "kMG"


def test_formats_the_column_cannot_take_are_refused() -> None:
    def plot(**tip: object) -> Trellis:
        return Trellis(GAP).points(x="fertility", y="life_expect", **tip)  # ty: ignore[invalid-argument-type]

    with pytest.raises(ValueError, match="holds categories"):
        plot(tooltip={"country": ".2f"})._scene()
    with pytest.raises(ValueError, match="holds numbers"):
        plot(tooltip={"pop": "%Y"})._scene()
    with pytest.raises(ValueError, match="holds times"):
        Trellis(WEATHER).line(x="date", y="temp_max", tooltip={"date": ".2f"})._scene()
    with pytest.raises(ValueError, match="neither a d3-format"):
        plot(tooltip={"pop": "zz"})
    with pytest.raises(TypeError, match="a format is a string"):
        plot(tooltip={"pop": 3})
    with pytest.raises(TypeError, match=r"tooltip=\['country'\]"):
        plot(tooltip="country")


def test_missing_values_are_blank() -> None:
    df = pl.DataFrame({"x": [1.0, 2.0], "y": [1.0, 2.0], "v": [None, 1234.5]})
    t = Trellis(df).points(x="x", y="y", tooltip={"v": ",.1f"})
    assert [t._tooltip(0, i)[0][1] for i in range(2)] == ["", "1,234.5"]
