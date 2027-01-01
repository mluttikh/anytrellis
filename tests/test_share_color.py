"""One colour scale for the plots of a figure: ``concat(share_color=)`` (decision 0041)."""

from __future__ import annotations

import json
import re
from html import unescape

import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis, concat
from anytrellis.compose import _joined_levels
from anytrellis.datasets import load
from anytrellis.figure import figure_legend
from anytrellis.styling import COLORMAPS, hex_of


def plot(values: list, name: str = "v", **kwargs) -> Trellis:
    n = len(values)
    t = Trellis(pl.DataFrame({"x": range(n), "y": range(n), name: values}), **kwargs)
    return t.points(x="x", y="y", color=name)


def legend(t: Trellis, index: int = 0) -> dict:
    return t._scene()[0]["legends"][index]


def colour(t: Trellis, value: float, name: str = "v") -> str:
    t._scene()
    return hex_of(t._colors.paint(name, np.array([value]))[0])


def marks(t: Trellis) -> list[str]:
    """Each point's colour, as sent."""
    spec, buffers = t._scene()
    raw = buffers.data[spec["layers"][0]["color"]["rgba"]["id"]]
    return [hex_of(c) for c in np.frombuffer(raw, np.uint8).reshape(-1, 4).tolist()]


def shared(*plots: Trellis, color: bool | str = True, **kwargs) -> tuple[Trellis, ...]:
    concat(*plots, share_color=color, **kwargs)._share_scales()
    return plots


def legends(*plots: Trellis) -> int:
    return figure_legend(list(plots), 700, "light")[0].count('font-weight="600"')


# ---- numbers ----------------------------------------------------------------------------------


def test_a_value_has_one_colour_in_every_plot() -> None:
    a, b = plot([-1.0, 0, 1]), plot([-3.0, 0, 4])
    own = legend(a)
    assert colour(a, 1.0) != colour(b, 1.0)
    fig = concat(a, b, share_color=True)
    assert not fig._bare()
    fig._share_scales()
    assert (legend(a)["lo"], legend(a)["hi"]) == (-3, 4)
    assert "open" not in legend(a)  # no limits: nothing lies beyond the ends
    assert legend(a) == legend(b)
    assert colour(a, 1.0) == colour(b, 1.0)
    # a page carries it
    page = concat(plot([-1.0, 0, 1]), plot([-3.0, 0, 4])).share(color=True)._embed_html()
    specs = [json.loads(unescape(m))["spec"] for m in
             re.findall(r"data-plot='(.*?)'", page)]  # fmt: skip
    assert [(s["legends"][0]["lo"], s["legends"][0]["hi"]) for s in specs] == [(-3, 4)] * 2
    # a figure that doesn't share gives each its own again
    (a | b)._svg(800, "light")
    assert legend(a) == own


