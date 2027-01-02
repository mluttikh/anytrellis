"""``axis()``: everything about one axis in one call (its range, scale, format, sharing,
title, and whether it is drawn), and the errors that say where the settings it took over
went."""

from __future__ import annotations

import polars as pl
import pytest

import anytrellis as at
from anytrellis import Trellis
from anytrellis.figure import figure_svg, layout

DF = pl.DataFrame({
    "x": [1.0, 2, 3, 4, 5, 6],
    "y": [1.0, 4, 9, 16, 25, 36],
    "g": ["a", "a", "a", "b", "b", "b"],
})  # fmt: skip


def plot() -> Trellis:
    return Trellis(DF, wrap="g").points(x="x", y="y")


def test_one_call_sets_an_axis_and_keeps_what_it_does_not_name() -> None:
    t = plot().axis("y", limits=(0, None), scale="sqrt", format=".1f", share=False)
    t.axis("y", title="Area")  # the others kept
    assert t._axis_given("y") == {"limits": (0, None), "scale": "sqrt", "format": ".1f",
                                  "share": False, "title": "Area"}  # fmt: skip
    spec, _ = t._scene()
    assert spec["y"]["format"] == ".1f"
    assert spec["y"]["share"] == "none"
    assert spec["y"]["title"] == "Area"
    assert spec["panels"][0]["y"][0] == 0  # from 0 (sqrt: in its own units)
    assert t._axis_given("x") == {}


def test_both_sets_x_and_y() -> None:
    t = plot().axis("both", share=False)
    assert t._share == {"x": "none", "y": "none"}


def test_auto_puts_one_setting_back_and_reset_all() -> None:
    t = plot().axis("y", limits=(0, 40), scale="log", format=".2s", share="row", title="")
    t.axis("y", scale="auto", title="auto")
    assert t._axis_given("y") == {"limits": (0, 40), "format": ".2s", "share": "row"}
    t.axis("y", limits="auto", format="auto", share="auto")
    assert t._axis_given("y") == {}
    t.axis("y", scale="log", show=False).axis("y", reset=True)
    assert t._axis_given("y") == {}
    t.axis("y", reset=True, scale="sqrt")  # reset first, then what is given
    assert t._axis_given("y") == {"scale": "sqrt"}


def test_repeat_starts_with_a_y_per_row_and_resets_to_it() -> None:
    t = Trellis(DF.with_columns(t=pl.col("x")), repeat=["x", "y"]).line(x="t", y="value")
    assert t._shared_as("y") == "row"
    t.axis("y", share=True).axis("y", reset=True)
    assert t._shared_as("y") == "row"
    assert ".axis(" not in t.code()


def test_code_writes_each_axis_as_it_is_now() -> None:
    t = plot().axis("x", scale="log").axis("y", share="row").axis("x", title="X")
    assert t.code().endswith('    .axis("x", scale="log", title="X")\n'
                             '    .axis("y", share="row")\n)')  # fmt: skip


def test_a_hidden_axis_draws_nothing_and_gives_its_room_to_the_panels() -> None:
    shown, _ = plot()._shown_scene()
    hidden, _ = plot().axis("both", show=False)._shown_scene()
    assert hidden["x"]["show"] is False
    assert (hidden["x"]["title"], hidden["y"]["title"]) == ("", "")
    a, b = layout(shown, 600), layout(hidden, 600)
    assert not any(p.show_x or p.show_y for p in b.panels)
    assert b.panels[0].rect.w > a.panels[0].rect.w  # no y labels: wider
    assert ">25<" in figure_svg(plot())
    assert ">25<" not in figure_svg(plot().axis("y", show=False))
    assert "show" not in shown["x"]


def test_settings_that_went_into_axis_say_where() -> None:
    with pytest.raises(
        TypeError, match=r'share_y is now set with axis\(\): t.axis\("y", share="row"\)'
    ):
        Trellis(DF, share_y="row")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match=r'x_scale.*t.axis\("x", scale="log"\)'):
        Trellis(DF, x_scale="log")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="unexpected keyword argument 'colour'"):
        Trellis(DF, colour="g")  # ty: ignore[invalid-argument-type]
    t = plot()
    for name in ("share", "scale", "limits", "format"):
        with pytest.raises(AttributeError, match=rf"{name}\(\) is now axis\(\)"):
            getattr(t, name)
    with pytest.raises(AttributeError, match=r"legend\(format=...\)"):
        t.format  # ty: ignore[unresolved-attribute]  # noqa: B018
    with pytest.raises(AttributeError, match=r't.axis\("y", share=False\)'):
        t.share_y = False  # ty: ignore[unresolved-attribute]
    with pytest.raises(AttributeError, match="no attribute 'nothing'"):
        t.nothing  # ty: ignore[unresolved-attribute]  # noqa: B018
    with pytest.raises(TypeError, match=r'y_title.*t.axis\("y", title=""\)'):
        at.points(DF, x="x", y="y", y_title="")


def test_bad_values_are_refused() -> None:
    t = plot()
    with pytest.raises(ValueError, match='axis must be "x", "y" or "both"'):
        t.axis("z", share=False)
    with pytest.raises(ValueError, match=r"axis\('y', limits=...\) is \(low, high\)"):
        t.axis("y", limits=5)  # ty: ignore[invalid-argument-type]
    with pytest.raises(ValueError, match="low must be under high"):
        t.axis("y", limits=(5, 1))
    with pytest.raises(ValueError, match="neither a d3-format string"):
        t.axis("y", format="%Q")
    with pytest.raises(TypeError, match="is True or False"):
        t.axis("y", show="no")  # ty: ignore[invalid-argument-type]
    assert t._axis_given("y") == {}  # refused: unchanged
