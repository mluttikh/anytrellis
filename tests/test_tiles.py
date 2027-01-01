"""Heat maps sent as grids (``Buffers.add_tiles``), colour values in 32 bits where that is
exact enough (``slim``), and the value a saved page's tooltip shows of many tiles."""

from __future__ import annotations

import numpy as np
import pytest

from anytrellis import Trellis
from anytrellis.codec import Buffers, refs_of, slim
from anytrellis.figure import _scene, select
from anytrellis.plot import TIP_CELLS, _buffer_ids


def grid(nx: int = 40, ny: int = 30, panels: int = 2) -> dict[str, np.ndarray]:
    x, y = np.meshgrid(np.linspace(-1, 1, nx), np.linspace(0, 0.3, ny))
    z = np.concatenate([np.sin(3 * x + k).ravel() * y.ravel() for k in range(panels)])
    return {"x": np.tile(x.ravel(), panels), "y": np.tile(y.ravel(), panels), "z": z,
            "p": np.repeat(np.arange(panels), nx * ny)}  # fmt: skip


def corners(columns: np.ndarray, rows: np.ndarray) -> np.ndarray:
    """Tiles between these edges, a row after another."""
    x = np.stack([columns[:-1], columns[1:]], 1)
    y = np.stack([rows[:-1], rows[1:]], 1)
    x, y = np.tile(x, (len(y), 1)), np.repeat(y, len(x), axis=0)
    return np.stack([x[:, 0], y[:, 0], x[:, 1], y[:, 1]], axis=1)


@pytest.mark.parametrize("columns", [40, 300], ids=["uint8", "uint16"])
def test_a_grid_is_sent_as_its_columns_and_rows_exactly(columns: int) -> None:
    rng = np.random.default_rng(0)
    uneven = np.cumsum(rng.random(columns + 1)) ** 3
    made = corners(uneven, np.log10(np.arange(1, 32)))
    made = made[rng.permutation(len(made))[: len(made) * 3 // 4]]  # some missing, any order
    buffers = Buffers()
    ref = buffers.add_tiles(made)
    assert set(buffers.data) == {r["id"] for r in refs_of(ref)}
    assert sum(map(len, buffers.data.values())) < made.nbytes / 5
    np.testing.assert_array_equal(buffers.read(ref), made)
    assert Buffers().add_tiles(made)["id"] == ref["id"]  # the same tiles, the same id
    assert Buffers().add_tiles(made[::-1])["id"] != ref["id"]


@pytest.mark.parametrize("case", ["few", "scattered", "widths"])
def test_other_rectangles_are_sent_corner_by_corner(case: str) -> None:
    made = corners(np.arange(41.0), np.arange(31.0))
    if case == "few":
        made = made[:100]
    elif case == "scattered":
        made = np.random.default_rng(0).random(made.shape)
    else:
        made[5, 2] += 0.5  # the same left side, two widths
    buffers = Buffers()
    ref = buffers.add_tiles(made)
    assert "x" not in ref
    assert refs_of(ref) == [ref]
    np.testing.assert_array_equal(buffers.read(ref), made)


def test_a_heat_map_names_every_buffer_it_needs() -> None:
    heat = Trellis(grid(), wrap="p").rect(x="x", y="y", color="z")
    spec, buffers = heat._scene()
    layer = spec["layers"][0]
    assert "x" in layer["coords"]
    assert set(_buffer_ids(layer)) == set(buffers.data)
    got = buffers.read(layer["coords"])
    half = (got[:, 2] - got[:, 0]) / 2
    np.testing.assert_allclose(got[:, 0] + half + spec["x"]["origin"], grid()["x"], atol=1e-12)


@pytest.mark.parametrize(
    ("values", "small"),
    [
        (np.random.default_rng(0).normal(size=1000), True),
        (np.r_[np.nan, np.linspace(0, 1, 50)], True),
        (np.arange(1000.0), True),
        (np.arange(1000.0) + 2**30, False),  # whole numbers, not exact
        (1e6 + np.random.default_rng(0).random(1000), False),  # far from 0, close together
        (1.8e12 + np.arange(1000.0) * 0.5, False),
        (np.array([1e300, 1.0]), False),
        (np.full(5, 0.1), False),
        (np.full(5, np.nan), False),
        (np.zeros(0), False),
    ],
)
def test_values_are_32_bit_where_that_is_enough(values: np.ndarray, small: bool) -> None:
    got = slim(values)
    assert (got.dtype == np.float32) == small
    np.testing.assert_allclose(got, values, rtol=1e-6)


def test_no_value_moves_to_another_step() -> None:
    edge = 0.3
    near = np.r_[np.linspace(0, 1, 11), np.nextafter(edge, 0)]
    assert slim(near).dtype == np.float32
    assert slim(near, [edge]).dtype == np.float64  # it would be on the edge
    assert slim(np.linspace(0, 1, 11), [0.1, edge, 0.7]).dtype == np.float32


def test_a_range_of_the_legend_chooses_the_same_tiles_in_an_image() -> None:
    data = grid()
    heat = Trellis(data, wrap="p").rect(x="x", y="y", color="z")
    low, high = float(np.sort(data["z"])[200]), float(np.sort(data["z"])[900])
    heat.select(color=(low, high))  # both ends are values
    chosen = heat.selected()
    assert len(chosen["z"]) == np.sum((data["z"] >= low) & (data["z"] <= high))
    spec, buffers = heat._scene()
    marks, _ = _scene(spec, buffers)
    assert marks[0].values is not None
    assert marks[0].values.dtype == np.float32
    brush = heat._current_selection()
    assert brush is not None
    mask = select(marks, brush, spec["legends"])[0]
    assert mask is not None
    assert mask.sum() == len(chosen["z"])


def test_many_tiles_say_how_their_value_is_written() -> None:
    side = int(TIP_CELLS**0.5) + 1
    data = grid(side, side, 1)
    plain = Trellis(data, labels={"z": "Height"}).rect(x="x", y="y", color="z")
    color = plain._scene()[0]["layers"][0]["color"]
    assert color["tip"] == {"name": "Height", "format": None, "whole": False}
    data["z"] = np.arange(side * side)
    whole = Trellis(data).rect(x="x", y="y", color="z", tooltip={"z": ",.0f"})
    assert whole._scene()[0]["layers"][0]["color"]["tip"] == \
        {"name": "z", "format": ",.0f", "whole": True}  # fmt: skip
    few = Trellis(grid()).rect(x="x", y="y", color="z")._scene()[0]["layers"][0]
    assert few["tips"]
    assert "tip" not in few["color"]
