# Colours, legends and order

## One colour, or a colour per value

`color=` takes a column or one colour:

| `color=` | Draws |
| --- | --- |
| a text or category column | a colour per category, from the palette, with a legend |
| a number column | a colour scale (a colormap), with a gradient legend |
| a hex colour (`"#d62728"`, `"#888"`, or with alpha `"#d6272880"`) | every mark of the layer in it |

```python exec="on" source="above" session="colours" html="true"
from anytrellis import Trellis
from anytrellis.datasets import load

cars = load("cars")
plot = Trellis(cars, wrap="origin", cols=3, panel_height=170)
plot.points(x="weight", y="mpg", color="year", size=5, tooltip=["name"])
plot
print(plot.embed_html())  # markdown-exec: hide
```

A number column you mean as categories (years, cylinder counts) gets a colour scale.
`as_category()` reads it as categories: a colour per value, from the palette, with a legend
of the values in order:

```python exec="on" source="above" session="colours" html="true"
plot = Trellis(cars, wrap="origin", cols=3, panel_height=170).as_category("cylinders")
plot.points(x="weight", y="mpg", color="cylinders", size=5, tooltip=["name"])
plot
print(plot.embed_html())  # markdown-exec: hide
```

The values are the levels, in order (`3, 4, 5, 6, 8`; negative numbers first), labelled as
numbers (`4`, not `4.0`), rows without one last as `(missing)`. The column is categories
everywhere in the plot: an axis gets a band per value, `group=` a series per value, and
`order("cylinders", [8, 6, 4])` orders them. With a database (`load="pages"`), the
database finds the values and selects by them.

## A palette

`palette=` gives the category colours, in the order of the categories:

```python exec="on" source="above" session="colours" html="true"
import polars as pl

kinds = ["sun", "fog", "drizzle", "rain", "snow"]
months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
monthly = (
    load("seattle_weather")
    .group_by("weather", year=pl.col("date").dt.year(), month=pl.col("date").dt.strftime("%b"))
    .agg(days=pl.len())
)
plot = (
    Trellis(monthly, wrap="year", cols=2, panel_height=130, title="Seattle weather",
            palette=["#e7ba52", "#c7c7c7", "#aec7e8", "#1f77b4", "#9467bd"])
    .order("month", months)
    .order("weather", kinds)
    .bars(x="month", y="days", color="weather")
)
plot
print(plot.embed_html())  # markdown-exec: hide
```

`palette=` also takes a name:

| Name | Colours |
| --- | --- |
| `"petroff10"` (the default), `"petroff8"`, `"petroff6"` | Petroff's, chosen to stay apart for readers with colour-vision deficiency and ranked by a survey of what people prefer; the first are the farthest apart, so a plot with few categories gets the most distinct ones |
| `"okabe-ito"` | Okabe and Ito's eight, made for colour-vision deficiency (black last) |
| `"observable10"` | Observable Plot's, the framed theme's |
| `"tab10"` | Tableau's ten, the default before and the classic theme's |

Rows whose category is missing are grey, and `(missing)` comes last in the legend. Another
colour: `palette={None: "red"}`. Beside missing rows, the named palettes use their own greys
last, so no category looks missing.

### More categories than colours

With more categories than the palette has colours, several share one. The plot then says so:
Python warns, and a chip in the header reads "40 categories share 10 colours". More colours
wouldn't help, as readers can't tell many more than ten apart. Instead:

- give each category a panel: `wrap="city"`;
- draw the lines in one colour with `group="city"`, and name them with `label="end"`;
- join the small categories in one, such as "other".

There is no note when something else tells the categories apart: a panel each, a place on an
axis, a name at the line's end, or a `shape=` or `dash=` of the same column. To repeat colours
on purpose, list them: `palette=["#1f77b4", "#ff7f0e"]`.

### Keep a category's colour

The palette's colours go to the categories in order, so a category's colour depends on
which others are in the plot. A dict gives categories their own, the same in every plot
that has them; the other categories take the palette's colours that are left:

