"""Ticks (figure.py, ticks.ts): Talbot's extended steps by the view's width, ``spacing``,
``every`` and ``ticks`` given, checked here and, on the same cases, in the browser
(js/test/tick-cases.json, read by js/test/ticks.test.ts). After a change to either, write the
cases again: ``python tests/test_ticks.py``."""

from __future__ import annotations

import datetime as dt
import itertools
import json
import random
import sys
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from anytrellis import Trellis
from anytrellis.axes import time_step
from anytrellis.figure import (
    DAY,
    MIN_GAP,
    extended_step,
    figure_svg,
    minor_ticks,
    period_ticks,
    ticks,
)

CASES = Path(__file__).parent.parent / "js" / "test" / "tick-cases.json"


def cases() -> list[dict[str, Any]]:
    """Ranges of every kind, sizes and settings, drawn from a fixed seed."""
    rnd = random.Random(7)
    out: list[dict[str, Any]] = []
    for n in range(600):
        kind = ("number", "number", "time", "log", "sqrt", "symlog")[n % 6]
        pixels = rnd.choice([40, 90, 150, 240, 400, 700])
        count = max(2, pixels // rnd.choice([36, 60, 80]))
        opts: dict[str, Any] = {}
        if kind == "time":
            lo = rnd.uniform(-1e12, 2e12)
            hi = lo + 10 ** rnd.uniform(4, 11.5)
            if n % 4 == 0:
                opts["every"] = list(
                    time_step(
                        rnd.choice(
                            [
                                "1 day",
                                "2 weeks",
                                "6 hours",
                                "1 month",
                                "3 months",
                                "1 year",
                                "15 minutes",
                            ]
                        )
                    )
                )
        elif kind == "log":
            lo = rnd.uniform(-3, 4)
            hi = lo + 10 ** rnd.uniform(-1.5, 1)
        elif kind == "sqrt":
            lo = rnd.uniform(0, 30)
            hi = lo + 10 ** rnd.uniform(-1, 2)
            if n % 4 == 0:
                opts["every"] = rnd.choice([1, 2.5, 10, 50])
        elif kind == "symlog":
            lo = rnd.uniform(-4, 3)
            hi = lo + 10 ** rnd.uniform(-1, 0.8)
            if n % 4 == 0:
                opts["every"] = rnd.choice([1, 5, 100])
        else:
            lo = rnd.uniform(-1, 1) * 10 ** rnd.uniform(-3, 6)
            hi = lo + 10 ** rnd.uniform(-3, 6)
            if n % 5 == 0:
                opts["every"] = rnd.choice([0.25, 1, 2.5, 5, 10, 1000]) * 10 ** rnd.randint(-2, 2)
            elif n % 5 == 1:
                span = hi - lo
                opts["given"] = sorted([lo + rnd.uniform(-0.5, 1.5) * span, lo + 0.3 * span,
                                        lo + rnd.uniform(0, 1) * span])  # fmt: skip
                opts["given"] = [[v, f"t{k}"] for k, v in enumerate(opts["given"])]
        if n % 7 == 3:
            opts["nth"] = rnd.choice([2, 3])
        if kind == "time" and n % 4 == 2:
            opts["period"] = True
        if kind in ("number", "time", "log") and n // 6 % 3:  # no draws: the others stay
            k = n // 18
            opts["minor"] = k % 2 == 0 if kind == "log" else (True, 4, True, 2, 5)[k % 5]
        origin = float(int(lo)) if kind == "time" else 0.0
        out.append({"kind": kind, "lo": lo - origin, "hi": hi - origin, "origin": origin,
                    "count": count, "pixels": pixels, **opts})  # fmt: skip
    for n in range(150):  # minor ticks at positions given, many of them in one cluster
        kind = ("number", "time", "log", "sqrt", "symlog")[n % 5]
        lo, span = (rnd.uniform(-50, 50), 10 ** rnd.uniform(-1, 3)) if kind == "number" else \
            (0.0, 10 ** rnd.uniform(5, 11)) if kind == "time" else \
            (rnd.uniform(0, 2), rnd.uniform(0.5, 4))  # fmt: skip
        at = [lo + span * rnd.uniform(-0.3, 1.3) for _ in range(rnd.choice([0, 3, 12, 40, 90]))]
        at += [lo + span * (0.5 + rnd.uniform(0, 0.02)) for _ in range(n % 3 * 15)]
        origin = 1.7e12 if kind == "time" else 0.0
        out.append({"kind": kind, "lo": lo, "hi": lo + span, "origin": origin, "count": 4,
                    "pixels": rnd.choice([90, 240, 700]), "minor": sorted(at)})  # fmt: skip
    for case in out:
        case["want"] = [list(t) for t in placed(case)]
        if "minor" in case:
            case["minors"] = minors(case)
    return out


def minors(case: dict[str, Any]) -> list[float]:
    """A case's minor ticks as figure.py places them, between its ticks (not its periods)."""
    major = ticks(case["kind"], case["lo"], case["hi"], case["origin"], case["count"],
                  pixels=case["pixels"], every=case.get("every"), given=case.get("given"),
                  nth=case.get("nth"))  # fmt: skip
    return minor_ticks(case["kind"], case["lo"], case["hi"], case["origin"], major,
                       case["pixels"], case["minor"])  # fmt: skip


def placed(case: dict[str, Any]) -> list[tuple[float, str]]:
    """A case's ticks as figure.py places them (period: the labels in their periods)."""
    place = period_ticks if case.get("period") else ticks
    return place(case["kind"], case["lo"], case["hi"], case["origin"], case["count"],
                 pixels=case["pixels"], every=case.get("every"), given=case.get("given"),
                 nth=case.get("nth"))  # fmt: skip


def test_the_browser_cases_are_figures() -> None:
    """js/test/tick-cases.json holds figure.py's ticks: ticks.ts is checked on them. The
    same labels at the same places, to 1e-12: libm's log10 and pow differ in the last bit
    between platforms (and from Math.log10)."""
    saved = json.loads(CASES.read_text())
    assert len(saved) == len(cases())
    wrong = []
    for case in saved:
        got = placed(case)
        want = case["want"]
        same = len(got) == len(want) and all(
            label == w[1] and abs(v - w[0]) <= 1e-12 * max(1.0, abs(v), abs(w[0]))
            for (v, label), w in zip(got, want, strict=True))  # fmt: skip
        if "minor" in case:
            got_minor, want_minor = minors(case), case["minors"]
            same = same and len(got_minor) == len(want_minor) and all(
                abs(a - b) <= 1e-12 * max(1.0, abs(a), abs(b))
                for a, b in zip(got_minor, want_minor, strict=True))  # fmt: skip
        if not same:
            wrong.append(case)
    assert wrong[:3] == []


def test_talbots_example_and_steps_of_its_own() -> None:
    assert extended_step(6.0, 4) == 2  # 8.1 to 14.1: 8, 10, 12, 14 (Talbot et al. 2010)
    assert extended_step(100.0, 5) == 25  # 0, 25, 50, 75, 100
    assert [s for _, s in ticks("number", 0, 1, 0, 4, pixels=150)] == \
        ["0.00", "0.25", "0.50", "0.75", "1.00"]  # fmt: skip


def test_panning_keeps_the_step() -> None:
    steps = set()
    for k in range(200):
        out = ticks("number", k * 0.37, k * 0.37 + 100, 0, 5, pixels=200)
        steps.add(round(out[1][0] - out[0][0], 9))
    assert len(steps) == 1  # one step wherever the view is


def test_no_two_ticks_closer_than_eight_px() -> None:
    every = ticks("number", 0, 1000, 0, 5, pixels=100, every=1)
    assert every[1][0] - every[0][0] >= 1000 * MIN_GAP / 100
    many = [[float(v), str(v)] for v in range(0, 1001, 5)]
    given = ticks("number", 0, 1000, 0, 5, pixels=200, given=many)
    assert min(b[0] - a[0] for a, b in itertools.pairwise(given)) >= 40
    month = ticks("time", 0, 3e11, 0, 5, pixels=100, every=["months", 1])
    assert month[1][0] - month[0][0] >= 3e11 * MIN_GAP / 100 - 3 * DAY


def test_given_ticks_fill_in_when_zoomed_past_them() -> None:
    given = [[0.0, "start"], [100.0, "end"]]
    assert ticks("number", -5, 105, 0, 4, pixels=300, given=given) == \
        [(0.0, "start"), (100.0, "end")]  # fmt: skip
    zoomed = ticks("number", 40, 60, 0, 4, pixels=300, given=given)
    assert len(zoomed) >= 3
    assert all(s not in ("start", "end") for _, s in zoomed)
    edge = ticks("number", 90, 110, 0, 4, pixels=300, given=given)
    assert (100.0, "end") in edge
    assert len(edge) >= 3
    assert ticks("number", 0, 100, 0, 4, pixels=300, given=[]) == []


DF = pl.DataFrame({"x": [1.0, 2, 3, 4, 5, 6], "y": [1.0, 4, 9, 16, 25, 36],
                   "g": ["a", "a", "b", "b", "c", "c"]})  # fmt: skip


def test_axis_takes_spacing_every_and_ticks() -> None:
    t = Trellis(DF).points(x="x", y="y")
    t.axis("y", spacing=60, ticks={0: "none", 18: "half", 36: "all"}).axis("x", every=0.5)
    spec, _ = t._scene()
    assert spec["y"]["spacing"] == 60
    assert spec["y"]["ticks"] == [[0.0, "none"], [18.0, "half"], [36.0, "all"]]
    assert spec["x"]["every"] == 0.5
    assert t._axis_given("y") == {"spacing": 60, "ticks": {0: "none", 18: "half", 36: "all"}}
    assert t.code().endswith('    .axis("x", every=0.5)\n'
                             '    .axis("y", spacing=60, ticks={0: "none", 18: "half", '
                             '36: "all"})\n)')  # fmt: skip
    svg = figure_svg(t)
    assert ">half<" in svg
    assert ">1.5<" in svg
    t.axis("y", ticks="auto", spacing="auto").axis("x", reset=True)
    assert t._axis_given("x") == t._axis_given("y") == {}


def test_given_ticks_are_labelled_by_the_format_or_as_the_axis_writes_them() -> None:
    t = Trellis(DF).points(x="x", y="y").axis("y", ticks=[0, 12.5, 25], format=".1f")
    assert t._scene()[0]["y"]["ticks"] == [[0.0, "0.0"], [12.5, "12.5"], [25.0, "25.0"]]
    t.axis("y", format="auto", ticks=[1000000, 2500000])
    assert [s for _, s in t._scene()[0]["y"]["ticks"]] == ["1.0M", "2.5M"]
    t.axis("y", ticks=[1, 10, 100], scale="log")
    assert t._scene()[0]["y"]["ticks"] == [[0.0, "1"], [1.0, "10"], [2.0, "100"]]


def test_time_axes_step_by_the_calendar() -> None:
    days = pl.DataFrame({"d": pl.date_range(dt.date(2024, 1, 1), dt.date(2025, 12, 31),
                                            eager=True)}).with_row_index("v")  # fmt: skip
    t = Trellis(days).line(x="d", y="v").axis("x", every="3 months")
    assert t._scene()[0]["x"]["every"] == ["months", 3]
    labels = {s for s in figure_svg(t).split(">") if s[:3] in ("Apr", "Jul", "Oct")}
    assert labels
    t.axis("x", every=dt.timedelta(weeks=2))
    assert t._scene()[0]["x"]["every"] == ["fixed", 14 * DAY]
    t.axis("x", every="auto", ticks=[dt.date(2024, 7, 1), dt.date(2025, 1, 1)])
    assert [s for _, s in t._scene()[0]["x"]["ticks"]] == ["Jul 2024", "2025"]


def test_categories_take_ticks_but_neither_spacing_nor_every() -> None:
    t = Trellis(DF).points(x="g", y="y").axis("x", ticks={"a": "A", "c": "C"})
    assert t._scene()[0]["x"]["ticks"] == [[0.0, "A"], [2.0, "C"]]
    with pytest.raises(ValueError, match="'z' is not a category"):
        Trellis(DF).points(x="g", y="y").axis("x", ticks=["z"])._scene()
    with pytest.raises(ValueError, match="holds categories"):
        Trellis(DF).points(x="g", y="y").axis("x", spacing=40)._scene()


def test_bad_settings_are_refused_and_change_nothing() -> None:
    t = Trellis(DF).points(x="x", y="y")
    with pytest.raises(ValueError, match="at least 8 px"):
        t.axis("y", spacing=5)
    with pytest.raises(ValueError, match="a whole number and a unit"):
        t.axis("x", every="fortnight")
    with pytest.raises(ValueError, match="above 0"):
        t.axis("x", every=-1)
    with pytest.raises(TypeError, match="list of values"):
        t.axis("y", ticks="0, 10")
    with pytest.raises(TypeError, match="label is a string"):
        t.axis("y", ticks={0: 1})  # ty: ignore[invalid-argument-type]
    with pytest.raises(ValueError, match="log axis's ticks are its decades"):
        t.axis("y", every=5, scale="log")
    t.axis("y", every=5)
    with pytest.raises(ValueError, match="log axis's ticks are its decades"):
        t.axis("y", scale="log")
    assert t._axis_given("y") == {"every": 5}  # refused: as it was
    with pytest.raises(ValueError, match="holds numbers; give a number"):
        t.axis("x", every="1 month")._scene()


if __name__ == "__main__":
    CASES.write_text(json.dumps(cases()))
    sys.exit(0)
