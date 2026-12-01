"""``axis(panels=, side=)``: which panels draw an axis (the outer ones, ticks alone on the
inner edges too, every panel, or in turn on either side) and where (under, over or both;
left, right or both); the layout and the image Python draws (figure.py), as the browser
does (layout.mjs)."""

from __future__ import annotations

import re

import pytest

from anytrellis import Trellis
from anytrellis.datasets import load
from anytrellis.figure import figure_svg, layout

CARS = load("cars")  # 5 cylinder counts: 3 columns, the second row with 2


def plot(**share: object) -> Trellis:
    t = Trellis(CARS, wrap="cylinders", cols=3, panel_height=120).points(x="weight", y="mpg")
    return t.axis("y", **share) if share else t  # ty: ignore[invalid-argument-type]


def edges(t: Trellis, width: float = 900) -> list[tuple[bool, bool, bool, bool]]:
    """Each panel's axes: under, over, left, right."""
    return [(b.show_x, b.show_x_top, b.show_y, b.show_y_right)
            for b in layout(t._scene()[0], width).panels]  # fmt: skip


def test_outer_is_as_it_was() -> None:
    given = plot().axis("both", panels="outer").axis("x", side="bottom").axis("y", side="left")
    assert edges(given) == edges(plot())
    assert edges(plot()) == [(False, False, True, False), (False, False, False, False),
                             (True, False, False, False), (True, False, True, False),
                             (True, False, False, False)]  # fmt: skip


def test_all_draws_every_panels_axes() -> None:
    assert all(e == (True, False, True, False) for e in edges(plot().axis("both", panels="all")))
    a = layout(plot()._scene()[0], 900)
    b = layout(plot().axis("both", panels="all")._scene()[0], 900)
    assert b.height > a.height  # an x axis under the first row too
    assert b.panels[1].rect.x > a.panels[1].rect.x  # y labels left of the second column


def test_ticks_puts_ticks_alone_on_the_inner_edges() -> None:
    t = plot().axis("both", panels="ticks")
    boxes = layout(t._scene()[0], 900).panels
    assert [b.tick_edges for b in boxes] == [("bottom",), ("bottom", "left"), ("left",), (),
                                             ("left",)]  # fmt: skip
    assert edges(t) == edges(plot())  # the same axes, the same room
    assert len(figure_svg(t)) > len(figure_svg(plot()))


def test_alternate_takes_turns() -> None:
    # columns' x: under, over, under; rows' y: left, right
    assert edges(plot().axis("both", panels="alternate")) == [
        (False, False, True, False), (False, True, False, False), (True, False, False, False),
        (True, False, False, False), (False, False, False, True)]  # fmt: skip
    first_over = edges(plot().axis("x", panels="alternate", side="top"))
    assert [e[:2] for e in first_over] == [(False, True), (False, False), (False, True),
                                           (False, False), (True, False)]  # fmt: skip


def test_sides() -> None:
    both = plot().axis("x", side="both").axis("y", side="both")
    assert edges(both) == [(False, True, True, False), (False, True, False, False),
                           (True, True, False, True), (True, False, True, False),
                           (True, False, False, True)]  # fmt: skip
    over = layout(plot().axis("x", side="top")._scene()[0], 900)
    first = over.panels[0]
    assert first.strip is not None
    assert first.rect.y - (first.strip.y + first.strip.h) > over.x_axis_h  # axis under strip
    right = layout(plot().axis("y", side="right")._scene()[0], 900)
    assert right.panels[0].rect.x < layout(plot()._scene()[0], 900).panels[0].rect.x
    svg = figure_svg(plot().axis("y", side="right"))
    assert re.search(r'text-anchor="start"[^>]*>40<|>40</text>', svg)


def test_free_and_sliced_axes_label_every_panel() -> None:
    for share in (False, "sliced"):
        for mode in ("outer", "ticks"):
            assert all(e[2] for e in edges(plot(share=share).axis("y", panels=mode)))


def test_an_opened_panel_has_its_axes_where_they_are() -> None:
    t = plot().axis("x", side="top").axis("y", side="both")
    spec, _ = t._scene()
    lay = layout(spec, 900, focused=1)
    (box,) = lay.panels
    assert (box.show_x, box.show_x_top, box.show_y, box.show_y_right) == (False, True, True, True)


def test_code_and_refusals() -> None:
    t = plot().axis("x", panels="alternate", side="top").axis("y", panels="ticks")
    assert t.code().endswith('    .axis("x", panels="alternate", side="top")\n'
                             '    .axis("y", panels="ticks")\n)')  # fmt: skip
    t.axis("x", reset=True).axis("y", panels="auto")
    assert t._axis_given("x") == t._axis_given("y") == {}
    with pytest.raises(ValueError, match="is one of 'outer'"):
        t.axis("x", panels="inner")
    with pytest.raises(ValueError, match="is one of 'bottom', 'top', 'both'"):
        t.axis("x", side="left")
    with pytest.raises(ValueError, match="is one of 'left', 'right', 'both'"):
        t.axis("y", side="top")
    with pytest.raises(ValueError, match="give the side the first goes on"):
        t.axis("x", panels="alternate", side="both")
    assert t._axis_given("x") == {}  # refused: unchanged


def test_a_short_last_page_keeps_the_pages_height() -> None:
    import polars as pl

    df = pl.DataFrame({"k": [chr(97 + i % 5) for i in range(50)], "x": range(50), "y": range(50)})
    t = Trellis(df, wrap="k", rows=2, cols=2).points(x="x", y="y")
    for side in ("top", "both"):
        spec, _ = t.axis("x", side=side)._scene()
        first = layout(spec, 600)
        last = layout(spec, 600, page=[4])  # one panel: no panel above or beside it
        assert first.height == last.height
        assert first.panels[0].rect.y == last.panels[0].rect.y
