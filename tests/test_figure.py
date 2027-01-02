"""Images drawn in Python (``save_svg``, ``save_png``): the plot as shown, without a browser.

The ticks, layout and selection are ports of the browser's; these tests check what the
image holds. (Their agreement with the TypeScript, case by case, was checked when they were
ported: same ticks for random ranges of every axis kind, same layouts, same selections.)
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

import anytrellis as at
from anytrellis import Trellis
from anytrellis.datasets import load
from anytrellis.figure import (
    DAY,
    FADED,
    THEMES,
    figure_svg,
    fit,
    format_number,
    layout,
    text_width,
    ticks,
    wrap_label,
)
from anytrellis.synthetic import sales, sensors

NS = "{http://www.w3.org/2000/svg}"


def parse(svg: str) -> ET.Element:
    return ET.fromstring(svg)


def texts(svg: str) -> list[str]:
    return [e.text or "" for e in parse(svg).iter(f"{NS}text")]


def size(svg: str) -> tuple[float, float]:
    root = parse(svg)
    return float(root.get("width", 0)), float(root.get("height", 0))


def opacities(svg: str) -> set[str]:
    return set(re.findall(r'(?:stroke|fill)-opacity="([\d.]+)"', svg))


@pytest.fixture
def temps() -> Trellis:
    return Trellis(sensors(stations=4, hours=24 * 7), wrap="station", title="Temperatures"
                   ).line(x="time", y="temp", color="sensor")  # fmt: skip


def test_an_svg_of_the_plot(temps: Trellis, tmp_path: Path) -> None:
    path = temps.save_svg(tmp_path / "temps.svg")
    svg = path.read_text(encoding="utf-8")
    words = texts(svg)
    assert "Temperatures" in words  # the title
    assert {f"station {i}" for i in range(1, 5)} <= set(words)  # the strips
    assert {"sensor", "s1", "s2", "s3"} <= set(words)  # the legend
    assert "↑ temp" in words  # the y title, over the axis
    assert "time" not in words  # dates say what they are: no x title
    assert any(re.fullmatch(r"Mar \d+", w) for w in words)  # time ticks
    assert len(parse(svg).findall(f".//{NS}path")) > 4 * 3  # marks, gridlines, axes
    # colours every SVG reader takes: #rrggbb and an opacity, no rgba()
    assert "rgba(" not in svg
    assert not re.search(r'"#[0-9a-f]{8}"', svg)


def test_the_size_is_the_shown_width_else_800(temps: Trellis) -> None:
    assert size(figure_svg(temps))[0] == 800
    assert size(figure_svg(temps, width=1200))[0] == 1200
    width, height = size(figure_svg(temps, width=600, height=500))
    assert (width, height) == (600, 500)
    # wider: the panels, and so the plot, grow
    assert size(figure_svg(temps, width=1200))[1] > size(figure_svg(temps, width=600))[1]


def test_the_view_the_browser_reports_is_drawn(temps: Trellis) -> None:
    w = temps.widget
    spec = temps._scene()[0]
    x0 = spec["panels"][0]["x"][0]
    # zoomed into one day (x is in ms relative to the origin), 700 px wide
    view = {"type": "view", "width": 700, "x": [[0, [x0 + 2 * DAY, x0 + 3 * DAY]]],
            "y": [[0, [5.0, 6.0]]]}  # fmt: skip
    w._on_msg(w, view, [])
    svg = figure_svg(temps)
    assert size(svg)[0] == 700
    words = texts(svg)
    assert any(re.fullmatch(r"\d\d:00", s) for s in words)  # hours: zoomed in
    assert "5.0" in words  # and y too


def test_a_selection_fades_the_other_marks(temps: Trellis) -> None:
    plain = figure_svg(temps)
    temps.select(color="s2")
    chosen = figure_svg(temps)
    assert str(FADED) in opacities(chosen)
    assert str(FADED) not in opacities(plain)
    # a brush is drawn
    temps.select(x=("2026-03-02", "2026-03-03"))
    assert 'stroke-opacity="0.8"' in figure_svg(temps)


def text_y(svg: str, word: str) -> float:
    """Where a text is, down the image (in the plot's group: its offset added)."""
    root = parse(svg)
    for g in root.iter(f"{NS}g"):
        shift = re.fullmatch(r"translate\(0 ([\d.]+)\)", g.get("transform", ""))
        for e in g.iter(f"{NS}text"):
            if e.text == word:
                return float(e.get("y", 0)) + (float(shift.group(1)) if shift else 0.0)
    for e in root.iter(f"{NS}text"):
        if e.text == word:
            return float(e.get("y", 0))
    raise AssertionError(word)


def test_a_legend_over_the_panels(temps: Trellis) -> None:
    under = figure_svg(temps.legend("bottom"))
    over = figure_svg(temps.legend("top"))
    assert size(over) == size(under)  # as high: the legend moved, not added
    assert text_y(under, "sensor") > text_y(under, "station 1")
    assert text_y(over, "Temperatures") < text_y(over, "sensor") < text_y(over, "station 1")


def test_a_range_of_a_number_colour_fades_the_rest() -> None:
    t = Trellis(sensors(stations=2, hours=48)).points(x="time", y="temp", color="temp")
    plain = figure_svg(t)
    t.select(color=(10, 15))
    assert opacities(figure_svg(t)) - opacities(plain)  # the points out of it fade


def test_a_long_legend_shows_its_first_entries() -> None:
    data = {"x": list(range(30)), "y": list(range(30)), "k": [f"k{i:02}" for i in range(30)]}
    words = texts(figure_svg(Trellis(data).points(x="x", y="y", color="k")))
    assert "k19" in words
    assert "k20" not in words
    assert "10 more" in words  # as the page: the first 20, and a search for the rest


def test_a_linked_plot_shows_what_the_other_selects() -> None:
    data = sensors(stations=2, hours=48)
    lines = Trellis(data, wrap="station").line(x="time", y="temp", color="sensor")
    counts = Trellis(data).hist(x="temp")
    at.link(lines, counts)
    lines.select(color="s1")
    assert str(FADED) in opacities(figure_svg(counts))


def test_an_opened_panel_alone(temps: Trellis) -> None:
    temps.open("station 2")
    words = texts(figure_svg(temps))
    assert "station 2" in words
    assert "station 1" not in words
    temps.close()
    assert "station 1" in texts(figure_svg(temps))


def test_themes(temps: Trellis) -> None:
    for name, theme in THEMES.items():
        background = parse(figure_svg(temps, theme=name)).find(f"{NS}rect")
        assert background is not None
        assert background.get("fill") == theme["bg"]
    with pytest.raises(ValueError, match="theme"):
        figure_svg(temps, theme="blue")


def test_too_small_an_image_is_refused(temps: Trellis) -> None:
    with pytest.raises(ValueError, match="width"):
        figure_svg(temps, width=50)
    with pytest.raises(ValueError, match="height"):
        figure_svg(temps, height=40)


def test_categories_logs_bars_and_labels() -> None:
    data = sales()
    bars = Trellis(data, wrap="store").bars(x="month", y="units", color="product")
    words = texts(figure_svg(bars, width=1000))
    assert {"Jan", "Jun", "Amsterdam", "Oslo"} <= set(words)
    pts = {"x": np.array([1.0, 10, 100, 1e4]), "y": np.array([1.0, 2, 3, 4]),
           "name": np.array(["a", "b", "c", "d"])}  # fmt: skip
    logged = (
        Trellis(pts).axis("x", scale="log").points(x="x", y="y").text(x="x", y="y", text="name")
    )
    words = texts(figure_svg(logged))
    assert {"1", "100", "10000"} <= set(words)
    assert {"a", "b", "c", "d"} <= set(words)


def test_sqrt_and_symlog_ticks_as_the_browser_writes_them() -> None:
    # (core.test.ts: "puts sqrt ticks on round values ...")
    def labels(kind: str, lo: float, hi: float, count: int) -> list[str]:
        return [t[1] for t in ticks(kind, lo, hi, 0, count)]

    assert labels("sqrt", 0, 10, 8) == [str(v) for v in range(0, 101, 10)]
    assert labels("sqrt", 0, 10, 4) == ["0", "20", "40", "60", "80", "100"]
    assert labels("sqrt", -0.4, 10.4, 5) == ["0", "20", "40", "60", "80", "100"]
    assert labels("symlog", -3.1, 3.1, 8) == ["−1000", "−100", "−10", "0", "10", "100", "1000"]
    assert labels("symlog", 0, 6.1, 6) == ["0", "100", "10000", "1M"]
    assert labels("symlog", -0.2, 0.3, 5) == ["−0.4", "−0.2", "0.0", "0.2", "0.4", "0.6", "0.8"]
    assert ticks("sqrt", 0, 10, 0, 8, None, ".1f")[1][1] == "10.0"


def test_a_reversed_axis_runs_from_high_to_low() -> None:
    data = {"x": np.array([0.0, 10.0]), "y": np.array([0.0, 100.0])}

    def tick_x(svg: str, label: str) -> float:
        found = re.search(rf'<text x="([-\d.]+)"[^>]*>{label}</text>', svg)
        assert found is not None, label
        return float(found.group(1))

    plain = figure_svg(Trellis(data).points(x="x", y="y"))
    flipped = figure_svg(Trellis(data).axis("x", scale="reverse").points(x="x", y="y"))
    assert tick_x(plain, "0") < tick_x(plain, "10")
    assert tick_x(flipped, "0") > tick_x(flipped, "10")
    assert sorted(texts(flipped)) == sorted(texts(plain))  # every label, either way round
    upside = figure_svg(Trellis(data).axis("y", scale="reverse").points(x="x", y="y"))
    assert sorted(texts(upside)) == sorted(texts(plain))
    rooted = figure_svg(Trellis(data).axis("y", scale="sqrt").points(x="x", y="y"))
    assert {"0", "20", "40", "100"} <= set(texts(rooted))


def test_x_labels_of_neighbouring_panels_do_not_run_together() -> None:
    # two months of hours: ticks at Mar 1, Apr 1 and May 1, the first and last at a panel's
    # edge
    data = sensors(stations=3, hours=24 * 61)
    t = Trellis(data, wrap="station", cols=3).line(x="time", y="temp")
    words = texts(figure_svg(t, width=700))
    # the label at a panel's right edge is pulled inward, short of the next panel's first
    # (how far apart: test_end_labels.py)
    assert words.count("May") == 3
    assert words.count("Mar") == 3


def test_ticks_as_the_browser_writes_them() -> None:
    assert [t[1] for t in ticks("number", -2, 2, 0, 4)] == ["−2", "−1", "0", "1", "2"]
    assert [t[1] for t in ticks("number", 0, 2e6, 0, 4)] == ["0", "500k", "1.0M", "1.5M", "2.0M"]
    assert format_number(0.30000000000000004, 0.1, 1) == "0.3"
    assert format_number(2.5, 1, 0) == "3"  # halves away from zero, as toFixed
    # weeks start on Mondays; months by name, years by number
    week = [t[1] for t in ticks("time", 0, 30 * DAY, 0, 5)]
    assert week[0] == "Jan 5"  # 1970-01-05 was a Monday
    months = [t[1] for t in ticks("time", 0, 400 * DAY, 0, 6)]
    assert months == ["1970", "Mar", "May", "Jul", "Sep", "Nov", "1971"]  # the nearest step
    # a week in a small panel: 2-day ticks, not one weekly one
    assert len(ticks("time", 0, 7 * DAY, 0, 3)) == 4
    assert [t[1] for t in ticks("log", 0, 4, 0, 5)] == ["1", "10", "100", "1000", "10000"]
    assert [t[1] for t in ticks("band", -0.5, 2.5, 0, 10, ["a", "b", "c"])] == ["a", "b", "c"]


def test_text_is_measured_and_fitted() -> None:
    assert text_width("iii") < text_width("mmm")
    assert text_width("ab", 24) == 2 * text_width("ab", 12)
    assert fit("short", 100) == "short"
    cut = fit("a rather long panel name", 60)
    assert cut.endswith("…")
    assert text_width(cut) <= 60


@pytest.mark.parametrize("width", [480, 517, 611, 777, 800, 925])
def test_tiles_that_touch_share_a_side(width: int, tmp_path: Path) -> None:
    """A hundredth of a pixel between two tiles can leave a whole line of pixels bare."""
    n = 31
    x, y = (g.ravel() for g in np.meshgrid(np.linspace(0, 30, n), np.linspace(0, 20, n)))
    t = Trellis({"x": x, "y": y, "v": np.hypot(x, y)}).rect(x="x", y="y", color="v")
    t.save_svg(tmp_path / "tiles.svg", width=width)
    tiles = re.findall(r"M([-0-9.]+) ([-0-9.]+)H([-0-9.]+)V([-0-9.]+)H[-0-9.]+z",
                       (tmp_path / "tiles.svg").read_text())  # fmt: skip
    assert len(tiles) == n * n
    for low, high in ((0, 2), (1, 3)):
        starts, ends = {t[low] for t in tiles}, {t[high] for t in tiles}
        assert len(starts) == len(ends) == n
        assert len(starts & ends) == n - 1  # all but the outer two


def test_narrow_rects_close_together_stay_apart() -> None:
    from anytrellis.figure import _sides

    a = np.arange(0, 5, 0.0015)  # closer than the sides of touching tiles are told apart
    low, high = _sides(a, a + 0.001)
    assert np.abs(low - a).max() < 0.02
    assert np.allclose(high - low, 1, atol=0.03)


def test_a_png(temps: Trellis, tmp_path: Path) -> None:
    pytest.importorskip("resvg_py")
    path = temps.save_png(tmp_path / "temps.png", width=600, scale=2)
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    svg_w, svg_h = size(figure_svg(temps, width=600))
    assert (width, height) == (round(svg_w * 2), round(svg_h * 2))
    with pytest.raises(ValueError, match="scale"):
        temps.save_png(tmp_path / "x.png", scale=0)


def test_a_png_without_resvg_says_how_to_get_it(
    temps: Trellis, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "resvg_py", None)
    with pytest.raises(ImportError, match=r"anytrellis\[png\]"):
        temps.save_png(tmp_path / "temps.png")


def test_long_categories_wrap_then_angle_rather_than_thin_out() -> None:
    barley = load("barley")
    # sites: "University Farm" fits its band on two lines
    sites = Trellis(barley, col="year").bars(x="site", y="yield", stat="mean")
    spec, _ = sites._shown_scene()
    lay = layout(spec, 1000)
    assert lay.x_labels == "wrap"
    words = texts(figure_svg(sites, width=1000))
    # only the labels that need it take two lines
    assert {"Grand Rapids", "University", "Farm", "Crookston"} <= set(words)
    # varieties in narrower panels: at 45 degrees, every one shown, a long one cut
    varieties = Trellis(barley, wrap="site").bars(x="variety", y="yield", stat="mean")
    spec, _ = varieties._shown_scene()
    angled = layout(spec, 1000)
    assert angled.x_labels == "angle"
    assert angled.x_axis_h > lay.x_axis_h  # the axis as high as the labels
    svg = figure_svg(varieties, width=1000)
    assert "rotate(-45)" in svg
    assert {"Glabron", "Manchuria", "Trebi", "Velvet"} <= set(texts(svg))
    # short categories: side by side, as before
    penguins = Trellis(load("penguins"), wrap="island").box(x="species", y="body_mass_g")
    assert layout(penguins._shown_scene()[0], 1000).x_labels == "flat"


def test_a_label_wraps_at_the_space_nearest_its_middle() -> None:
    assert wrap_label("University Farm") == ["University", "Farm"]
    assert wrap_label("Wisconsin No. 38") == ["Wisconsin", "No. 38"]
    assert wrap_label("Velvet") == ["Velvet"]