def test_the_settings_of_one_plot_hold_for_the_others() -> None:
    a, b = plot([-1.0, 0, 1]), plot([-3.0, 0, 4])
    a.colormap("PuOr", scale="diverging").legend(title="Deviation", format=".1f")
    b.colormap(midpoint=0.5)
    shared(a, b)
    assert legend(a) == legend(b)
    assert (legend(b)["title"], legend(b)["format"]) == ("Deviation", ".1f")
    assert colour(b, 0.5) == COLORMAPS["PuOr"][len(COLORMAPS["PuOr"]) // 2]
    assert "colormap" in a.code()
    assert "PuOr" not in b.code()  # its own settings alone
    # limits too: of the scale, whatever the data
    a, b = shared(plot([-1.0, 0, 1]).colormap(limits=(-2, 2)), plot([-3.0, 0, 4]))
    assert (legend(b)["lo"], legend(b)["hi"], legend(b)["open"]) == (-2, 2, [True, True])


def test_settings_that_differ_are_refused() -> None:
    a, b = plot([0.0, 1]).colormap("Blues"), plot([0.0, 2]).colormap("magma")
    with pytest.raises(ValueError, match=r"colormap\(colormap=...\) is 'Blues' in one"):
        shared(a, b)
    b.colormap("Blues")
    shared(a, b)
    assert legend(a) == legend(b)


@pytest.mark.parametrize("scale", ["binned", "quantile"])
def test_steps_are_those_of_all_the_data(scale) -> None:
    a, b = plot([*np.arange(10.0)]).colormap(scale=scale, bins=4), plot([*np.arange(10.0, 41)])
    shared(a, b)
    whole = plot([*np.arange(41.0)]).colormap(scale=scale, bins=4)
    assert legend(a) == legend(b) == legend(whole)


def test_counts_of_hexagons_share_a_scale() -> None:
    rng = np.random.default_rng(0)
    few, many = (Trellis(pl.DataFrame({"x": rng.normal(size=n), "y": rng.normal(size=n)}))
                 .hexbin(x="x", y="y") for n in (300, 5000))  # fmt: skip
    top = legend(many)["hi"]
    assert legend(few)["hi"] < top
    shared(few, many)
    assert legend(few)["hi"] == legend(many)["hi"] == top


def test_only_the_columns_of_one_name_are_shared() -> None:
    a, b = plot([0.0, 1]), plot([0.0, 5])
    c = plot([100.0, 200], name="t").colormap("Blues")
    shared(a, b, c)
    assert legend(a)["hi"] == 5
    assert (legend(c)["lo"], legend(c)["hi"]) == (100, 200)
    assert legend(a)["colors"] == COLORMAPS["viridis"]
    with pytest.raises(ValueError, match=r"no two of the plots .*\['t', 'v'\]"):
        shared(plot([0.0, 1]), plot([0.0, 1], name="t"))


def test_a_changed_plot_gives_its_peers_the_new_scale() -> None:
    a, b = plot([0.0, 1]), plot([0.0, 5])
    assert concat(a, b, share_color=True).widget is not None
    frame = pl.DataFrame({"x": [0], "y": [0], "v": [9.0]})
    b.points(x="x", y="y", color="v", data=frame)
    assert a.widget._spec["legends"][0]["hi"] == 9
    a.colormap("Blues")
    assert b.widget._spec["legends"][0]["colors"] == COLORMAPS["Blues"]


def test_rows_and_columns() -> None:
    a, b, c, d = (plot([0.0, hi]) for hi in (1, 2, 3, 4))
    shared(a, b, c, d, cols=2, color="row")
    assert [legend(p)["hi"] for p in (a, b, c, d)] == [2, 2, 4, 4]
    shared(a, b, c, d, cols=2, color="col")
    assert [legend(p)["hi"] for p in (a, b, c, d)] == [3, 4, 3, 4]
    with pytest.raises(ValueError, match="share_color must be"):
        concat(a, b, share_color="v")


def test_with_shared_axes() -> None:
    a, b = plot([0.0, 1, 2]), plot([0.0, 5])
    shared(a, b, share_x=True, share_y=True)
    assert legend(a) == legend(b)
    assert a._joined["x"] == b._joined["x"]


def test_a_database_shares_too() -> None:
    frame = pl.DataFrame({"x": [0, 1], "y": [0, 1], "p": ["a", "b"], "v": [0.0, 9.0]})
    lazy = Trellis(frame.lazy(), wrap="p", load="pages").points(x="x", y="y", color="v")
    a = plot([-4.0, 1])
    shared(a, lazy)
    assert (legend(a)["lo"], legend(a)["hi"]) == (-4, 9) == (legend(lazy)["lo"], legend(lazy)["hi"])
    a.colormap(scale="quantile")
    with pytest.raises(ValueError, match="load='pages'"):
        shared(a, lazy)


# ---- categories -------------------------------------------------------------------------------


def test_a_category_has_one_colour_in_every_plot() -> None:
    a, b = plot(["Asia", "USA"]), plot(["USA", "Europe"])
    assert marks(a)[0] == marks(b)[1]  # by themselves: Asia as Europe
    shared(a, b)
    assert legend(a) == legend(b)
    assert legend(a)["labels"] == ["Asia", "Europe", "USA"]
    by = dict(zip(legend(a)["labels"], legend(a)["colors"], strict=True))
    assert marks(a) == [by["Asia"], by["USA"]]
    assert marks(b) == [by["USA"], by["Europe"]]
    assert legends(a, b) == 1
    assert a.select(color=["USA"]).selected().height == 1
    assert a.select(color=["Europe"]).selected().height == 0


def test_palettes_are_shared() -> None:
    a = plot(["Asia", "USA"], palette={"USA": "#d62728"})
    b = plot(["USA", "Europe"], palette={"Europe": "#1f77b4"})
    shared(a, b)
    by = dict(zip(legend(b)["labels"], legend(b)["colors"], strict=True))
    assert (by["USA"], by["Europe"]) == ("#d62728", "#1f77b4")
    assert legend(a) == legend(b)
    a, b = shared(plot(["p"], palette="okabe-ito"), plot(["p", "q"]))
    assert legend(a) == legend(b)
    with pytest.raises(ValueError, match="different palettes"):
        shared(plot(["p"], palette="okabe-ito"), plot(["p"], palette="tab10"))
    with pytest.raises(ValueError, match="'p' different colours"):
        shared(plot(["p"], palette={"p": "#111111"}), plot(["p"], palette={"p": "#222222"}))


def test_the_order_of_the_categories() -> None:
    assert _joined_levels([("a", "c"), ("b", "d")]) == ("a", "b", "c", "d")
    assert _joined_levels([("site 2", "(missing)"), ("site 10",)]) == \
        ("site 2", "site 10", "(missing)")  # fmt: skip
    assert _joined_levels([("-2", "10"), ("9",)]) == ("-2", "9", "10")
    # an order given in one plot leads, wherever it is; the others' come before those after
    assert _joined_levels([("mid",), ("low", "high")]) == ("low", "high", "mid")
    assert _joined_levels([("low", "high"), ("low", "mid", "high")]) == ("low", "mid", "high")


def test_shapes_follow_the_shared_categories() -> None:
    a, b = plot(["p", "r"], redundant=True), plot(["q", "r"], redundant=True)
    shared(a, b)
    assert legend(a) == legend(b)
    assert legend(a)["shapes"] == [0, 1, 2]
    a._scene()
    assert a._colors.channels is not None
    assert a._colors.channels.shapes["v"] == ["p", "q", "r"]


def test_a_conflict_in_a_shown_figure_can_be_put_right() -> None:
    a, b = plot([0.0, 1]).colormap("Blues"), plot([0.0, 5])
    assert concat(a, b, share_color=True).widget is not None
    with pytest.raises(ValueError, match="by different settings"):
        b.colormap("magma")
    a.colormap("magma")
    for p in (a, b):
        assert p.widget._spec["legends"][0]["colors"] == COLORMAPS["magma"]


def test_summaries_and_nested_figures_share() -> None:
    cars = load("cars")
    some = cars.filter(pl.col("origin") != "Japan")
    a = Trellis(cars).hist(x="mpg", color="origin")
    b = Trellis(some).hist(x="mpg", color="origin")
    c = Trellis(some).box(x="cylinders", y="mpg", color="origin").as_category("cylinders")
    concat(a, b / c, share_color=True)._svg(900, "light")
    assert legend(a) == legend(b) == legend(c)
    assert legend(c)["labels"] == ["Europe", "Japan", "USA"]


def test_times_share_a_range() -> None:
    days = pl.Series(["2024-01-01", "2024-01-05", "2024-02-01"]).str.to_datetime()
    a, b = plot(days[:2].to_list()), plot(days[1:].to_list())
    shared(a, b)
    assert legend(a) == legend(b)


def test_numbers_and_categories_cannot_share() -> None:
    with pytest.raises(ValueError, match=r"different kinds .*category, number"):
        shared(plot([1.0, 2.0]), plot(["1", "2"]))
