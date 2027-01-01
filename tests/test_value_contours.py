"""Contour lines of a column's values on a grid (``contour(z=)``): where they run, what is
left open, the levels the panels share, and the same lines from a database."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis
from anytrellis.figure import THEMES


def surface(nx: int = 30, ny: int = 24, **more: Any) -> pl.DataFrame:
    """Values on a grid: a plane with a hill on it."""
    gx, gy = np.meshgrid(np.linspace(0, 3, nx), np.linspace(-1, 1, ny), indexing="ij")
    x, y = gx.ravel(), gy.ravel()
    return pl.DataFrame({"x": x, "y": y, "v": height(x, y), **more})


def height(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return 10 * x + 4 * y + 30 * np.exp(-((x - 1.5) ** 2 + y**2) * 4)


def drawn(t: Trellis, name: str = "contour") -> tuple[Any, np.ndarray]:
    """A contour's segments, and each one's level."""
    t._scene()
    layer, table, g = next(d for d in t._geometry if d[0].name == name)
    assert g is not None
    return g, table.column(layer.stat_args["z"]).values[g.rows]


def spec_of(t: Trellis, name: str = "contour") -> dict[str, Any]:
    return next(lr for lr in t._scene()[0]["layers"] if lr["name"] == name)


# ---- where the lines run ---------------------------------------------------------------------


def test_lines_of_a_plane_are_where_it_has_the_level() -> None:
    gx, gy = np.meshgrid(np.r_[0.0, 1.0, 3.0, 4.0], np.r_[0.0, 2.0, 3.0], indexing="ij")
    df = pl.DataFrame({"x": gx.ravel(), "y": gy.ravel(), "v": (2 * gx + gy).ravel()})
    g, level = drawn(Trellis(df).contour(x="x", y="y", z="v", levels=[1.5, 4, 7.25]))
    assert set(level) == {1.5, 4.0, 7.25}
    for x, y in ((g.x0, g.y0), (g.x1, g.y1)):  # linear between places: exact on a plane
        assert np.allclose(2 * x + y, level)


def test_lines_follow_a_curved_surface_and_end_only_at_its_edge() -> None:
    df = surface(120, 100)
    g, level = drawn(Trellis(df).contour(x="x", y="y", z="v"))
    assert np.abs(height(g.x0, g.y0) - level).max() < 0.05
    for v in np.unique(level):
        m = level == v
        ends = np.round(np.r_[np.c_[g.x0, g.y0][m], np.c_[g.x1, g.y1][m]], 9)
        at, n = np.unique(ends, axis=0, return_counts=True)
        loose = at[n == 1]
        edge = np.isclose(loose[:, 0], [[0], [3]]).any(0) | np.isclose(
            loose[:, 1], [[-1], [1]]
        ).any(0)
        assert edge.all()


def test_the_order_of_the_rows_does_not_matter() -> None:
    df = surface()
    a, _ = drawn(Trellis(df).contour(x="x", y="y", z="v"))
    b, _ = drawn(Trellis(df.sample(fraction=1, shuffle=True, seed=1)).contour(x="x", y="y", z="v"))
    assert np.array_equal(a.x0, b.x0)
    assert np.array_equal(a.y1, b.y1)


def test_coordinates_apart_by_rounding_alone_are_one_place() -> None:
    df = pl.DataFrame({"x": [0.3, 0.1 + 0.2, 1.0, 1.0], "y": [0.0, 1.0, 0.0, 1.0],
                       "v": [0.0, 0.0, 1.0, 1.0]})  # fmt: skip
    g, _ = drawn(Trellis(df).contour(x="x", y="y", z="v", levels=[0.5]))
    assert np.allclose([g.x0, g.x1], 0.65)
    assert g.count == 1


@pytest.mark.parametrize("gone", ["null", "nan", "inf", "no row"])
def test_a_place_without_a_value_is_left_open(gone: str) -> None:
    gx, gy = np.meshgrid(np.arange(5.0), np.arange(5.0), indexing="ij")
    df = pl.DataFrame({"x": gx.ravel(), "y": gy.ravel(), "v": (gx + gy).ravel()})
    hole = (pl.col("x") == 2) & (pl.col("y") == 2)
    if gone == "no row":
        df = df.filter(~hole)
    else:
        value = {"null": None, "nan": float("nan"), "inf": float("inf")}[gone]
        df = df.with_columns(pl.when(hole).then(pl.lit(value)).otherwise("v").alias("v"))
    g, _ = drawn(Trellis(df).contour(x="x", y="y", z="v", levels=[3.5]))
    for x, y in ((g.x0, g.y0), (g.x1, g.y1)):
        assert np.allclose(x + y, 3.5)
    # the triangle of a cell's three other corners is drawn: none nearer the missing one
    mx, my = (g.x0 + g.x1) / 2, (g.y0 + g.y1) / 2
    assert (np.abs(mx - 2) + np.abs(my - 2)).min() >= 1
    length = np.hypot(g.x1 - g.x0, g.y1 - g.y0).sum()
    assert length == pytest.approx(2.5 * np.sqrt(2))


# ---- the levels ------------------------------------------------------------------------------


def test_levels_are_round_within_the_values_and_shared_by_the_panels() -> None:
    df = pl.concat([surface().with_columns(k=pl.lit(k), v=pl.col("v") * s)
                    for k, s in (("low", 0.3), ("high", 1.0))])  # fmt: skip
    t = Trellis(df, wrap="k").contour(x="x", y="y", z="v")
    g, level = drawn(t)
    every = np.unique(level)
    assert np.allclose(np.diff(every), 5)
    assert np.allclose(every % 5, 0)
    low = set(level[g.panel == [p.label for p in t._grid.panels].index("low")])
    assert 1 < len(low) < len(every)
    assert low < set(every)


@pytest.mark.parametrize("n", [2, 5, 10, 20])
def test_levels_are_the_edges_of_as_many_binned_colours(n: int) -> None:
    df = surface()
    t = Trellis(df).rect(x="x", y="y", color="v").contour(x="x", y="y", z="v", levels=n)
    t.colormap(scale="binned", bins=n)
    _, level = drawn(t)
    breaks = t._colors.breaks["v"]
    assert breaks is not None
    assert set(level) == set(breaks[1:-1])


def test_levels_given_are_kept_and_one_value_has_none() -> None:
    df = surface()
    _, level = drawn(Trellis(df).contour(x="x", y="y", z="v", levels=np.array([20.0, 7.3, 900])))
    assert set(level) == {7.3, 20.0}
    flat = df.with_columns(v=pl.lit(4.0))
    t = Trellis(flat).contour(x="x", y="y", z="v")
    assert drawn(t)[0].count == 0
    x = t._scene()[0]["panels"][0]["x"]
    assert x[0] <= 0  # the range of its grid all the same
    assert x[1] >= 3


# ---- panels and colours ----------------------------------------------------------------------


def test_each_panel_has_its_own_grid() -> None:
    a = surface(20, 20, k=["a"] * 400)
    b = surface(13, 17, k=["b"] * 221).with_columns(x=pl.col("x") + 10)
    t = Trellis(pl.concat([a, b]), wrap="k").contour(x="x", y="y", z="v").axis("x", share=False)
    g, _ = drawn(t)
    assert g.x1[g.panel == 0].max() <= 3
    assert g.x0[g.panel == 1].min() >= 10


@pytest.mark.parametrize(("facet", "per"), [("auto", [1, 2, 3]), ("all", [6, 6, 6]),
                                            ("exclude", [5, 4, 3])])  # fmt: skip
def test_other_panels_lines_are_laid_over_each_other(facet: Any, per: list[int]) -> None:
    # each panel's rows a grid of their own: never one grid of several values a place
    df = pl.concat([pl.DataFrame({"x": [0.0, 1, 0, 1], "y": [0.0, 0, 1, 1], "v": [0.0, 1, 0, 1],
                                  "k": [k] * 4}) for k in "abc"])  # fmt: skip
    df = df.with_columns(v=pl.col("v") * pl.col("k").replace_strict({"a": 1, "b": 3, "c": 5}))
    t = Trellis(df, wrap="k").contour(x="x", y="y", z="v", levels=[0.5, 2, 4], facet=facet)
    g, level = drawn(t)
    n = np.bincount(g.panel, minlength=3)
    assert n.tolist() == per
    assert len(level) == sum(per)
    solid = spec_of(t)["color"]["solid"]
    assert (solid is None) == (facet != "exclude")  # the others' in grey


def test_margins_show_every_panels_lines() -> None:
    df = pl.concat([surface().with_columns(k=pl.lit(k)) for k in "ab"])
    t = Trellis(df, col="k", margins=True).contour(x="x", y="y", z="v", levels=[20])
    n = np.bincount(drawn(t)[0].panel)
    assert n[2] == n[0] + n[1]


def test_a_set_of_lines_for_each_category_colour() -> None:
    df = pl.concat([surface().with_columns(k=pl.lit(k), v=pl.col("v") + d)
                    for k, d in (("a", 0.0), ("b", 2.0))])  # fmt: skip
    t = Trellis(df).contour(x="x", y="y", z="v", color="k", levels=[20])
    assert spec_of(t)["color"]["codes"] is not None
    assert t._scene()[0]["legends"][0]["labels"] == ["a", "b"]
    with pytest.raises(ValueError, match="several values at one 'x' and 'y'"):
        Trellis(df).contour(x="x", y="y", z="v")._scene()


def test_lines_take_the_themes_text_colour_their_levels_or_one_given(tmp_path: Path) -> None:
    df = surface()
    t = Trellis(df).contour(x="x", y="y", z="v").points(x="x", y="y")
    assert spec_of(t)["color"]["solid"] is None
    assert spec_of(t)["color"]["rgba"] is None
    first = Trellis(df).points(x="x", y="y")
    assert spec_of(t, "points")["color"] == spec_of(first, "points")["color"]  # uses none up
    for theme in ("light", "dark"):
        t.save_svg(tmp_path / "t.svg", theme=theme)
        assert f'stroke="{THEMES[theme]["text"]}" ' in (tmp_path / "t.svg").read_text()
    by = Trellis(df).contour(x="x", y="y", z="v", color="v")
    assert spec_of(by)["color"]["values"] is not None
    assert by._scene()[0]["legends"][0]["title"] == "v"
    red = Trellis(df).contour(x="x", y="y", z="v", color="#ff0000")
    assert spec_of(red)["color"]["solid"] == [255, 0, 0, 255]


# ---- axes --------------------------------------------------------------------------------------


def test_times_and_log_axes() -> None:
    days = pl.datetime_range(pl.datetime(2024, 1, 1), pl.datetime(2024, 1, 10), "1d", eager=True)
    df = pl.DataFrame({"t": days}).join(pl.DataFrame({"f": [1.0, 10.0, 100.0]}), how="cross")
    df = df.with_columns(v=pl.col("f").log10() * 10 + pl.col("t").dt.day())
    t = Trellis(df).contour(x="t", y="f", z="v", levels=[12]).axis("y", scale="log")
    g, _ = drawn(t)
    day = (g.x0 - g.x0.min()) / 86_400_000
    assert np.allclose(10 * g.y0 + day, (10 * g.y0 + day)[0])  # straight in decades
    assert t._scene()[0]["x"]["kind"] == "time"


# ---- values written on the lines --------------------------------------------------------------


def labelled(t: Trellis, width: int = 700) -> list[Any]:
    """The values written on the lines in a saved image, and the plot's units there."""
    from anytrellis.figure import _scene, _views, layout, line_labels

    spec, buffers = t._scene()
    lay = layout(spec, width)
    marks, _ = _scene(spec, buffers)
    out = []
    for v in _views(spec, lay, {}):
        line_labels(marks, v, lay.font_size)
        out += [(v, b) for m in marks for b in m.gaps.get(v.panel, [])]
    return out


