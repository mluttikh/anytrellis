"""``Trellis(link=, combine="all")``: a selection in each panel, and what is in all selected."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import polars as pl
import pytest

import anytrellis as at
from anytrellis import Trellis, pairs
from anytrellis.datasets import load
from anytrellis.figure import _scene
from anytrellis.figure import select as image_select
from anytrellis.selection import brush_panel, brush_parts, with_part

GAP = load("gapminder")


def plot(data: Any = None, **kw: Any) -> Trellis:
    args: dict[str, Any] = {"wrap": "year", "link": "country", "combine": "all"} | kw
    return Trellis(GAP if data is None else data, **args).points(x="fertility", y="life_expect")


def among(year: int, lo: float, hi: float) -> set[str]:
    rows = GAP.filter((pl.col("year") == year) & pl.col("fertility").is_between(lo, hi))
    return set(rows["country"])


BOTH = among(1955, 6, 9) & among(2005, 0, 3)
"""High fertility in 1955 and low in 2005."""


def countries(t: Trellis) -> set[str]:
    rows = t.selected()
    if isinstance(rows, duckdb.DuckDBPyRelation):
        rows = rows.pl()
    return {str(c) for c in rows["country"]}


def test_what_is_in_all_panels() -> None:
    t = plot()
    t.select(x=(6, 9), panel="1955")
    assert countries(t) == among(1955, 6, 9)
    t.select(x=(0, 3), panel="2005")
    assert countries(t) == BOTH
    assert len(BOTH) == 16
    assert t.selected().height == GAP.filter(pl.col("country").is_in(list(BOTH))).height
    assert [s["panel"] for s in t.selection] == ["1955", "2005"]
    t.select(x=(5, 9), panel="1955")  # again there: in place of its own, and the last now
    assert [s["panel"] for s in t.selection] == ["2005", "1955"]
    assert countries(t) == among(1955, 5, 9) & among(2005, 0, 3)
    t.select(panel="2005")  # that panel's alone goes
    assert countries(t) == among(1955, 5, 9)
    t.select()
    assert t.selection is None
    assert t.selected().height == 0


def test_by_default_the_last_replaces() -> None:
    t = plot(combine=None)
    t.select(x=(6, 9), panel="1955")
    t.select(x=(0, 3), panel="2005")
    assert t.selection["panel"] == "2005"
    assert countries(t) == among(2005, 0, 3)


def test_the_switch() -> None:
    t = plot(combine=None)
    t.select(x=(6, 9), panel="1955")
    t.combine = "all"  # the one there stays
    t.select(x=(0, 3), panel="2005")
    assert countries(t) == BOTH
    assert t.widget.combine == "all"
    assert "combine='all'" in t.code() or 'combine="all"' in t.code()
    t.widget.combine = None  # in the browser: the last stays
    assert t.combine is None
    assert t.selection["panel"] == "2005"
    assert "combine" not in t.code()
    assert t.widget.selection is not None
    assert "and" not in t.widget.selection


def test_it_needs_a_link() -> None:
    with pytest.raises(ValueError, match="needs link="):
        Trellis(GAP, wrap="year", combine="all")
    with pytest.raises(ValueError, match="combine= is"):
        plot(combine="any")
    t = Trellis(GAP, wrap="year")
    with pytest.raises(ValueError, match="needs link="):
        t.combine = "all"


def test_colours_and_clicks_and_every_panel() -> None:
    t = Trellis(GAP, wrap="year", link="country", combine="all")
    t.points(x="fertility", y="life_expect", color="region")
    t.select(x=(6, 9), panel="1955").select(x=(0, 3), panel="2005")
    t.select(color=["South Asia"])  # narrows both
    south = set(GAP.filter(pl.col("region") == "South Asia")["country"])
    assert countries(t) == BOTH & south
    assert [s["color"] for s in t.selection] == [["South Asia"]] * 2
    t.select(x=(2, 9), panel="1980")  # and stays
    assert countries(t) <= south
    t.select()
    some = GAP.filter((pl.col("year") == 1955) & pl.col("country").is_in(["India", "France"]))
    t.select(at=list(zip(some["fertility"], some["life_expect"], strict=True)), panel="1955")
    assert countries(t) >= {"India", "France"}
    t.select(x=(0, 2), panel="2005")
    assert "France" in countries(t)
    assert "India" not in countries(t)
    t.select()
    t.select(y=(75, 90))  # in any year
    t.select(x=(6, 9), panel="1955")
    ever = set(GAP.filter(pl.col("life_expect") >= 75)["country"])
    assert countries(t) == ever & among(1955, 6, 9)


@pytest.mark.parametrize("load_", ["all", "pages"])
def test_from_a_database(load_: str) -> None:
    rel = duckdb.from_arrow(GAP.to_arrow())
    t = plot(rel, load=load_, rows=1, cols=2)
    t.select(x=(6, 9), panel="1955").select(x=(0, 3), panel="2005")
    assert countries(t) == BOTH


def test_the_pages_selected_in_are_read() -> None:
    """A selection on another page: its marks are needed here, for their keys."""
    t = plot(rows=1, cols=2)
    _ = t.widget
    names = t.panels()
    assert t._window is not None
    assert names.index("2005") not in t._window
    t.select(x=(6, 9), panel="1955").select(x=(0, 3), panel="2005")
    assert names.index("2005") in t._window  # at once, not when a page is turned
    t.show_page(4)
    assert {names.index("1955"), names.index("2005")} <= set(t._window)


def test_images_select_as_the_browser(tmp_path: Path) -> None:
    t = plot()
    t.select(x=(6, 9), panel="1955")
    one = t.save_svg(tmp_path / "a.svg").read_text()
    t.select(x=(0, 3), panel="2005")
    two = t.save_svg(tmp_path / "b.svg").read_text()
    assert one != two
    spec, buffers = t._shown_scene()
    marks, _ = _scene(spec, buffers, "#000000")
    (lit,) = image_select(marks, t._current_selection() or {}, spec["legends"])
    assert lit is not None
    assert lit.sum() == t.selected().height == 16 * 11  # the countries, in every year


def test_pairs_combine_rows() -> None:
    cars = load("cars").drop_nulls(["mpg", "horsepower", "weight"])
    p = pairs(cars, ["mpg", "horsepower", "weight"], combine="all")
    p.select(x=(3000, 4000), panel=("mpg", "weight"))
    p.select(x=(80, 120), panel=("mpg", "horsepower"))
    want = cars.filter(pl.col("weight").is_between(3000, 4000)
                       & pl.col("horsepower").is_between(80, 120))  # fmt: skip
    assert p.selected().equals(want)
    assert p.widget._spec["link_noun"] == "rows"
    assert "combine" in p.code()


def test_with_linked_plots() -> None:
    """What is in all of a plot's panels is its selection in the link."""
    t = plot()
    lives = Trellis(GAP).points(x="year", y="life_expect")
    link = at.link(t, lives, on="country", combine="all")
    t.select(x=(6, 9), panel="1955").select(x=(0, 3), panel="2005")
    assert set(lives.selected()["country"]) == BOTH
    assert link._state(lives) == {"combine": "all", "selections": 2, "others": 2,
                                  "noun": "values of country"}  # fmt: skip
    lives.select(y=(75, 90))
    long = set(GAP.filter(pl.col("life_expect") >= 75)["country"])
    assert countries(t) == BOTH & long
    assert link._state(t)["selections"] == 3
    assert link._state(t)["count"] == len(BOTH & long)


def test_parts() -> None:
    a = {"x": [0, 1], "y": None, "panel": 1}
    b = {"x": [2, 3], "y": None, "panel": 2, "legend": {"index": 0, "levels": [1]}}
    both = with_part(a, b, 2)
    assert both == {**b, "and": [a]}
    assert [p["panel"] for p in brush_parts(both)] == [1, 2]
    assert all(p["legend"] == b["legend"] for p in brush_parts(both))
    assert with_part(both, None, 2) == {**a, "legend": b["legend"]}
    alone = {"x": None, "y": None, "panel": None, "legend": b["legend"]}
    assert with_part(with_part(both, None, 2), None, 1) == alone  # the colours stay
    assert with_part(a, None, 1) is None
    clicked = {"x": None, "y": None, "panel": None, "at": [[0, 0, 4], [1, 1, 4]]}
    assert brush_panel(clicked) == 4
    assert np.array_equal(
        [brush_panel(p) for p in brush_parts(with_part(a, clicked, 4) or {})], [1, 4]
    )
