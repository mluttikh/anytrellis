"""Beeswarm points (``points(jitter="swarm")``): side by side across their category's
band, laid out where drawn, at the panel's size (channels.py: swarm, figure.py:
_swarm_marks; channels.ts: swarm, view.ts: layOutSwarms)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis
from anytrellis.channels import SWARM_GAP, SWARM_REACH, swarm
from anytrellis.datasets import load
from anytrellis.figure import _scene, _swarm_marks, layout


def apart(v: np.ndarray, off: np.ndarray, r: np.ndarray) -> float:
    """The least room between two points' edges, less the gap kept (px)."""
    gaps = [np.hypot(v[i] - v[j], off[i] - off[j]) - r[i] - r[j] - SWARM_GAP
            for i in range(len(v)) for j in range(i)]  # fmt: skip
    return min(gaps)


def test_points_go_side_by_side_nearest_the_middle() -> None:
    off = swarm(np.array([0.0, 0, 0, 3, 10]), np.full(5, 2.5), 100)
    np.testing.assert_allclose(off, [0, 6, -6, 11.196152, 0], atol=1e-6)


def test_no_two_points_touch() -> None:
    rng = np.random.default_rng(1)
    v = np.round(rng.normal(0, 30, 300))
    r = rng.uniform(2, 6, 300)
    off = swarm(v, r, 1e9)
    assert apart(v, off, r) > -1e-6
    assert abs(off).max() < 600  # in a swarm, not a line (300 points side by side: ~2400 px)


def test_a_full_band_holds_the_rest_at_its_edge() -> None:
    off = swarm(np.zeros(5), np.full(5, 2.5), 7)
    np.testing.assert_allclose(off, [0, 6, -6, 7, -7])


PENGUINS = load("penguins")


def swarmed(t: Trellis, width: float = 700) -> tuple[dict, list, np.ndarray]:
    spec, buffers = t._scene()
    lay = layout(spec, width)
    marks, _ = _scene(spec, buffers)
    home = marks[0].coords.copy()
    _swarm_marks(spec, lay, marks)
    return spec, marks, home


def test_saved_images_lay_the_swarm_out_at_their_size() -> None:
    t = Trellis(PENGUINS, panel_height=300).points(x="species", y="body_mass_g", jitter="swarm")
    spec, marks, home = swarmed(t)
    assert spec["layers"][0]["swarm"] is True
    c = marks[0].coords
    moved = c[:, 0] - home[:, 0]
    ok = np.isfinite(moved)
    assert abs(moved[ok]).max() <= SWARM_REACH + 1e-9  # within its band
    assert (abs(moved[ok]) > 0.01).mean() > 0.8
    np.testing.assert_array_equal(c[:, 0], c[:, 2])
    np.testing.assert_array_equal(c[:, 1], home[:, 1])  # the values stay
    # a narrower image: the same points further across their bands (fewer px a band)
    _, narrow, _ = swarmed(t, 400)
    assert np.nanmax(abs(narrow[0].coords[:, 0] - home[:, 0])) > np.nanmax(abs(moved))


def test_along_y_and_with_sizes() -> None:
    t = Trellis(PENGUINS, panel_height=300).points(
        x="flipper_length_mm", y="species", size="body_mass_g", jitter="swarm")  # fmt: skip
    _, marks, home = swarmed(t, 900)
    c = marks[0].coords
    np.testing.assert_array_equal(c[:, 0], home[:, 0])
    assert np.nanmax(abs(c[:, 1] - home[:, 1])) > 0.05


def test_code_and_refusals() -> None:
    t = Trellis(PENGUINS).points(x="species", y="body_mass_g", jitter="swarm")
    assert 'jitter="swarm"' in t.code()
    plain = Trellis(PENGUINS).points(x="species", y="body_mass_g", jitter=0.4)
    assert plain._scene()[0]["layers"][0]["swarm"] is False
    with pytest.raises(ValueError, match='or "swarm"'):
        Trellis(PENGUINS).points(x="species", y="body_mass_g", jitter="bees")  # ty: ignore[invalid-argument-type]
    for x, y in (("bill_length_mm", "body_mass_g"), ("species", "island")):
        with pytest.raises(ValueError, match="one axis of categories, the other of numbers"):
            Trellis(PENGUINS).points(x=x, y=y, jitter="swarm")._scene()


