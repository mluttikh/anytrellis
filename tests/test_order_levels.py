"""``order()`` with levels that the data hasn't: ignored, with a warning when likely a slip."""

from __future__ import annotations

import warnings
from typing import Any

import polars as pl
import pytest

from anytrellis import Trellis

DATA = pl.DataFrame({
    "site": ["A2", "A9", "A10"] * 2, "g": ["p", "q"] * 3, "n": [1, 2, 3] * 2,
    "x": range(6), "y": [1.0, 2, 3, 4, 5, 6],
})  # fmt: skip


def panels(t: Trellis) -> list[str]:
    return list(dict.fromkeys(t.panels()))


@pytest.fixture
def strict() -> Any:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        yield


@pytest.mark.parametrize("how", ["wrap", "row", "col", "page"])
def test_absent_levels_are_ignored_on_facets(how: str, strict: None) -> None:
    facets: dict[str, Any] = {how: "site"}
    t = Trellis(DATA, **facets).points(x="x", y="y").order("site", ["A9", "A2", "A30"])
    assert panels(t) == ["A9", "A2", "A10"]  # no panel for A30


def test_on_number_columns_axes_and_colours(strict: None) -> None:
    t = Trellis(DATA, wrap="n").points(x="x", y="y").order("n", [3, 7, 1])
    assert panels(t) == ["3", "1", "2"]
    t = Trellis(DATA, wrap="g").points(x="site", y="y", color="site")
    spec = t.order("site", ["A9", "A30", "A2"])._scene()[0]
    assert spec["x"]["levels"] == spec["legends"][0]["labels"] == ["A9", "A2", "A10"]


def test_a_level_listed_twice_counts_once(strict: None) -> None:
    t = Trellis(DATA, wrap="site").points(x="x", y="y").order("site", ["A9", "A9", "A2"])
    assert panels(t) == ["A9", "A2", "A10"]


def test_the_rows_stay_in_their_panels() -> None:
    t = Trellis(DATA, wrap="site").points(x="x", y="y").order("site", ["A30", "A9", "A2"])
    t._scene()
    geom = t._geometry[0][2]
    assert geom is not None
    assert {(t.panels()[p], DATA["site"][int(r)])
            for p, r in zip(geom.panel, geom.rows, strict=True)} == \
        {(s, s) for s in ("A2", "A9", "A10")}  # fmt: skip


def test_the_code_keeps_the_list_as_given() -> None:
    t = Trellis(DATA, wrap="site").points(x="x", y="y").order("site", ["A9", "A30"])
    assert '.order("site", ["A9", "A30"])' in t.code()


FACET: dict[str, Any] = {"wrap": "site"}
AXIS: dict[str, Any] = {"wrap": "g"}


@pytest.mark.parametrize(("facets", "x"), [(FACET, "x"), (AXIS, "site")])
@pytest.mark.parametrize(
    ("levels", "says"),
    [(["B1", "B2"], "none of the levels listed is in the data"), (["a9", "A2"], "'a9' .'A9' is")],
)
def test_likely_mistakes_warn_once(facets: dict[str, Any], x: str, levels: list[str],
                                   says: str) -> None:  # fmt: skip
    t = Trellis(DATA, **facets).points(x=x, y="y").order("site", levels)
    with pytest.warns(UserWarning, match=says) as seen:
        t.panels()
    assert len(seen) == 1
    assert seen[0].filename == __file__
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        t.axis("y", title="value").panels()  # built again


def test_both_cases_in_the_data_are_no_mistake(strict: None) -> None:
    both = pl.DataFrame({"s": ["a", "A"], "x": [0, 1], "y": [0, 1]})
    assert panels(Trellis(both, wrap="s").points(x="x", y="y").order("s", ["a", "A", "b"])) == \
        ["a", "A"]  # fmt: skip


@pytest.mark.parametrize("mark", ["points", "box"])
def test_a_page_from_a_database_is_no_reason_to_warn(mark: str, strict: None) -> None:
    """The levels are the whole table's, not those of the page read."""
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect()
    con.register("frame", DATA.to_arrow())
    con.execute("create table t as select * from frame")
    t = Trellis(con.table("t"), wrap="n", rows=1, cols=1, load="pages")
    t = getattr(t, mark)(x="site", y="y").order("site", ["A30", "A10", "A9"]).order("n", [3, 9])
    assert t.panels() == ["3", "1", "2"]
    assert t._scene()[0]["x"]["levels"] == ["A10", "A9", "A2"]
