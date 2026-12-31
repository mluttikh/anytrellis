"""Colour scales: ``colormap()`` picks a number column's colormap and how its values take
it (linear, diverging around a midpoint, binned in round steps, quantile; between limits), and
``palette=`` names a category palette or gives categories their own colours."""

from __future__ import annotations

import re

import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis
from anytrellis.datasets import load
from anytrellis.figure import figure_legend, figure_svg
from anytrellis.styling import COLORMAPS, PALETTES, NumberScale, colormap_rgba, hex_of, ramp_rgba


@pytest.fixture(scope="module")
def cars():
    return load("cars")


def legend(t: Trellis, index: int = 0) -> dict:
    spec, _ = t._shown_scene()
    return spec["legends"][index]


# ---- colormaps --------------------------------------------------------------------------------


def test_the_colormaps_named_in_the_design_review_are_built_in() -> None:
    for name in ("viridis", "cividis", "magma", "Blues", "RdBu", "PuOr"):
        assert name in COLORMAPS
        assert f"{name}_r" in COLORMAPS
        assert COLORMAPS[f"{name}_r"] == COLORMAPS[name][::-1]
    assert "okabe-ito" in PALETTES
    assert len(PALETTES["okabe-ito"]) == 8


def test_a_colormap_runs_low_to_high_and_missing_values_are_grey() -> None:
    out = colormap_rgba(np.array([0.0, 1.0, np.nan]), "viridis", 0, 1)
    assert hex_of(out[0]) == COLORMAPS["viridis"][0]
    assert hex_of(out[1]) == COLORMAPS["viridis"][-1]
    assert out[2].tolist() != out[0].tolist()
    # a list of colours is a colormap too
    two = ramp_rgba(np.array([0.0, 0.5, 1.0]), ["#000000", "#ffffff"])
    assert [hex_of(c) for c in two] == ["#000000", "#808080", "#ffffff"]


def test_a_colormap_is_chosen_by_name_or_given_as_colours(cars) -> None:
    t = Trellis(cars, wrap="origin").points(x="weight", y="mpg", color="horsepower")
    assert legend(t)["colors"] == COLORMAPS["viridis"]
    assert legend(t.colormap("cividis"))["colors"] == COLORMAPS["cividis"]
    assert legend(t.colormap(["#ffffff", "#ff0000"]))["colors"] == ["#ffffff", "#ff0000"]
    with pytest.raises(ValueError, match="unknown colormap 'jet'"):
        t.colormap("jet")
    with pytest.raises(ValueError, match="at least two"):
        t.colormap(["#ff0000"])
    with pytest.raises(ValueError, match="a colour scale is one of"):
        t.colormap(scale="log")
    with pytest.raises(ValueError, match="bins must be"):
        t.colormap(bins=1)


def test_settings_given_before_are_kept(cars) -> None:
    t = Trellis(cars).points(x="weight", y="mpg", color="horsepower")
    t.colormap("Blues").colormap(scale="binned").colormap(bins=8)
    assert t._number_scale == NumberScale(colormap="Blues", scale="binned", bins=8)


# ---- diverging --------------------------------------------------------------------------------


def test_a_diverging_scale_is_as_deep_on_both_sides_of_its_midpoint() -> None:
    s = NumberScale(scale="diverging", midpoint=10)
    t = s.positions(np.array([0.0, 10.0, 20.0, 15.0]), 0.0, 15.0, None)
    # the farther side (0, 10 below) reaches the end; 15 is as far above as 5 is below
    assert t.tolist() == [0.0, 0.5, 1.0, 0.75]
    middle = s.rgba(np.array([10.0]), 0.0, 15.0, None)[0]
    assert hex_of(middle) == "#f7f7f7"  # RdBu's light middle
    assert s.colors == COLORMAPS["RdBu_r"]  # red high


def test_a_diverging_legend_shows_the_colours_the_values_take(cars) -> None:
    t = (
        Trellis(cars)
        .points(x="weight", y="mpg", color="mpg")
        .colormap(scale="diverging", midpoint=float(cars["mpg"].min()))
    )
    lg = legend(t)
    # every value is above the midpoint: the legend runs from the middle to the red end
    assert lg["colors"][0] == "#f7f7f7"
    assert lg["colors"][-1] == COLORMAPS["RdBu_r"][-1]


# ---- stepped scales ---------------------------------------------------------------------------


