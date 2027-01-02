"""The compared panel's marks among those that cover them: outlines, and what the plot says."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis
from anytrellis.compared import OUTLINE, outline
from anytrellis.figure import THEMES, figure_svg


def sites() -> pl.DataFrame:
    """Three sites of 40 rows, C's values far above the others'."""
    n = 40
    return pl.DataFrame({
        "site": np.repeat(["A", "B", "C"], n),
        "kind": np.tile(["u", "v"], 3 * n // 2),
        "x": np.tile(np.arange(n) % 10, 3).astype(float),
        "row": np.tile(np.arange(n) // 10, 3).astype(float),
        "v": np.r_[np.arange(n) % 7, np.arange(n) % 5 + 2, np.arange(n) % 7 + 50.0],
    })  # fmt: skip


def plot(**kwargs: Any) -> Trellis:
    return Trellis(sites(), wrap="site", cols=3, **kwargs)


def outlines(t: Trellis) -> int:
    """The outlines in the image: paths stroked ``OUTLINE`` wide in the text's colour."""
    ink = THEMES["light"]["text"]
    return figure_svg(t).count(f'stroke="{ink}" stroke-width="{OUTLINE}"')


def ways(t: Trellis) -> list[Any]:
    return [lr["compared"] for lr in t._scene()[0]["layers"]]


def test_an_outline_around_bars_that_touch_is_one() -> None:
    bars = np.array([[0, 0, 1, 3], [1, 0, 2, 5], [3, 0, 4, 2]], float)
    lines, of = outline("steps", bars, False)
    got = {tuple(line) for line in lines.tolist()}
    assert got == {
        (0, 3, 1, 3), (1, 5, 2, 5), (3, 2, 4, 2),  # the tops
        (0, 0, 0, 3), (1, 3, 1, 5), (2, 0, 2, 5), (3, 0, 3, 2), (4, 0, 4, 2),
    }  # fmt: skip
    assert len(of) == len(lines)


def test_a_stack_is_outlined_as_a_whole_below_zero_too() -> None:
    stack = np.array([[0, 0, 1, 3], [0, 3, 1, 4], [0, 0, 1, -2]], float)
    got = {tuple(line) for line in outline("steps", stack, False)[0].tolist()}
    assert got == {(0, 4, 1, 4), (0, -2, 1, -2), (0, -2, 0, 4), (1, -2, 1, 4)}


def test_bars_apart_have_an_outline_each_without_their_base() -> None:
    bars = np.array([[0, 0, 1, 3], [1, 0, 2, 0], [1, 0, 2, np.nan]], float)
    lines, of = outline("bars", bars, False)  # (a bar of 0 or of nothing has none)
    assert {tuple(line) for line in lines.tolist()} == {(0, 3, 1, 3), (0, 0, 0, 3), (1, 0, 1, 3)}
    assert set(of.tolist()) == {0}
    sideways = outline("bars", bars[:1, [1, 0, 3, 2]], True)[0]
    assert sorted(sideways.tolist()) == sorted(lines[:, [1, 0, 3, 2]].tolist())
    for how in ("bars", "steps"):
        assert outline(how, np.zeros((0, 4)), False)[0].shape == (0, 4)


def test_which_marks_get_an_outline() -> None:
    assert ways(plot().hist(x="v")) == ["steps"]
    assert ways(plot().bars(x="kind", stat="count")) == ["bars"]
    assert ways(plot().bars(x="kind", stat="count", opacity=0.3)) == [None]  # seen through
    assert ways(plot().area(x="x", y="v")) == ["top"]
    assert ways(plot().line(x="x", y="v").points(x="x", y="v")) == [None, None]
    assert ways(plot().rect(x="x", y="row", color="v")) == ["covered"]
    assert ways(plot().hexbin(x="x", y="v")) == ["covered"]
    assert set(ways(plot().horizon(x="x", y="v"))) == {"covered"}
    assert set(ways(plot().smooth(x="x", y="v"))) == {None}
    assert set(ways(plot().box(x="kind", y="v"))) == {None}


def test_bars_are_outlined_in_the_others() -> None:
    t = plot().hist(x="v")
    assert outlines(t) == 0
    assert outlines(t.compare("A")) == 2
    assert outlines(plot().bars(y="kind", stat="count").compare("A")) == 2
    assert outlines(plot().area(x="x", y="v", color="kind").compare("A")) == 2
    assert outlines(plot().line(x="x", y="v").compare("A")) == 0


