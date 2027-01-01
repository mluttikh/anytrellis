"""Plots in a page of one's own: ``embed_html`` and the code they need, ``save_bundle``."""

from __future__ import annotations

import json
import re
from html import unescape
from pathlib import Path

import pytest

import anytrellis as at
from anytrellis import Trellis, bundle

DATA = {"x": [1.0, 2.0, 3.0], "y": [3.0, 1.0, 2.0], "g": ["a", "b </script> & *c*", "b\n\nc"]}


def plot() -> Trellis:
    return Trellis(DATA, wrap="g", title="One\n\ntwo").points(x="x", y="y")


def test_an_embed_is_one_line_of_html_with_its_data_and_no_code() -> None:
    html = plot().embed_html()
    assert re.fullmatch(r"<div class='anytrellis-embed' data-plot='[^'<>]*'></div>", html)
    assert "\n" not in html
    assert "<script" not in html  # a site's instant navigation would run it
    found = re.search(r"data-plot='(.*?)'", html)
    assert found
    assert json.loads(unescape(found[1]))["spec"]["package_version"] == at.__version__


def test_figures_and_links_embed_too() -> None:
    a, b = plot(), plot()
    figure = at.concat(a, b, title="Both\n\nof them")
    assert "\n" not in figure.embed_html()
    assert figure.embed_html().count("class='anytrellis-embed'") == 2
    both = at.link(a, b)
    assert "repeat(2," in both.embed_html(cols=2)
    assert "\n" not in both.embed_html()
    with pytest.raises(ValueError, match="cols"):
        both.embed_html(cols=0)
    assert at.pairs({"p": [1.0, 2.0], "q": [2.0, 1.0]}).embed_html().startswith("<div")


def test_save_bundle_writes_the_code_once(tmp_path: Path) -> None:
    script, css = at.save_bundle(tmp_path / "docs" / "assets")
    assert (script.name, css.name) == ("standalone.js", "widget.css")
    text = script.read_text(encoding="utf-8")
    assert text.startswith(f'window.anytrellisVersion="{at.__version__}";')
    assert bundle.bundle()[0] in text
    assert ".atr-root" in css.read_text(encoding="utf-8")
    before = [p.stat().st_mtime_ns for p in (script, css)]
    at.save_bundle(str(tmp_path / "docs" / "assets"))  # the same: a watching server rests
    assert [p.stat().st_mtime_ns for p in (script, css)] == before
    script.write_text("old", encoding="utf-8")
    at.save_bundle(tmp_path / "docs" / "assets")
    assert script.read_text(encoding="utf-8") == text


def test_save_bundle_says_when_there_is_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bundle, "_STATIC", tmp_path)
    with pytest.raises(FileNotFoundError, match="npm run build"):
        at.save_bundle(tmp_path / "out")
    assert not (tmp_path / "out").exists()