def test_a_binned_scale_steps_in_round_widths(cars) -> None:
    t = Trellis(cars).points(x="weight", y="mpg", color="mpg").colormap(scale="binned", bins=4)
    lg = legend(t)
    assert lg["kind"] == "bins"
    assert lg["labels"] == ["0–10", "10–20", "20–30", "30–40", "40–50"]
    assert len(set(lg["colors"])) == len(lg["colors"])
    # a mark's colour is its bin's
    s = t._number_scale
    breaks = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]
    a, b = s.rgba(np.array([21.0, 29.0]), 9.0, 46.6, breaks)
    assert a.tolist() == b.tolist()


def test_bins_are_labelled_by_the_colour_format(cars) -> None:
    t = Trellis(cars).points(x="weight", y="mpg", color="weight")
    t.colormap(scale="binned", bins=4).legend(format=",.0f")
    assert legend(t)["labels"][0] == "1,000–2,000"
    assert "1,000–2,000" in re.findall(r"<text[^>]*>([^<]*)</text>", figure_svg(t))


def test_negative_bins_are_spaced() -> None:
    s = NumberScale(scale="binned", bins=4)
    lg = s.legend(-10.0, 10.0, s.breaks(-10.0, 10.0, None), None)
    assert lg["labels"][0] == "−10 – −5"
    assert lg["labels"][-1] == "5–10"


def test_a_quantile_scale_puts_as_many_values_in_each_step() -> None:
    values = np.arange(1000, dtype=np.float64) ** 2  # skewed
    s = NumberScale(scale="quantile", bins=4)
    breaks = s.breaks(values.min(), values.max(), values)
    assert breaks is not None
    assert len(breaks) == 5
    t = s.positions(values, values.min(), values.max(), breaks)
    counts = np.unique(t, return_counts=True)[1]
    assert counts.tolist() == [250, 250, 250, 250]


def test_a_quantile_scale_legend(cars) -> None:
    t = Trellis(cars).points(x="weight", y="mpg", color="horsepower")
    lg = legend(t.colormap("cividis", scale="quantile", bins=3))
    assert lg["kind"] == "bins"
    assert len(lg["labels"]) == 3


def test_a_stepped_legend_is_drawn_as_entries_in_images(cars) -> None:
    t = Trellis(cars).points(x="weight", y="mpg", color="mpg").colormap(scale="binned", bins=4)
    words = re.findall(r"<text[^>]*>([^<]*)</text>", figure_svg(t))
    assert "10–20" in words
    assert "40–50" in words


# ---- limits (decision 0039) --------------------------------------------------------------------


def deviations(*extra: float, **settings) -> Trellis:
    dev = [-1.0, -0.4, 0.0, 0.5, 1.0, *extra]
    t = Trellis(pl.DataFrame({"x": range(len(dev)), "dev": dev}))
    return t.points(x="x", y="dev", color="dev").colormap(**settings)


def colour(t: Trellis, value: float) -> str:
    t._scene()
    return hex_of(t._colors.paint("dev", np.array([value]))[0])


@pytest.mark.parametrize("scale", ["linear", "diverging", "binned"])
def test_limits_keep_the_colours_whatever_the_data(scale) -> None:
    plain, outlier = (deviations(*e, scale=scale, limits=(-2, 2)) for e in ((), (9.0,)))
    assert legend(plain) == legend(outlier)
    for v in (-1.0, 0.0, 1.0):
        assert colour(plain, v) == colour(outlier, v)
    # values outside take the end colours, missing ones stay grey
    assert colour(outlier, 9.0) == colour(outlier, 2.0)
    assert colour(outlier, -9.0) == colour(outlier, -2.0)
    assert colour(outlier, np.nan) not in (colour(outlier, 2.0), colour(outlier, -2.0))


def test_the_legend_marks_the_ends_that_are_limits() -> None:
    words = lambda t: re.findall(r"<text[^>]*>([^<]*)</text>", figure_svg(t))  # noqa: E731
    both = deviations(9.0, scale="diverging", limits=(-2, 2))
    assert (legend(both)["lo"], legend(both)["hi"], legend(both)["open"]) == (-2, 2, [True, True])
    assert {"≤ -2", "≥ 2"} <= set(words(both))
    low = deviations(limits=(0, None))
    assert (legend(low)["lo"], legend(low)["hi"], legend(low)["open"]) == (0, 1, [True, False])
    assert "≤ 0" in words(low)
    assert not any("≥" in w for w in words(low))
    assert "open" not in legend(deviations())


def test_a_gradient_keeps_its_ends_beside_it() -> None:
    from anytrellis.figure import _legend_groups, _wrapped

    t = deviations(limits=(-2, 2)).legend(title="A long title")
    (group,) = _legend_groups(t._shown_scene()[0], None)
    whole = _wrapped(group, 1000)[1]
    assert len({p.y for p in _wrapped(group, whole)[0]}) == 1
    title, *scale = _wrapped(group, whole - 5)[0]  # the title above, not one end below
    assert len({p.y for p in scale}) == 1
    assert scale[0].y > title.y
    assert scale[0].x == 0


