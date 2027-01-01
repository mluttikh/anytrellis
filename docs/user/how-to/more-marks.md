# Draw areas, bands, rects, segments and text

## Areas

`area()` fills under a line, down to zero. With a category `color=`, areas stack, so the
top edge is the total; `position="fill"` stacks them as shares of the total at each x (up
to 100%), and `position="identity"` overlaps them instead:

```python exec="on" source="above" session="more" html="true"
import polars as pl

from anytrellis import Trellis
from anytrellis.datasets import load

gapminder = load("gapminder")
by_region = gapminder.group_by("region", "year").agg(pl.col("pop").sum())
plot = Trellis(by_region, panel_height=240, title="Population by region")
plot.area(x="year", y="pop", color="region", tooltip=["region"])
plot
print(plot.embed_html())  # markdown-exec: hide
```

A plot without a facet column is one panel: a trellis of one.

## Bands

`band()` fills between two columns: a range, an interval, an envelope.

```python exec="on" source="above" session="more" html="true"
weather = load("seattle_weather").with_columns(year=pl.col("date").dt.year())
plot = Trellis(weather, wrap="year", cols=2, panel_height=130,
               title="Seattle: each day's low to high").axis("x", share=False).axis("y", title="°C")
plot.band(x="date", ymin="temp_min", ymax="temp_max", color="#d62728", opacity=0.35)
plot
print(plot.embed_html())  # markdown-exec: hide
```

## Rects and heatmaps

`rect()` draws a tile per row, centred on x and y and one step of the data wide and high.
With a number `color=`, that is a heatmap:

```python exec="on" source="above" session="more" html="true"
daily = weather.with_columns(month=pl.col("date").dt.month(), day=pl.col("date").dt.day())
plot = Trellis(daily, wrap="year", cols=2, panel_height=130, title="Seattle: daily high (°C)")
plot.rect(x="day", y="month", color="temp_max", tooltip=["date"])
plot
print(plot.embed_html())  # markdown-exec: hide
```

`width=` and `height=` shrink the tiles (as a share of the step). With `x2=` and `y2=`, a
rect goes from (x, y) to (x2, y2) instead: periods, ranges, regions.

## Contour lines

`contour(z=)` draws lines of equal value, as a map draws height: where a column measured on
a grid of x and y is 30, 40, 50. Over a heatmap they give the colours values to read, and
the shape of the surface:

```python exec="on" source="above" session="more" html="true"
import numpy as np

gx, gy = np.meshgrid(np.linspace(0, 30, 61), np.linspace(0, 20, 41), indexing="ij")
x, y = gx.ravel(), gy.ravel()

def plate(minutes):  # a plate heated at two points, as the heat spreads (simulated)
    size = 6 + 2.4 * minutes
    near = lambda a, b: 6 / size * np.exp(-((x - a) ** 2 + (y - b) ** 2) / size)
    return pl.DataFrame({"x": x, "y": y, "minutes": minutes,
                         "temperature": 20 + 75 * near(9, 8) + 60 * near(20, 13)})

heat = pl.concat([plate(m) for m in (1, 4, 16)])
plot = Trellis(heat, wrap="minutes", cols=3, aspect="equal", strip_label="{minutes} min",
               title="A plate heated at two points (simulated)")
plot.rect(x="x", y="y", color="temperature", opacity=0.6)
plot.contour(x="x", y="y", z="temperature")
plot
print(plot.embed_html())  # markdown-exec: hide
```

Each line has its value written on it where it runs straight and clear of the others. A
line too short or too crowded has none: zoom in and it gets one, or hover it. Every panel
has the same levels, so a line means the same everywhere.

