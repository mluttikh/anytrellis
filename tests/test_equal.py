"""Equal units: ``aspect="equal"`` shows a unit of x as long as one of y."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from anytrellis import Trellis
from anytrellis.equal import fit_equal, linked_panels
from anytrellis.figure import _ranges, _views, layout
from anytrellis.stats import HexGrid


def tiles(nx: int = 15, ny: int = 13, name: str = "a") -> dict[str, Any]:
    x, y = np.meshgrid(np.arange(nx) * 20.0, np.arange(ny) * 15.0)
    return {"m": [name] * x.size, "x": x.ravel(), "y": y.ravel(), "v": x.ravel()}


def both(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    return {k: np.concatenate([a[k], b[k]]) for k in a}


def scales(t: Trellis, width: float = 700, height: float | None = None,
           shown: dict[str, Any] | None = None) -> list[tuple[float, float]]:  # fmt: skip
    """Each panel's px a unit, along x and y, in an image."""
    spec, _ = t._scene()
    lay = layout(spec, width, height)
    return [(abs(v.sx), abs(v.sy)) for v in _views(spec, lay, shown or {})]


def test_the_panels_take_the_datas_shape_with_its_tiles() -> None:
    t = Trellis(tiles(), aspect="equal").rect(x="x", y="y", color="v")
    spec, _ = t._scene()
    assert spec["equal"] is True
    assert spec["aspect"] == pytest.approx(13 * 15 / (15 * 20))  # whole tiles, not their middles
    (sx, sy), = scales(t)  # fmt: skip
    assert sx == pytest.approx(sy, rel=1e-9)  # exact: the pixels rounded off widen a range


def test_a_plot_without_it_sends_nothing_new() -> None:
    spec, _ = Trellis(tiles(), aspect=1).rect(x="x", y="y")._scene()
    assert "equal" not in spec


@pytest.mark.parametrize("size", [{"height": 300}, {"panel_height": 120}])
def test_a_height_given_widens_a_range_and_squeezes_none(size: dict[str, Any]) -> None:
    t = Trellis(tiles(), aspect="equal", **size).rect(x="x", y="y")
    spec, _ = t._scene()
    (x, y), = _ranges(spec, layout(spec, 700), {})  # fmt: skip
    p = spec["panels"][0]
    assert y == pytest.approx(p["y"])
    assert x[0] < p["x"][0]
    assert x[1] > p["x"][1]
    (sx, sy), = scales(t)  # fmt: skip
    assert sx == pytest.approx(sy, rel=1e-9)


def test_very_long_data_keeps_a_usable_panel() -> None:
    x = np.arange(2000.0)
    t = Trellis({"x": x, "y": x % 2}, aspect="equal").points(x="x", y="y")
    spec, _ = t._scene()
    assert spec["aspect"] == 0.02
    (sx, sy), = scales(t)  # fmt: skip
    assert sx == pytest.approx(sy, rel=1e-9)


def test_free_scales_each_have_equal_units() -> None:
    data = both(tiles(), tiles(5, 13, "b"))
    t = Trellis(data, wrap="m", cols=2, aspect="equal").axis("both", share=False)
    a, b = scales(t.rect(x="x", y="y"))
    assert a[0] == pytest.approx(a[1], rel=1e-9)
    assert b[0] == pytest.approx(b[1], rel=1e-9)


def test_panels_that_share_a_range_share_the_scale() -> None:
    data = both(tiles(), tiles(5, 13, "b"))
    t = Trellis(data, wrap="m", cols=2, aspect="equal").axis("x", share=False)
    found = scales(t.rect(x="x", y="y"))
    assert np.ptp(np.array(found)) == pytest.approx(0, abs=1e-9)
    spec, _ = t._scene()
    assert len(set(linked_panels(spec))) == 1
    free = t.axis("y", share=False)._scene()[0]
    assert len(set(linked_panels(free))) == 2
    sliced = t.axis("x", share="sliced")._scene()[0]
    assert len(set(linked_panels(sliced))) == 1


def test_a_range_is_widened_about_its_centre_and_once() -> None:
    fitted = fit_equal([0], [((0, 10), (0, 10))], [(200, 100)])
    assert fitted == [((-5, 15), (0, 10))]
    assert fit_equal([0], fitted, [(200, 100)]) == fitted


