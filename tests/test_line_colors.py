"""A number colour on a line: along it, not a line per value; a warning when that joins lines."""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis

N = 50
T = np.linspace(0, 10, N)
RNG = np.random.default_rng(0)
SLITS: dict[str, Any] = {
    "x": np.tile(T, 3), "slit": np.repeat([-5.0, 0.0, 5.0], N),
    "y": np.concatenate([np.sin(T) + k for k in range(3)]),
    "top": np.concatenate([np.sin(T) + k + 0.5 for k in range(3)]),
    "g": np.repeat(["a", "b", "b"], N),
}  # fmt: skip


def segments(t: Trellis) -> int:
    t._scene()
    geom = t._geometry[0][2]
    assert geom is not None
    return int((geom.x0 != geom.x1).sum())


@pytest.fixture
def strict() -> Any:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        yield


@pytest.mark.parametrize(
    ("mark", "ys"),
    [("line", {"y": "y"}), ("area", {"y": "y"}), ("band", {"ymin": "y", "ymax": "top"})],
)
def test_lines_joined_warn_once(mark: str, ys: dict[str, str]) -> None:
    t = getattr(Trellis(SLITS), mark)(x="x", color="slit", **ys)
    with pytest.warns(UserWarning, match="Add group='slit' for an? " + mark) as seen:
        t._scene()
    assert len(seen) == 1
    assert seen[0].filename == __file__
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        t.axis("y", title="flow")._scene()  # built again


def test_the_fix_it_names_is_one(strict: None) -> None:
    assert segments(Trellis(SLITS).line(x="x", y="y", color="slit", group="slit")) == 3 * (N - 1)
    assert segments(Trellis(SLITS).line(x="x", y="y", color="slit").as_category("slit")) == \
        3 * (N - 1)  # fmt: skip


def test_a_group_that_leaves_some_joined_is_kept() -> None:
    t = Trellis(SLITS).line(x="x", y="y", color="slit", group="g")
    with pytest.warns(UserWarning, match=r"Add group=\['g', 'slit'\]"):
        t._scene()


def test_times_and_categories_along_x() -> None:
    days = np.tile(np.arange("2026-01-01", "2026-02-20", dtype="datetime64[D]"), 3)
    for x in (days, days.astype(str)):
        with pytest.warns(UserWarning, match="group='slit'"):
            Trellis({**SLITS, "x": x}).line(x="x", y="y", color="slit")._scene()


def test_one_coloured_line_has_no_warning(strict: None) -> None:
    temp = RNG.normal(20, 5, N)
    line = {"x": T, "y": np.sin(T), "temp": temp}
    assert segments(Trellis(line).line(x="x", y="y", color="temp")) == N - 1
    assert segments(Trellis({**line, "temp": np.round(temp)}).line(
        x="x", y="y", color="temp")) == N - 1  # fmt: skip
    again = {k: np.r_[v, v[:5]] for k, v in line.items()}  # some times measured twice
    again["temp"][-5:] += 1
    Trellis(again).line(x="x", y="y", color="temp")._scene()
    Trellis(SLITS, wrap="slit").line(x="x", y="y", color="slit")._scene()  # a panel each
    Trellis(SLITS).points(x="x", y="y", color="slit")._scene()


def test_redundant_does_not_split_by_numbers(strict: None) -> None:
    line = {"x": T, "y": np.sin(T), "temp": RNG.normal(20, 5, N)}
    assert segments(Trellis(line, redundant=True).line(x="x", y="y", color="temp")) == N - 1


def test_pages_from_a_database() -> None:
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect()
    con.register("frame", pl.DataFrame({**SLITS, "w": ["p"] * (3 * N)}).to_arrow())
    con.execute("create table t as select * from frame")
    t = Trellis(con.table("t"), wrap="w", load="pages").line(x="x", y="y", color="slit")
    with pytest.warns(UserWarning, match="group='slit'"):
        t._scene()
