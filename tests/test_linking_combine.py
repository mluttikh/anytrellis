"""``link(combine="all")``: each plot keeps its selection, and the rows in all are shown."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import polars as pl
import pytest
from test_linking import CARS, Sent, ids, mask

import anytrellis as at
from anytrellis import Trellis
from anytrellis.datasets import load


def three() -> tuple[Trellis, Trellis, Trellis]:
    return (Trellis(CARS).points(x="weight", y="mpg"), Trellis(CARS).hist(x="hp", binwidth=50),
            Trellis(CARS).points(x="hp", y="weight"))  # fmt: skip


def test_the_rows_in_all_selections() -> None:
    a, b, c = three()
    link = at.link(a, b, c, combine="all")
    a.select(x=(1.5, 5.5))  # c1-c4
    assert ids(c.selected()) == ["c1", "c2", "c3", "c4"]
    b.select(x=(55, 95))  # the first bin, 50-100: c0-c3
    assert a.selection is not None
    assert b.selection is not None
    for p in (a, b, c):
        assert ids(p.selected()) == ["c1", "c2", "c3"]
    c.select(y=(2.5, 20))  # a third
    for p in (a, b, c):
        assert ids(p.selected()) == ["c2", "c3"]
    assert c.widget._linked == {"combine": "all", "selections": 3, "others": 2, "noun": "rows",
                                "count": 2}  # fmt: skip
    b.select()  # only its own goes
    assert ids(a.selected()) == ["c2", "c3", "c4"]
    b.select(x=(155, 170))  # none in all: said, and every brush stays
    assert a.selected().height == 0
    assert b.widget._linked is not None
    assert b.widget._linked["count"] == 0
    assert all(p.selection is not None for p in (a, b, c))
    link.clear()
    assert all(p.selection is None and p.selected().height == 0 for p in (a, b, c))


def test_each_plot_is_sent_what_the_others_select(monkeypatch: pytest.MonkeyPatch) -> None:
    a, b, c = three()
    sent = {k: Sent() for k in "abc"}
    for p, s in zip((a, b, c), sent.values(), strict=True):
        monkeypatch.setattr(p.widget, "send", s)
    at.link(a, b, c, combine="all")
    a.select(x=(1.5, 5.5))
    assert not sent["a"].highlights()  # its own brush: the browser's
    b.select(x=(55, 95))
    message, buffers = sent["a"].highlights()[-1]
    assert mask(message["layers"][0], buffers) == [1, 1, 1, 1, 0, 0, 0, 0, 0, 0]
    before = len(sent["b"].highlights())
    message, buffers = sent["b"].highlights()[-1]
    share = np.frombuffer(buffers[message["layers"][0]["fraction"]], dtype=np.float32)
    assert share.tolist() == [0.75, 0.5, 0]
    message, buffers = sent["c"].highlights()[-1]
    assert mask(message["layers"][0], buffers) == [0, 1, 1, 1, 0, 0, 0, 0, 0, 0]
    b.select(x=(105, 120))  # dragged on: what the others select is as it was
    assert len(sent["b"].highlights()) == before


def test_switching() -> None:
    a, b, c = three()
    link = at.link(a, b, c)
    assert link.combine is None
    a.select(x=(1.5, 5.5))
    w = b.widget
    w._on_msg(w, {"type": "combine", "combine": "all"}, [])  # the header's button
    assert link.combine == "all"
    b.select(x=(55, 95))
    assert ids(c.selected()) == ["c1", "c2", "c3"]
    a.select(x=(2.5, 5.5))  # the last made now
    link.combine = None
    assert b.selection is None
    assert ids(c.selected()) == ["c2", "c3", "c4"]
    for bad in ("any", True):
        with pytest.raises(ValueError, match="combine="):
            link.combine = bad
    with pytest.raises(ValueError, match="combine="):
        at.link(*three(), combine="any")
    assert "combine='all'" in repr(at.link(*three(), combine="all"))


def test_selections_made_before_linking_and_unlink() -> None:
    a, b, c = three()
    a.select(x=(1.5, 5.5))
    b.select(x=(55, 95))
    link = at.link(a, b, c, combine="all")
    assert ids(c.selected()) == ["c1", "c2", "c3"]
    c.hist(x="hp", name="h")  # a layer added
    assert ids(c.selected("h")) == ["c1", "c2", "c3"]
    link.unlink()
    assert c.selected().height == 0
    assert ids(a.selected()) == ["c1", "c2", "c3", "c4"]  # its own again
    assert a.widget._linked is None


@pytest.mark.parametrize("kind", ["memory", "pages"])
def test_by_key_what_is_in_all_is_keys_not_rows(kind: str) -> None:
    """High fertility in some year, and a long life in some (other) year."""
    gapminder = load("gapminder")
    data: Any = gapminder
    options: dict[str, Any] = {}
    if kind == "pages":
        data = duckdb.from_arrow(gapminder.to_arrow())
        options = {"load": "pages"}

    def read(rows: Any) -> pl.DataFrame:
        return rows if isinstance(rows, pl.DataFrame) else rows.pl()

    a = Trellis(data, wrap="year", **options).points(x="fertility", y="pop")
    b = Trellis(data, wrap="region", **options).points(x="year", y="life_expect")
    c = Trellis(data, wrap="region", **options).hist(x="year", binwidth=5)
    at.link(a, b, c, on="country", combine="all")
    a.select(x=(6, 9))
    b.select(y=(75, 90))
    want = {"Costa Rica", "Mexico", "North Korea"}
    assert set(read(c.selected())["country"]) == want
    assert read(c.selected()).height == gapminder.filter(pl.col("country").is_in(want)).height
    own = gapminder.filter(pl.col("country").is_in(want) & (pl.col("fertility") >= 6))
    assert read(a.selected()).height == own.height  # its own brush's rows, of those countries
    long = gapminder.filter(pl.col("country").is_in(want) & (pl.col("life_expect") >= 75))
    assert read(b.selected()).height == long.height
    state = c.widget._linked
    assert state is not None
    assert (state["count"], state["noun"]) == (3, "values of country")
    b.select()
    assert read(c.selected())["country"].n_unique() == 27


def test_an_image_shows_what_is_in_both(tmp_path: Path) -> None:
    a, b, c = three()
    at.link(a, b, c, combine="all")

    def image() -> str:
        return a.save_svg(tmp_path / "a.svg").read_text()

    a.select(x=(1.5, 5.5))
    alone = image()
    b.select(x=(55, 95))
    assert image() != alone  # one of its four no longer stands out
    b.select()
    assert image() == alone
