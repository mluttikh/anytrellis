"""Category colours that say what they mean: grey for missing, a note when they repeat."""

from __future__ import annotations

import warnings
from typing import Any

import pytest

from anytrellis import Trellis, concat
from anytrellis.styling import MISSING_COLOR, PALETTES, beside_missing

MANY: dict[str, Any] = {
    "x": list(range(80)),
    "y": [i % 7 for i in range(80)],
    "c": [f"c{i % 40}" for i in range(80)],
}
FEW: dict[str, Any] = {"x": [1, 2, 3, 4], "y": [1, 2, 3, 4], "c": ["b", None, "a", "b"]}


def colours(t: Trellis) -> dict[str, str]:
    legend = t._scene()[0]["legends"][0]
    return dict(zip(legend["labels"], legend["colors"], strict=True))


def repeats(t: Trellis) -> dict[str, str] | None:
    return t._scene()[0].get("colors_repeat")


def test_missing_is_grey_and_last() -> None:
    got = colours(Trellis(FEW).points(x="x", y="y", color="c"))
    assert list(got) == ["a", "b", "(missing)"]
    assert got["(missing)"] == MISSING_COLOR


def test_missing_stays_last_when_a_layer_adds_categories() -> None:
    more = {"x": [1, 2], "y": [1, 2], "c": ["z", "a"]}
    t = Trellis(FEW).points(x="x", y="y", color="c", shape="c")
    t.points(more, x="x", y="y", color="c", shape="c")
    assert list(colours(t)) == ["a", "b", "z", "(missing)"]
    assert t._colors.channels is not None
    assert t._colors.channels.shapes["c"] == ["a", "b", "z", "(missing)"]


@pytest.mark.parametrize("key", [None, "(missing)"])
def test_missing_takes_a_colour_given(key: Any) -> None:
    t = Trellis(FEW, palette={key: "#ff0000"}).points(x="x", y="y", color="c")
    assert colours(t)["(missing)"] == "#ff0000"


def test_no_category_is_grey_beside_missing_ones() -> None:
    data = {"x": range(5), "y": range(5), "c": ["a", "b", "c", "d", None]}
    data = {k: list(v) for k, v in data.items()}
    petroff = PALETTES["petroff10"]
    assert colours(Trellis(data).points(x="x", y="y", color="c"))["d"] == petroff[4]
    whole = {k: v[:4] for k, v in data.items()}
    assert colours(Trellis(whole).points(x="x", y="y", color="c"))["d"] == petroff[3]
    mine = ["#ff0000", "#a0a0a0", "#00ff00", "#0000ff"]
    assert colours(Trellis(data, palette=mine).points(x="x", y="y", color="c"))["b"] == mine[1]


@pytest.mark.parametrize("name", list(PALETTES))
def test_greys_last_keeps_every_colour(name: str) -> None:
    assert sorted(beside_missing(PALETTES[name])) == sorted(PALETTES[name])


def test_repeated_colours_warn_once_and_are_noted() -> None:
    t = Trellis(MANY).points(x="x", y="y", color="c")
    with pytest.warns(UserWarning, match="40 categories and the palette 10 colours") as seen:
        note = [repeats(t) for _ in range(2)][1]
    assert len(seen) == 1
    assert note is not None
    assert note["short"] == "40 categories share 10 colours"
    assert "wrap='c'" in note["text"]


@pytest.mark.parametrize(
    ("plot", "layer"),
    [
        ({"wrap": "c"}, {}),
        ({"palette": ["red", "blue"]}, {}),
        ({"legend": "none"}, {}),
        ({}, {"shape": "c"}),
    ],
)
def test_no_note_when_told_apart_or_on_purpose(plot: Any, layer: Any) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert repeats(Trellis(MANY, **plot).points(x="x", y="y", color="c", **layer)) is None


def test_no_note_for_names_at_the_lines_or_on_the_axis() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert repeats(Trellis(MANY).line(x="x", y="y", color="c", label="end")) is None
        assert repeats(Trellis(MANY).bars(x="c", y="y", color="c")) is None


def test_missing_and_given_colours_are_not_counted() -> None:
    data = {"x": list(range(12)), "y": list(range(12)), "c": [*"abcdefghijk", None]}
    with pytest.warns(UserWarning, match="11 categories"):
        repeats(Trellis(data).points(x="x", y="y", color="c"))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        t = Trellis(data, palette={"a": "#123456"}).points(x="x", y="y", color="c")
        assert repeats(t) is None


def test_a_figure_shares_the_grey() -> None:
    clean = {"x": [1, 2], "y": [1, 2], "c": ["a", "z"]}
    plots = [Trellis(d).points(x="x", y="y", color="c") for d in (FEW, clean)]
    fig = concat(*plots, share_color=True)
    assert "(missing)" in fig.embed_html()
    assert plots[0]._colors.colors("c")[-1] == MISSING_COLOR