def test_segments_are_in_order_along_their_lines() -> None:
    df = surface(40, 40).filter(pl.col("x") + pl.col("y") < 3.4)  # (with a ragged edge)
    t = Trellis(df).contour(x="x", y="y", z="v")
    plain = drawn(Trellis(df).contour(x="x", y="y", z="v", label=False))[0]
    g, level = drawn(t)
    breaks = ((g.x0[1:] != g.x1[:-1]) | (g.y0[1:] != g.y1[:-1])).sum()
    assert breaks < 3 * len(np.unique(level))  # a few lines a level, not broken up

    # the same segments, some the other way round
    def pieces(h: Any) -> set[Any]:
        rows = zip(h.x0, h.y0, h.x1, h.y1, strict=True)
        return {tuple(sorted([(a, b), (c, d)])) for a, b, c, d in rows}

    assert pieces(g) == pieces(plain)


def test_values_are_on_their_lines_and_clear_of_each_other() -> None:
    from anytrellis.figure import _overlap

    t = Trellis(surface(60, 50)).contour(x="x", y="y", z="v", levels=12)
    found = labelled(t)
    assert len(found) > 5
    for i, (v, b) in enumerate(found):
        x, y = (b.x - v.ox) / v.sx, (b.y - v.oy) / v.sy
        assert height(x, y) == pytest.approx(float(b.text), abs=0.6)
        assert abs(b.angle) <= np.pi / 2
        assert v.rect.x < b.x < v.rect.x + v.rect.w
        assert not any(_overlap(b, o) for _, o in found[i + 1 :])