def test_binned_limits_are_edges() -> None:
    lg = legend(deviations(scale="binned", bins=8, limits=(-2.2, 2.2)))
    assert len(lg["labels"]) == 8
    assert (lg["breaks"][0], lg["breaks"][4], lg["breaks"][-1]) == (-2.2, 0.0, 2.2)
    assert lg["labels"][:2] == ["< −1.65", "−1.65 – −1.10"]
    assert lg["labels"][-1] == "≥ 1.65"
    # one end: round steps from it
    lg = legend(deviations(scale="binned", bins=4, limits=(-0.7, None)))
    assert np.allclose(np.diff(lg["breaks"]), 0.5)
    assert lg["breaks"][0] == -0.7
    assert lg["breaks"][-1] >= 1.0
    lg = legend(deviations(scale="binned", bins=4, limits=(None, 0.7)))
    assert lg["breaks"][-1] == 0.7
    assert lg["breaks"][0] <= -1.0


@pytest.mark.parametrize("scale", ["linear", "diverging", "binned"])
@pytest.mark.parametrize("limits", [(5, None), (None, -5)])
def test_data_all_beyond_the_one_limit(scale, limits) -> None:
    lg = legend(deviations(scale=scale, limits=limits))
    assert lg["lo"] < lg["hi"]


def test_limits_are_kept_and_taken_away() -> None:
    t = deviations(limits=(-2, 2)).colormap("Blues")
    assert t._number_scale.limits == (-2.0, 2.0)
    assert "limits=(-2, 2)" in t.code()
    assert t.colormap(limits="auto")._number_scale.limits is None
    assert legend(t)["hi"] == 1.0


@pytest.mark.parametrize("bad", [(2, -2), (1, 1), (0, np.nan), (0, np.inf), 2, (1, 2, 3), "x",
                                 ("a", "b"), (True, 2)])  # fmt: skip
def test_limits_that_are_not_a_range(bad) -> None:
    with pytest.raises(ValueError, match=r"colormap\(limits="):
        deviations(limits=bad)


def test_limits_refused_where_they_have_no_meaning(cars) -> None:
    with pytest.raises(ValueError, match="quantile"):
        deviations(scale="quantile", limits=(0, 1))
    two = Trellis(cars).points(x="weight", y="mpg", color="mpg")
    two.points(x="weight", y="mpg", color="horsepower").colormap(limits=(0, 10))
    with pytest.raises(ValueError, match="'mpg', 'horsepower'"):
        two._scene()
    times = Trellis(pl.DataFrame({"x": [1, 2], "t": pl.Series(["2024-01-01", "2024-01-02"])
                                  .str.to_datetime()}))  # fmt: skip
    with pytest.raises(ValueError, match="holds times"):
        times.points(x="x", y="x", color="t").colormap(limits=(0, 1))._scene()


def test_a_selection_past_a_limit() -> None:
    t = deviations(5.0, 9.0, limits=(-2, 2))
    t.select(color=(1, None))  # as a drag to the gradient's end
    assert t.selected()["dev"].to_list() == [1.0, 5.0, 9.0]
    assert t.selection is not None
    chosen = t.selection["color"]
    assert chosen == (1.0, np.inf)
    assert t._selection is not None
    assert t._selection["legend"]["range"] == [1.0, None]  # JSON has no infinity
    figure_svg(t)
    assert t.select(color=chosen).selected().height == 3  # what it gives, it takes
    assert t.select(color=(1, 2)).selected()["dev"].to_list() == [1.0]  # a range as given


def test_plots_with_the_same_limits_share_a_legend() -> None:
    def legends(**settings) -> int:
        plots = [deviations(**settings), deviations(9.0, **settings)]
        return figure_legend(plots, 600, "light")[0].count(">dev</text>")

    assert legends() == 2
    assert legends(limits=(-2, 2)) == 1


# ---- a binned scale around a midpoint (decision 0040) ------------------------------------------


def side(color: str) -> str:
    """Which side of RdBu_r a colour is on."""
    r, b = int(color[1:3], 16), int(color[5:7], 16)
    return "middle" if abs(r - b) < 3 else "above" if r > b else "below"