```python exec="on" source="above" session="colours" html="true"
plot = Trellis(cars, wrap="cylinders", cols=5, panel_height=150,
               palette={"USA": "#d62728", "Europe": "#1f77b4"})
plot.points(x="weight", y="mpg", color="origin", size=5)
plot
print(plot.embed_html())  # markdown-exec: hide
```

## Number colours: `colormap()`

A number colour column runs along viridis, lowest to highest. `colormap()` picks another
colormap and how the values take it:

```python
plot.colormap("cividis")                         # another colormap
plot.colormap(["#ffffff", "#d62728"])            # your own, low to high
plot.colormap(scale="diverging", midpoint=0)     # change from zero
plot.colormap("Blues", scale="binned", bins=6)   # steps of round width
plot.colormap(scale="quantile", bins=4)          # four steps, a quarter of the values each
```

The colormaps are `"viridis"`, `"cividis"` (also for colour-vision deficiency) and
`"magma"`, dark to light; `"Blues"`, one hue; and `"RdBu"` and `"PuOr"`, which diverge from
a light middle. `"_r"` reverses any of them (`"viridis_r"`).

A **diverging** scale puts the colormap's middle at `midpoint=` and goes as deep on both
sides, so equal distances above and below look equally strong; the side with less range
doesn't reach its end. Its default is `"RdBu_r"`, red above the midpoint:

```python exec="on" source="above" session="colours" html="true"
gap = load("gapminder")
change = gap.with_columns(gap=pl.col("life_expect") - pl.col("life_expect").mean())
plot = Trellis(change, wrap="year", cols=4, panel_height=120,
               subtitle="Life expectancy above and below the average of all years")
plot.points(x="fertility", y="life_expect", color="gap", size=5, tooltip=["country"])
plot.colormap(scale="diverging", midpoint=0)
plot
print(plot.embed_html())  # markdown-exec: hide
```

A gradient is hard to read a value back from. A **binned** scale gives about `bins=`
steps of round width (`10–20`, `20–30`, ...), a colour each, and its legend lists them; a
**quantile** scale gives exactly `bins=` steps with as many values in each, for skewed
columns such as population. `format(color=)` writes the ranges:

```python exec="on" source="above" session="colours" html="true"
plot = Trellis(gap, wrap="year", cols=4, panel_height=120)
plot.points(x="fertility", y="life_expect", color="pop", size=5, tooltip=["country"])
plot.colormap("cividis", scale="quantile", bins=4).legend(format=".2s")
plot
print(plot.embed_html())  # markdown-exec: hide
```

### Hold the colours to a range

By default, the scale runs from the data's lowest value to its highest, so one outlier
changes every colour, and two plots of different data can't be compared by colour.
`limits=` sets the values at its two ends:

```python exec="on" source="above" session="colours" html="true"
plot = Trellis(change, wrap="year", cols=4, panel_height=120,
               subtitle="Life expectancy, held to 20 years above and below the average")
plot.points(x="fertility", y="life_expect", color="gap", size=5, tooltip=["country"])
plot.colormap(scale="diverging", limits=(-20, 20))
plot
print(plot.embed_html())  # markdown-exec: hide
```

Values outside take the end colours, and the legend marks the ends that stand for them
(`≤ -20`, `≥ 20`). Dragging on the gradient to such an end also selects the values beyond
it; from Python, that is `select(color=(10, None))`. Tooltips show the values as they are.

- Either end may be `None`, for the data's own: `limits=(0, None)`. `limits="auto"` goes
  back to the data's range.
- With `scale="binned"` and both limits, there are exactly `bins=` steps of even width
  between them. Add `midpoint=0` to colour them by their side of zero; a step with the
  midpoint inside it takes the middle colour.
- The limits hold for one number colour column. A plot with several refuses them, as does
  a quantile scale, whose steps come from the values.