def test_a_line_stops_at_its_value(tmp_path: Path) -> None:
    from anytrellis.figure import LineLabel, line_gaps

    box = LineLabel(0, 50, 0, 0.0, 20, 10, "5", "#000000", 1.0)
    args = [np.array(v, dtype=float) for v in ([0, 45, 0], [0, 0, 9], [100, 55, 100], [0, 0, 9])]
    pieces, src = line_gaps(*args, [box])
    assert pieces.tolist() == [[0, 0, 40, 0], [60, 0, 100, 0], [0, 9, 100, 9]]
    assert src.tolist() == [0, 0, 2]
    t = Trellis(surface()).contour(x="x", y="y", z="v")
    t.save_svg(tmp_path / "a.svg")
    texts = re.findall(
        r"rotate\([-0-9.]+\)\"><text[^>]*>([^<]+)</text>", (tmp_path / "a.svg").read_text()
    )
    assert texts
    assert {float(v) for v in texts} <= set(drawn(t)[1])


def test_how_values_are_written_or_not() -> None:
    df = surface().with_columns(v=pl.col("v") - 20)

    def names(**more: Any) -> Any:
        spec = spec_of(Trellis(df).contour(x="x", y="y", z="v", levels=[-5, 2.5], **more))
        return (spec["line_labels"] or {}).get("names")

    assert names() == ["−5", "2.5"]
    assert names(label=".1f") == ["−5.0", "2.5"]
    assert names(label=False) is None
    two = pl.concat([df.with_columns(k=pl.lit(k)) for k in "ab"])
    t = Trellis(two, wrap="k").contour(x="x", y="y", z="v", facet="exclude")
    assert spec_of(t)["line_labels"] is None  # context, in grey
    assert "line_labels" not in {
        k for k, v in spec_of(Trellis(df).contour(x="x", y="y")).items() if v
    }