def test_points_of_one_value_line_up_across_the_band(tmp_path: Path) -> None:
    df = pl.DataFrame({"g": ["a"] * 9, "v": [1.0] * 9})
    t = Trellis(df, panel_height=200).points(x="g", y="v", jitter="swarm", size=10)
    _, marks, _ = swarmed(t, 400)
    xs = np.sort(marks[0].coords[:, 0])
    assert len(set(np.round(xs, 6))) == 9  # all in one row, none on another
    t.save_svg(tmp_path / "s.svg", width=400)


def test_dodged_points_each_colour_in_its_slot() -> None:
    known = PENGUINS.drop_nulls("sex")
    t = Trellis(known, panel_height=300).points(
        x="species", y="body_mass_g", color="sex", jitter="swarm", position="dodge")  # fmt: skip
    spec, marks, home = swarmed(t)
    assert spec["layers"][0]["slot"] == pytest.approx(0.4)
    codes = marks[0].codes  # female 0, male 1
    assert codes is not None
    centre = np.where(codes == 0, -0.2, 0.2)
    np.testing.assert_allclose(home[:, 0] - np.round(home[:, 0]), centre)  # the slots' middles
    moved = marks[0].coords[:, 0] - home[:, 0]
    assert abs(moved).max() <= SWARM_REACH * 0.4 + 1e-9  # each swarm within its slot
    assert (abs(moved) > 0.01).mean() > 0.6
    jit = Trellis(known).points(x="species", y="body_mass_g", color="sex", jitter=0.5,
                                position="dodge")  # fmt: skip
    spec, buffers = jit._scene()
    assert spec["layers"][0]["slot"] == pytest.approx(0.4)
    m = _scene(spec, buffers)[0][0]
    off = m.coords[:, 0] - np.round(m.coords[:, 0])
    assert (abs(off) <= 0.2 + 0.25 * 0.4 + 1e-9).all()  # a slot's middle ± half its jitter
    assert m.codes is not None
    assert ((off < 0) == (m.codes == 0)).all()


def test_dodge_needs_a_colour_of_categories() -> None:
    plain = Trellis(PENGUINS).points(x="species", y="body_mass_g", jitter=0.3)
    assert plain._scene()[0]["layers"][0]["slot"] is None
    same = Trellis(PENGUINS).points(x="species", y="body_mass_g", color="species",
                                    position="dodge")  # fmt: skip
    x = _scene(*same._scene())[0][0].coords[:, 0]
    np.testing.assert_array_equal(x, np.round(x))  # coloured by the band: in its middle
    assert 'position="dodge"' in same.code()
    # a summary's own points (dodged boxes' outliers, error bars' means) are not moved again
    for t in (
        Trellis(PENGUINS).box(x="species", y="body_mass_g", color="sex"),
        Trellis(PENGUINS).errorbar(x="species", y="body_mass_g", color="sex"),
    ):
        assert all(lr["slot"] is None for lr in t._scene()[0]["layers"])
    with pytest.raises(ValueError, match="color= must be a column of categories"):
        Trellis(PENGUINS).points(x="species", y="body_mass_g", position="dodge")._scene()
    with pytest.raises(ValueError, match="color= must be a column of categories"):
        Trellis(PENGUINS).points(x="species", y="body_mass_g", color="flipper_length_mm",
                                 position="dodge")._scene()  # fmt: skip
    with pytest.raises(ValueError, match="neither axis holds categories"):
        Trellis(PENGUINS).points(x="bill_length_mm", y="body_mass_g", color="sex",
                                 position="dodge")._scene()  # fmt: skip
    with pytest.raises(ValueError, match="'identity' or 'dodge'"):
        Trellis(PENGUINS).points(x="species", y="body_mass_g", position="stack")  # ty: ignore[invalid-argument-type]
