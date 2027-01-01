"""The tables in ``code()``: named by ``name_data``, by the notebook, or by a stand-in with a
comment; and values that aren't tables are never written as one."""

from __future__ import annotations

import datetime as dt
import sys
import types
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import polars as pl
import pytest

import anytrellis as at
from anytrellis import Trellis
from anytrellis.figure import figure_svg

SCAN = pl.DataFrame({"x": [0.0, 1, 2] * 2, "y": [1.0, 3, 2, 2, 4, 1], "s": ["a"] * 3 + ["b"] * 3})


def prepare(table: pl.DataFrame, x: str) -> pl.DataFrame:
    return table.with_columns(place=pl.col(x) * 25.4)


def limits(table: pl.DataFrame) -> pl.DataFrame:
    return table.select(y=pl.col("y").max() - 0.5)


def profile(lines: pl.DataFrame, x: str = "x") -> Trellis:
    """A library's plot function: two tables its caller never sees."""
    table, lim = prepare(lines, x), limits(lines)
    t = Trellis(table, wrap="s").line(x="place", y="y").rule(y="y", data=lim)
    return (t.name_data(table, "lib.prepare({lines}, x={x})", lines=lines, x=x)
            .name_data(lim, "lib.limits({lines})", lines=lines))  # fmt: skip


