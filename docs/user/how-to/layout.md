# Choose a facet layout

A trellis has two layouts: a **wrap** of one column's levels, filled row by row, or a
**grid** that crosses two columns. Pick a wrap when the panels are a list (countries,
stations, years); pick a grid when they are a table of two things (sex by species).

## A wrap: `wrap=` and `cols=`

```python exec="on" source="above" session="layout" html="true"
from anytrellis import Trellis
from anytrellis.datasets import load

penguins = load("penguins")
plot = Trellis(penguins, wrap="island", cols=3, panel_height=180)
plot.points(x="flipper_length_mm", y="body_mass_g", color="species")
plot
print(plot.embed_html())  # markdown-exec: hide
```

`cols=` sets how many panels go in a row; without it, a wrap has about the square root
of the number of panels. When the last row is not full, the legend goes in its empty cells if it fits there.

A wrap of more than 100 panels shows them a page at a time; `rows=` sets a page's rows
(see [Page through many panels](pages.md)).

### More columns than fit

A panel gets no narrower than 24 pixels. When a row needs more than the plot's width, the
panels scroll sideways: with a trackpad or the scrollbar, or with the arrow keys, which move
from panel to panel. The side they go on past is shaded. A saved image is as wide as its
panels need, with a warning when that is more than the `width=` you gave. Fewer columns
(`cols=`), or [pages](pages.md), give each panel more room.

### The direction a wrap fills

A wrap fills its cells row by row from the top left, as text runs. `direction="v"` fills
them column by column instead, as ggplot2's `facet_wrap(dir = "v")` does, which keeps
neighbouring levels one under another:

```python exec="on" source="above" session="layout" html="true"
gapminder = load("gapminder")
plot = Trellis(gapminder, wrap="year", cols=4, direction="v", panel_height=110)
plot.points(x="fertility", y="life_expect", color="region", size=4)
plot
print(plot.embed_html())  # markdown-exec: hide
```

Two letters name any start and direction: the first where a run starts (`l`eft, `r`ight,
`t`op, `b`ottom), the second where the next run goes. `"lt"` is `"h"`, the default;
`"tl"` is `"v"`; `"lb"` fills rows from the bottom up, so the first level is at the bottom
left, as lattice draws them; `"rt"` fills rows from the right, for a language read right
to left. Filled by columns, a wrap keeps its `cols=` and has as few rows as hold every
panel. A paged wrap fills each page the same way. The settings panel's Fill choice changes
it, and so does `plot.direction = "v"`.

## Panels placed by hand: a layout table

Some panels belong in a shape: the countries of a map, the wells of a plate, the floors and
rooms of a building. `layout=` places each panel at a row and column, as R's geofacet
does. Give a table with the wrap column and `row` and `col`, counted from 1, or a dict
`{level: (row, col)}`. The cells without a panel stay empty:

```python exec="on" source="above" session="layout" html="true"
import polars as pl

europe = pl.DataFrame(
    [("Iceland", 1, 1), ("Norway", 1, 4), ("Finland", 1, 5),
     ("Ireland", 2, 1), ("United Kingdom", 2, 2), ("Netherlands", 2, 3),
     ("Germany", 2, 4), ("Poland", 2, 5),
     ("France", 3, 2), ("Belgium", 3, 3), ("Switzerland", 3, 4), ("Austria", 3, 5),
     ("Portugal", 4, 1), ("Spain", 4, 2), ("Italy", 4, 4), ("Croatia", 4, 5),
     ("Georgia", 4, 7), ("Greece", 5, 5), ("Turkey", 5, 6)],
    schema=["country", "row", "col"], orient="row",
)
in_europe = gapminder.filter(pl.col("region") == "Europe & Central Asia")
plot = Trellis(in_europe, wrap="country", layout=europe, panel_height=70)
plot.area(x="year", y="fertility")
plot
print(plot.embed_html())  # markdown-exec: hide
```

