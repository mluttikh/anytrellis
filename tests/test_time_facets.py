"""Time columns as facets: split into periods by ``period()``, or by the plot itself when they
have many different times; in memory and in a database alike."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import polars as pl
import pytest

import anytrellis as at
from anytrellis import Trellis
from anytrellis.data import Table
from anytrellis.figure import figure_svg
from anytrellis.periods import LENGTHS, REPEATING, Period, chosen_step, find_periods

XY: dict[str, Any] = {"x": "t", "y": "y"}
DAY = 86_400_000.0


def times(start: str, n: int, step: str = "1h") -> pl.DataFrame:
    first = dt.datetime.fromisoformat(start)
    t = pl.datetime_range(first, interval=step, end=first + dt.timedelta(days=366 * 300),
                          eager=True).head(n) if n < 3000 else \
        pl.Series([first + i * dt.timedelta(hours=1) for i in range(n)])  # fmt: skip
    return pl.DataFrame({"t": t, "y": np.arange(n) % 17, "g": np.arange(n) % 2})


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


@pytest.mark.parametrize("source", SOURCES)
def test_many_times_are_split_by_a_step_that_suits(source: str) -> None:
    t = Trellis(SOURCES[source](times("2026-01-01", 8760)), wrap="t").points(**XY)
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    assert t.panels() == [f"{m} 2026" for m in months]
    assert note(t)["short"] == "t by month"
    assert "8,760 different times" in note(t)["text"]
    assert "period('t', 'day')" in note(t)["text"]
    assert t.stats()["rows"][1] == 28 * 24
    few = Trellis(SOURCES[source](times("2026-01-01", 12, "1d")), wrap="t").points(**XY)
    assert len(few.panels()) == 12
    assert note(few) is None


@pytest.mark.parametrize(
    ("days", "start", "step"),
    [(1 / 48, 0, "5 minutes"), (23 / 24, 0, "2 hours"), (9, 0, "day"), (82, 4, "week"),
     (364, 0, "month"), (364, 15, "month"), (729, 0, "quarter"), (1460, 0, "year"),
     (5478, 0, "2 years"), (54786, 0, "20 years"), (10 / 86400, 0, "second")],
)  # fmt: skip
def test_the_step_chosen(days: float, start: float, step: str) -> None:
    lo = (20454 + start) * DAY  # from 1 January 2026
    assert chosen_step(lo, lo + days * DAY) == step


@pytest.mark.parametrize(
    "step",
    [*LENGTHS, *REPEATING, "30 seconds", "15 minutes", "6 hours", "3 years", "100 years"],
)
def test_a_database_names_periods_as_memory_does(step: str) -> None:
    rng = np.random.default_rng(4)
    long = {"second": 3e6, "30 seconds": 9e7, "minute": 2e8, "15 minutes": 3e9, "hour": 1e10,
            "6 hours": 9e10, "day": 4e11, "week": 2e12}  # fmt: skip
    reach = long.get(step, 4e12)
    ms = np.sort(rng.integers(-int(reach), int(reach), 2000))
    df = pl.DataFrame({"t": pl.Series(ms).cast(pl.Datetime("ms"))})
    frames = [df, df.select(pl.col("t").dt.replace_time_zone("UTC")
                            .dt.convert_time_zone("America/New_York"))]  # fmt: skip
    if LENGTHS.get(step, DAY) >= DAY:
        frames.append(df.select(pl.col("t").cast(pl.Date)))
    for frame in frames:
        here = Table(frame)
        found = find_periods([here], "t", Period("t", step))
        assert not isinstance(found, int)
        want = found.column(here.column("t"))
        assert set(want.values) <= set(found.labels)
        assert len(set(found.labels)) == len(found.labels)
        con = duckdb.connect()
        con.execute("set timezone='America/New_York'")
        con.register("a", frame.to_arrow())
        for lazy in (con.sql("select * from a"), frame.lazy()):
            there = Table(lazy)
            assert find_periods([there], "t", Period("t", step)) == found
            got = nw_list(found.expr(there), there)
            assert got == list(want.values)


def nw_list(expr: Any, table: Table) -> list[str]:
    return table.lazy.select(expr).collect().to_dict(as_series=False).popitem()[1]


def test_what_periods_are_called() -> None:
    df = pl.DataFrame({"t": [dt.datetime.fromisoformat("2026-01-01 09:05:07")], "y": [1]})
    want = {"second": "1 Jan 2026, 09:05:07", "15 minutes": "1 Jan 2026, 09:00",
            "6 hours": "1 Jan 2026, 06:00", "day": "1 Jan 2026", "week": "29 Dec 2025",
            "month": "Jan 2026", "quarter": "Q1 2026", "year": "2026", "10 years": "2020 to 2029",
            "hour of day": "09:00", "day of week": "Thu", "day of month": "1",
            "month of year": "Jan", "quarter of year": "Q1"}  # fmt: skip
    for step, name in want.items():
        assert Trellis(df, wrap=at.period("t", step)).points(**XY).panels() == [name]


@pytest.mark.parametrize("to", ["pandas", "polars", "duckdb"])
def test_periods_go_by_the_columns_own_time_zone(to: str) -> None:
    hours = pd.date_range("2026-01-01", "2026-12-31 23:00", freq="h", tz="Europe/Amsterdam")
    df: Any = pd.DataFrame({"t": hours, "y": 1.0})
    if to != "pandas":
        df = pl.DataFrame({"t": hours.tz_convert("UTC").tz_localize(None).to_numpy(), "y": 1.0})
        df = df.with_columns(pl.col("t").dt.replace_time_zone("UTC")
                             .dt.convert_time_zone("Europe/Amsterdam"))  # fmt: skip
    if to == "duckdb":
        con = duckdb.connect()
        con.execute("set timezone='Europe/Amsterdam'")
        con.register("a", df.to_arrow())
        df = con.sql("select * from a")
    t = Trellis(df, wrap=at.period("t", "month")).points(**XY)
    assert len(t.panels()) == 12
    assert t.stats()["rows"][:3] == [744, 672, 743]  # (an hour less on 29 March)


@pytest.mark.parametrize("load", ["all", "pages"])
def test_pages_from_a_database(load: Any) -> None:
    df = times("2025-11-20", 2000)
    here = Trellis(df, wrap=at.period("t", "week"), rows=1, cols=2).points(**XY)
    there = Trellis(in_duckdb(df), wrap=at.period("t", "week"), rows=1, cols=2, load=load)
    there.points(**XY)
    assert here.panels()[:2] == ["17 Nov 2025", "24 Nov 2025"]
    assert there.panels() == here.panels()
    assert there.stats()["rows"] == here.stats()["rows"]
    assert there.show_page(3).panels() == here.panels()
    for t in (here, there):
        t.select(y=(0, 5), panel="24 Nov 2025")
    got: Any = there.selected()
    got = got.pl() if hasattr(got, "pl") else pl.DataFrame(got)
    assert got.columns == df.columns
    assert sorted(got["t"]) == sorted(here.selected()["t"])


@pytest.mark.parametrize("source", SOURCES)
def test_years_by_months(source: str) -> None:
    t = Trellis(SOURCES[source](times("2025-01-01", 17_520)), row=at.period("t", "year"),
                col=at.period("t", "month of year")).points(**XY)  # fmt: skip
    spec = t._scene()[0]
    assert len(t.panels()) == 24
    assert spec["grid"]["row_title"] == "t (year)"
    assert spec["grid"]["col_title"] == "t (month of year)"
    assert spec["grid"]["col_labels"][:3] == ["Jan", "Feb", "Mar"]
    assert "by year of t (2 rows) and month of year of t (12 columns)" in t.description
    assert "__" not in t.description
    assert "__month" not in str(spec)


def test_each_panel_has_its_own_stretch_of_the_axis() -> None:
    t = Trellis(times("2026-01-15", 2000), wrap=at.period("t", "month")).line(**XY)
    spec = t._scene()[0]
    assert spec["x"]["share"] == "sliced"
    spans = [p["x"] for p in spec["panels"]]
    assert len({round(hi - lo) for lo, hi in spans}) == 1
    lo, hi = spans[0]
    assert hi - lo == pytest.approx(31 * DAY * 1.08)
    assert lo + spec["x"]["origin"] == pytest.approx(
        20454 * DAY - 31 * DAY * 0.04
    )  # from 1 January, not the 15th
    assert "each panel has its own range" in t.description
    assert "share" not in t.code()
    t.axis("x", share=True)
    assert t._scene()[0]["x"]["share"] == "all"
    assert 'axis("x", share=True)' in t.code()
    assert t.axis("x", share="auto")._scene()[0]["x"]["share"] == "sliced"


@pytest.mark.parametrize(
    ("make", "share"),
    [
        (lambda d: Trellis(d, wrap=at.period("t", "day of week")).points(**XY), "all"),
        (lambda d: Trellis(d, wrap=at.period("t", "week")).points(x="y", y="g"), "all"),
        (lambda d: Trellis(d, wrap=at.period("t", "week")).points(**XY).axis("x", share=False),
         "none"),
        (lambda d: Trellis(d, row=at.period("t", "month"), col="g", margins=True).points(**XY),
         "none"),
        (lambda d: Trellis(d, wrap="g").points(**XY), "all"),
    ],
)  # fmt: skip
def test_when_the_axis_is_shared(make: Callable[[Any], Trellis], share: str) -> None:
    assert make(times("2026-01-01", 2000))._scene()[0]["x"]["share"] == share


def test_times_on_y_too() -> None:
    t = Trellis(times("2026-01-01", 2000), wrap="t").points(x="y", y="t")
    spec = t._scene()[0]
    assert (spec["x"]["share"], spec["y"]["share"]) == ("all", "sliced")


def test_daily_bars_fit_their_week() -> None:
    days = times("2026-01-05", 28, "1d")
    spec = Trellis(days, wrap=at.period("t", "week")).bars(**XY)._scene()[0]
    lo, hi = (v + spec["x"]["origin"] for v in spec["panels"][0]["x"])
    assert lo < (20458 - 0.3) * DAY  # half a bar before Monday
    assert hi > (20458 + 7) * DAY


def test_periods_without_rows() -> None:
    df = times("2026-01-01", 2000).filter(pl.col("t").dt.month() != 2)
    t = Trellis(df, wrap=at.period("t", "month")).points(**XY)
    assert t.panels() == ["Jan 2026", "Mar 2026"]
    assert "Feb 2026" in t._scene()[0]["levels_absent"]["text"]
    every = Trellis(df, wrap=at.period("t", "month"), empty="levels").points(**XY)
    assert every.panels() == ["Jan 2026", "Feb 2026", "Mar 2026"]


@pytest.mark.parametrize("source", SOURCES)
def test_missing_times_and_none_at_all(source: str) -> None:
    df = times("2026-01-01", 2000).with_columns(
        t=pl.when(pl.col("y") == 3).then(None).otherwise(pl.col("t")))  # fmt: skip
    t = Trellis(SOURCES[source](df), wrap="t").points(x="y", y="g")
    assert t.panels()[-1] == "(missing)"
    assert len(t.panels()) == 14  # (13 weeks, the first and last in part)
    none = df.head(3).with_columns(t=pl.lit(None, dtype=pl.Datetime("us")))
    gone = Trellis(SOURCES[source](none), wrap=at.period("t")).points(x="y", y="g")
    assert gone.panels() in (["(missing)"], [""])


def test_a_layers_own_table_goes_by_the_same_periods() -> None:
    t = Trellis(times("2026-02-01", 1000), wrap=at.period("t", "month")).points(**XY)
    early = {"t": np.array(["2026-01-10"], dtype="datetime64[ms]"), "y": [1.0]}
    t.points(early, name="early", **XY)
    t._scene()
    assert t.panels() == ["Jan 2026", "Feb 2026", "Mar 2026"]


def test_orders_statistics_strips_and_labels() -> None:
    df = times("2026-01-01", 2000)
    t = Trellis(df, wrap=at.period("t", "month"), labels={"t": "Time"},
                strip_label="{t}!").points(**XY)  # fmt: skip
    assert t._scene()[0]["panels"][0]["strip"] == "Jan 2026!"
    assert "one panel per month of Time (3)" in t.description
    down = (
        Trellis(df, wrap=at.period("t", "month"))
        .points(**XY)
        .order("t", by="mean", of="t", descending=True)
    )
    assert down.panels()[0] == "Mar 2026"
    given = Trellis(df, wrap=at.period("t", "month"), rows=1).points(**XY)
    given.panel_stats({"t": ["Jan 2026", "Feb 2026", "Mar 2026"], "risk": [1, 2, 3]})
    assert given.stats()["risk"] == [1, 2, 3]


def test_code_images_and_saved_pages() -> None:
    df = times("2026-01-01", 2000)
    t = Trellis(df, wrap=at.period("t", "month")).line(**XY)
    assert 'wrap=period("t", "month")' in t.code()
    assert 'wrap=period("t")' in Trellis(df, wrap=at.period("t")).points(**XY).code()
    assert "Feb 2026" in figure_svg(t, width=700)
    assert "__month_of" not in t._embed_html()


@pytest.mark.parametrize(
    ("make", "said"),
    [
        (lambda: at.period("t", "fortnight"), "no such step"),
        (lambda: at.period("t", "5 hours"), "no such step"),
        (lambda: at.period("t", "0 years"), "no such step"),
        (lambda: Trellis(times("2026-01-01", 20), wrap=at.period("y")), "holds numbers"),
        (lambda: Trellis(times("2026-01-01", 20), wrap=at.cut("t")), "period"),
        (lambda: Trellis(times("2026-01-01", 20), row=at.period("t", "day"),
                         col=at.period("t", "day")), "already"),
        (lambda: Trellis(times("2026-01-01", 8760), wrap=at.period("t", "second"))
         .points(**XY).panels(), "longer step"),
    ],
)  # fmt: skip
def test_what_period_refuses(make: Callable[[], Any], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        make()


def test_period_takes_a_name_and_a_text() -> None:
    assert at.period("t", "1 month") == at.period("t", "month") == at.period("t", "months")
    with pytest.raises(TypeError, match="step"):
        at.period("t", 3)  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="name"):
        at.period(pd.Series([1]))  # ty: ignore[invalid-argument-type]
