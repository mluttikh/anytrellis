"""Each panel less the one it is compared with: ``compare(show="difference")``."""

from __future__ import annotations

import math
import statistics
from typing import Any

import numpy as np
import polars as pl
import pytest

from anytrellis import Trellis, concat
from anytrellis.compared import shown_as
from anytrellis.difference import Difference
from anytrellis.figure import figure_svg
from anytrellis.stats import _t_quantile


def runs() -> pl.DataFrame:
    """Two measurements at 5 times on 3 machines: B is A + 1, C is 3 A without its last time."""
    a = [1.0, 2.0, 4.0, 3.0, 5.0]
    rows = [(m, float(t), k, v + (k == "q") * 10)
            for m, vs in (("A", a), ("B", [v + 1 for v in a]), ("C", [3 * v for v in a[:4]]))
            for t, v in enumerate(vs) for k in "pq"]  # fmt: skip
    return pl.DataFrame(rows, schema=["machine", "t", "kind", "v"], orient="row")


def groups(seed: int = 1) -> pl.DataFrame:
    """Uneven samples in 3 panels and two categories, ``(C, v)`` without rows."""
    rng = np.random.default_rng(seed)
    parts = [pl.DataFrame({"g": g, "k": k, "x": rng.uniform(0, 10, n),
                           "y": rng.normal(mean, sd, n)})
             for g, k, n, mean, sd in (("A", "u", 30, 10, 1), ("A", "v", 12, 20, 3),
                                       ("B", "u", 9, 12, 2), ("B", "v", 25, 15, 1),
                                       ("C", "u", 40, 9, 4))]  # fmt: skip
    return pl.concat(parts)


def layer(t: Trellis, mark: str, index: int = 0) -> tuple[Any, Any, Any]:
    """The drawn layer, its table and its geometry."""
    t._scene()
    return [e for e in t._geometry if e[0].mark == mark and e[2] is not None][index]


def ends(t: Trellis, mark: str) -> dict[tuple[int, float], float]:
    """Each mark's end by its panel and x."""
    _, _, g = layer(t, mark)
    return {(int(p), float(x)): float(y) for p, x, y in zip(g.panel, g.x1, g.y1, strict=True)}


def test_points_less_the_reference_at_the_same_x_and_colour() -> None:
    t = Trellis(runs(), wrap="machine").points(x="t", y="v", color="kind")
    t.compare("A", show="difference")
    _, _, g = layer(t, "points")
    by = {(p, x): set() for p, x in zip(g.panel.tolist(), g.x0.tolist(), strict=True)}
    for p, x, y in zip(g.panel.tolist(), g.x0.tolist(), g.y0.tolist(), strict=True):
        by[p, x].add(y)
    assert {y for (p, _), ys in by.items() if p == 0 for y in ys} == {0.0}
    assert {y for (p, _), ys in by.items() if p == 1 for y in ys} == {1.0}
    assert by[2, 2.0] == {8.0, 3 * 4 + 10 - 14}
    assert t._minus is not None
    assert t._minus.alone == 2  # A's last time, which C hasn't, in both colours
    assert t.description.endswith("Each panel minus A; 2 values have no match.")
    tips = dict(t._tooltip(1, int(np.flatnonzero(g.panel == 1)[0])))
    assert {k: v for k, v in tips.items() if k.startswith("v,")} == {
        "v, this panel": "2", "v, A": "1"}  # fmt: skip


def test_percent_and_a_reference_of_zero() -> None:
    d = Difference(np.array([0, 0]), True, "A", "A")
    got = d.value(np.array([3.0, 1.0, -1.0]), np.array([2.0, 0.0, -2.0]))
    assert got[0] == 50
    assert np.isnan(got[1])
    assert got[2] == 50  # higher than -2
    t = Trellis(runs().filter(kind="p"), wrap="machine").line(x="t", y="v")
    t.compare("A", show="percent")
    assert {round(v) for (p, _), v in ends(t, "line").items() if p == 2} == {200}
    assert t._scene()[0]["y"]["title"] == "v, % from A"


def test_a_row_of_a_grid_with_its_values_along_x() -> None:
    data = runs().with_columns(t=pl.format("t{}", pl.col("t").cast(pl.Int64)))
    t = Trellis(data, row="machine", col="kind").points(x="v", y="t")
    t.compare(row="A", show="difference")
    spec = t._scene()[0]
    assert spec["x"]["title"] == "v minus A"
    _, _, g = layer(t, "points")
    assert set(g.x0[np.isin(g.panel, [2, 3])].tolist()) == {1.0}
    assert "Each panel minus A in its column" in t.description
    zero = spec["layers"][0]
    assert (zero["type"], zero["axis"]) == ("rule", "x")
    assert zero["values"][0] + spec["x"]["origin"] == 0