The table can be a DataFrame, a DuckDB query or any table the plot takes, and can hold
more places than the data has panels (a map of every country, used for a few): those cells
stay empty. A panel without a place is an error, and so are two panels in one cell. With
several wrap columns, the table has each of them (and a dict's keys are tuples). A layout
table places every panel, so it doesn't go with `cols=`, `direction=` or `rows=`; with
`page=`, every page has the same cells.

## Columns repeated as rows

Measurements side by side in columns (a temperature, a rainfall, a wind speed) are often
best read stacked, on one time axis, each on its own scale. `repeat=` makes a row of
panels per column:

```python exec="on" source="above" session="layout" html="true"
weather = load("seattle_weather")
plot = Trellis(weather, repeat=["temp_max", "precipitation", "wind"],
               labels={"temp_max": "High (°C)", "precipitation": "Rain (mm)",
                       "wind": "Wind (m/s)"}, panel_height=90)
plot.line(x="date", y="value", width=0.8)
plot
print(plot.embed_html())  # markdown-exec: hide
```

The data is melted: a row per row and column, the column's name in `measure` and its value
in `value`, which the layers draw as `y`. The rows keep the order given, each strip names
its column by its label, and each row has its own y scale (`axis("y", share="row")`;
give `axis("y", share=True)` for one scale). `col=` and `page=` still facet, so
`Trellis(weather, repeat=[...], col="year")` is a grid of measurements by years.
`selected()` returns the melted rows, with `measure` and `value`. From a database, the
melt is part of the query, so `load="pages"` reads a page's rows only. The columns must
all be numbers (or all times); `repeat=` doesn't go with `row=` or `wrap=`, and a data
that has a `measure` or `value` column already has to rename it.

## A grid: `row=` and `col=`

```python exec="on" source="above" session="layout" html="true"
known = penguins.drop_nulls("sex")
plot = Trellis(known, row="sex", col="species", panel_height=150)
plot.points(x="bill_length_mm", y="bill_depth_mm", color="island")
plot
print(plot.embed_html())  # markdown-exec: hide
```

A grid keeps every combination, also those without rows, so its rows and columns stay
aligned. `row=` alone makes a column of panels, and `col=` alone a row of them.

## Several columns as one facet

Each of `wrap=`, `row=` and `col=` takes a list of columns too: a panel per combination of
their levels.

```python exec="on" source="above" session="layout" html="true"
plot = Trellis(penguins, wrap=["species", "island"], cols=3, panel_height=150)
plot.points(x="flipper_length_mm", y="body_mass_g", color="sex")
plot
print(plot.embed_html())  # markdown-exec: hide
```

Each column gets a strip, the first on the outside. A strip spans the panels next to each
other that share its level, as ggh4x's nested strips do in R: here one Adelie strip
over its three islands. A grid nests its strips the same way, the column strips stacked
on top and the row strips side by side on the right, the first column's outermost.

`strips="joined"` shows one strip per panel instead, with the levels joined by ` · `:

```python
Trellis(penguins, wrap=["species", "island"], strips="joined")
```

Either way, a panel's name in `panels()` and `open()` is its levels joined by ` · `
(`"Adelie · Biscoe"`).

## Numbers as facets

A number column with a few values, such as 4, 6 and 8 cylinders, has a panel for each. So have
whole numbers with about as many rows each: lots, runs, years. A quantity has too many values
for that, so the plot splits it into four ranges of about as many rows each, and a note in the
header says so:

```python exec="on" source="above" session="layout" html="true"
cars = load("cars")
plot = Trellis(cars, wrap="weight", cols=4, panel_height=170)
plot.points(x="horsepower", y="mpg", color="origin")
plot
print(plot.embed_html())  # markdown-exec: hide
```

`cut()` says which ranges: how many, the numbers to split at, or how wide each is.

```python
from anytrellis import cut

Trellis(cars, wrap=cut("weight", 6))             # six, of about as many rows each
Trellis(cars, wrap=cut("weight", [2500, 3500]))  # under 2500, 2500 to 3499, 3500 or more
Trellis(cars, wrap=cut("weight", width=1000))    # 1000 to 1999, 2000 to 2999, ...
Trellis(cars, row=cut("weight", 3), col="origin")
```

Use numbers or a width to compare plots of different data: their panels are then the same
ranges, where a count gives each plot its own. With a width, ranges without rows have no panel.

Each range starts at its first number and stops before the next one's. Rows without a number
have a panel `(missing)`. To get a panel for every value, read the numbers as categories:
`.as_category("weight")`.

A value with more rows than a range would have gets a panel of its own. Most days have no rain,
so `wrap="precipitation"` gives a panel `0`, and three ranges of the days with rain.

The plot takes a column for a quantity when it has more than 12 different values, unless they are
whole numbers with about as many rows each (two or more on average, and a standard deviation of
at most 0.6 times that). It can be wrong: lots of very different sizes look like a quantity, and
ages from a balanced survey look like names. In a report that runs on new data, say what you want
with `cut()` or `as_category()`.

## Times as facets

A time column with more than 12 different times is split into periods, a panel each. The plot
takes the shortest step that gives about 12 panels or fewer, so a year gets its months, and a
note in the header says which:

```python exec="on" source="above" session="layout" html="true"
import polars as pl

weather = load("seattle_weather")
plot = Trellis(weather.filter(pl.col("date").dt.year() == 2012), wrap="date", cols=4,
               panel_height=110)
plot.line(x="date", y="temp_max")
plot
print(plot.embed_html())  # markdown-exec: hide
```

With the same times along an axis, as here, each panel has its own stretch of that axis, all as
long and from the start of the period. The first of every month is then in the same place, and
the lines fill their panels. `axis("x", share=True)` gives every panel the whole year instead.

`period()` says which step. There are two kinds: a stretch of time, and a part that repeats.

```python
from anytrellis import period

Trellis(weather, wrap=period("date", "quarter"))      # Q1 2012, Q2 2012, ...
Trellis(weather, wrap=period("date", "2 years"))      # 2012 to 2013, 2014 to 2015
Trellis(weather, wrap=period("date", "day of week"))  # Mon, Tue, ...: each of all weeks
Trellis(weather, row=period("date", "year"), col=period("date", "month of year"))
```

| A stretch | A part that repeats |
| --- | --- |
| `"second"`, `"minute"`, `"hour"` | `"hour of day"` |
| `"day"`, `"week"` (from Monday, named by that day) | `"day of week"`, `"day of month"` |
| `"month"`, `"quarter"`, `"year"` | `"month of year"`, `"quarter of year"` |

Several make a longer stretch: `"15 minutes"`, `"6 hours"`, `"10 years"`. Times are taken in the
column's own time zone. A period without rows has no panel, and a note in the header names it;
`empty="levels"` draws an empty panel for it.

## A grid with cells that can't have data

A grid has a cell for every combination of its rows and columns. Some combinations can't
happen: a species that doesn't live on an island, a step that comes before the step it
starts from. Those cells stay empty, and with many of them the grid is mostly empty frames.
`empty="blank"` leaves them out. The other panels keep their rows and columns, and the axes
are drawn into the blank cells next to them:

```python exec="on" source="above" session="layout" html="true"
import polars as pl

counted = penguins.with_columns(
    title=pl.format("{} on {}: {} birds", "species", "island", pl.len().over("species", "island"))
)
plot = Trellis(counted, row="species", col="island", empty="blank", strip_label="title",
               panel_height=140)
plot.points(x="flipper_length_mm", y="body_mass_g", color="sex")
plot
print(plot.embed_html())  # markdown-exec: hide
```

Keep the default, `empty="draw"`, when an empty cell is news: data that should be there
and isn't. With `page=`, a cell is left out when it has no data on any page, so every page
has the same cells and turning the pages moves nothing. A cell with data on some pages
only is drawn, empty, on the others: there, its emptiness is news.

`strip_label="title"` names each panel with the value of a column, in a strip over the
panel. The column must have one value per panel; make it with the data, as above, or in
the database's query. A panel without one is named by its levels. The rows' and columns'
strips go, since each panel names itself. The panel's name in `panels()` and `open()` stays
its levels (`"Adelie · Biscoe"`).

### Levels without rows

An enum (Polars, DuckDB) or a pandas `Categorical` may declare levels that the data hasn't: a
site without a measurement this month. They get no panel, and a chip in the header says so:
"1 of 3 levels has no rows". When such a gap is what the reader should see, `empty="levels"`
draws an empty panel for each:

```python exec="on" source="above" session="layout" html="true"
sites = pl.Enum(["Duluth", "Morris", "Waseca"])
measured = pl.DataFrame({"site": ["Duluth", "Duluth", "Waseca", "Waseca"],
                         "day": [1, 2, 1, 2], "value": [3.1, 3.4, 2.2, 2.9]},
                        schema_overrides={"site": sites})
plot = Trellis(measured, wrap="site", cols=3, empty="levels", panel_height=130)
plot.line(x="day", y="value")
plot
print(plot.embed_html())  # markdown-exec: hide
```

It does the same for levels that only `order("site", [...])` lists, so text columns can have
them too. With several facet columns there is a panel for every combination. A pandas table
that was filtered still declares the levels filtered out;
`df["site"].cat.remove_unused_categories()` forgets them.

### A template for the strips

A template names columns in braces and fills them in for each panel, so the strips can say
more than the levels without a column made for them:

```python exec="on" source="above" session="layout" html="true"
gapminder = load("gapminder")
plot = Trellis(gapminder, wrap="country", rows=2, cols=4, strip_label="{country} ({region})")
plot.line(x="year", y="life_expect")
plot
print(plot.embed_html())  # markdown-exec: hide
```

Each column must have one value per panel, as the facet columns have; a column with
several is refused, naming the panel. `"origin: {origin}"` writes the column's name with
its level, as ggplot2's `label_both`. A literal brace is written twice (`"{{"`). The
database fills it in with the panels, a page at a time.

## Margins: the rows and columns together

`margins=True` adds an "(all)" row under a grid's rows and an "(all)" column right of its
columns, as ggplot2's `facet_grid(margins = TRUE)` does. Each panel of the (all) column has
every row of its row, each panel of the (all) row every row of its column, and the corner
has them all. Every layer draws them, and summaries (a smooth, a histogram, a box) are
computed from their rows, so each margin shows what its row or column has in common:

```python exec="on" source="above" session="layout" html="true"
cars = load("cars").filter(pl.col("cylinders").is_in([4, 6, 8]))
plot = Trellis(cars, row="origin", col="cylinders", margins=True, panel_height=110)
plot.points(x="horsepower", y="mpg", size=4).smooth(x="horsepower", y="mpg")
plot
print(plot.embed_html())  # markdown-exec: hide
```

`margins="row"` adds the (all) row alone, `margins="col"` the (all) column. A row selected
in a margin is selected in its own panel too, and `selected()` has it once. Margins work
with `empty="blank"` (a margin is drawn when its row or column has data) and with `page=`
(each page's grid has its own), but not with `load="pages"`, where the database
summarises each panel's rows on its own.

## Size

| Argument | Sets |
| --- | --- |
| `panel_height=160` | Each panel's height in pixels |
| `height=600` | The whole plot's height; the panels share it |
| `aspect=1` | Each panel's height as a multiple of its width: `1` is square |
| `aspect="bank"` | The shape that shows the lines' median slope at 45 degrees |
| `aspect="equal"` | The data's shape: a unit of x as long as one of y, zoomed too |
| none of them | Each panel is about 0.6 times as high as it is wide, from 90 to 300 pixels |

The width is the notebook's or the page's. A plot keeps the width it is given and fits
its panels in it.

Full screen and an opened panel take the room the screen gives. Panels with an `aspect`,
banked or a number, keep their shape there: as large as fits, and narrower and centred
when the screen is too low for the whole width. An image of a given `height`
(`save_png(height=...)`) keeps it in the same way. Without an `aspect`, the panels
stretch to the screen's height.

### Panels sized by their range: `space=`

With free scales, one panel may show three categories and the next eight, each squeezed
into the same width. `space="free_x"` makes each column of panels as wide as its x range
takes of them all, so a category (or a year) is as wide in every panel, as ggplot2's
`facet_grid(space = "free_x")` does:

```python exec="on" source="above" session="layout" html="true"
cars = load("cars").with_columns(cyl=pl.col("cylinders").cast(pl.String))
plot = Trellis(cars, col="origin", space="free_x", panel_height=180).axis("x", share="col")
plot.bars(x="cyl", stat="count", color="cyl")
plot
print(plot.embed_html())  # markdown-exec: hide
```

`space="free_y"` sizes each row by its y range in the same way, and `space="free"` both.
The ranges are the panels' own, so `space=` goes with free scales along its lines:
`"free_x"` with `axis("x", share="col")` or `False`, `"free_y"` with `axis("y",
share="row")` or `False`.
A wrap's columns hold panels of different ranges, so in a wrap `"free_x"` needs one row
of panels and `"free_y"` one column. `plot.space = "fixed"` sizes every panel the same
again.

### Equal units: maps

On a map, x and y are in the same unit, and a circle should look round. `aspect="equal"`
makes a unit of x as long on screen as one of y:

```python exec="on" source="above" session="layout" html="true"
import math

plate = pl.DataFrame(
    [
        (side, float(x), float(y), math.hypot(x, y) * (1 if side == "front" else -1))
        for side in ("front", "back")
        for x in range(-140, 141, 20)
        for y in range(-90, 91, 15)
    ],
    schema=["side", "x (mm)", "y (mm)", "height"],
    orient="row",
)
plot = Trellis(plate, wrap="side", cols=2, aspect="equal")
plot.rect(x="x (mm)", y="y (mm)", color="height")
plot
print(plot.embed_html())  # markdown-exec: hide
```

The panels take the shape of the data, its tiles whole. It stays true as you zoom: the
wheel, a pinch and a zoom box zoom both axes together, and a box is drawn in the panel's
shape, so you see what you will get. When the panel has another shape (a `height=` or
`panel_height=`, full screen, panels with scales of their own), a range is widened; the
data is never stretched, and never cut off.

Both axes must be numbers on a linear scale. `space=` and `fit_y=True` size an axis by
itself, so they don't go with it.

### Banking to 45 degrees

How steep a line looks depends on the panel's shape, and changes are easiest to compare
when the line's segments slope at about 45 degrees (Cleveland, *Visualizing Data*, 1993).
`aspect="bank"` picks the shape that shows the median slope of every line's segments at
45 degrees, each measured in its own panel's ranges:

```python exec="on" source="above" session="layout" html="true"
weather = load("seattle_weather").with_columns(
    year=pl.col("date").dt.year().cast(pl.String),
    day=pl.col("date").dt.ordinal_day().cast(pl.Float64),
)
plot = Trellis(weather, wrap="year", cols=1, aspect="bank")
plot.smooth(x="day", y="temp_max", span=0.3, se=False)
plot
print(plot.embed_html())  # markdown-exec: hide
```

It banks the `smooth()` fits, or without them the `line()` layers. Day-to-day noise has
steep segments, so a noisy line alone banks to a flat, wide panel: add a smooth to bank
the trend instead, with the line still drawn around it. Segments that neither rise nor
fall don't count, and the shape stays between 0.02 and 5 times as high as wide. `panel_height=` and `height=` take precedence. With
`load="pages"`, the shape comes from the panels read first and stays as the pages turn.

## Titles, a subtitle and a caption

```python
plot = Trellis(
    cars, wrap="origin",
    title="Fuel use falls with weight in every region",
    subtitle="Miles per gallon by weight, 1970 to 1982 models",
    caption="Source: UCI Machine Learning Repository",
    labels={"mpg": "Fuel use (mpg)", "weight": "Weight (lb)", "cylinders": "Cylinders"},
)
plot.points(x="weight", y="mpg", color="cylinders")
```

A title can say what the plot shows; the subtitle under it, what is plotted, in what units,
over what period; the caption under the plot, where the data come from. Readers remember
annotated charts better, and the text is part of every image you export, from the page or
with `save_svg` / `save_png`. A long subtitle or caption wraps.

`labels=` names columns for readers, once for the plot: the axis titles, the legend's title,
the tooltips, a page column's title and the sort and filter menus show the label in place of
the name. Code goes on naming columns as they are: `select(color="Europe")`,
`sort_panels("mean mpg")`. A pairs plot shows the labels on its strips too.

`axis("x", title=)` and `axis("y", title=)` set an axis title outright, over its label:

```python
Trellis(cars, wrap="origin").axis("x", title="weight (lb)").axis("y", title="miles per gallon")
```

A time axis has no title (dates say what they are) unless you give one; `title=""` hides
any, and `show=False` the whole axis. The y title sits level over the plot's top left, `↑ miles per gallon`, where it reads
without tilting your head.

## The look

Three themes come with anytrellis:

| `theme=` | What it draws |
| --- | --- |
| `"minimal"` (the default) | Nothing behind the data but a faint grid (across y, and across x for points); strips as semibold titles at each panel's left; the y title level over the plot; Petroff's colour-vision-tested palette |
| `"framed"` | After Observable Plot: a thin frame around each panel and more room between them, so each facet reads as one; strips centred over the panels; the x title at the end of its axis (`weight →`); d3's observable10 palette |
| `"classic"` | anytrellis before 0.6: grey panels and strips, a full grid, titles on their side, tab10 |

```python
Trellis(cars, row="origin", col="cylinders", theme="framed")
```

### Change the look

A theme is a dozen settings, and `anytrellis.Theme` starts from a named one and changes
any of them:

```python
import anytrellis as at

roomy = at.Theme("minimal", frame=True, panel_gap=14, strip_align="center")
Trellis(cars, wrap="origin", theme=roomy)
```

| Setting | Values |
| --- | --- |
| `panel_fill` | `True`: each panel filled light grey |
| `frame` | `True`: a thin line around each panel |
| `grid` | `"auto"` (across y, and across x for points), `"x"`, `"y"`, `"both"`, `"none"` |
| `grid_opacity` | the grid's opacity, 0 to 1 (it is the text colour, so it suits light and dark) |
| `axis_lines` | which axes draw a line along the panels' edge: `"x"`, `"y"`, `"both"`, `"none"` |
| `strip_fill` | `True`: strips filled grey; `False`: the label alone, as a title |
| `strip_align` | `"left"` or `"center"` |
| `strip_bold` | semibold strip labels |
| `y_title` | `"top"`: level over the plot (`↑ mpg`); `"side"`: on its side at the left |
| `x_title` | `"center"` under the plot, or `"end"` of the axis (`weight →`) |
| `row_labels` | a grid's row labels `"level"` at the right, or on their `"side"` |
| `panel_gap` | pixels between panels |
| `palette` | category colours: a name (`"petroff10"`, `"observable10"`, `"tab10"`, ...) or a list |
| `font_size` | the text's size in pixels, or `"auto"` (see below) |
| `context` | `"paper"`, `"notebook"`, `"talk"` or `"poster"` (see below) |

### Text size, and plots for slides

Text is 12 px. In minimal and framed (`font_size="auto"`), panels under 160 px wide set
their ticks, strips and axis titles at 11 px, so a wrap of many small panels stays
legible, and an opened panel sets them at 13 px. `font_size=14` sets a size that doesn't
step; the title is 1.15 times as big, the caption 11/12.

`context=` scales the text, the lines and the points together, for where the plot is
shown, as seaborn's contexts do:

| `context=` | Scale | For |
| --- | --- | --- |
| `"paper"` | 0.8 | a figure in a document |
| `"notebook"` (the default) | 1 | a notebook |
| `"talk"` | 1.5 | slides |
| `"poster"` | 2 | a poster |

```python exec="on" source="above" session="layout" html="true"
import anytrellis as at

plot = Trellis(cars, wrap="origin", theme=at.Theme(context="talk"),
               title="Heavier cars use more fuel")
plot.points(x="weight", y="mpg", color="cylinders")
plot
print(plot.embed_html())  # markdown-exec: hide
```

Line widths and point sizes you give are scaled too, so `width=2` draws 3 px lines in
talk. Images saved from Python (`save_png`, `save_svg`) are drawn the same way.

`set_theme` makes a theme the default of every plot made after it in the session, so a
notebook sets it once at the top:

```python
at.set_theme("framed", palette="tab10")
at.set_theme(context="talk")              # minimal, for slides
at.set_theme()                            # back to minimal
```

A plot's `theme=` and `palette=` still win over the session's. The theme is drawn the same
in the notebook, in a saved page and in `save_svg` / `save_png`.

## The legend's place

```python
plot.legend("right", title="Cylinders")
```

`"auto"` (the default) puts it in a wrap's empty cells when it fits, and under the plot
otherwise; `"top"` puts it over the panels, under the title; `"bottom"` always puts it
under the plot; `"right"` in a column right of the
plot, the panels narrowed to make room (under the plot when it is too tall for that);
`"none"` leaves it out. `Trellis(legend=...)` takes the same. `title=` names it, by
default the colour column's label; with several colour columns, give a dict by column.

## One panel at a time

Double-click a panel to see it alone, or use the button that shows at its top right when
you point at it; Page Up and Page Down step through the others at the same zoom, and
Backspace goes back. The arrow keys move a ring from panel to panel, and Enter opens the
one it is on (or the one under the pointer). `Trellis(..., panel_buttons=False)` leaves
the buttons out (for a page to publish, say); the double-click and the keys still work.
From Python:

```python exec="on" source="above" result="python" session="layout"
plot = Trellis(penguins, wrap="island").points(x="flipper_length_mm", y="body_mass_g")
print(plot.panels())
```

```python
plot.open("Biscoe")   # a grid's panel: plot.open("female", "Gentoo")
plot.focused          # "Biscoe", also when opened in the browser
plot.close()
```

## Compare every panel with one

*Compare with this*, the last of a panel's buttons (or ++c++ with the pointer or the ring
on it), draws that panel's marks in grey in every other: each panel against a reference
you choose as you go, without writing a layer for it. A chip in the header says which, and
Clear, ++esc++ or the button again stops it.

```python exec="on" source="above" session="layout" html="true"
gapminder = load("gapminder")
plot = Trellis(gapminder, wrap="region", cols=3, panel_height=130)
plot.line(x="year", y="life_expect", group="country", width=1)
plot.compare("Europe & Central Asia")
plot
print(plot.embed_html())  # markdown-exec: hide
```

Bars and areas would hide grey marks under them, so the compared panel's also get an outline
on top:

```python exec="on" source="above" session="layout" html="true"
penguins = load("penguins")
plot = Trellis(penguins, wrap="species", cols=3, panel_height=130)
plot.hist(x="flipper_length_mm", binwidth=2)
plot.compare("Adelie")
plot
print(plot.embed_html())  # markdown-exec: hide
```

The tiles of a heat map, hexagons, filled contours and horizon charts cover everything, so
there the chip says that the panel isn't drawn. For a heat map, show the
[difference](#as-a-difference) instead. With `axis("y", share=False)` it says in how
many panels not all of it fits the axes.

### With a row or a column of a grid

In a grid, each panel is compared with the one in its column of the row you choose, or in its
row of the column you choose:

```python exec="on" source="above" session="layout" html="true"
plot = Trellis(penguins.drop_nulls("sex"), row="sex", col="species", panel_height=130)
plot.points(x="flipper_length_mm", y="body_mass_g")
plot.compare(row="female")
plot
print(plot.embed_html())  # markdown-exec: hide
```

`compare(col="Adelie")` compares each row with its Adelie panel, and both together compare every
panel with that one. The button and ++c++ ask which of the three. With `page=`, each page is
compared with its own panels. Where the grid has no such panel, the chip says in how many.

### As a difference

Two curves in one panel show that they differ, but not by how much. `show="difference"` draws
each panel less the one it is compared with:

```python exec="on" source="above" session="layout" html="true"
barley = load("barley")
plot = Trellis(barley, row="year", col="site", panel_height=130)
plot.points(x="yield", y="variety")
plot.compare(row="1931", show="difference")
plot
print(plot.embed_html())  # markdown-exec: hide
```

At Morris every variety yielded more in 1932, and nearly everywhere else less.
`show="percent"` gives the difference in percent of the reference. In a notebook the chip in the
header switches between *Marks*, *Difference* and *Percent*; a saved page has no Python to
compute another, so it keeps the one it was saved with.

Each value is compared with the one at the same place, in the same colour and group:

| Layer | What is subtracted |
| --- | --- |
| `line`, `points`, `bars` | The values: y, or x along categories. One row at each place. |
| `rect` with a number colour | The tiles' colours, from blue through grey at 0 to red. |
| `hist`, `bars(stat="count")` | The counts. No rows counts as 0. |
| `bars` with another `stat` | The mean, sum or other statistic. |
| `errorbar` | The means, with the interval of their difference (`extent="ci"` or `"se"`). |
| `smooth` | The fits, with the interval of their difference, where both panels have one. |

Nothing is filled in between: a value without a match is not drawn, and the chip says how many
there are. It also names the layers it leaves out, such as boxes, or points with several rows at one
place. The axis is the differences' own, the same in every panel: limits, ticks and `share=` for
the values don't apply to it. A wrap shown in pages can be sorted by it, the panels that differ
most first: `plot.sort_panels("difference", descending=True)`
([Sort and filter](pages.md#sort-and-filter)).

!!! note "What the intervals say"
    The interval of a difference is not the gap between two intervals: two 95% intervals can
    overlap while that of the difference leaves out 0. Each is a 95% interval by itself
    (Welch's), so with twenty panels expect about one to leave out 0 by chance. They take the
    rows of the two panels to be independent. For the same subjects measured twice, compute each
    subject's difference first and plot that.

### In code and in images

`plot.compare()` stops comparing, and `plot.compared` is what the panels are compared with. Saved images
draw it too and name it under the plot, as does `plot.description`. To draw all the other panels' rows behind each panel instead
(each against the rest), give the layer `facet="exclude"`.