@pytest.mark.parametrize("midpoint", [0, 0.25, -0.3])
def test_bins_are_coloured_by_their_side_of_the_midpoint(midpoint) -> None:
    # an outlier far on one side: the colours still say which side a value is on
    t = deviations(9.0, scale="binned", bins=8, midpoint=midpoint)
    lg = legend(t)
    assert midpoint in lg["breaks"]
    for color, a, b in zip(lg["colors"], lg["breaks"], lg["breaks"][1:], strict=False):
        assert side(color) == ("above" if a >= midpoint else "below"), (a, b)
    for v in (-1.0, -0.4, 0.0, 0.5, 1.0, 9.0):
        assert side(colour(t, v)) == ("above" if v >= midpoint else "below")


def test_a_binned_midpoint_is_as_deep_on_both_sides() -> None:
    s = NumberScale(scale="binned", midpoint=0)
    t = s.positions(np.array([-0.5, 0.5, 3.5]), -1, 4, [-1.0, 0.0, 1.0, 2.0, 3.0, 4.0])
    assert t.tolist() == [0.4375, 0.5625, 0.9375]
    # even limits: the colours as spread over the bins
    even = NumberScale("RdBu_r", scale="binned", bins=8, limits=(-2, 2))
    around = NumberScale(scale="binned", bins=8, limits=(-2, 2), midpoint=0)
    v = np.linspace(-3, 3, 50)
    breaks = even.breaks(-2, 2, None)
    assert np.allclose(even.positions(v, -2, 2, breaks), around.positions(v, -2, 2, breaks))


def test_a_bin_across_the_midpoint_is_the_middle_colour() -> None:
    lg = legend(deviations(scale="binned", bins=5, limits=(-1, 3), midpoint=0))
    assert [side(c) for c in lg["colors"]] == ["below", "middle", "above", "above", "above"]


def test_bins_without_a_midpoint_are_as_they_were() -> None:
    lg = legend(deviations(scale="binned", bins=4))
    ends = NumberScale("viridis", scale="binned").rgba(np.array([-1.0, 1.0]), -1, 1, lg["breaks"])
    assert [lg["colors"][0], lg["colors"][-1]] == [hex_of(c) for c in ends]
    t = deviations(scale="binned", midpoint=0)
    assert t._number_scale.colors == COLORMAPS["RdBu_r"]
    assert t.colormap(midpoint="auto")._number_scale.colors == COLORMAPS["viridis"]


@pytest.mark.parametrize("value", [-0.5, 0.0, 3.0])
def test_one_value_is_still_on_its_side_of_the_midpoint(value) -> None:
    t = Trellis(pl.DataFrame({"x": [1, 2], "dev": [value, value]}))
    t.points(x="x", y="dev", color="dev").colormap(scale="binned", midpoint=0)
    assert side(colour(t, value)) == ("above" if value >= 0 else "below")


# ---- category palettes ------------------------------------------------------------------------


def test_a_named_palette(cars) -> None:
    t = Trellis(cars, palette="okabe-ito").points(x="weight", y="mpg", color="origin")
    assert legend(t)["colors"] == PALETTES["okabe-ito"][:3]


def test_categories_keep_the_colours_given_them(cars) -> None:
    t = Trellis(cars, palette={"USA": "#d62728"}).points(x="weight", y="mpg", color="origin")
    lg = legend(t)
    colors = dict(zip(lg["labels"], lg["colors"], strict=True))
    assert colors["USA"] == "#d62728"
    # the others take the theme's colours in order
    plain = legend(Trellis(cars).points(x="weight", y="mpg", color="origin"))
    assert [colors["Europe"], colors["Japan"]] == plain["colors"][:2]
    # in another plot without Europe, USA is still red
    us_japan = cars.filter(pl.col("origin") != "Europe")
    other = legend(Trellis(us_japan, palette={"USA": "#d62728"}).points(
        x="weight", y="mpg", color="origin"))  # fmt: skip
    assert dict(zip(other["labels"], other["colors"], strict=True))["USA"] == "#d62728"


def test_a_colour_given_a_category_isnt_used_for_another(cars) -> None:
    first = legend(Trellis(cars).points(x="weight", y="mpg", color="origin"))["colors"][0]
    t = Trellis(cars, palette={"USA": first}).points(x="weight", y="mpg", color="origin")
    lg = legend(t)
    assert lg["colors"].count(first) == 1


def test_a_palette_dict_is_checked(cars) -> None:
    with pytest.raises(ValueError, match="unknown colour 'not a colour'"):
        Trellis(cars, palette={"USA": "not a colour"})
    with pytest.raises(TypeError, match="needs a colour string"):
        Trellis(cars, palette={"USA": 3})  # ty: ignore[invalid-argument-type]