| Argument | Sets |
| --- | --- |
| `levels=10` | about how many levels, at round values; or the values, a list: `[25, 50]` |
| `label=` | `False`: no values on the lines; a [format](scales.md#write-the-values-axisformat), as `".1f"`: how they are written |
| `color=` | by default the text's colour, light or dark as the page; the `z` column itself colours each line by its level; a category column draws a set of lines for each |
| `width=1`, `opacity=1` | as for `line()` |

With `colormap(scale="binned", bins=10)` and `levels=10`, the lines are where the heatmap's
colours change. (A colour scale with a `midpoint=` or `limits=` has steps of its own: give
those as a list.)

The values must be on a grid: each x with each y, one value a place. The steps needn't be
even. Where a value is missing, the lines stop rather than guess, so a round plate or a
coast keeps its shape. Scattered points need interpolating onto a grid first (for example
with SciPy's `griddata`). Several values at one place need their mean, a facet or a
category `color=` to tell them apart.

The lines stand for no rows, so a brush selects none. With `load="pages"`, every panel's
grid is read at once, as the levels come from them all.

Without `z=`, `contour()` draws where the *rows* are thickest: see
[Show distributions](distributions.md#two-columns-at-once).

## Segments

`segments()` draws a line from (x, y) to (x2, y2) for each row: a change, a link, a move.
Give `x2=`, `y2=` or both; the one not given stays as it was, so `y2=` alone draws a
vertical line.

```python exec="on" source="above" session="more" html="true"
change = gapminder.filter(pl.col("year").is_in([1955, 2005])).pivot(
    on="year", index=["country", "region"], values=["fertility", "life_expect"])
plot = Trellis(change, wrap="region", cols=3, panel_height=170,
               title="From 1955 to 2005").axis("x", title="Children per woman").axis("y", title="Life expectancy")
plot.segments(x="fertility_1955", y="life_expect_1955", x2="fertility_2005",
              y2="life_expect_2005", tooltip=["country"])
plot.points(x="fertility_2005", y="life_expect_2005", size=4)
plot
print(plot.embed_html())  # markdown-exec: hide
```

`width=`, `color=` and `opacity=` work as for `line()`. A brush selects the segments with
an end inside it.

### Arrows

`arrow="end"` puts an arrowhead at each segment's (x2, y2), so a move shows its way without
a point at one end; `"start"` puts it at (x, y) and `"both"` at both ends:

```python exec="on" source="above" session="more" html="true"
plot = Trellis(change, wrap="region", cols=3, panel_height=170,
               title="From 1955 to 2005").axis("x", title="Children per woman").axis("y", title="Life expectancy")
plot.segments(x="fertility_1955", y="life_expect_1955", x2="fertility_2005",
              y2="life_expect_2005", arrow="end", color="region", tooltip=["country"])
plot
print(plot.embed_html())  # markdown-exec: hide
```

A head is two strokes back from the tip, in the segment's colour and width, 6 px plus
twice the width long. It keeps that size as you zoom, and a segment shorter than the head
gets a head of 0.6 of its length. With `width="pop"`, each head is as thick as its
segment.

## Text

`text()` writes a column's values at (x, y). `dx=` and `dy=` move the labels by pixels, so
they keep their distance from their points while you zoom; a label that would run past
the panel's edge moves to the other side of its point.

```python exec="on" source="above" session="more" html="true"
eight = gapminder.filter(
    pl.col("year").is_in([1955, 2005])
    & pl.col("country").is_in(["China", "India", "Japan", "Netherlands", "Brazil",
                               "Nigeria", "United States", "Egypt"])
)
plot = (
    Trellis(eight, wrap="year", panel_height=220, title="Eight countries, 1955 and 2005")
    .points(x="fertility", y="life_expect", color="region", size=7)
    .text(x="fertility", y="life_expect", text="country", align="left", dx=6)
)
plot
print(plot.embed_html())  # markdown-exec: hide
```

With many labels, `repel=True` keeps them apart: each takes the first spot around its
point (right, left, above, below, the corners, then farther out with a line back) where
it covers no other label nor a point. A label with no room is left out, until zooming in
makes room; the table's first rows are placed first, so sort it by importance.

```python exec="on" source="above" session="more" html="true"
y2005 = gapminder.filter(pl.col("year") == 2005)
plot = Trellis(y2005, wrap="region", cols=3, panel_height=170)
plot.points(x="fertility", y="life_expect")
plot.text(x="fertility", y="life_expect", text="country", repel=True, size=10)
plot
print(plot.embed_html())  # markdown-exec: hide
```

## Notes

`annotate()` writes a note at a data position, in one panel (`panel=` its name), several
or every one. `dx=` and `dy=` move the text from the position, with a line back to it;
with `x=` alone the note sits at the panel's top, with `y=` alone at its left:

```python exec="on" source="above" session="more" html="true"
weather = load("seattle_weather")
plot = Trellis(weather, wrap="weather", cols=3, panel_height=140)
plot.line(x="date", y="temp_max", width=0.8)
plot.annotate("Heat wave", x="2015-06-27", y=33, panel="sun", dx=-30, dy=18)
plot.rule(x="2014-01-01").annotate("A new sensor", x="2014-01-01", dx=4)
plot
print(plot.embed_html())  # markdown-exec: hide
```

## Reference lines

`rule(x=...)` draws vertical lines and `rule(y=...)` horizontal ones, at a value or a list
of values, across every panel:

```python
plot.rule(y=70, color="#888888", dash=(4, 3))
plot.rule(x=[1960, 1980, 2000])
```

A target, a mean or a limit that differs from panel to panel comes from a table: give it
as the rule's data and name its column. Each row's line goes in the panel of its facet
columns' values; a table without them puts its lines in every panel, and one with some of
them in every panel that matches:

```python exec="on" source="above" session="more" html="true"
barley = load("barley")
targets = barley.group_by("site").agg(target=pl.col("yield").mean())
plot = Trellis(barley, wrap="site", cols=3, panel_height=170)
plot.points(x="yield", y="variety", color="year")
plot.rule(targets, x="target", dash=(4, 3))
plot
print(plot.embed_html())  # markdown-exec: hide
```

Rules are not selected, and neither are text labels.
