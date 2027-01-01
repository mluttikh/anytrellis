"""Boolean columns: ``False`` and ``True`` where they name groups, 0 and 1 where measured."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import polars as pl
import pytest

from anytrellis import Trellis, pairs

N = 60
RNG = np.random.default_rng(0)
DATA: dict[str, Any] = {
    "t": RNG.normal(size=N), "u": RNG.normal(size=N), "line": ["a", "b", "c"] * 20,
    "ok": RNG.random(N) > 0.3,
}  # fmt: skip
BOTH = ["False", "True"]


def duck(data: dict[str, Any] = DATA) -> Any:
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect()
    con.register("frame", pl.DataFrame(data).to_arrow())
    con.execute("create table t as select * from frame")
    return con.table("t")


SOURCES: dict[str, Any] = {
    "dict": lambda: DATA,
    "objects": lambda: {**DATA, "ok": np.array(DATA["ok"].tolist(), dtype=object)},
    "polars": lambda: pl.DataFrame(DATA),
    "lazy": lambda: pl.LazyFrame(DATA),
    "pandas": lambda: pd.DataFrame(DATA),
    "duckdb": duck,
}


def legend(t: Trellis) -> dict[str, Any]:
    return t._scene()[0]["legends"][0]


@pytest.mark.parametrize("source", SOURCES)
def test_groups_are_false_and_true(source: str) -> None:
    data = SOURCES[source]()
    lg = legend(Trellis(data).rect(x="t", y="u", color="ok"))
    assert (lg["kind"], lg["labels"]) == ("category", BOTH)
    assert Trellis(data, wrap="ok").points(x="t", y="u").panels() == BOTH
    assert legend(Trellis(data).points(x="t", y="u", shape="ok"))["labels"] == BOTH
    assert legend(Trellis(data).line(x="t", y="u", dash="ok"))["labels"] == BOTH


@pytest.mark.parametrize("source", SOURCES)
def test_quantities_are_0_and_1(source: str) -> None:
    data = SOURCES[source]()
    t = Trellis(data).bars(x="line", y="ok", stat="mean")
    t._scene()
    geom = t._geometry[0][2]
    assert geom is not None
    share = [np.mean(DATA["ok"][i::3]) for i in range(3)]
    assert np.allclose(np.sort(geom.y1), np.sort(share))
    ranked = Trellis(data, wrap="line").points(x="t", y="u").order("line", by="mean", of="ok")
    assert ranked.panels() == ["abc"[i] for i in np.argsort(share, kind="stable")]
    assert Trellis(data).points(x="ok", y="ok")._scene()[0]["x"]["kind"] == "number"


@pytest.mark.parametrize("source", SOURCES)
def test_a_number_and_a_colour_in_one_plot(source: str) -> None:
    t = Trellis(SOURCES[source]()).points(x="t", y="ok", color="ok")
    spec = t._scene()[0]
    assert (spec["y"]["kind"], legend(t)["labels"]) == ("number", BOTH)
    geom = t._geometry[0][2]
    assert geom is not None
    assert geom.codes is not None
    assert np.array_equal(geom.codes, geom.y0)


def test_a_missing_value_is_last() -> None:
    frame = pl.DataFrame({"x": [1, 2, 3], "y": [1, 2, 3], "ok": [True, None, False]})
    for data in (frame, frame.to_dict(as_series=False)):
        assert Trellis(data, wrap="ok").points(x="x", y="y").panels() == [*BOTH, "(missing)"]
        assert legend(Trellis(data).points(x="x", y="y", color="ok"))["labels"] == \
            [*BOTH, "(missing)"]  # fmt: skip


def test_as_category_gives_a_band_each() -> None:
    t = Trellis(DATA).box(x="ok", y="t").as_category("ok")
    assert t._scene()[0]["x"]["levels"] == BOTH


def test_order_palette_and_open_name_them() -> None:
    t = Trellis(DATA, wrap="ok", palette={"True": "#00ff00", "False": "#ff0000"})
    t.points(x="t", y="u", color="ok").order("ok", [True, False]).open(True)
    assert t.panels() == ["True", "False"]
    assert legend(t)["colors"] == ["#00ff00", "#ff0000"]


SPLIT: dict[str, dict[str, Any]] = {
    "hist": {"x": "t"}, "density": {"x": "t"}, "ecdf": {"x": "t"},
    "box": {"x": "line", "y": "t"}, "violin": {"x": "line", "y": "t"},
    "errorbar": {"x": "line", "y": "t"}, "smooth": {"x": "t", "y": "u"},
    "bars": {"x": "line", "stat": "count"}, "contour": {"x": "t", "y": "u"},
}  # fmt: skip


@pytest.mark.parametrize("mark", SPLIT)
@pytest.mark.parametrize("paged", [False, True])
def test_summaries_split_as_by_text(mark: str, paged: bool) -> None:
    """The same marks as with a text column of the same groups."""
    text = {**DATA, "ok": np.where(DATA["ok"], "True", "False")}
    made = []
    for data in (DATA, text):
        t = Trellis(duck(data), wrap="line", load="pages") if paged else Trellis(data, wrap="line")
        t = getattr(t, mark)(**SPLIT[mark], color="ok")
        assert legend(t)["labels"] == BOTH
        made.append([np.sort(np.round(np.stack([g.panel, g.x0, g.y0, g.x1, g.y1]), 6), axis=1)
                     for _, _, g in t._geometry if g is not None])  # fmt: skip
    assert len(made[0]) == len(made[1])
    for a, b in zip(*made, strict=True):
        assert np.allclose(a, b)


@pytest.mark.parametrize("paged", [False, True])
def test_a_summary_coloured_by_what_it_is_drawn_along(paged: bool) -> None:
    for mark, more in (("bars", {"stat": "count"}), ("hist", {})):
        t = Trellis(duck(), wrap="line", load="pages") if paged else Trellis(DATA)
        t = getattr(t, mark)(x="ok", color="ok", **more)
        assert t._scene()[0]["x"]["levels"] == BOTH
        geom = t._geometry[0][2]
        assert geom is not None
        assert geom.codes is not None
        assert np.array_equal(np.round((geom.x0 + geom.x1) / 2), geom.codes)
        total = {c: float(geom.y1[geom.codes == c].sum()) for c in (0, 1)}
        assert total == {0: float((~DATA["ok"]).sum()), 1: float(DATA["ok"].sum())}


@pytest.mark.parametrize("paged", [False, True])
@pytest.mark.parametrize("mark", ["points", "hist"])
def test_selecting_a_colour(mark: str, paged: bool) -> None:
    def rows(t: Trellis) -> int:
        found = t.selected()
        return len(found["ok"]) if isinstance(found, dict) else len(found.fetchall())

    t = Trellis(duck(), wrap="ok", load="pages", rows=1, cols=1) if paged else Trellis(DATA)
    t = t.points(x="t", y="u", color="ok") if mark == "points" else t.hist(x="t", color="ok")
    assert rows(t.select(color=True)) == int(DATA["ok"].sum())
    assert rows(t.select(color=["False"])) == int((~DATA["ok"]).sum())


def test_pages_of_a_boolean_read_its_rows() -> None:
    t = Trellis(duck(), wrap="ok", rows=1, cols=1, load="pages").points(x="t", y="u")
    assert t.panels() == BOTH
    for page, count in ((1, (~DATA["ok"]).sum()), (2, DATA["ok"].sum())):
        t.show_page(page)
        t._scene()
        geom = t._geometry[0][2]
        assert geom is not None
        assert int((geom.panel == page - 1).sum()) == count


def test_pairs_coloured_by_a_boolean() -> None:
    p = pairs(pl.DataFrame(DATA), columns=["t", "u"], color="ok")
    assert legend(p)["labels"] == BOTH


def test_linked_counts_in_a_database() -> None:
    """Another plot's selection fills as much of each bar as with a text column."""
    from anytrellis import link

    text = {**DATA, "ok": np.where(DATA["ok"], "True", "False")}
    made = []
    for data in (DATA, text):
        table = duck(data)
        a = Trellis(table, wrap="line", load="pages").points(x="t", y="u", color="ok")
        b = Trellis(table, wrap="line", load="pages").hist(x="t", color="ok")
        link(a, b, on="line")
        a.select(x=(0, 9), panel="a", color=["True"])
        b._scene()
        key = True if data is DATA else "True"
        found = b._linked_summary(b._layers[0], ("line", "ok"), [("a", key)])
        assert found is not None
        made.append([v.tolist() for v in found.values()])
    assert made[0] == made[1]
    assert sum(made[0][0]) == int(DATA["ok"][::3].sum())
