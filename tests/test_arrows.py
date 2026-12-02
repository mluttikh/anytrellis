"""Arrowheads on segments (``segments(arrow=)``): two strokes back from each tip, a size in
pixels whatever the zoom, drawn alike by the browser (channels.ts: arrowHeads) and
``save_svg`` (channels.py: arrow_heads)."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Literal

import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis
from anytrellis.channels import ARROW_ANGLE, arrow_heads, arrow_length


def heads(ax, ay, bx, by, which="end", width=1.5):
    f = lambda v: np.asarray(v, dtype=float)  # noqa: E731
    return arrow_heads(f(ax), f(ay), f(bx), f(by), which, np.full(len(ax), width))


def test_a_head_is_two_strokes_back_from_the_tip() -> None:
    h, src = heads([0], [0], [100], [0])
    reach = arrow_length(1.5)
    assert reach == 9
    back = (100 - reach * math.cos(ARROW_ANGLE), reach * math.sin(ARROW_ANGLE))
    want = [[100, 0, back[0], -back[1]], [100, 0, back[0], back[1]]]
    np.testing.assert_allclose(sorted(h.tolist(), key=lambda r: r[3]), want)
    assert src.tolist() == [0, 0]


def test_start_both_and_the_heads_size() -> None:
    start, _ = heads([0], [0], [100], [0], "start")
    assert start[:, :2].tolist() == [[0, 0], [0, 0]]
    assert (start[:, 2] > 0).all()
    both, src = heads([0, 0], [0, 0], [100, 0], [0, 50], "both")
    assert len(both) == 8
    assert sorted(src.tolist()) == [0, 0, 0, 0, 1, 1, 1, 1]
    wide, _ = heads([0], [0], [100], [0], width=4)
    assert np.hypot(*(wide[0, 2:] - wide[0, :2])) == pytest.approx(arrow_length(4))


def test_a_short_segment_keeps_a_head_of_its_size_and_a_point_none() -> None:
    h, _ = heads([0, 5], [0, 5], [5, 5], [0, 5])
    assert len(h) == 2  # the point (5, 5) to itself: no way to point
    assert np.hypot(*(h[0, 2:] - h[0, :2])) == pytest.approx(3)  # 0.6 of 5 px
    bad, _ = heads([0], [np.nan], [1], [1])
    assert len(bad) == 0


FLOWS = pl.DataFrame({"g": ["a", "a", "b"], "x0": [0.0, 1, 2], "y0": [0.0, 1, 0],
                      "x1": [1.0, 2, 3], "y1": [1.0, 0, 2], "w": [1.0, 2, 3]})  # fmt: skip


def strokes(svg: str) -> int:
    """The line pieces drawn as round-capped strokes."""
    paths = re.findall(r'<path d="([^"]+)" fill="none"[^>]*stroke-linecap="round"', svg)
    return sum(p.count("M") for p in paths)


def test_the_spec_and_code_carry_it() -> None:
    t = Trellis(FLOWS, wrap="g").segments(x="x0", y="y0", x2="x1", y2="y1", arrow="end")
    assert t._scene()[0]["layers"][0]["arrow"] == "end"
    assert 'arrow="end"' in t.code()
    plain = Trellis(FLOWS, wrap="g").segments(x="x0", y="y0", x2="x1", y2="y1")
    assert plain._scene()[0]["layers"][0]["arrow"] is None
    with pytest.raises(ValueError, match='arrow is "end", "start", "both" or None'):
        Trellis(FLOWS).segments(x="x0", y="y0", x2="x1", y2="y1", arrow="tip")  # ty: ignore[invalid-argument-type]


def test_saved_images_draw_the_heads(tmp_path: Path) -> None:
    def drawn(arrow: Literal["start", "end", "both"] | None = None,
              width: float | str = 1.5) -> str:  # fmt: skip
        t = Trellis(FLOWS, wrap="g").segments(x="x0", y="y0", x2="x1", y2="y1", arrow=arrow,
                                              width=width)  # fmt: skip
        t.save_svg(tmp_path / "a.svg", width=600)
        return (tmp_path / "a.svg").read_text()

    assert strokes(drawn()) == 3
    assert strokes(drawn(arrow="end")) == 3 + 2 * 3
    assert strokes(drawn(arrow="both")) == 3 + 4 * 3
    # a width column's heads as wide as their segments
    widths = re.findall(r'stroke-width="([\d.]+)"', drawn(arrow="end", width="w"))
    assert len(set(widths) - {"1"}) >= 3