# ---- what it is told -------------------------------------------------------------------------


def test_the_tooltip_the_description_and_the_code() -> None:
    df = surface()
    t = Trellis(df).contour(x="x", y="y", z="v", levels=(20, 10))
    assert t.description.startswith("Contour lines of v over x and y.")
    assert "z='v'" in t.code().replace('"', "'")
    assert "(20, 10)" in t.code()
    t.select(x=(0, 3))
    assert t.selected().height == 0
    both = Trellis(df).rect(x="x", y="y", color="v").contour(x="x", y="y", z="v")
    assert both.description.startswith("Rectangles and contour lines of y against x, coloured by v")


@pytest.mark.parametrize(("more", "message"), [
    ({"z": "nope"}, "nope"),
    ({"z": "x"}, "column of its own"),
    ({"z": "v", "fill": True}, "rect"),
    ({"z": "v", "bw_adjust": 2}, "as they are"),
    ({"z": "v", "gridsize": 50}, "as they are"),
    ({"z": "v", "levels": 0}, "at least 1"),
    ({"z": "v", "levels": True}, "at least 1"),
    ({"z": "v", "levels": []}, "list of values"),
    ({"z": "v", "levels": [1, float("nan")]}, "list of values"),
    ({"z": "v", "levels": "ten"}, "list of values"),
    ({"z": "v", "label": 3}, "label must be"),
    ({"z": "v", "label": "nope"}, "nope"),
    ({"label": True}, "z="),
    ({"levels": [0.1, 0.2]}, "z="),
])  # fmt: skip
def test_arguments_are_checked(more: dict[str, Any], message: str) -> None:
    with pytest.raises((ValueError, KeyError), match=re.escape(message)):
        Trellis(surface()).contour(x="x", y="y", **more)


def test_columns_are_checked() -> None:
    df = surface().with_columns(s=pl.lit("a"), when=pl.datetime(2024, 1, 1))
    for z, what in (("s", "categories"), ("when", "times")):
        with pytest.raises(ValueError, match=f"must be numbers.*{what}"):
            Trellis(df).contour(x="x", y="y", z=z)._scene()
    with pytest.raises(ValueError, match="numbers or times"):
        Trellis(df).contour(x="s", y="y", z="v")._scene()
    with pytest.raises(ValueError, match="split by a category"):
        Trellis(df.with_columns(w=pl.col("v"))).contour(x="x", y="y", z="v", color="w")._scene()


def test_scattered_points_are_refused() -> None:
    rng = np.random.default_rng(1)
    df = pl.DataFrame({k: rng.normal(0, 1, 50_000) for k in ("x", "y", "v")})
    with pytest.raises(ValueError, match=r"on a grid.*50,000 of the 2,\d+"):
        Trellis(df).contour(x="x", y="y", z="v")._scene()


# ---- from a database -------------------------------------------------------------------------


@pytest.mark.parametrize("more", [{}, {"color": "v"}, {"levels": [5, 21.5]}])
def test_the_same_lines_from_a_database(more: dict[str, Any], tmp_path: Path) -> None:
    df = pl.concat([surface().with_columns(k=pl.lit(k), v=pl.col("v") * s)
                    for k, s in (("a", 0.3), ("b", 1.0), ("c", 2.0))])  # fmt: skip
    df.write_parquet(tmp_path / "s.parquet")
    lazy = duckdb.sql(f"select * from '{tmp_path / 's.parquet'}'")

    def plot(data: Any, **how: Any) -> Trellis:
        return Trellis(data, wrap="k", cols=1, rows=1, **how).contour(x="x", y="y", z="v", **more)

    (a, la), (b, lb) = drawn(plot(df)), drawn(plot(lazy, load="pages"))
    assert np.array_equal(a.panel, b.panel)
    assert np.allclose(a.x0, b.x0)
    assert np.array_equal(la, lb)