def test_an_error_bar_has_welchs_interval_of_the_difference() -> None:
    data = groups()
    t = Trellis(data, wrap="g").errorbar(x="k", y="y").compare("A", show="difference")
    _, _, mean = layer(t, "points")
    _, _, bars = layer(t, "line")
    a = data.filter(g="A", k="u")["y"].to_list()
    b = data.filter(g="B", k="u")["y"].to_list()
    want = statistics.fmean(b) - statistics.fmean(a)
    va, vb = statistics.variance(a) / len(a), statistics.variance(b) / len(b)
    df = (va + vb) ** 2 / (va**2 / (len(a) - 1) + vb**2 / (len(b) - 1))
    half = _t_quantile(0.975, df) * math.sqrt(va + vb)
    at = np.flatnonzero((mean.panel == 1) & (mean.x0 == 0))
    assert mean.y0[at] == pytest.approx([want])
    first = np.flatnonzero((bars.panel == 1) & (bars.x0 == 0) & (bars.x1 == 0))[0]
    assert sorted([bars.y0[first], bars.y1[first]]) == pytest.approx([want - half, want + half])
    assert not (bars.panel == 0).any()  # the reference less itself is 0, surely
    assert "with the interval of the difference" in t.description
    assert "1 value has no match" in t.description  # A's v, which C hasn't


def test_the_interval_covers_the_true_difference() -> None:
    """95% of intervals hold it, in units and in percent, with uneven spreads."""
    rng = np.random.default_rng(7)
    n, reps = (12, 40), 3000
    a = rng.normal(50, 3, (reps, n[0]))
    b = rng.normal(60, 9, (reps, n[1]))
    for percent, true in ((False, 10.0), (True, 20.0)):
        d = Difference(np.array([0, 0]), percent, "A", "A")
        am, bm = a.mean(1), b.mean(1)
        se, df = d.interval(bm, am, b.std(1, ddof=1) / n[1] ** 0.5, a.std(1, ddof=1) / n[0] ** 0.5,
                            np.full(reps, n[1] - 1.0), np.full(reps, n[0] - 1.0))  # fmt: skip
        t = np.array([_t_quantile(0.975, k) for k in df])
        held = np.abs(d.value(bm, am) - true) <= t * se
        assert 0.935 < held.mean() < 0.965


def test_counts_and_histograms_take_no_rows_as_none() -> None:
    data = groups()
    t = Trellis(data, wrap="g").bars(x="k", stat="count").compare("A", show="difference")
    got = ends(t, "bars")
    _, _, g = layer(t, "bars")
    assert {(int(p), round((x0 + x1) / 2)): y for p, x0, x1, y in
            zip(g.panel, g.x0, g.x1, g.y1, strict=True)} == {
        (0, 0): 0, (0, 1): 0, (1, 0): 9 - 30, (1, 1): 25 - 12, (2, 0): 10, (2, 1): -12}  # fmt: skip
    assert len(got) == 6
    assert "no match" not in t.description
    h = Trellis(data, wrap="g").hist(x="x", bins=5, color="k").compare("A", show="difference")
    _, table, g = layer(h, "bars")
    sums = np.bincount(g.panel, weights=table.column("count").values[g.rows])
    n = data.group_by("g").len().sort("g")["len"].to_numpy().astype(int)
    assert sums.tolist() == (n - n[0]).tolist()


def test_bars_less_than_the_reference_go_below_zero() -> None:
    t = Trellis(groups(), wrap="g").bars(x="k", y="y", stat="mean").compare("A", show="difference")
    _, _, g = layer(t, "bars")
    assert (g.y0 == 0).all()
    assert (g.y1[g.panel == 1] < 0).any()
    lo, hi = t._scene()[0]["panels"][0]["y"]
    assert lo < 0 < hi


def test_a_heat_map_diverges_from_zero() -> None:
    x, y = np.meshgrid(np.arange(6.0), np.arange(4.0))
    data = pl.concat([pl.DataFrame({"s": s, "x": x.ravel(), "y": y.ravel(),
                                    "v": x.ravel() * k})
                      for s, k in (("A", 1), ("B", -1))])  # fmt: skip
    t = Trellis(data, wrap="s").rect(x="x", y="y", color="v").colormap("viridis", limits=(0, 5))
    t.compare("A", show="difference")
    (legend,) = t._scene()[0]["legends"]
    assert legend["title"] == "v minus A"
    _, _, g = layer(t, "rect")
    assert (g.values[g.panel == 0] == 0).all()
    assert g.values.min() == -10
    assert len({tuple(c) for c in g.rgba[g.panel == 0].tolist()}) == 1
    assert "isn't drawn" not in t.description


def test_a_smooth_where_both_have_one() -> None:
    x = np.linspace(0, 10, 60)
    data = pl.concat([pl.DataFrame({"s": "A", "x": x, "y": 2 * x}),
                      pl.DataFrame({"s": "B", "x": x + 5, "y": 2 * x + 13})])  # fmt: skip
    t = Trellis(data, wrap="s").points(x="x", y="y").smooth(x="x", y="y", method="linear")
    t.compare("A", show="difference")
    _, _, g = layer(t, "line")
    there = g.panel == 1
    assert g.x0[there].min() >= 5
    assert g.x1[there].max() <= 10
    assert g.y0[there] == pytest.approx(3.0)


