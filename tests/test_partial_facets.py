"""A layer's own table with some of the facet columns: in every panel that matches."""

from __future__ import annotations

import warnings
from collections import Counter
from typing import Any

import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis
from anytrellis.facets import Also

LOTS, TERMS = ("A", "B"), ("z1", "z2", "z3")


@pytest.fixture
def data() -> pl.DataFrame:
    rows = [(lot, z, x, float(x + i)) for lot in LOTS for i, z in enumerate(TERMS)
            for x in range(4)]  # fmt: skip
    return pl.DataFrame(rows, schema=["lot", "term", "x", "y"], orient="row")


@pytest.fixture
def ref() -> pl.DataFrame:
    return pl.DataFrame({"term": ["z1", "z2", "z3", "z9"], "x": [0, 1, 2, 3],
                         "lim": [1.0, 2.0, 3.0, 9.0]})  # fmt: skip


def drawn(t: Trellis, layer: int = 1) -> list[tuple[tuple[str, ...], int]]:
    """Each (panel's levels, source row) a plain layer draws."""
    t._scene()
    geom = t._geometry[layer][2]
    assert geom is not None
    return sorted((t._grid.panels[p].keys, int(r))
                  for p, r in zip(geom.panel, geom.rows, strict=True))  # fmt: skip


LAYOUTS: list[dict[str, Any]] = [
    {"wrap": "term", "page": "lot"},
    {"row": "lot", "col": "term"},
    {"col": "term", "page": "lot"},
    {"wrap": ["lot", "term"]},
]


@pytest.mark.parametrize("how", LAYOUTS)
def test_rows_go_to_every_panel_that_matches(how: dict[str, Any], data: pl.DataFrame,
                                             ref: pl.DataFrame) -> None:  # fmt: skip
    t = Trellis(data, **how).points(x="x", y="y").points(ref, x="x", y="lim")
    assert drawn(t) == sorted(((lot, z), i) for lot in LOTS for i, z in enumerate(TERMS))
    assert len(t._grid.panels) == 6  # z9, in the reference alone, adds none


@pytest.mark.parametrize("how", LAYOUTS)
def test_as_a_table_with_every_column_would(how: dict[str, Any], data: pl.DataFrame,
                                            ref: pl.DataFrame) -> None:  # fmt: skip
    full = pl.DataFrame({"lot": list(LOTS)}).join(ref, how="cross")
    made = []
    for own in (ref, full):
        t = Trellis(data, **how).points(x="x", y="y").rule(own, y="lim")
        rule = t._scene()[0]["layers"][1]
        made.append(sorted(zip(rule["panels"], rule["values"], strict=True)))
    assert made[0] == made[1]


def test_a_panel_without_data_is_not_made(data: pl.DataFrame, ref: pl.DataFrame) -> None:
    some = data.filter((pl.col("lot") == "A") | (pl.col("term") == "z2"))
    wrap = Trellis(some, wrap="term", page="lot").points(x="x", y="y").points(ref, x="x", y="lim")
    want = [(("A", "z1"), 0), (("A", "z2"), 1), (("A", "z3"), 2), (("B", "z2"), 1)]
    assert drawn(wrap) == want
    grid = Trellis(some, row="lot", col="term", empty="blank")
    assert drawn(grid.points(x="x", y="y").points(ref, x="x", y="lim")) == want


def test_a_margin_draws_a_row_once(data: pl.DataFrame, ref: pl.DataFrame) -> None:
    t = Trellis(data, row="lot", col="term", margins=True).points(x="x", y="y")
    found = drawn(t.points(ref, x="x", y="lim"))
    assert max(Counter(found).values()) == 1
    # a term's row: its 2 panels, its column's margin, each lot's margin, the corner
    assert Counter(row for _, row in found) == {0: 6, 1: 6, 2: 6}


def test_a_histogram_counts_a_row_once_in_a_margin(data: pl.DataFrame) -> None:
    own = pl.DataFrame({"term": ["z1"] * 5, "v": [1.0, 1, 2, 2, 3]})
    t = Trellis(data, row="lot", col="term", margins=True).hist(own, x="v", bins=3)
    t.points(x="x", y="y")
    t._scene()
    part = t._drawn[0]
    assert part.part is not None
    bars = part.table.column("__panel__").values.astype(int)
    counts = np.diff(part.part.members.starts)
    assert {int(counts[bars == p].sum()) for p in np.unique(bars)} == {5}


def test_exclude_leaves_a_row_out_of_all_its_panels(data: pl.DataFrame,
                                                    ref: pl.DataFrame) -> None:  # fmt: skip
    t = Trellis(data, wrap="term", page="lot").points(x="x", y="y")
    found = drawn(t.points(ref, x="x", y="lim", facet="exclude"))
    assert found == sorted(((lot, z), i) for lot in LOTS for z in TERMS
                           for i in range(3) if TERMS[i] != z)  # fmt: skip