- Plots with the same limits and colour column share one legend in
  `concat(..., legend="collect")`. To give the plots of a figure one scale over all their
  data, use [`share_color=True`](figures.md#one-colour-scale-for-several-plots).

!!! note "Looking for values out of range"

    A panel of more than 100,000 points is drawn as cells, each in the colour of the mean of
    its points, so a single value outside the limits may not show until you zoom in. See
    [Large data](large.md).

### Steps around a midpoint

A binned scale spreads its colours over its steps, lowest to highest, whatever the
colormap: with `"RdBu_r"` alone, the light middle is halfway along the data, not at zero.
Give `midpoint=` and the steps start from it, those above in one hue, those below in the
other, both sides equally deep:

```python exec="on" source="above" session="colours" html="true"
plot = Trellis(change, wrap="year", cols=4, panel_height=120,
               subtitle="Life expectancy above and below the average, in steps")
plot.points(x="fertility", y="life_expect", color="gap", size=5, tooltip=["country"])
plot.colormap(scale="binned", bins=8, midpoint=0)
plot
print(plot.embed_html())  # markdown-exec: hide
```

`midpoint="auto"` takes it away. A linear or a quantile scale has no midpoint.

With a database (`load="pages"`), only a binned scale works: a quantile one needs every
row's value.

## Order categories

Categories (panels, bands on an axis, colours) are in alphabetical order, except a pandas
`Categorical` or a Polars or DuckDB enum, which keep their own. `order()` sets it:

```python
plot.order("month", ["Jan", "Feb", "Mar"])              # these first, the rest after
plot.order("site", by="median", of="yield")             # by a summary of another column
plot.order("site", by="median", of="yield", descending=True)
```

The list may have levels that the data hasn't: they are ignored, and make no empty panel or
band. So one list of every month or site, in order, serves each plot. When none of them is
in the data, or one differs from the data's in case only (`"jan"` for `"Jan"`), a warning
says so.

Months are text, so they too would be alphabetical (Apr, Aug, Dec, ...). Listing them puts
them in calendar order, on the axis here:

```python exec="on" source="above" session="order" html="true"
from anytrellis import Trellis
from anytrellis.synthetic import sales

months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
plot = Trellis(sales(), wrap="store", panel_height=150)
plot.line(x="month", y="units", color="product").order("month", months)
plot
print(plot.embed_html())  # markdown-exec: hide
```

`by=` takes `"median"`, `"mean"`, `"min"`, `"max"`, `"sum"` or `"count"`. Ordering panels
by what they show, rather than by name, is what makes many patterns visible: see the
barley example in [Coming from Altair or lattice](from-altair-lattice.md#cleveland-and-lattice).

## The legend

The legend lists each colour column's categories, or its range. Hovering an entry makes
its marks stand out in every panel. Clicking an entry selects that colour's marks;
Shift+click adds or removes more (see [Select data](../tutorials/select.md)). A
double-click shows that colour alone, the others hidden, until you double-click it again
or press Esc.

A number colour's legend is a gradient: drag on it to select the marks whose values are in
that range, or from Python, `select(color=(low, high))`. A binned scale's entries each
select their range, and Shift+click widens it. A value on the edge between two steps
belongs to the upper one, in its colour and when you select.

```python
t = Trellis(cars, wrap="origin").points(x="weight", y="mpg", color="horsepower")
t.select(color=(100, 150))  # as dragging on the gradient from 100 to 150
t.selection["color"]        # (100.0, 150.0)
```

With more than 20 entries, the legend shows the first 20, how many more there are, and a
search box that finds the rest. Images show the first 20.

In a wrap whose last row is not full, the legend goes in the empty cells when it fits;
`legend()` puts it elsewhere or renames it (see [Layout](layout.md#the-legends-place)).

## Light and dark

The plot follows the notebook's theme: JupyterLab's, VS Code's or marimo's light and dark
themes, and these pages' (try the toggle at the top). Marks keep their colours; the
background, grid and text change.