def test_from_the_database_the_same() -> None:
    import duckdb

    data = groups()
    for add in (lambda t: t.errorbar(x="k", y="y", level=(0.5, 0.95)),
                lambda t: t.bars(x="k", stat="count"), lambda t: t.hist(x="x", bins=6, color="k"),
                lambda t: t.smooth(x="x", y="y", method="linear")):  # fmt: skip
        rel = duckdb.from_arrow(data.to_arrow())
        for show in ("difference", "percent"):
            here = add(Trellis(data, wrap="g")).compare("A", show=show)
            there = add(Trellis(rel, wrap="g", load="pages")).compare("A", show=show)
            assert here.description == there.description
            here._scene()
            there._scene()
            for (_, _, a), (_, _, b) in zip(here._geometry, there._geometry, strict=True):
                if a is None:
                    assert b is None
                    continue
                for end in ("x0", "y0", "x1", "y1"):
                    assert getattr(a, end) == pytest.approx(getattr(b, end), nan_ok=True, rel=1e-6)


def test_what_has_no_difference_is_left_out_and_said() -> None:
    t = Trellis(groups(), wrap="g").points(x="k", y="y").errorbar(x="k", y="y").rule(y=12)
    t.compare("A", show="difference")
    assert "not shown: points (several rows at one place), rule (it marks a value)" in t.description
    assert t.selected("points").height == 0
    with pytest.raises(ValueError, match=r"no layer .*box: a box is not one value"):
        Trellis(groups(), wrap="g").box(x="k", y="y").compare("A", show="difference")
    spread = Trellis(groups(), wrap="g").errorbar(x="k", y="y", extent="sd")
    with pytest.raises(ValueError, match="is a spread"):
        spread.compare("A", show="difference")
    assert spread.compared is None  # as it was
    assert "minus" not in spread.description
    log = Trellis(runs().filter(kind="p"), wrap="machine").line(x="t", y="v").axis("y", scale="log")
    with pytest.raises(ValueError, match="on a log axis"):
        log.compare("A", show="difference")


def test_an_axis_of_differences_has_none_of_the_values_settings() -> None:
    t = Trellis(runs().filter(kind="p"), wrap="machine").line(x="t", y="v")
    t.axis("y", limits=(0, 100), share=False, ticks=[0, 50, 100], title="Speed")
    t.compare("A", show="difference")
    spec = t._scene()[0]
    assert spec["y"]["title"] == "Speed minus A"
    assert "ticks" not in spec["y"]
    assert len({tuple(p["y"]) for p in spec["panels"]}) == 1
    assert spec["panels"][0]["y"][1] < 20
    t.compare("A")
    assert t._scene()[0]["y"]["title"] == "Speed"
    assert "difference" not in t._scene()[0]


def test_a_figure_shares_no_range_with_differences() -> None:
    data = runs().filter(kind="p")
    a = Trellis(data, wrap="machine").line(x="t", y="v")
    b = Trellis(data, wrap="machine").line(x="t", y="v").compare("A", show="difference")
    figure_svg(concat(a, b, share_y=True).plots[1])
    assert a._scene()[0]["panels"][0]["y"][1] > 12
    assert b._scene()[0]["panels"][0]["y"][1] < 9


def test_margins_and_wrong_words() -> None:
    t = Trellis(runs(), row="machine", col="kind", margins=True).line(x="t", y="v")
    with pytest.raises(ValueError, match="no independent group"):
        t.compare(row="A", show="difference")
    wrap = Trellis(runs(), wrap="machine").line(x="t", y="v", color="kind")
    with pytest.raises(ValueError, match="show is one of"):
        wrap.compare("A", show="ratio")  # ty: ignore[invalid-argument-type]
    with pytest.raises(ValueError, match="give what to subtract"):
        wrap.compare(show="difference")


def test_code_views_and_the_browser() -> None:
    t = Trellis(runs(), wrap="machine").line(x="t", y="v", color="kind")
    assert shown_as("A", "percent") == {"panel": "A", "show": "percent"}
    assert shown_as({"panel": "A", "show": "percent"}, "marks") == "A"
    assert shown_as({"row": "A"}, "difference") == {"row": "A", "show": "difference"}
    t.compare("A", show="difference")
    assert '.compare("A", show="difference")' in t.code()
    t.save_view("less").compare().show_view("less")
    assert t.compared == {"panel": "A", "show": "difference"}
    assert t._scene()[0]["y"]["title"] == "v minus A"
    w = t.widget
    w.compare_panel = "A"  # the switch in the header
    assert w._spec["y"]["title"] == "v"
    w.compare_panel = {"panel": "B", "show": "percent"}
    assert w._spec["y"]["title"] == "v, % from B"
    assert w._spec["subtracts"] is True
    w.compare_panel = None
    assert "difference" not in w._spec


def test_the_browser_is_told_when_there_is_none() -> None:
    t = Trellis(groups(), wrap="g").points(x="k", y="y")
    sent: list[dict[str, Any]] = []
    w = t.widget
    w.send = lambda content, buffers=None: sent.append(content)
    w.compare_panel = {"panel": "A", "show": "difference"}
    assert w.compare_panel == "A"
    assert t.compared == "A"
    (told,) = [m for m in sent if m["type"] == "notice"]
    assert "several rows at one place" in told["text"]