def test_selected_gives_each_row_once(data: pl.DataFrame, ref: pl.DataFrame) -> None:
    t = Trellis(data, row="lot", col="term", margins=True).points(x="x", y="y")
    t.points(ref, x="x", y="lim", name="ref").select(x=(-1, 1.5))
    assert t.selected("ref")["term"].to_list() == ["z1", "z2"]


@pytest.mark.parametrize("mark", ["line", "area", "box", "density", "ecdf", "hexbin", "horizon",
                                  "bars", "smooth", "violin", "contour"])  # fmt: skip
def test_every_mark_as_a_table_with_every_column(mark: str, data: pl.DataFrame) -> None:
    """In the data's panels, what the table repeated for each lot gives."""
    rng = np.random.default_rng(1)
    own = pl.DataFrame({"term": np.repeat(TERMS, 40), "g": ["p", "q"] * 60,
                        "u": np.tile(np.arange(40.0), 3), "v": rng.normal(size=120)})  # fmt: skip
    full = pl.DataFrame({"lot": list(LOTS)}).join(own, how="cross")
    args: dict[str, Any] = {"x": "u", "y": "v"}
    if mark in ("box", "violin", "bars"):
        args["x"] = "g"
        args |= {"stat": "mean"} if mark == "bars" else {}
    elif mark in ("density", "ecdf"):
        args = {"x": "v"}
    made = []
    for table in (own, full):
        t = Trellis(data, row="lot", col="term")
        t = getattr(t, mark)(table, **args)
        t._scene()
        out = []
        for _, _, geom in t._geometry:
            assert geom is not None
            ends = np.stack([geom.panel, geom.x0, geom.y0, geom.x1, geom.y1], axis=1)
            out.append(sorted(map(tuple, np.round(ends, 9).tolist())))
        made.append(out)
    assert made[0] == made[1]


def test_a_horizon_is_in_its_panels_and_not_in_margins(data: pl.DataFrame) -> None:
    own = pl.DataFrame({"term": ["z1"] * 5, "u": range(5), "v": [0.0, 1, 2, 1, 0]})
    t = Trellis(data, row="lot", col="term", margins=True).horizon(own, x="u", y="v")
    t._scene()
    panels = {t._grid.panels[int(p)].keys for _, _, g in t._geometry if g is not None
              for p in g.panel}  # fmt: skip
    assert panels == {("A", "z1"), ("B", "z1")}


def test_statistics_come_from_a_table_with_every_column(data: pl.DataFrame,
                                                        ref: pl.DataFrame) -> None:  # fmt: skip
    plain = Trellis(data, wrap="term", page="lot").points(x="x", y="y")
    with_ref = Trellis(data, wrap="term", page="lot").points(ref, x="x", y="lim")
    with_ref.points(x="x", y="y")
    a, b = (t._scene()[0]["pages"]["stats"] for t in (plain, with_ref))
    assert a == b


def test_some_table_has_every_facet_column(data: pl.DataFrame, ref: pl.DataFrame) -> None:
    with pytest.raises(ValueError, match="no data has the facet columns"):
        Trellis(wrap="term", page="lot").points(ref, x="x", y="lim")._scene()


def test_a_column_named_in_other_case_warns(data: pl.DataFrame, ref: pl.DataFrame) -> None:
    t = Trellis(data, wrap="term", page="lot").points(x="x", y="y")
    with pytest.warns(UserWarning, match=r"no facet column 'term'.*It has 'Term'") as seen:
        t.points(ref.rename({"term": "Term"}), x="x", y="lim")
    assert seen[0].filename == __file__
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        t.rule(ref, y="lim")


def test_from_a_database_a_page_at_a_time(data: pl.DataFrame, ref: pl.DataFrame) -> None:
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect()
    con.register("frame", data.to_arrow())
    con.execute("create table t as select * from frame")
    t = Trellis(con.table("t"), wrap="term", page="lot", load="pages")
    # (the last: the paged points have a layer of cells after them)
    found = drawn(t.points(x="x", y="y").points(ref, x="x", y="lim"), -1)
    assert found == sorted(((lot, z), i) for lot in LOTS for i, z in enumerate(TERMS))


def test_pairs_of_panels_count_once() -> None:
    also = Also.of_pairs(np.array([0, 0, 0, 2, 2]), np.array([1, 1, 0, 3, -1]), 4)
    at, panels = also.extra(np.array([2, 0, 1, 0]))
    assert at.tolist() == [0, 1, 3]
    assert panels.tolist() == [3, 1, 1]


def test_many_panels_of_one_level_stay_small() -> None:
    """One level's panels are listed once, not once for each of them."""
    n = 20_000
    t = Trellis({"m": ["a"] * n, "s": np.arange(n), "x": np.zeros(n), "y": np.zeros(n)},
                wrap="s", page="m").as_category("s")  # fmt: skip
    t.points(x="x", y="y").points({"m": ["a"], "x": [0], "y": [1]}, x="x", y="y")
    assert len(drawn(t)) == n