@pytest.fixture
def notebook(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Gives the notebook its variables."""

    def give(**names: Any) -> None:
        for name, value in names.items():
            monkeypatch.setattr(sys.modules["__main__"], name, value, raising=False)

    return give


def rerun(t: Trellis, **names: Any) -> Trellis:
    lib = types.SimpleNamespace(prepare=prepare, limits=limits)
    return eval(t.code(), {"Trellis": Trellis, "lib": lib, "datetime": dt, **names})


def test_a_blank_takes_the_name_the_reader_gave(notebook: Any) -> None:
    other = SCAN.with_columns(y=pl.col("y") * 2)
    notebook(my_scan=SCAN, data=other, lines=other)
    t = profile(SCAN)
    assert t.code() == (
        '(\n    Trellis(lib.prepare(my_scan, x="x"), wrap="s")\n'
        '    .line(x="place", y="y")\n'
        '    .rule(y="y", data=lib.limits(my_scan), color="#6b7480")\n)'
    )
    again = rerun(t, my_scan=SCAN, data=other, lines=other)
    assert figure_svg(again) == figure_svg(t)


def test_a_source_without_a_name_is_told_of(notebook: Any) -> None:
    notebook(data=SCAN)
    code = profile(SCAN.filter(pl.col("x") >= 0)).code()
    assert code.startswith("# data_2: a table without a name here\n(\n")
    assert "lib.prepare(data_2, " in code
    assert "lib.limits(data_2)" in code


def test_each_table_without_a_name_has_its_own_stand_in() -> None:
    lim = limits(SCAN)
    t = Trellis(SCAN, wrap="s").line(x="x", y="y").rule(y="y", data=lim)
    t.points(x="x", y="y", data=SCAN)
    code = t.code()
    assert code.startswith(
        "# data: a table without a name here\n# data_2: a table without a name here\n"
        "(\n    Trellis(data, "
    )
    assert 'rule(y="y", data=data_2' in code
    assert 'points(x="x", y="y", data=data)' in code
    assert figure_svg(rerun(t, data=SCAN, data_2=lim)) == figure_svg(t)


def test_plain_text_is_written_as_it_is() -> None:
    t = Trellis(SCAN).points(x="x", y="y").name_data(SCAN, "load('scan', {{'n': 1}})")
    assert t.code().startswith("(\n    Trellis(load('scan', {'n': 1}))\n")
    t.name_data(SCAN, "prepared")  # the last one counts
    assert "Trellis(prepared)" in t.code()
    assert "name_data" not in t.code()


def test_tables_made_from_each_other_and_in_any_library(notebook: Any) -> None:
    with duckdb.connect() as db:
        for table in (
            SCAN.lazy(),
            SCAN.to_arrow(),
            SCAN.to_pandas(),
            db.from_arrow(SCAN.to_arrow()),
        ):
            notebook(mine=table)
            made = SCAN.clone()
            t = Trellis(made).points(x="x", y="y").name_data(made, "f({t})", t=table)
            assert "Trellis(f(mine))" in t.code()
            assert "# data: a table without" in Trellis(made).points(x="x", y="y").code()
    a, b = SCAN.clone(), SCAN.clone()
    t = Trellis(a).points(x="x", y="y").points(x="x", y="y", data=b)
    t.name_data(a, "f({b})", b=b).name_data(b, "g({a})", a=a)  # no end to it: a stand-in
    assert "Trellis(f(g(data)))" in t.code()


def test_values_are_python_and_keep_their_meaning() -> None:
    def code(text: str, **values: Any) -> str:
        t = Trellis(SCAN).points(x="x", y="y").name_data(SCAN, text, **values)
        return t.code().split("Trellis(", 1)[1].split("\n")[0][:-1]

    made = code("f({a}, k={b})", a='a "b"', b={"m": [1, None]})
    assert made == 'f("a \\"b\\"", k={"m": [1, None]})'
    assert code("f({a})", a="{b}") == 'f("{b}")'  # a brace in a value is no blank
    assert code("f({a})", a=-1) == "f(-1)"
    assert code("{a} ** 2", a=-1) == "(-1) ** 2"
    assert code("{a}", a=(1,)) == "(1,)"


@pytest.mark.parametrize(
    ("text", "values", "message"),
    [
        ("f({t})", {}, r"no value for \{t\}; give t="),
        ("f()", {"t": 1}, "no blank for t="),
        ("f({t}", {"t": 1}, "one Python expression"),
        ("a = f({t})", {"t": 1}, "one Python expression"),
        ("f({t})  # note", {"t": 1}, "one Python expression"),
        ("f({t}), g", {"t": 1}, "one Python expression"),
        ("*{t}", {"t": 1}, "one Python expression"),
        ("", {}, "one Python expression"),
        ("f('{t}')", {"t": "a"}, "not inside quotes"),
        ("f({{}, {t})", {"t": 1}, "doubled"),
        ("f({'a': 1})", {}, "doubled"),
        ("f({t.x})", {"t": 1}, "doubled"),
        ("f({t!r})", {"t": 1}, "doubled"),
        ("f({})", {}, "doubled"),
        ("f({t})", {"t": SCAN}, "can't be made from itself"),
    ],
)
def test_code_that_could_not_be_right_is_refused(
    text: str, values: dict[str, Any], message: str
) -> None:
    t = Trellis(SCAN).points(x="x", y="y")
    with pytest.raises(ValueError, match=message):
        t.name_data(SCAN, text, **values)
    assert "Trellis(data)" in t.code()  # as it was


def test_only_a_table_of_the_plot_can_be_named() -> None:
    with pytest.raises(ValueError, match="no such table"):
        Trellis(SCAN).points(x="x", y="y").name_data(SCAN.clone(), "f()")


def test_the_settings_panel_copies_the_same() -> None:
    t = Trellis(SCAN).points(x="x", y="y")
    w = t.widget
    t.name_data(SCAN, "load()")
    assert w._code == t.code()
    assert "load()" in w._code


def test_pairs_takes_a_name_too() -> None:
    p = at.pairs(SCAN, ["x", "y"]).name_data(SCAN, "load()")
    assert p.code() == 'pairs(load(), ["x", "y"])'


DAYS = pl.DataFrame({"d": [dt.date(2024, 1, 1), dt.date(2024, 3, 1)], "y": [1, 2]})


@pytest.mark.parametrize(
    "week", [dt.timedelta(days=7), np.timedelta64(7, "D"), np.timedelta64(7 * 86400 * 10**9, "ns"),
             pd.Timedelta(days=7)],
)  # fmt: skip
def test_a_time_step_is_written_as_one(week: Any) -> None:
    t = Trellis(DAYS).line(x="d", y="y").axis("x", every=week)
    assert "every=datetime.timedelta(days=7)" in t.code()
    assert figure_svg(rerun(t, data=DAYS)) == figure_svg(t)


@pytest.mark.parametrize(
    "at_", [np.array([0.5, 1.5]), pl.Series([0.5, 1.5]), pd.Series([0.5, 1.5]),
            pl.Series([0.5, 1.5]).to_arrow()],
)  # fmt: skip
def test_positions_are_written_out(at_: Any) -> None:
    t = Trellis(SCAN).points(x="x", y="y").rule(x=at_)
    assert ".rule(x=[0.5, 1.5], " in t.code()
    assert figure_svg(rerun(t, data=SCAN)) == figure_svg(t)


def test_many_positions_and_other_values_have_a_stand_in() -> None:
    t = Trellis(SCAN).points(x="x", y="y").rule(x=np.arange(60.0))
    code = t.code()
    assert "# value: an argument without a name here (ndarray)\n" in code
    assert ".rule(x=value, " in code
    columns = {"x": np.arange(60.0), "y": np.arange(60.0)}
    assert "Trellis(data)" in Trellis(columns).points(x="x", y="y").code()
    small = {"x": np.arange(2), "y": [3, 4]}
    assert 'Trellis({"x": [0, 1], "y": [3, 4]})' in Trellis(small).points(x="x", y="y").code()
