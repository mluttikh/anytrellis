"""Write the save_html pages the browser checks run on: ``uv run python js/test/pages.py
<dir>``, then ``node js/test/select.mjs <dir>/years.html`` (and legend.mjs, zoom.mjs,
many.mjs, details.mjs, paging.mjs, levels.mjs, reverse.mjs, tooltip.mjs, legends.mjs,
channels.mjs, labels.mjs, panels.mjs, settings.mjs, marks.mjs, layout.mjs, lasso.mjs,
savedlink.mjs, views.mjs, keys.mjs, concat.mjs, wide.mjs)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

import anytrellis
from anytrellis import Trellis
from anytrellis.datasets import load
from anytrellis.synthetic import sensors


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    gapminder = load("gapminder")
    years = Trellis(gapminder, wrap="year", cols=4, panel_height=150,
                    title="Fertility and life expectancy, 1955-2005")  # fmt: skip
    years.points(x="fertility", y="life_expect", color="region", size=6,
                 tooltip=["country", "pop"])  # fmt: skip
    years.save_html(out / "years.html")
    # reversed axes (reverse.mjs): x high to low, y a sqrt scale high at the bottom
    flipped = (Trellis(gapminder, wrap="year", cols=4, panel_height=150)
               .axis("x", scale="reverse").axis("y", scale=("sqrt", "reverse")))  # fmt: skip
    flipped.points(x="fertility", y="pop", color="region", size=6, tooltip=["country"])
    flipped.save_html(out / "reversed.html")
    labelled = Trellis(gapminder, wrap="year", cols=4, panel_height=150,
                       title="Fertility and life expectancy, 1955-2005",
                       subtitle="Each point is a country, five years apart. As families got "
                       "smaller, people lived longer, in every region, and the regions drew "
                       "closer together over the fifty years. Brush a panel to follow its "
                       "countries through the others.",
                       caption="Source: Gapminder",
                       labels={"fertility": "Children per woman", "life_expect": "Life expectancy",
                               "region": "Region", "pop": "Population"})  # fmt: skip
    # (tooltip.mjs: its tooltip columns in the saved page, formatted)
    labelled.points(x="fertility", y="life_expect", color="region", size=6,
                    tooltip={"country": None, "pop": ".3s"})  # fmt: skip
    labelled.save_html(out / "labelled.html")
    right = Trellis(gapminder, wrap="year", cols=4, panel_height=150,
                    title="Fertility and life expectancy, 1955-2005")  # fmt: skip
    right.points(x="fertility", y="life_expect", color="region", size=6, tooltip=["country"])
    right.legend("right").axis("y", format=".0f").axis("y", limits=(20, 90))
    right.save_html(out / "legend-right.html")
    # legends (legends.mjs): a number colour's gradient, a stepped scale's bins, and a long
    # legend over the panels
    number = Trellis(gapminder, wrap="year", cols=4, panel_height=150)
    number.points(x="fertility", y="life_expect", color="life_expect", size=6)
    number.save_html(out / "legend-number.html")
    bins = Trellis(gapminder, wrap="year", cols=4, panel_height=150)
    bins.points(x="fertility", y="life_expect", color="life_expect", size=6)
    bins.colormap(scale="binned", bins=5).save_html(out / "legend-bins.html")
    # the same between limits the data passes: the ends stand for the values beyond
    for name, scale in (("legend-limits", "linear"), ("legend-limits-bins", "binned")):
        held = Trellis(gapminder, wrap="year", cols=4, panel_height=150)
        held.points(x="fertility", y="life_expect", color="life_expect", size=6)
        held.colormap(scale=scale, limits=(50, 70)).save_html(out / f"{name}.html")
    countries = gapminder["country"].unique(maintain_order=True).head(30).to_list()
    many = Trellis(gapminder.filter(pl.col("country").is_in(countries)), wrap="region", cols=3,
                   panel_height=150, title="Life expectancy")  # fmt: skip
    many.line(x="year", y="life_expect", color="country").legend("top")
    many.save_html(out / "legend-many.html")
    linked = Trellis(gapminder, wrap="year", cols=4, panel_height=150, link="country",
                     title="Fertility and life expectancy, 1955-2005")  # fmt: skip
    linked.points(x="fertility", y="life_expect", color="region", size=6, tooltip=["country"])
    linked.save_html(out / "gap-link.html")
    # a selection kept in each panel (combine.mjs), and how many countries Python finds
    wide = {"cols": 4, "panel_height": 150, "link": "country", "combine": "all"}
    kept = Trellis(gapminder, wrap="year", title="High in 1955, low in 2005", **wide)
    kept.points(x="fertility", y="life_expect", color="region", size=6, tooltip=["country"])
    kept.select(x=(6, 9), panel="1955").select(x=(0, 3), panel="2005")
    kept.save_html(out / "gap-combine.html")
    counts = {"both": kept.selected()["country"].n_unique(), "rows": kept.selected().height}
    (out / "gap-combine.json").write_text(json.dumps(counts))
    # points with filled marks over and under them (tooltip.mjs, fills)
    quartet = load("anscombe")
    fit = {"x": "x", "y": "y", "method": "linear", "fullrange": True, "color": "#d62728"}
    spots = {"x": [1.3, 2.2, 3.4, 4.1, 5.3, 6.2], "y": [2.2, 5.1, 3.3, 6.2, 1.4, 4.3]}
    squares = {"x": [i % 8 for i in range(64)], "y": [i // 8 for i in range(64)],
               "z": [i % 8 + i // 8 for i in range(64)]}  # fmt: skip
    for name, plot in {
        "band-over": Trellis(quartet, wrap="dataset", panel_height=150)
        .points(x="x", y="y", size=7).smooth(**fit),
        "band-under": Trellis(quartet, wrap="dataset", panel_height=150)
        .smooth(**fit).points(x="x", y="y", size=7),
        "tiles-under": Trellis(squares).rect(x="x", y="y", color="z")
        .points(x="x", y="y", data=spots, size=8, color="black"),
        "tiles-over": Trellis(squares).points(x="x", y="y", data=spots, size=8)
        .rect(x="x", y="y", color="z"),
        "bars-under": Trellis(spots).bars(x="x", y="y", width=0.8, color="#bbb")
        .points(x="x", y="y", data={"x": spots["x"], "y": [v / 2 for v in spots["y"]]}),
    }.items():  # fmt: skip
        plot.save_html(out / f"fills-{name}.html")
    # rows left out (tooltip.mjs): 2 of 6
    Trellis({"x": [1, 2, 3, 4, 5, 6], "y": [1, 10, 0, 100, 5, -1]}, title="Left out",
            height=300).points(x="x", y="y").axis("y", scale="log").save_html(
        out / "left-out.html")  # fmt: skip
    # more categories than colours (tooltip.mjs)
    Trellis({"x": list(range(24)), "y": [i % 7 for i in range(24)],
             "c": [f"c{i}" for i in range(24)]}, title="Repeats", height=300).points(
        x="x", y="y", color="c").save_html(out / "repeats.html")  # fmt: skip
    # no rows, and levels without rows (tooltip.mjs)
    Trellis({"x": [], "y": [], "g": []}, title="Nothing", wrap="g", height=300).points(
        x="x", y="y").save_html(out / "nothing.html")  # fmt: skip
    absent = pl.DataFrame({"x": [1, 2], "y": [1, 2], "g": ["a", "b"]},
                          schema_overrides={"g": pl.Enum(["a", "b", "c"])})  # fmt: skip
    Trellis(absent, title="Levels", wrap="g", height=300).points(x="x", y="y").save_html(
        out / "levels.html")  # fmt: skip
    # a number facet split into ranges (tooltip.mjs)
    Trellis({"x": list(range(40)), "y": list(range(40)), "z": [i / 7 for i in range(40)]},
            title="Ranges", wrap="z", height=300).points(x="x", y="y").save_html(
        out / "ranges.html")  # fmt: skip
    # a time facet split into months, each with its own stretch of x (tooltip.mjs)
    days = pl.datetime_range(pl.datetime(2026, 1, 1), pl.datetime(2026, 12, 31), "1d", eager=True)
    Trellis({"t": days, "y": [i % 30 for i in range(365)]}, title="Periods", wrap="t", cols=4,
            height=420).line(x="t", y="y").save_html(out / "time-facets.html")  # fmt: skip
    # comparing with a panel whose marks the others' cover (panels.mjs): a histogram outlined,
    # sideways bars, a heat map (nothing to draw), and points on own axes (not all fit)
    penguins = load("penguins")
    plot = Trellis(penguins, wrap="species", cols=3, height=240)
    plot.hist(x="flipper_length_mm", binwidth=2).compare("Adelie")
    plot.save_html(out / "compare-hist.html")
    plot = Trellis(penguins, wrap="species", cols=3, height=240)
    plot.bars(y="island", stat="count").compare("Adelie").save_html(out / "compare-bars.html")
    plot = Trellis(penguins, wrap="species", cols=3, height=240)
    plot.points(x="flipper_length_mm", y="body_mass_g").axis("y", share=False)
    plot.compare("Adelie").save_html(out / "compare-free.html")
    plot = Trellis(penguins, row="sex", col="species", height=420)
    plot.points(x="flipper_length_mm", y="body_mass_g").save_html(out / "compare-grid.html")
    plot = Trellis(penguins, wrap="species", cols=3, height=240)
    plot.errorbar(x="sex", y="body_mass_g").compare("Adelie", show="difference")
    plot.save_html(out / "difference.html")
    plot = Trellis(load("gapminder"), wrap="country", cols=4, rows=2, height=300)
    plot.line(x="year", y="life_expect").compare("Japan", show="difference")
    plot.sort_panels("difference", descending=True).save_html(out / "difference-sorted.html")
    cells = pl.DataFrame({"x": [i % 9 for i in range(108)], "y": [i // 9 % 4 for i in range(108)],
                          "site": ["ABC"[i // 36] for i in range(108)],
                          "v": [float(i % 17) for i in range(108)]})  # fmt: skip
    plot = Trellis(cells, wrap="site", cols=3, height=240).rect(x="x", y="y", color="v")
    plot.compare("A").save_html(out / "compare-tiles.html")
    plot = Trellis(penguins, wrap="species", cols=3, height=240)
    plot.hist(x="flipper_length_mm", binwidth=2, facet="exclude", name="others")
    plot.hist(x="flipper_length_mm", binwidth=2, color="species")
    plot.save_html(out / "exclude-hist.html")
    # a heat map of more tiles than the spec has tooltips for (tooltip.mjs): a value of the
    # page's, and the step of a scale clicked in the legend
    n = 160
    tiles = pl.DataFrame({"col": [i % n for i in range(n * n)] * 2,
                          "row": [i // n for i in range(n * n)] * 2,
                          "half": ["a"] * n * n + ["b"] * n * n})  # fmt: skip
    tiles = tiles.with_columns(level=((pl.col("col") + pl.col("row")) / 100))
    heat = Trellis(tiles, wrap="half").rect(x="col", y="row", color="level")
    heat.colormap(scale="binned", bins=16).save_html(out / "many-tiles.html")
    # tooltips (tooltip.mjs): every series at one x; lines grouped within a colour: one
    some = gapminder.filter(pl.col("country").is_in(
        ["Japan", "Chile", "Brazil", "India", "Kenya", "Iceland"]))  # fmt: skip
    series = Trellis(some, labels={"life_expect": "Life expectancy", "year": "Year"})
    series.line(x="year", y="life_expect", color="country").save_html(out / "series.html")
    grouped = Trellis(gapminder, wrap="region", cols=3, panel_height=150)
    grouped.line(x="year", y="life_expect", color="region", group="country", tooltip=["country"])
    grouped.save_html(out / "grouped.html")
    temps = Trellis(sensors(stations=6), wrap="station", title="Temperature")
    temps.line(x="time", y="temp", color="sensor").save_html(out / "sensors.html")
    cars = load("cars").with_columns(cyl=pl.col("cylinders").cast(pl.String))
    density = Trellis(cars, wrap="origin", cols=3, panel_height=150)
    density.density(x="mpg", color="cyl", fill=True).save_html(out / "density.html")
    Trellis(cars).hist(x="mpg").save_html(out / "hist.html")
    steps = {"t": [0.0, 1.0, 3.0], "v": [1.0, 2.0, 5.0]}
    Trellis(steps).line(x="t", y="v", step="post").save_html(out / "steps.html")
    Trellis(cars).violin(x="origin", y="mpg").save_html(out / "violin.html")
    Trellis(cars).errorbar(x="origin", y="mpg").save_html(out / "errorbar.html")
    paged = Trellis(sensors(stations=150, sensors=1, hours=24 * 7), wrap="station",
                    title="150 stations")  # fmt: skip
    paged.line(x="time", y="temp", width=1).save_html(out / "paged.html")
    paged_db(out)
    regions = Trellis(sensors(stations=40, sensors=1, hours=48), wrap="station", page="region",
                      rows=2, cols=4, title="Stations by region")  # fmt: skip
    regions.line(x="time", y="temp", width=1).save_html(out / "regions.html")
    sites = Trellis(site_readings(), row="sensor", col="metric", page="site",
                    title="A grid per site").axis("y", share="page")  # fmt: skip
    sites.line(x="t", y="v").save_html(out / "sites.html")
    many_plots(out / "many.html", gapminder)
    # shapes, sizes and dashes (channels.mjs)
    penguins = load("penguins")
    Trellis(penguins, wrap="island", cols=3, panel_height=200).points(
        x="bill_length_mm", y="bill_depth_mm", color="species", shape="species",
        size="body_mass_g", tooltip=["sex"]).save_html(out / "channels.html")  # fmt: skip
    flat = pl.DataFrame({"x": [0.0, 100.0, 0.0, 100.0], "y": [1.0, 1.0, 2.0, 2.0],
                         "k": ["first", "first", "second", "second"]})  # fmt: skip
    Trellis(flat, panel_height=200).line(x="x", y="y", dash="k", color="k", width=2).save_html(
        out / "dashes.html")  # fmt: skip
    # opacity by a column (channels.mjs): a legend of squares, each mark its own
    Trellis(gapminder.filter(pl.col("year") == 2005), panel_height=300).points(
        x="fertility", y="life_expect", color="region", opacity="pop", size=8,
        opacity_range=(0.2, 1)).save_html(out / "faded.html")  # fmt: skip
    # line widths by a column (channels.mjs): a thin solid line and a thick dashed one
    weights = flat.with_columns(pl.when(pl.col("k") == "first").then(0.0).otherwise(10.0)
                                .alias("w"))  # fmt: skip
    Trellis(weights, panel_height=200).line(
        x="x", y="y", dash="k", width="w", width_range=(1, 8)
    ).save_html(out / "weighted.html")
    # arrowheads on segments (channels.mjs): one level arrow, its head at x = 80
    arrow = pl.DataFrame({"x0": [20.0], "y0": [1.0], "x1": [80.0], "y1": [1.0]})
    Trellis(arrow, panel_height=200).segments(
        x="x0", y="y0", x2="x1", y2="y1", arrow="end", width=2
    ).axis("x", limits=(0, 100)).save_html(out / "arrows.html")
    # a beeswarm (channels.mjs): side by side across the bands, laid out at the panel's size
    Trellis(penguins, panel_height=320).points(
        x="species", y="body_mass_g", color="sex", jitter="swarm", tooltip=["island"]
    ).save_html(out / "swarm.html")
    # dodged (channels.mjs): each sex's swarm in its own slot of the band
    Trellis(penguins.drop_nulls("sex"), panel_height=320).points(
        x="species", y="body_mass_g", color="sex", jitter="swarm", position="dodge"
    ).save_html(out / "swarm-dodge.html")
    dense_points(out / "dense.html")
    # names at the lines' ends, labels kept apart, notes (labels.mjs)
    some = gapminder.filter(pl.col("country").is_in(["Japan", "Brazil", "India", "Nigeria"]))
    some = some.with_columns(half=pl.when(pl.col("year") < 1980).then(pl.lit("before 1980"))
                             .otherwise(pl.lit("from 1980")))  # fmt: skip
    ends = Trellis(some, wrap="half", panel_height=220)
    ends.line(x="year", y="life_expect", color="country", label="end")
    ends.save_html(out / "ends.html")
    y05 = gapminder.filter(pl.col("year") == 2005)
    notes = Trellis(y05, wrap="region", cols=3, panel_height=200).points(
        x="fertility", y="life_expect").text(x="fertility", y="life_expect", text="country",
                                             repel=True)  # fmt: skip
    notes.annotate("Long lives", x=1.5, y=82, panel="Europe & Central Asia", dx=40, dy=20)
    notes.annotate("Replacement", x=2.1, dx=4)
    notes.save_html(out / "notes.html")
    # pins, the arrow keys, comparing (panels.mjs)
    countries = Trellis(gapminder, wrap="country", rows=2, cols=4, panel_height=110)
    countries.line(x="year", y="life_expect", color="region").save_html(out / "pins.html")
    # the settings panel left out (settings.mjs)
    Trellis(gapminder, wrap="region", controls=False).points(
        x="fertility", y="life_expect").save_html(out / "nocontrols.html")  # fmt: skip
    # hexagons, contours, rugs and segments (marks.mjs)
    Trellis(gapminder, wrap="region", cols=3, panel_height=180).hexbin(
        x="fertility", y="life_expect", bins=14).save_html(out / "hexbin.html")  # fmt: skip
    penguins = load("penguins")
    (Trellis(penguins, wrap="island", cols=3, panel_height=220)
     .points(x="bill_length_mm", y="bill_depth_mm", color="species", opacity=0.4)
     .contour(x="bill_length_mm", y="bill_depth_mm", color="species", levels=4)
     .rug(x="bill_length_mm", y="bill_depth_mm", color="species")
     .save_html(out / "contours.html"))  # fmt: skip
    gx, gy = np.meshgrid(np.linspace(0, 30, 31), np.linspace(0, 20, 21), indexing="ij")
    hills = [pl.DataFrame({"x": gx.ravel(), "y": gy.ravel(), "k": k,
                           "height": (100 - (gx.ravel() - 15) ** 2 - gy.ravel() ** 2 / k)})
             for k in (1, 4)]  # fmt: skip
    Trellis(pl.concat(hills), wrap="k", panel_height=260).contour(
        x="x", y="y", z="height", levels=[-50, 0, 50], width=2,
    ).save_html(out / "valuecontours.html")  # fmt: skip
    Trellis(penguins, wrap="island", cols=3, panel_height=220).contour(
        x="bill_length_mm", y="bill_depth_mm", fill=True,
    ).save_html(out / "filled.html")  # fmt: skip
    change = gapminder.filter(pl.col("year").is_in([1955, 2005])).pivot(
        on="year", index=["country", "region"], values=["fertility", "life_expect"])  # fmt: skip
    Trellis(change, wrap="region", cols=3, panel_height=180).segments(
        x="fertility_1955", y="life_expect_1955", x2="fertility_2005", y2="life_expect_2005",
        tooltip=["country"]).save_html(out / "segments.html")  # fmt: skip
    layouts(out)
    many_columns(out)
    lassos(out)
    saved_links(out)
    views(out)
    keyboard(out)
    figures(out)
    equal_units(out)
    min_span(out)
    embeds(out)


def lassos(out: Path) -> None:
    """A lasso and marks clicked, selected in Python, and the rows Python selects
    (``<name>.selected.json``): the browser selects as many marks (lasso.mjs)."""

    gapminder = load("gapminder")
    tri = [(2.0, 50.0), (7.0, 50.0), (4.0, 80.0), (2.5, 70.0)]
    first = gapminder.row(0, named=True)
    for name, chosen in {"lasso": {"lasso": tri},
                         "clicked": {"at": [(first["fertility"], first["life_expect"])],
                                     "panel": str(first["year"])}}.items():  # fmt: skip
        t = Trellis(gapminder, wrap="year", cols=4, panel_height=150)
        t.points(x="fertility", y="life_expect", color="region", size=6)
        t.select(**chosen)
        t.save_html(out / f"{name}.html")
        (out / f"{name}.selected.json").write_text(json.dumps(len(t.selected())))


def figures(out: Path) -> None:
    """Different plots in one figure (concat.mjs): a scatter linked with a histogram, a box
    plot under them, two columns of 2 and 1 shares (``concat.html``); where Python's image
    puts each plot across a figure 824 px wide, as the page is at 856 (``concat.json``);
    three plots whose legends the figure collects (``concat-legend.html``); two plots that
    share their ranges beside one that doesn't (``concat-shared.html``); a grid with an
    empty cell (``concat-blank.html``, ``concat-blank.json``)."""
    import re

    from anytrellis import concat, link

    cars = load("cars")
    a = Trellis(cars, wrap="origin", title="Weight and mpg").points(x="weight", y="mpg")
    b = Trellis(cars, title="Horsepower").hist(x="horsepower")
    c = Trellis(cars, title="mpg by origin").box(x="origin", y="mpg")
    link(a, b)
    fig = concat(a, b, c, cols=2, widths=[2, 1], title="Cars")
    fig.save_html(out / "concat.html")
    placed = re.findall(r'<svg x="([\d.]+)" y="[\d.]+" width="([\d.]+)"', fig._svg(824, "light"))
    (out / "concat.json").write_text(json.dumps([[float(x), float(w)] for x, w in placed]))
    # the legends collected (concat-legend.html): the same colours in two plots, a third
    # without a legend; the figure shows one legend, its clicks choose in both
    d = Trellis(cars, wrap="origin", title="Weight").points(x="weight", y="mpg", color="origin")
    e = Trellis(cars, title="Horsepower").hist(x="horsepower", color="origin")
    f = Trellis(cars, title="Acceleration").hist(x="acceleration")
    concat(d, e, f, cols=3, legend="collect").save_html(out / "concat-legend.html")
    # an empty cell, its row shared with nothing (concat-blank.html)
    g, h, i = (Trellis(cars.filter(pl.col("origin") == o), title=o).points(x="weight", y="mpg")
               for o in ("Europe", "Japan", "USA"))  # fmt: skip
    blank = concat(g, None, h, i, cols=2, share_x="col", share_y="row")
    blank.save_html(out / "concat-blank.html")
    placed = re.findall(r'<svg x="([\d.]+)" y="[\d.]+" width="([\d.]+)"', blank._svg(824, "light"))
    (out / "concat-blank.json").write_text(json.dumps([[float(x), float(w)] for x, w in placed]))
    # ranges shared (concat-shared.html): light and heavy cars zoom together, the third alone
    light = Trellis(cars.filter(pl.col("weight") < 3000), title="Light").points(
        x="horsepower", y="mpg")  # fmt: skip
    heavy = Trellis(cars.filter(pl.col("weight") >= 3000), wrap="origin", title="Heavy").points(
        x="horsepower", y="mpg")  # fmt: skip
    alone = Trellis(cars, title="All").points(x="horsepower", y="mpg")
    shared = concat(light, heavy, share_x=True, share_y=True)
    concat(shared, alone, widths=[2, 1]).save_html(out / "concat-shared.html")
    # colours shared (concat-colors.html): origins that differ, and mpg's range, one legend each
    west, east = (Trellis(cars.filter(pl.col("origin") != o), title=f"Without {o}").points(
        x="weight", y="mpg", color="origin") for o in ("Japan", "Europe"))  # fmt: skip
    low, high = (Trellis(cars.filter(keep)).points(x="weight", y="horsepower", color="mpg")
                 for keep in (pl.col("mpg") < 25, pl.col("mpg") >= 20))  # fmt: skip
    concat(west, east, low, high, cols=2, share_color=True, legend="collect").save_html(
        out / "concat-colors.html")  # fmt: skip


def min_span(out: Path) -> None:
    """Noise beside a signal, y free and at least 0.02 wide (minspan.mjs)."""
    import numpy as np

    x = np.arange(60.0)
    noise = np.random.default_rng(1).uniform(-1e-12, 1e-12, 60)
    data = {"x": np.r_[x, x], "y": np.r_[noise, x / 60 - 0.5],
            "g": ["noise"] * 60 + ["signal"] * 60}  # fmt: skip
    t = Trellis(data, wrap="g", cols=2).line(x="x", y="y")
    t.axis("y", share=False, min_span=0.02).save_html(out / "min-span.html")
    # coefficients about zero, one panel all above it, sliced: fitted, zero stays in the middle
    t = Trellis(data | {"y": np.r_[x / 60, 3 - x / 15]}, wrap="g", cols=2).bars(x="x", y="y")
    t.axis("y", share="sliced", midpoint=0).save_html(out / "midpoint.html")


def equal_units(out: Path) -> None:
    """Equal units (equal.mjs), x and y in mm: two maps sharing both ranges
    (``equal.html``), each free (``equal-free.html``), at a height given that widens x
    (``equal-height.html``), and two maps in a figure that zoom together
    (``equal-concat.html``); ``equal.json``: each plot's ranges as Python's image shows them."""

    from anytrellis import concat
    from anytrellis.figure import _ranges, layout

    def map_of(name: str, nx: int, ny: int) -> pl.DataFrame:
        cells = [(name, 20.0 * i, 15.0 * j, i * j) for i in range(nx) for j in range(ny)]
        return pl.DataFrame(cells, schema=["map", "x", "y", "v"], orient="row")

    same = pl.concat([map_of("a", 15, 13), map_of("b", 15, 13)])
    free = pl.concat([map_of("a", 15, 13), map_of("b", 5, 13)])

    def plot(data: pl.DataFrame, **kw: Any) -> Trellis:
        return Trellis(data, wrap="map", cols=2, aspect="equal", **kw).rect(
            x="x", y="y", color="v")  # fmt: skip

    plots = {
        "equal": plot(same),
        "equal-free": plot(free).axis("both", share=False),
        "equal-height": plot(same, panel_height=150),
    }
    ranges = {}
    for name, t in plots.items():
        t.save_html(out / f"{name}.html")
        spec, _ = t._scene()
        ranges[name] = _ranges(spec, layout(spec, 900), {})
    (out / "equal.json").write_text(json.dumps(ranges))
    one, two = (Trellis(map_of(n, 15, 13), title=n, aspect="equal").rect(x="x", y="y", color="v")
                for n in ("measured", "modelled"))  # fmt: skip
    concat(one, two, share_x=True, share_y=True, share_color=True).save_html(
        out / "equal-concat.html")  # fmt: skip


def embeds(out: Path) -> None:
    """A site's page (embed.mjs): an empty ``<main>``, the code from ``save_bundle`` beside it
    (``embed/``), and plots to put in it (``embed.json``: one, a figure with one legend, a
    link, and one of a data version the code can't read)."""

    from anytrellis import concat, link, save_bundle

    save_bundle(out / "embed")
    (out / "embed.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<link rel='stylesheet' href='embed/widget.css'></head><body><main></main>"
        "<script src='embed/standalone.js'></script><script src='embed/standalone.js'></script>"
        "</body></html>",
        encoding="utf-8",
    )
    cars = load("cars")

    def plot() -> Trellis:
        return Trellis(cars, panel_height=150).points(x="weight", y="mpg", color="origin")

    one = plot().embed_html()
    parts = {
        "one": one,
        "figure": concat(plot(), plot(), legend="collect").embed_html(),
        "link": link(plot(), plot()).embed_html(cols=2),
        "unread": one.replace('"version": 2', '"version": 99', 1),
        "old": _as_before(one),
        "newer": re.sub(r'"package_version": "[^"]*"', '"package_version": "999.0"', one),
    }
    (out / "embed.json").write_text(json.dumps(parts), encoding="utf-8")


def _as_before(embed: str) -> str:
    """An embed as 0.12 wrote it: its data not compressed, in a script."""
    import base64
    import html
    import re
    import zlib

    found = re.search(r"data-plot='(.*?)'", embed)
    assert found
    payload = json.loads(html.unescape(found[1]))
    payload["spec"]["version"] = 1
    for k, text in payload["buffers"].items():
        kind, _, small = text.rpartition(",")
        data = base64.b64decode(small)
        payload["buffers"][k] = base64.b64encode(zlib.decompress(data) if kind else data).decode()
    data = json.dumps(payload).replace("<", "\\u003c")
    return ("<div class='anytrellis-embed'><script type='application/json'>"
            f"{data}</script></div>")  # fmt: skip


def keyboard(out: Path) -> None:
    """The arrow keys among marks and the table view (keys.mjs): cars by origin, with the
    table view Python gives and each panel's points with a weight and an mpg
    (``keys.json``); two lines in one panel (``keys-line.html``)."""

    cars = load("cars")
    t = Trellis(cars, wrap="origin", title="Cars").points(x="weight", y="mpg", tooltip=["name"])
    t.save_html(out / "keys.html")
    drawn = cars.filter(pl.col("weight").is_not_null() & pl.col("mpg").is_not_nan())
    counts = {o: drawn.filter(pl.col("origin") == o).height for o in t.panels()}
    (out / "keys.json").write_text(json.dumps({"table": t._table_view(), "points": counts}))
    two = pl.DataFrame({"x": [0, 1, 2, 0, 1, 2], "y": [1.0, 2.0, 1.0, 5.0, 6.0, 5.0],
                        "series": ["a", "a", "a", "b", "b", "b"]})  # fmt: skip
    lines = Trellis(two, title="Two lines").line(x="x", y="y", color="series")
    lines.save_html(out / "keys-line.html")


def views(out: Path) -> None:
    """A paged wrap with views kept in Python (views.mjs): "warm" (sorted, filtered, a page
    on), "zoomed" (the first half of x) and "pinned"; per view, the panels Python shows and
    its zoom (``views.json``)."""

    t = Trellis(pl.DataFrame(sensors(stations=60, sensors=1, hours=48)), wrap="station",
                rows=2, cols=4, title="Stations")  # fmt: skip
    t.line(x="time", y="temp", width=1)
    spec, _ = t._scene()
    lo, hi = spec["panels"][0]["x"]
    t.sort_panels("mean temp", descending=True).filter_panels(**{"mean temp": (8, None)})
    t.show_page(2).save_view("warm")
    t.sort_panels(None).filter_panels().show_page(1)
    t.save_view("zoomed", {"zoom": {"x": [[0, [lo, (lo + hi) / 2]]], "y": []}})
    t.pin("station 7").save_view("pinned").unpin()
    want = {}
    for name in t.views:
        t.show_view(name)
        panels = [t.panels().index(n) for n in t.shown_panels()]
        want[name] = {"panels": panels, "zoom": t.views[name]["zoom"]}
    t.sort_panels(None).filter_panels().unpin().show_page(1)
    t._start_zoom = None  # the page opens as the plot starts
    t._view = None
    t.save_html(out / "views.html")
    (out / "views.json").write_text(json.dumps(want))


def paged_db(out: Path) -> None:
    """paged.html's plot reading DuckDB (``load="pages"``), saved a few panels at a time
    (paging.mjs: every page of it draws, turns, sorts and filters as paged.html's)."""
    import duckdb

    import anytrellis.plot as plot

    readings = pl.DataFrame(sensors(stations=150, sensors=1, hours=24 * 7))
    rel = duckdb.from_arrow(readings.to_arrow())
    paged = Trellis(rel, wrap="station", title="150 stations", load="pages")
    paged.line(x="time", y="temp", width=1)
    chunk = plot.CHUNK_ROWS
    plot.CHUNK_ROWS = 2000  # chunks of 12 panels
    try:
        paged.save_html(out / "paged-db.html")
    finally:
        plot.CHUNK_ROWS = chunk


def saved_links(out: Path) -> None:
    """Plots linked in a saved page (savedlink.mjs): cars' weight and mpg beside a histogram
    of horsepower per origin, with a brush made in Python and the shares Python's link fills
    the bars to (``link-saved.json``); and a link on="country" of two plots reading DuckDB
    (``load="pages"``), with the marks the second lights (``link-db.json``)."""

    import duckdb
    import numpy as np

    from anytrellis import link
    from anytrellis.linking import highlight_message

    cars = load("cars")
    scatter = Trellis(cars, title="Weight and mpg").points(x="weight", y="mpg")
    counts = Trellis(cars, wrap="origin", cols=3, title="Horsepower").hist(x="horsepower")
    both = link(scatter, counts)
    scatter.select(x=(2000, 3000), y=(20, 40))
    message, buffers = highlight_message(counts._highlight_entries(), counts._highlight)
    shares = [None if e is None or "fraction" not in e
              else np.frombuffer(buffers[e["fraction"]], dtype=np.float32).tolist()
              for e in message["layers"]]  # fmt: skip
    both.save_html(out / "link-saved.html", cols=2)
    (out / "link-saved.json").write_text(json.dumps(shares))
    known = cars.drop_nulls(["mpg", "horsepower"])
    a = Trellis(known, title="Weight", panel_height=200).points(x="weight", y="mpg")
    b = Trellis(known, title="Horsepower", panel_height=200).hist(x="horsepower", binwidth=10)
    c = Trellis(known, title="Displacement", panel_height=200).points(x="acceleration",
                                                                     y="displacement")  # fmt: skip
    combined = link(a, b, c, combine="all")
    a.select(x=(3000, 4000))
    c.select(x=(15, 18))
    combined.save_html(out / "link-combine.html")
    gapminder = load("gapminder")
    rel = duckdb.from_arrow(gapminder.to_arrow())
    years = Trellis(rel, wrap="year", rows=1, cols=3, load="pages")
    years.points(x="fertility", y="life_expect")
    growth = Trellis(rel, wrap="region", rows=1, cols=3, load="pages")
    growth.line(x="year", y="pop", color="country")
    db = link(years, growth, on="country")
    years._scene()
    years.select(x=(6, 9), y=(20, 40), panel="1955")
    memory = Trellis(gapminder, wrap="year", rows=1, cols=3).points(x="fertility", y="life_expect")
    memory.select(x=(6, 9), y=(20, 40), panel="1955")
    chosen = memory.selected()["country"].unique().to_list()
    db.save_html(out / "link-db.html")
    lit = gapminder.filter(pl.col("country").is_in(chosen) & pl.col("pop").is_not_null()).height
    (out / "link-db.json").write_text(json.dumps({"countries": len(chosen), "rows": lit}))


def many_columns(out: Path) -> None:
    """Grids of more panels than fit: 40 columns, the same with a legend on the right, and
    100 rows (wide.mjs). A mark in the middle of every panel."""

    def grid(rows: int, cols: int) -> pl.DataFrame:
        cells = [(f"row {r}", f"c{c:02d}", x, 0.5 + (x - 0.5) * (c % 3 - 1))
                 for r in range(rows) for c in range(cols) for x in (0.0, 0.5, 1.0)]  # fmt: skip
        return pl.DataFrame(cells, schema=["r", "c", "x", "y"], orient="row")

    wide = Trellis(grid(2, 40), row="r", col="c", panel_height=120)
    wide.points(x="x", y="y").save_html(out / "wide.html")
    named = Trellis(grid(2, 40), row="r", col="c", panel_height=120).legend("right")
    named.points(x="x", y="y", color="r").save_html(out / "wide-legend.html")
    tall = Trellis(grid(100, 2), row="r", col="c", panel_height=120)
    tall.points(x="x", y="y").save_html(out / "tall.html")


def layouts(out: Path) -> None:
    """Panels placed by a layout table, sized by their range, columns repeated as rows, a
    paged wrap filled down its columns, axes hidden, ticks given, labels angled or none and in
    their periods, minor ticks,
    axes on either side, alternating, ticks alone and on every panel (layout.mjs), each with
    figure.py's boxes at the widths the browser may lay it out at (``<name>.boxes.json``)."""

    from anytrellis.figure import layout

    gapminder = load("gapminder")
    europe = pl.DataFrame(
        [("Iceland", 1, 1), ("Norway", 1, 4), ("Finland", 1, 5), ("Ireland", 2, 1),
         ("United Kingdom", 2, 2), ("Netherlands", 2, 3), ("Germany", 2, 4), ("Poland", 2, 5),
         ("France", 3, 2), ("Belgium", 3, 3), ("Switzerland", 3, 4), ("Austria", 3, 5),
         ("Portugal", 4, 1), ("Spain", 4, 2), ("Italy", 4, 4), ("Croatia", 4, 5),
         ("Georgia", 4, 7), ("Greece", 5, 5), ("Turkey", 5, 6)],
        schema=["country", "row", "col"], orient="row",
    )  # fmt: skip
    cars = load("cars").with_columns(cyl=pl.col("cylinders").cast(pl.String))
    weather = load("seattle_weather")
    plots = {
        "geo": Trellis(gapminder.filter(pl.col("region") == "Europe & Central Asia"),
                       wrap="country", layout=europe, panel_height=70)
        .area(x="year", y="life_expect"),
        "space": Trellis(cars, col="origin", space="free_x", panel_height=200)
        .axis("x", share="col")
        .bars(x="cyl", stat="count"),
        "repeat": Trellis(weather, repeat=["temp_max", "precipitation", "wind"],
                          labels={"temp_max": "High (°C)"}, space="free_y", height=420)
        .line(x="date", y="value", width=0.8),
        "downwards": Trellis(gapminder, wrap="country", rows=2, cols=3, direction="v",
                             panel_height=90).line(x="year", y="life_expect"),
        "hidden": Trellis(gapminder, wrap="region", cols=3, panel_height=90)
        .axis("both", show=False).line(x="year", y="life_expect", group="country"),
        "ticks": Trellis(gapminder, wrap="region", cols=3, panel_height=120)
        .axis("y", ticks={40: "forty years", 60: "sixty", 80: "eighty years"})
        .axis("x", every=10, spacing=40).line(x="year", y="life_expect", group="country"),
        "edge-labels": Trellis(pl.DataFrame({"x": [0, 50, 100] * 3, "y": [1, 3, 2] * 3,
                                      "s": ["a"] * 3 + ["b"] * 3 + ["c"] * 3}),
                        wrap="s", cols=3, panel_height=120)
        .axis("x", limits=(0, 100), ticks=[0, 50, 100]).line(x="x", y="y"),
        "angled": Trellis(load("barley"), wrap="site", cols=3, panel_height=110)
        .axis("x", angle=60).axis("y", labels="none").points(x="variety", y="yield"),
        "periods": Trellis(weather, panel_height=160)
        .axis("x", period=True, labels="every 2").line(x="date", y="temp_max", width=0.8),
        "minor": Trellis(weather, panel_height=160)
        .axis("both", minor=True).line(x="date", y="temp_max", width=0.8),
        "positions": Trellis(gapminder, wrap="region", cols=3, panel_height=120)
        .axis("y", ticks={40: "forty", 80: "eighty"}, minor=[40, 43.5, 51, 52.2, 66, 80])
        .axis("x", minor=[1957, 1963.5, 1990]).line(x="year", y="life_expect", group="country"),
        "sides": Trellis(load("cars"), wrap="cylinders", cols=3, panel_height=120)
        .axis("x", side="both").axis("y", side="right").points(x="weight", y="mpg"),
        "alternate": Trellis(load("barley"), wrap="site", cols=3, panel_height=110)
        .axis("both", panels="alternate").axis("x", angle=45).points(x="variety", y="yield"),
        "inner": Trellis(load("cars"), wrap="cylinders", cols=3, panel_height=120)
        .axis("x", panels="ticks").axis("y", panels="all").points(x="weight", y="mpg"),
    }  # fmt: skip
    for name, plot in plots.items():
        plot.save_html(out / f"{name}.html")
        spec, _ = plot._scene()
        boxes = {w: [[b.index, b.rect.x, b.rect.y, b.rect.w, b.rect.h,
                      [b.show_x, b.show_x_top, b.show_y, b.show_y_right, list(b.tick_edges)]]
                     for b in layout(spec, w).panels] for w in range(900, 1001)}  # fmt: skip
        (out / f"{name}.boxes.json").write_text(json.dumps(boxes))


def site_readings() -> pl.DataFrame:
    """Three sites (the higher their number, the higher their readings), each two sensors by
    three metrics; site C has no sensor b."""
    rng = np.random.default_rng(5)
    rows = []
    for k, site in enumerate("ABC"):
        for sensor in "ab":
            if site == "C" and sensor == "b":
                continue
            for metric in ("temp", "rain", "wind"):
                t = np.arange(50.0)
                rows.append(pl.DataFrame({"site": site, "sensor": sensor, "metric": metric, "t": t,
                                          "v": 10.0 * (k + 1) + rng.normal(0, 1, 50)}))  # fmt: skip
    return pl.concat(rows)


def dense_points(path: Path, n: int = 150_000) -> None:
    """Two panels of more points than anytrellis.detail.DENSE: drawn as cells."""
    rng = np.random.default_rng(3)
    cloud = {
        "x": rng.normal(size=2 * n),
        "y": rng.normal(size=2 * n),
        "kind": rng.choice(["a", "b"], 2 * n, p=[0.7, 0.3]),
        "half": np.repeat(["left", "right"], n),
    }
    Trellis(cloud, wrap="half", title="Dense").points(x="x", y="y", color="kind").save_html(path)


def many_plots(path: Path, gapminder: pl.DataFrame, count: int = 20) -> None:
    """A page as the documentation makes one: many plots (``embed_html``) between text,
    the bundle and its CSS once."""
    static = Path(anytrellis.__file__).parent / "static"
    css = (static / "widget.css").read_text(encoding="utf-8")
    script = (static / "standalone.js").read_text(encoding="utf-8")
    text = "<p style='height:500px'>Text between the plots.</p>"
    plots = []
    for i, year in enumerate(sorted(gapminder["year"].unique())[:count] * 2):
        if len(plots) == count:
            break
        rows = gapminder.filter(pl.col("year") == year)
        plot = Trellis(rows, wrap="region", panel_height=90, title=f"{year} ({i + 1})")
        plots.append(plot.points(x="fertility", y="life_expect").embed_html())
    body = text.join(plots)
    path.write_text(
        f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head>"
        f"<body>{body}<script>{script}</script></body></html>",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "pages"))