def test_the_other_panels_bars_are_outlined_too() -> None:
    t = plot().hist(x="v", facet="exclude", name="others").hist(x="v")
    assert outlines(t) == 3
    assert "Compared" not in t.description
    red = plot().hist(x="v", facet="exclude", color="#ff0000", name="others").hist(x="v")
    assert figure_svg(red).count(f'stroke="#ff0000" stroke-width="{OUTLINE}"') == 3


def test_images_and_the_description_name_the_panel() -> None:
    t = plot().line(x="x", y="v").compare("B")
    said = "Compared with B, in grey."
    assert t.description.endswith(said)
    svg = figure_svg(t)
    assert f">{said}</text>" in svg
    assert said in svg.split("</desc>")[0] or said in svg.split("</title>")[0]
    t.compare()
    assert "Compared" not in t.description
    assert "Compared" not in figure_svg(t)
    bars = plot().bars(x="kind", stat="count").compare("B")
    assert bars.description.endswith("Compared with B, in grey with an outline.")


def test_a_note_where_the_reference_does_not_fit() -> None:
    t = plot().axis("y", share=False).points(x="x", y="v").compare("A")
    assert "not all of it fits the axes of 2 panels" in t.description  # B starts at 2, C at 50
    assert "fits" not in plot().points(x="x", y="v").compare("A").description
    # only the panels shown count, and the compared one alone is compared with nothing
    assert "axes of 1 panel." in t.open("C").description
    assert "Compared" not in t.open("A").description


def test_a_heat_map_says_that_nothing_is_drawn() -> None:
    t = plot().rect(x="x", y="row", color="v")
    plain = figure_svg(t).count("<path")
    t.compare("A")
    assert t.description.endswith(
        "Compared with A, which isn't drawn: these marks would cover it.")  # fmt: skip
    assert figure_svg(t).count("<path") == plain
    # a layer that can be seen is drawn
    both = plot().rect(x="x", y="row", color="v").line(x="x", y="row").compare("A")
    assert both.description.endswith("Compared with A, in grey.")


def test_an_empty_reference() -> None:
    data = sites().with_columns(v=pl.when(pl.col("site") == "A").then(None).otherwise("v"))
    t = Trellis(data, wrap="site").hist(x="v").compare("A")
    assert outlines(t) == 0
    assert "Compared with A" in t.description


def test_the_browser_outlines_the_same(tmp_path: Path) -> None:
    """compared.ts and compared.py on the same bars, stacked, apart and sideways."""
    js = Path(__file__).parents[1] / "js"
    npx, node = shutil.which("npx"), shutil.which("node")
    if npx is None or node is None or not (js / "node_modules" / "esbuild").exists():
        pytest.skip("needs js/node_modules")
    rng = np.random.default_rng(3)
    cases: list[tuple[str, np.ndarray, bool]] = []
    for how in ("steps", "bars", "top"):
        for along_y in (False, True):
            h = rng.integers(-4, 9, 12).astype(float)
            x = np.repeat(np.arange(6) * 0.1, 2)
            base = np.where(np.arange(12) % 2, np.r_[0, h[:-1]], 0.0)
            bars = np.stack([x, base, x + 0.1, base + h], axis=1)
            cases.append((how, bars[:, [1, 0, 3, 2]] if along_y else bars, along_y))
    script = tmp_path / "run.mjs"
    subprocess.run(
        [npx, "esbuild", "src/core/compared.ts", "--bundle", "--format=esm",
         f"--outfile={tmp_path / 'compared.mjs'}"],
        cwd=js, check=True, capture_output=True)  # fmt: skip
    script.write_text(
        'import { outline } from "./compared.mjs";\n'
        f"const cases = {json.dumps([[h, b.ravel().tolist(), a] for h, b, a in cases])};\n"
        "console.log(JSON.stringify(cases.map(([h, c, a]) =>"
        " outline(h, c, 0, c.length / 4, a))));"
    )
    done = subprocess.run([node, str(script)], check=True, capture_output=True, text=True)
    for (how, bars, along_y), got in zip(cases, json.loads(done.stdout), strict=True):
        want = outline(how, bars, along_y)[0]
        lines = np.array(got["lines"]).reshape(-1, 4)
        key = lambda a: sorted(map(tuple, np.round(a, 9).tolist()))  # noqa: E731
        assert key(lines) == key(want), (how, along_y)