def test_the_zoom_reported_is_drawn_at_equal_units() -> None:
    t = Trellis(tiles(), aspect="equal").rect(x="x", y="y")
    spec, _ = t._scene()
    p = spec["panels"][0]
    shown = {"x": {p["xg"]: (0.0, 50.0)}, "y": {p["yg"]: (0.0, 10.0)}}
    (sx, sy), = scales(t, shown=shown)  # fmt: skip
    assert sx == pytest.approx(sy, rel=1e-9)
    (x, _), = _ranges(spec, layout(spec, 700), shown)  # fmt: skip
    assert x == pytest.approx((0, 50), abs=0.2)


def test_detail_is_sent_for_the_range_drawn() -> None:
    t = Trellis(tiles(), aspect="equal").points(x="x", y="y")
    spec, _ = t._scene()
    p = spec["panels"][0]
    view = {"x": [[p["xg"], [0.0, 10.0]]], "y": [[p["yg"], [0.0, 10.0]]], "panels": [[0, 400, 200]]}
    shown = t._shown_panels(spec, view)[0]
    assert shown.x1 - shown.x0 == pytest.approx(20)


def test_hexagons_are_regular_in_the_datas_units() -> None:
    rng = np.random.default_rng(1)
    x, y = rng.normal(0, 30, 500), rng.normal(0, 5, 500)
    grid = HexGrid.over(x, y, 12, "equal")
    assert grid.sy / grid.sx == pytest.approx(np.sqrt(3))
    cx, cy = grid.centres(grid.cells(x, y))
    assert np.hypot(x - cx, y - cy).max() <= grid.sx / np.sqrt(3) + 1e-9  # in its hexagon
    flat = HexGrid.over(np.zeros(9), np.arange(9.0), 4, "equal")  # one x: from y
    assert flat.sx == pytest.approx(2)
    spec, _ = Trellis({"x": x, "y": y}, aspect="equal").hexbin(x="x", y="y", bins=12)._scene()
    assert spec["equal"] is True


@pytest.mark.parametrize(("make", "match"), [
    (lambda t: t.points(x="m", y="y"), "x has categories"),
    (lambda t: t.points(x="x", y="w").axis("y", scale="log"), "y has a log scale"),
])  # fmt: skip
def test_axes_without_units_of_one_kind_are_refused(make: Any, match: str) -> None:
    data = {**tiles(), "w": tiles()["y"] + 1}
    with pytest.raises(ValueError, match=match):
        make(Trellis(data, aspect="equal"))._scene()


def test_settings_that_contradict_it_are_refused() -> None:
    with pytest.raises(ValueError, match="fit_y"):
        Trellis(tiles(), aspect="equal", fit_y=True).points(x="x", y="y")._scene()
    t = Trellis(tiles(), wrap="m", cols=1, aspect="equal", space="free_x")
    with pytest.raises(ValueError, match="space"):
        t.axis("x", share=False).points(x="x", y="y")._scene()
    with pytest.raises(ValueError, match="'bank' or 'equal'"):
        Trellis(tiles(), aspect="same")


def test_it_and_a_height_stay_together_in_any_order() -> None:
    t = Trellis(tiles(), aspect="equal").points(x="x", y="y")
    t.panel_height = 200
    assert (t.aspect, t.panel_height) == ("equal", 200)
    assert 'aspect="equal"' in t.code()
    assert "panel_height=200" in t.code()
    t.aspect = 1
    assert t.panel_height is None
    t.height = 300
    assert t.aspect is None
    t.aspect = "equal"
    assert (t.aspect, t.height) == ("equal", 300)


def test_the_settings_panel_offers_it_for_numbers() -> None:
    def shape(t: Trellis) -> dict[str, Any]:
        sections = t._scene()[0]["settings"]
        return next(s for sec in sections for s in sec["settings"] if s["name"] == "aspect")

    t = Trellis(tiles(), panel_height=200).points(x="x", y="y")
    assert ["equal", "Equal units"] in shape(t)["options"]
    t._apply_settings({"aspect": "equal"})
    assert shape(t)["value"] == "equal"
    t._apply_settings({"aspect": "fixed"})
    assert (shape(t)["value"], t.aspect, t.panel_height) == ("fixed", None, 200)
    unlike = Trellis({"x": [0, 9000], "y": [0, 9]}).points(x="x", y="y")
    assert "equal" not in [v for v, _ in shape(unlike)["options"]]
    bands = Trellis(tiles()).points(x="m", y="y")
    assert "equal" not in [v for v, _ in shape(bands)["options"]]
