# Cheat sheet

All of anytrellis on one page, as code. Every block runs, in order, as one script (the
tests run it), so a line copied from here works. The guides linked in each section say
more; the [reference](reference/index.md) lists every argument. For an AI assistant,
[llms.txt](https://mluttikh.github.io/anytrellis/llms.txt) maps the documentation.

## A plot

```python
import polars as pl

from anytrellis import Trellis
from anytrellis.datasets import load

cars = load("cars")  # also barley, gapminder, penguins, seattle_weather, anscombe
t = Trellis(cars, wrap="origin")  # a panel per origin
t.points(x="weight", y="mpg", color="cylinders")
t  # the last line of a notebook cell shows it
```

```python
import anytrellis as at

at.points(cars, x="weight", y="mpg", wrap="origin")  # the same in one call
at.line(cars, x="weight", y="mpg"); at.bars(cars, x="origin", y="mpg", stat="mean")
at.area(cars, x="weight", y="mpg"); at.hist(cars, x="mpg"); at.density(cars, x="mpg")
at.box(cars, x="origin", y="mpg"); at.violin(cars, x="origin", y="mpg")
at.ecdf(cars, x="mpg"); at.hexbin(cars, x="weight", y="mpg")

import pandas as pd

pd.options.plotting.backend = "anytrellis"  # df.plot draws with anytrellis
cars.to_pandas().plot.scatter(x="weight", y="mpg", by="origin")  # by=: wrap=

import anytrellis.polars  # df.trellis on Polars tables (anytrellis.pandas: pandas)

cars.trellis.hist(x="mpg", color="origin")
```

See [Make a plot in one call](how-to/one-call.md).

Every method that adds or changes something returns the plot, so calls chain. The data
can be Polars, pandas, PyArrow, DuckDB, Ibis or a dict of arrays
([Plot your own tables](how-to/tables.md)).

## Facets

```python
gapminder = load("gapminder")
weather = load("seattle_weather")
grid = {"Spain": (2, 1), "France": (1, 1), "Germany": (1, 2)}  # or a table: country, row, col

Trellis(cars, wrap="origin", cols=3)  # panels wrapped into 3 columns
Trellis(cars, wrap="weight")  # a quantity: 4 ranges of about as many rows
Trellis(cars, wrap=at.cut("weight", [2500, 3500]))  # split at these; or how many: 6
Trellis(cars, wrap=at.cut("weight", width=1000))  # 1000 to 1999, 2000 to 2999, ...
Trellis(weather, wrap="date")  # times: a step that gives about 12 panels or fewer
Trellis(weather, wrap=at.period("date", "month"))  # or "week", "6 hours", "day of week", ...
Trellis(cars, row="origin", col="cylinders")  # a grid: origins by cylinders
Trellis(cars, row="origin", col="cylinders", empty="blank")  # cells without data left out
Trellis(cars, wrap="origin", empty="levels")  # a panel too for levels without rows
Trellis(cars, row="origin", col="cylinders", margins=True)  # "(all)" panels: "row", "col"
Trellis(cars, wrap=["origin", "cylinders"], strips="joined")  # one strip, "USA · 4"
Trellis(gapminder, wrap="country", strip_label="region")  # a column names each panel
Trellis(gapminder, wrap="country", strip_label="{country} ({region})")  # or a template
Trellis(cars, wrap="name", rows=3)  # pages of 3 rows; over 100 panels page anyway
Trellis(cars, wrap="cylinders", page="origin")  # a page per origin
Trellis(cars, wrap="name", direction="v")  # filled down the columns; "lb": from bottom left
Trellis(gapminder.filter(pl.col("country").is_in(list(grid))), wrap="country", layout=grid)
Trellis(weather, repeat=["temp_max", "wind"]).line(x="date", y="value")  # a row a column
```

See [Choose a facet layout](how-to/layout.md) and [Page through many
panels](how-to/pages.md).

## Scales and size

```python
Trellis(cars, wrap="origin").axis("y", share=False)  # also "row", "col", "page", "sliced"
Trellis(cars, wrap="origin").axis("both", share=False)  # every panel its own x and y
Trellis(cars, wrap="origin").axis("y", scale="log")  # also "sqrt", "symlog", "linear"
Trellis(cars, wrap="origin").axis("x", show=False)  # no x axis: no ticks, labels, title
Trellis(cars, wrap="origin", aspect=1)  # square panels; aspect="bank": slopes at 45°
Trellis(cars, aspect="equal")  # a unit of x as long as one of y: maps; zoomed too
Trellis(cars, col="origin", space="free_x").axis("x", share="col")  # widths by their x ranges
Trellis(cars, wrap="origin", panel_height=150)  # or height=600, the whole plot
Trellis(cars, wrap="origin", fit_y=True)  # y follows the data in view as x zooms
Trellis(cars, wrap="origin", panel_buttons=False)  # no open, pin, compare buttons on hover
Trellis(cars, wrap="origin", left_out_note=False)  # no "8 rows not shown" (see t.left_out)
Trellis(cars, wrap="origin", redundant=True)  # a colour column also as shapes and dashes
Trellis(cars, wrap="origin", alt="Heavier cars use more fuel.")  # for screen readers
Trellis(cars, wrap="origin").points(x="weight", y="mpg").description  # the one made for it
Trellis(cars, wrap="origin", controls=False)  # no settings panel (a page to publish)

t = Trellis(cars, wrap="origin").points(x="weight", y="mpg")
t.cols = 2  # each a setting of the settings panel, read back as it changes there
t.direction = "v"
t.space = "fixed"
t.aspect = 1
t.color = "cylinders"  # the layers' colour column (None: none)
t.title = "Fuel use"  # also t.subtitle, t.caption: each redraws the plot shown
t.panel_height = 160  # or t.height; a shape (t.aspect) set after it lets it go
print(t.code())  # the Python of the plot as it is now (the panel's "Copy as Python")
t.name_data(cars, "lib.read({file})", file="cars.csv")  # how code() writes a table a function made
t.axis("y", scale=("sqrt", "reverse"))  # high to low; "reverse" alone: a linear axis reversed
t.axis("y", limits=(0, None))  # y from 0; None: the data's own end
t.axis("y", scale="auto")  # one setting back as it starts; reset=True: all of the axis's
t.axis("y", min_span=0.02)  # each range at least 0.02 wide: noise stays flat
t.axis("y", min_span="auto", limits="auto", midpoint=0)  # 0 in the middle of each range
t.axis("y", midpoint="auto")
t.axis("y", spacing=60)  # ticks about 60 px apart (default 36; x: 80)
t.axis("x", every=5)  # a tick every 5; a time axis: every="1 month", "2 weeks"
t.axis("y", ticks={0: "none", 50: "half"})  # these ticks, or a list: [0, 25, 50]
t.axis("x", labels="angle", angle=60)  # also "flat", "wrap", "none", "every 2"
t.axis("y", minor=True)  # unlabelled ticks between the ticks; minor=4: in quarters
t.axis("x", minor=[0, 2.3, 5.1, 9.7])  # unlabelled ticks at these positions
t.axis("x", panels="all")  # every panel's axis; also "outer", "ticks", "alternate"
t.axis("x", side="both")  # under and over the panels; y: "left", "right", "both"
Trellis(weather).line(x="date", y="temp_max").axis("x", period=True)  # labels mid-month
t.as_category("cylinders")  # read numbers as categories
t.order("origin", ["USA", "Japan", "Europe"])  # levels in this order
t.order("origin", by="median", of="mpg", descending=True)  # mean, min, max, sum, count
```

See [Share or free the scales](how-to/scales.md) and [Log, sqrt, symlog and reversed
scales](how-to/log.md).

## Marks

```python
barley = load("barley")
penguins = load("penguins")
weather = load("seattle_weather")

Trellis(cars, wrap="origin").points(x="weight", y="mpg", color="cylinders", size=5,
                                    opacity=0.85, tooltip=["name"])
Trellis(cars).points(x="weight", y="mpg", tooltip={"name": None, "horsepower": ".0f"})
Trellis(barley, wrap="year").points(x="site", y="yield", jitter=0.3)  # spread in its band
Trellis(barley, wrap="year").points(x="site", y="yield", jitter="swarm")  # side by side
Trellis(barley, wrap="year").points(x="site", y="yield", color="variety", jitter="swarm",
                                    position="dodge")  # each colour in its own slot
Trellis(penguins, wrap="island").points(x="bill_length_mm", y="bill_depth_mm",
                                        color="species", shape="species",
                                        size="body_mass_g")  # size_range=(2, 14)
Trellis(cars, wrap="origin").points(x="weight", y="mpg",
                                    opacity="year")  # opacity_range=(0.15, 1)
Trellis(gapminder, wrap="region").line(x="year", y="pop", group="country",
                                       dash="country")  # or dash=(4, 3), every line
Trellis(gapminder, wrap="region").line(x="year", y="life_expect", group="country",
                                       width="pop")  # width_range=(0.5, 5)
Trellis(gapminder, wrap="region").line(x="year", y="life_expect", group="country",
                                       width=1)  # step="post", "pre" or "mid"
Trellis(barley, wrap="site").as_category("year").bars(
    x="variety", y="yield", color="year", position="dodge")  # "stack", "fill", "identity"
Trellis(barley, wrap="site").bars(x="yield", y="variety",  # a category y: horizontal
                                  stat="mean")  # of the rows there; "sum", "median", "count"
Trellis(gapminder, wrap="region").area(x="year", y="pop", group="country")  # stacked
Trellis(weather, wrap="weather").band(x="date", ymin="temp_min", ymax="temp_max")
Trellis(barley, wrap="year").rect(x="site", y="variety", color="yield")  # tiles
Trellis(weather, wrap="weather").segments(x="date", y="temp_min", y2="temp_max")  # x2=
Trellis(weather).segments(x="date", y="temp_min", y2="temp_max", arrow="end")  # "start", "both"
Trellis(cars, wrap="origin").text(x="weight", y="mpg", text="cylinders", size=9)
Trellis(cars, wrap="origin").text(x="weight", y="mpg", text="name", repel=True)  # apart
Trellis(gapminder).line(x="year", y="life_expect", group="country",
                        label="end")  # names at the ends, no legend
Trellis(weather, wrap="weather").horizon(x="date", y="temp_max", bands=3)

t = Trellis(cars, wrap="origin").points(x="weight", y="mpg")
t.rule(y=30, dash=(4, 3))  # a line across every panel
t.rule({"origin": ["USA", "Japan"], "goal": [25, 35]}, y="goal")  # a line per panel
t.annotate("Light and frugal", x=2000, y=40, panel="Japan", dx=30, dy=10)  # a note
Trellis(cars, wrap="origin").points(x="weight", y="mpg", facet="exclude")  # grey context
```

Every mark takes `facet=`: `"auto"`, `"include"`, `"all"` (every row in every panel) or
`"exclude"` (the other panels' rows), and `name=`. See [Draw lines, points and
bars](how-to/marks.md) and [Draw areas, bands, rects, segments and text](how-to/more-marks.md).

## Summaries

Computed per panel (and per colour), on the shared scales:

```python
Trellis(penguins, wrap="island").hist(x="body_mass_g", color="species", bins=30)
Trellis(penguins, wrap="island").hist(x="body_mass_g", stat="percent")  # or "density"
Trellis(penguins, wrap="island").density(x="body_mass_g", color="species", fill=True)
Trellis(penguins, wrap="island").box(x="species", y="body_mass_g")
Trellis(penguins, wrap="island").violin(x="species", y="body_mass_g")
Trellis(penguins, wrap="island").errorbar(x="species", y="body_mass_g")  # extent="sd"
Trellis(penguins, wrap="island").errorbar(x="species", y="body_mass_g", level=(0.66, 0.95))
Trellis(penguins, wrap="island").bars(x="species", stat="count")  # rows at each x
Trellis(penguins, wrap="island").bars(x="species", y="body_mass_g", stat="mean")  # sum, median
Trellis(penguins, wrap="island").ecdf(x="body_mass_g", color="species")  # complementary=True
Trellis(cars, wrap="origin").points(x="weight", y="mpg").smooth(x="weight", y="mpg")
Trellis(cars, wrap="origin").smooth(x="weight", y="mpg", method="linear", se=False)
Trellis(penguins, wrap="island").density(x="body_mass_g").rug(x="body_mass_g")  # y=, both
Trellis(gapminder, wrap="region").hexbin(x="fertility", y="life_expect", bins=20)
Trellis(penguins, wrap="island").contour(x="bill_length_mm", y="bill_depth_mm", levels=5)
Trellis(penguins, wrap="island").contour(x="bill_length_mm", y="bill_depth_mm", fill=True)
# lines of a column's values on a grid (every x with every y): .contour(x=, y=, z="height")
```

See [Show distributions](how-to/distributions.md) and [Fit a smooth line](how-to/smooth.md).

## Every pair of columns

```python
from anytrellis import pairs

p = pairs(penguins, ["bill_length_mm", "bill_depth_mm", "body_mass_g"], color="species",
          diag="hist", corner=True)  # a Pairs, which is a Trellis
p.selected()  # the brushed rows
```

See [Plot every pair of columns](how-to/pairs.md).

## Colours and legend

```python
Trellis(penguins, palette={None: "red"})  # missing categories: grey unless given
Trellis(cars, wrap="origin", palette="okabe-ito")  # petroff10, observable10, tab10, ...
Trellis(cars, wrap="cylinders", palette={"USA": "#1f77b4", "Japan": "#d62728"}).points(
    x="weight", y="mpg", color="origin")  # these colours for these categories

t = Trellis(cars, wrap="origin").points(x="weight", y="mpg", color="horsepower")
t.colormap("cividis")  # number colours: viridis, magma, Blues, RdBu, PuOr, "_r" reversed
t.colormap(scale="diverging", midpoint=100)  # also "binned" and "quantile", bins=5
t.colormap(scale="binned", midpoint=100)  # steps either side of it
t.colormap(limits=(50, 200))  # the ends of the scale; values outside: the end colours
t.legend("right", title="Power (hp)")  # "auto", "top", "bottom", "right", "none"
t.select(color=(100, 150))  # a number colour's range: as dragging on its gradient
Trellis(cars, wrap="origin", legend="none")
```

See [Colours, legends and order](how-to/colours.md).

## Words and numbers

```python
t = Trellis(cars, wrap="origin",
            title="Heavier cars use more fuel",
            subtitle="Fuel economy against weight, 1970 to 1982",
            caption="Source: UCI auto-mpg",
            labels={"mpg": "Fuel economy (mpg)", "weight": "Weight (lb)"})
t.points(x="weight", y="mpg", color="horsepower")
t.axis("x", title="Weight", format=",.0f")  # over its label; title="": none
t.axis("y", format=".1f")  # d3-format; times strftime: "%b %Y"
t.legend(format=".0f")  # a number colour legend's values
```

## The look

```python
from anytrellis import Theme, get_theme, set_theme

Trellis(cars, wrap="origin", theme="framed")  # "minimal" (the default), "framed", "classic"
Trellis(cars, wrap="origin", theme=Theme("minimal", grid="both", panel_gap=16))
set_theme("framed")  # every plot from now on
set_theme(strip_fill=True)  # the minimal theme, one setting changed
set_theme(context="talk")  # text, lines and points 1.5 times: "paper", "notebook", "poster"
set_theme(font_size=14)  # px; "auto": 12, 11 in narrow panels, 13 in an opened one
set_theme(redundant=True)  # every plot: colour columns also as shapes and dashes
get_theme()
set_theme()  # back to minimal
```

See [Theme and set_theme](reference/theme.md).

## Selection and panels

```python
t = Trellis(gapminder, wrap="year", link="country")  # a selection follows each country
t.points(x="fertility", y="life_expect", color="region")
t.select(x=(1, 3), panel="1955")  # as a brush in the browser; select() clears it
t.select(color=["Europe & Central Asia"])  # as clicking the legend
t.select(lasso=[(1, 50), (3, 50), (2, 70)])  # inside a lasso, its corners
t.select(at=[(1.9, 80.1)], panel="2005")  # the mark there, as clicking it
t.combine = "all"  # with link=: a selection per panel, the countries in all; also Trellis(combine="all")
t.select(x=(5, 9), panel="2005")  # one more; select(panel="2005") clears it
t.selection  # what is selected (combined: a list, one per panel)
t.selected()  # the selected rows, as the same kind of table

t.panels()  # the panels' names
t.open("2005")  # one panel alone; t.close() goes back
t.focused  # the opened panel's name
t.close()
t.compare("1955")  # 1955's marks, grey (bars outlined), in every other panel; compare() stops
t.compared  # what the panels are compared with
# in a grid: t.compare(row="1931"), t.compare(col="Morris"), or both
# less the reference: t.compare("1955", show="difference"), or show="percent"
# then, in pages, the least like it first: t.sort_panels("difference", descending=True)
t.compare()
```

```python
from anytrellis import link

a = Trellis(cars, wrap="origin").points(x="weight", y="mpg")
b = Trellis(cars, wrap="origin").hist(x="horsepower")
both = link(a, b)  # a brush in one selects in both; link(a, b, on="name") by a key
both.combine = "all"  # each keeps its selection: the rows in both; also link(a, b, combine="all")
both.clear()  # clear the selections
html = both.to_html()  # one page of both, linked without a kernel
both.unlink()
```

```python
from anytrellis import Concat, concat

c = Trellis(cars).box(x="origin", y="mpg")
(a | b) / c  # a figure: a and b side by side, c under them
figure = concat(a, b, c, cols=2, widths=[2, 1], title="Cars")  # a grid; a Concat
figure.plots  # its plots, row by row
concat(a, None, b, c, cols=2)  # None: an empty cell
concat(a, b, align=False)  # panels not lined up: each plot as it is alone
concat(a, b, legend="collect")  # one legend under the figure, its clicks in each plot
concat(a, b, share_y=True)  # one y range for both ("row", "col": in each row, column)
concat(a, b, share_color=True, legend="collect")  # one colour scale, one legend
(a | b).share(x=True)  # the same, on a figure made with | or /
figure.save_html("figure.html")  # one page; to_html() as text
figure.save_svg("figure.svg")  # one image; save_png too
assert isinstance(figure, Concat)
```

See [Select data and use it in Python](tutorials/select.md) and
[Link plots](how-to/link.md); figures: [one figure](how-to/figures.md).

## Many panels

```python
from anytrellis import synthetic

t = Trellis(synthetic.sensors(stations=120), wrap="station")  # over 100 panels: pages
t.line(x="time", y="temp", color="sensor")
t.pages, t.page, t.page_names  # how many pages, the one shown, their names
t.show_page(2)
t.stats()  # rows, mean, median, min, max, sd and trend of each panel (any plot: its table)
t.sort_panels("trend temp", descending=True)
t.filter_panels("station 1", **{"mean temp": (10, None)})  # filter_panels() clears
t.panel_stats({"station": ["station 1", "station 2"], "region": ["north", "south"]})
t.shown_panels()  # the panels on the page shown
t.pin("station 7")  # first on every page, whatever the sort and filters
t.pinned  # the pinned panels; t.unpin("station 7"), or t.unpin() for all
t.paging  # the page, sort and filters shown
t.save_view("warming")  # the sort, filters, pins, page and zoom shown, kept by name
t.show_view("warming")  # and shown again; the bar's Views menu lists them
t.views  # {"warming": {...}}; t.drop_view("warming") forgets one
```

`synthetic.sales()` and `synthetic.scatter()` make other test tables. See [Page through
many panels](how-to/pages.md).

## Large data and databases

```python
import duckdb
import polars as pl

frame = pl.DataFrame(synthetic.sensors(stations=200))
table = duckdb.sql("select * from frame")  # or a Polars LazyFrame, an Ibis table
t = Trellis(table, wrap="station", load="pages")  # reads the page shown, not every row
t.line(x="time", y="temp")
```

Lines of over 20,000 points and dense points are drawn at a level of detail; zooming
reads more. `renderer="webgl2"` (or `"webgpu"`, `"canvas2d"`, default `"auto"`) picks
how the plot is drawn. See [Plot large data](how-to/large.md).

## Share

```python
t = Trellis(cars, wrap="origin").points(x="weight", y="mpg")
t.save_html("cars.html")  # opens in a browser, no Python needed; t.to_html() as text
t.embed_html()  # for a page of your own (docs, a web app), as text; figures and links too
at.save_bundle("docs/assets")  # the code such a page loads once: standalone.js, widget.css
t.save_svg("cars.svg", width=800)  # drawn in Python, no browser
t.save_png("cars.png", scale=2)  # needs pip install "anytrellis[png]"
t.save_svg("figure.svg", width="180mm")  # sizes for print: mm, cm, in, pt
t.save_png("figure.png", width="180mm", dpi=300)  # 300 pixels an inch, recorded in it
t.save_pdf("figure.pdf", width="180mm")  # vector; needs pip install "anytrellis[pdf]"
t.save_pdf("pages.pdf", pages="all")  # a paged plot: every page in one PDF (or [1, "north"])
t.widget  # the notebook widget that shows the plot
```

See [Share a plot](how-to/share.md).

## Mouse and keys

Click a plot first, then:

| Do | To |
| --- | --- |
| Scroll, drag | zoom x, pan (Shift+scroll: zoom y; on an axis: that axis alone) |
| Shift+drag, ++z++ | box zoom |
| ++s++, ++l++ | drag selects with a brush, a lasso; a click selects a mark |
| Hover, click | the values there (lines by colour: every one at that x); a click pins them |
| Double-click a panel, ++enter++ | see it alone; ++backspace++ back |
| ++page-up++ ++page-down++ | previous or next panel, or page |
| ++y++ | fit y to the data in view |
| ++r++, ++u++ | reset the zoom, undo it |
| ++esc++ | unpin, clear the selection |
| ++left++ ++right++ ++up++ ++down++, ++home++ ++end++ | in a panel opened: step through its marks, said to a screen reader |
| ++t++ | the plot as a table: each panel's statistics and, when few, the rows |
| ++e++, ++f++, ++question++ | export, full screen, help |

See [Mouse and keys](reference/mouse-and-keys.md).
