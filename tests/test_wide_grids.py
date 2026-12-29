"""More columns than fit at the narrowest panel: the image is as wide as they need, never
cut off (decision 0038)."""

from __future__ import annotations

import re
import warnings
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from anytrellis import Trellis, concat
from anytrellis.figure import MIN_PANEL, figure_svg, layout


def table(rows: int, cols: int) -> pl.DataFrame:
    cells = [(f"row {r}", f"c{c:02d}", x, x * r) for r in range(rows) for c in range(cols)
             for x in range(3)]  # fmt: skip
    return pl.DataFrame(cells, schema=["r", "c", "x", "y"], orient="row")


def grid(rows: int = 3, cols: int = 30, **options: Any) -> Trellis:
    return Trellis(table(rows, cols), row="r", col="c", **options).points(x="x", y="y")


def size(svg: str) -> tuple[float, float]:
    m = re.search(r'width="([\d.]+)" height="([\d.]+)"', svg)
    assert m
    return float(m[1]), float(m[2])


@pytest.mark.parametrize("look", ["minimal", "classic"])
@pytest.mark.parametrize("width", [300, 600, 868])
def test_every_panel_and_strip_is_inside_the_layout(width: int, look: str) -> None:
    lay = layout(grid(theme=look)._shown_scene()[0], width)
    assert lay.width > width
    assert len(lay.panels) == 90
    assert min(b.rect.w for b in lay.panels) == MIN_PANEL
    assert max(b.rect.x + b.rect.w for b in lay.panels) < lay.width
    assert max(s.rect.x + s.rect.w for s in lay.strips) <= lay.width


def test_a_layout_that_fits_keeps_its_width() -> None:
    spec = grid(cols=5)._shown_scene()[0]
    assert [layout(spec, w).width for w in (500, 640.5, 1200)] == [500, 640.5, 1200]


def test_the_image_shows_the_last_column_and_the_row_labels() -> None:
    svg = figure_svg(grid(), width=600)
    width, _ = size(svg)
    assert width > 600
    assert all(f"row {r}" in svg for r in range(3))
    assert f'viewBox="0 0 {width:g} ' in svg


@pytest.mark.parametrize("position", ["right", "top", "bottom"])
def test_a_legend_goes_with_the_panels(position: str) -> None:
    t = Trellis(table(3, 30), row="r", col="c").points(x="x", y="y", color="r").legend(position)
    lay = layout(t._shown_scene()[0], 600)
    width, _ = size(figure_svg(t, width=600))
    assert width >= lay.width


def test_a_width_not_kept_is_a_warning(tmp_path: Path) -> None:
    with pytest.warns(UserWarning, match=r"px wide, not 600.*fewer columns") as got:
        grid().save_svg(tmp_path / "a.svg", width=600)
    assert got[0].filename == __file__  # the caller's line
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        grid().save_svg(tmp_path / "b.svg")  # no width asked for: as wide as it needs
        grid(cols=5).save_svg(tmp_path / "c.svg", width=600)


def test_a_printed_size_is_the_size_drawn(tmp_path: Path) -> None:
    with pytest.warns(UserWarning, match="px wide, not 340"):
        out = grid().save_svg(tmp_path / "a.svg", width="90mm")
    m = re.search(r'width="([\d.]+)mm".*?viewBox="0 0 ([\d.]+) ', out.read_text())
    assert m
    assert float(m[1]) == pytest.approx(float(m[2]) * 25.4 / 96, rel=1e-3)


@pytest.mark.parametrize("nested", [False, True])
def test_a_figure_gives_each_plot_its_room(tmp_path: Path, nested: bool) -> None:
    wide, narrow = grid(), grid(cols=2)
    fig = concat(narrow, concat(wide, narrow, cols=1)) if nested else narrow | wide
    with pytest.warns(UserWarning, match="px wide, not 800"):
        svg = fig.save_svg(tmp_path / "f.svg", width=800).read_text()
    total, _ = size(svg)
    assert total > 1600  # two columns as wide: each the wide grid's
    places = re.findall(r'<svg x="([\d.]+)" y="[\d.]+" width="([\d.]+)"', svg)
    ends = [float(x) + float(w) for x, w in places]
    assert ends
    assert max(ends) <= total + 0.5
