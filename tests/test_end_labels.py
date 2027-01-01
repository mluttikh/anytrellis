"""Labels at the end of an x axis's range, where another panel follows: pulled inward, not
left out (decision 0052); as the browser draws them (js/test/layout.mjs: edge-labels)."""

from __future__ import annotations

import datetime as dt
import itertools
import re

import polars as pl
import pytest

from anytrellis import Theme, Trellis
from anytrellis.figure import figure_svg, text_width

LABEL = re.compile(r'<text x="([\d.]+)" y="([\d.]+)"[^>]*text-anchor="middle"[^>]*>([^<]*)<')


def labels(t: Trellis, width: float = 620) -> list[tuple[float, str]]:
    """The x labels drawn, left to right: their middles and texts (not the axis's title)."""
    found = [(float(x), float(y), s) for x, y, s in LABEL.findall(figure_svg(t, width=width))]
    row = min(y for _, y, s in found if s != "x")
    return sorted((x, s) for x, y, s in found if y == row)


def panels(n: int, gap: int = 8, xs: tuple[float, ...] = (0, 50, 100)) -> Trellis:
    data = pl.DataFrame({"x": list(xs) * n, "y": [1.0, 3, 2] * n,
                         "s": [f"p{i}" for i in range(n) for _ in xs]})  # fmt: skip
    return Trellis(data, wrap="s", cols=n, theme=Theme(panel_gap=gap)).line(x="x", y="y")


@pytest.mark.parametrize("gap", [0, 8, 16])
def test_every_panel_has_its_last_label(gap: int) -> None:
    for limits in ((0, 100), (-4, 104)):
        t = panels(3, gap).axis("x", limits=limits, ticks=[0, 50, 100])
        drawn = labels(t)
        assert [s for _, s in drawn] == ["0", "50", "100"] * 3
        for (a, s), (b, u) in itertools.pairwise(drawn):  # and none runs into the next
            assert b - text_width(u, 12) / 2 - (a + text_width(s, 12) / 2) >= 6


def test_the_tick_stays_where_its_value_is() -> None:
    drawn = labels(panels(2).axis("x", limits=(0, 100), ticks=[0, 50, 100]))
    svg = figure_svg(panels(2).axis("x", limits=(0, 100), ticks=[0, 50, 100]), width=620)
    marks = {float(x) for x in re.findall(r"M([\d.]+) [\d.]+V", svg)}
    end = next(x for x, s in drawn if s == "100")
    assert any(0 < m - (end + text_width("100", 12) / 2) <= 7 for m in marks)


def test_left_out_when_it_still_does_not_fit() -> None:
    t = panels(3).axis("x", limits=(0, 100), ticks={0: "0", 92: "ninety-two", 100: "a hundred"})
    drawn = [s for _, s in labels(t)]
    assert drawn.count("ninety-two") >= 2
    assert drawn.count("a hundred") <= 1  # not over the one before it


def test_a_periods_label_stays_in_its_period() -> None:
    days = [dt.date(2024, 1, 1) + dt.timedelta(days=i) for i in range(0, 100, 3)]
    data = pl.DataFrame({"x": days * 2, "y": [1.0] * 2 * len(days),
                         "s": ["a"] * len(days) + ["b"] * len(days)})  # fmt: skip
    t = Trellis(data, wrap="s", cols=2).line(x="x", y="y").axis("x", period=True, every="1 month")
    for _, group in itertools.groupby(labels(t), key=lambda d: d[0] > 310):
        at = [x for x, _ in group]
        gaps = [b - a for a, b in itertools.pairwise(at)]
        assert max(gaps) - min(gaps) < 8  # evenly apart: none pulled in
