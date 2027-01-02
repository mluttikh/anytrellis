# Share or free the scales

Panels share both scales by default: the same value is at the same place in every panel,
so you compare them at a glance, and zooming one zooms all. Free a scale when the panels'
values differ so much that a shared scale flattens some of them.

Everything about an axis is set with one call, `axis()`: how the panels share it, its
range, its scale, how its values are written, its title, and whether it is drawn at all.
Each call changes what it names and keeps the rest:

```python
plot.axis("y", share=False, limits=(0, None), format=".1f")
plot.axis("x", scale="log", title="Weight (lb)")
plot.axis("both", share=False)   # x and y alike
plot.axis("y", format="auto")    # one setting back as the plot starts
plot.axis("y", reset=True)       # all of them
```

| `axis(share=)` | The scale is shared by |
| --- | --- |
| `True` (default) | all panels |
| `"row"` | the panels of a row (a grid, or a wrap's row) |
| `"col"` | the panels of a column |
| `False` | nothing: each panel has its own |
| `"sliced"` | nothing, but every panel's range is as wide as the widest |

Set them when you make the plot, or later, on the plot shown:

```python
Trellis(df, wrap="station").axis("y", share=False)
Trellis(df, row="origin", col="cylinders").axis("x", share="col")
```

## Free y, shared x

The common case: series of very different sizes over the same time. Each panel draws its
own y axis, so the values stay readable:

```python exec="on" source="above" session="scales" html="true"
import polars as pl

from anytrellis import Trellis
from anytrellis.datasets import load

gapminder = load("gapminder")
regions = (
    gapminder.group_by("region", "year").agg(pl.col("pop").sum())
)
plot = Trellis(regions, wrap="region", cols=3, panel_height=120,
               title="Population by region").axis("y", share=False)
plot.line(x="year", y="pop")
plot
print(plot.embed_html())  # markdown-exec: hide
```

x is still shared: zoom in on x in one panel and all of them follow.

## The same width in every panel: sliced scales

Free scales stretch each panel's data over the whole panel, so a small change looks as
big as a large one. `axis("y", share="sliced")` gives each panel its own range, about its
own data, but makes every range as wide as the widest: a change of 10 years is as tall in
every panel, whatever its level. This is lattice's `relation="sliced"`. Panels that are stretches of the time
along an axis ([Times as facets](layout.md#times-as-facets)) have it by default.

```python exec="on" source="above" session="scales" html="true"
life = gapminder.group_by("region", "year").agg(pl.col("life_expect").median())
plot = Trellis(life, wrap="region", cols=3, panel_height=120,
               title="Median life expectancy by region").axis("y", share="sliced")
plot.line(x="year", y="life_expect")
plot
print(plot.embed_html())  # markdown-exec: hide
```

Europe's rise is half as tall as South Asia's, as it is in years. Zooming y in one panel
zooms every panel to the same width, each about its own centre; panning moves one panel
alone. Bars keep their base at 0 and grow upwards. An axis of categories has no width to
share, so it can't be sliced.

## A scale per row or per column of a grid

In a grid, `axis("x", share="col")` gives each column its own x, and the rows still compare:

```python exec="on" source="above" session="scales" html="true"
cars = load("cars").filter(pl.col("cylinders").is_in([4, 6, 8]))
plot = (
    Trellis(cars, row="origin", col="cylinders", panel_height=110)
    .axis("x", share="col")
    .points(x="horsepower", y="mpg", size=4, tooltip=["name"])
)
plot
print(plot.embed_html())  # markdown-exec: hide
```

## Where axes are drawn

A panel draws an axis only where its scale differs from its neighbour's: with shared
scales, only the outer panels have axes; with free ones, every panel does. Zooming over an
axis zooms that axis alone, and with it every panel that shares it.

`axis(panels=)` changes which panels draw it, and `axis(side=)` where:

```python
plot.axis("x", panels="ticks")      # the outer axes, and ticks alone between the panels
plot.axis("both", panels="all")     # every panel its own axes
plot.axis("x", panels="alternate")  # under the first column, over the second, and so on
plot.axis("x", side="both")         # under the panels and over them
plot.axis("y", side="right")        # right of the panels
```

`"ticks"` lets the eye carry a value across the gaps without a label on each; `"all"`
labels every panel, at the room of an axis per row and column. `"alternate"` puts the
columns' x axes in turn under and over the panels, and the rows' y axes left and right, so
wide labels get twice the room (lattice's `alternating`). On a tall wrap, `side="both"`
puts an x axis near the top rows too. An x axis over the panels goes between their strips
and them; a y axis on the right, between them and a grid's row strips.

Free and sliced scales label every panel in every mode: each panel has its own numbers. A
panel opened on its own draws its axes on the sides given, and images (`save_png`,
`save_svg`) draw them as the browser does.

```python exec="on" source="above" session="scales" html="true"
plot = (
    Trellis(load("cars"), wrap="cylinders", cols=3, panel_height=120)
    .axis("both", panels="alternate")
    .points(x="weight", y="mpg")
)
plot
print(plot.embed_html())  # markdown-exec: hide
```

`axis("x", show=False)` draws no x axis at all, neither ticks, labels nor title, and gives
its room to the panels; the grid lines stay. For sparkline-like wraps where only the shape
matters:

```python
Trellis(df, wrap="station").line(x="time", y="temp").axis("both", show=False)
```

## Zoom stays linked

Panels that share a scale zoom and pan together, whatever you share. Fit y to the data in
view with **y** (or `Trellis(..., fit_y=True)`): a shared y fits all its panels together,
so they stay comparable.

## Set an axis's range: `axis(limits=)`

```python
plot.axis("y", limits=(0, None))                    # y from 0; its top from the data
plot.axis("x", limits=("2026-03-01", "2026-04-01"))  # a time axis: dates or datetimes
plot.axis("y", limits="auto")                       # the data's range again
```

Either end can be `None`: that end comes from the data, panel by panel when the scale is
free. Zooming starts from the limits, and Reset returns to them. A log axis takes its
values (`axis("x", limits=(1, 1000))`), a category axis takes none: choose its categories with
`order()` or by filtering the data.

## Keep noise flat: `axis(min_span=)`

On a free scale, a panel holding only rounding errors fills its height with them, as a
signal would. `min_span=` is the least width a range starts with, in the axis's units: take
the smallest difference that matters in your data.

```python exec="on" source="above" session="scales" html="true"
import numpy as np

t = np.arange(200)
noise = np.random.default_rng(1).uniform(-1e-12, 1e-12, 200)
shift = pl.DataFrame({
    "time": np.tile(t, 2),
    "shift": np.concatenate([noise, 0.05 * np.sin(t / 20)]),
    "sensor": ["at rest"] * 200 + ["moving"] * 200,
})
plot = Trellis(shift, wrap="sensor", panel_height=140, title="Wavelength shift (nm)")
plot.line(x="time", y="shift").axis("y", share=False, min_span=0.02)
plot
print(plot.embed_html())  # markdown-exec: hide
```

Without it, *at rest* would run from -1e-12 to 1e-12 and look like the busier of the two.

- A narrower range is widened about its data's centre, whatever its level; a wider one
  stays as it is. The room at its ends counts.
- Bars keep their base at 0, and an end given by `limits=` stays: the other one moves. With
  both given, `limits=` decides.
- It holds while y is fitted to the data in view (**y**). Zooming in by hand goes closer.
- A time axis takes `"1 day"`, `"2 weeks"` or a timedelta. A log, sqrt, symlog or category
  axis takes none.

To keep certain values in view instead, such as a tolerance, draw them:
`rule(y=[-0.01, 0.01])` is part of every panel's range.

## Put zero in the middle: `axis(midpoint=)`

Coefficients, differences and errors are read against zero: which side, and how far.
`midpoint=0` keeps it in the middle of every range, which reaches as far to both sides as
the data do to one.

```python exec="on" source="above" session="scales" html="true"
rng = np.random.default_rng(4)
size = {"defocus": 3.0, "coma": 0.4, "spherical": 0.05}
fits = pl.DataFrame([
    {"term": term, "run": run, "coefficient": s * (0.4 + rng.normal(0, 0.3))}
    for term, s in size.items() for run in range(24)
])
plot = Trellis(fits, wrap="term", cols=3, panel_height=140)
plot.bars(x="run", y="coefficient").axis("y", share=False, midpoint=0)
plot
print(plot.embed_html())  # markdown-exec: hide
```

- Panels that share y have one range, centred; change `share=` and each group gets its own.
  Limits computed beforehand (`limits=(-m, m)`) would stay as they were.
- Any value will do. On a log axis of ratios, `midpoint=1` puts twice and half as far from
  the middle; a time axis takes a date. A sqrt axis, with nothing below 0, and a category
  axis take none.
- One end given by `limits=` is mirrored: `limits=(None, 2)` gives -2 to 2. With both given,
  `limits=` decides. `min_span=` holds as well.
- It stays in the middle while y is fitted to the data in view (**y**), not as you zoom or
  pan by hand.

`colormap(midpoint=0)` does the same for colours: see [Choose
colours](colours.md).

## Write the values: `axis(format=)`

```python
plot.axis("x", format="$,.0f")    # $3,000
plot.axis("y", format=".1%")      # 12.3%
plot.axis("x", format="%b %Y")    # a time axis: Mar 2026
plot.legend(format=".0f")         # a number colour legend's values
```

Numbers take [d3-format](https://d3js.org/d3-format) strings: `",.0f"` groups thousands,
`".2s"` writes 1.2k and 3.4M, `".1%"` multiplies by 100, `"+.1f"` always shows the sign.
Times take strftime strings, in UTC as the axis is: `%Y`,
`%b`, `%B`, `%d`, `%-d` (not padded), `%H:%M`, `%a`, `%j` and the rest that d3 knows.
The format is used for the tick labels, the tooltips and images saved from Python alike;
`axis("x", format="auto")` brings back the automatic labels.

### Cut trailing zeros: `~`

A format writes all its digits, so 0 is `0.00` with `".3g"`. (Python's own `.3g` cuts the
zeros; d3's doesn't.) A `~` before the letter cuts them:

| `format=` | 0 | 0.5 | 1500 | 1234567 |
| --- | --- | --- | --- | --- |
| `".3g"` | `0.00` | `0.500` | `1.50e+3` | `1.23e+6` |
| `".3~g"` | `0` | `0.5` | `1.5e+3` | `1.23e+6` |
| `"~g"` | `0` | `0.5` | `1500` | `1.23457e+6` |
| `".1f"` | `0.0` | `0.5` | `1500.0` | `1234567.0` |
| `",.2~f"` | `0` | `0.5` | `1,500` | `1,234,567` |
| `".2s"` | `0.0` | `500m` | `1.5k` | `1.2M` |
| `"~s"` | `0` | `500m` | `1.5k` | `1.23457M` |

The number is how many digits are kept: significant ones for `g` and `s`, decimals for `f`.
Too few round the labels: with `".1f"`, a tick at 0.25 reads 0.3. Without `format=` the
labels have the decimals their steps need, the same number on each tick (0.00, 0.25, 0.50).

## Choose the ticks: `spacing`, `every`, `ticks`

The ticks are worked out again as panels grow and shrink and as you zoom: about one every
80 px along x and every 36 px along y, at round steps. Three settings change them:

```python
plot.axis("y", spacing=60)                     # about 60 px apart: fewer ticks
plot.axis("x", every=5)                        # one every 5: 0, 5, 10, ...
plot.axis("x", every="1 month")                # a time axis: each month; "2 weeks", "6 hours"
plot.axis("y", ticks=[0, 50, 100])             # these ticks and no others
plot.axis("y", ticks={50: "target", 100: "max"})  # with labels of their own
```

`spacing` keeps its density at any size, so it is the setting to reach for first; it is
at least 8 px, since closer gridlines make values harder to read. `every` steps in the
axis's values (a sqrt or symlog axis's values too) or, on a time axis, in calendar units:
ms, second, minute, hour, day, week, month, quarter, year, or a `timedelta`. Zoom out until
its ticks would be under 8 px apart and every 2nd, 5th, ... of them is kept. A log axis
takes no `every`: its ticks are its decades.

`ticks` puts ticks where you say: numbers, dates on a time axis, categories on a category
axis (the others' labels left out). Labels you don't give are written by `format`. Zoom in
until fewer than two of them are in view and the automatic ticks fill in around them, so
the axis is never blank; `ticks=[]` draws none.

```python exec="on" source="above" session="scales" html="true"
plot = (
    Trellis(life, wrap="region", cols=3, panel_height=120, title="Median life expectancy")
    .axis("y", ticks={50: "50 years", 60: "60", 70: "70 years"})
    .axis("x", every=10)
    .line(x="year", y="life_expect")
)
plot
print(plot.embed_html())  # markdown-exec: hide
```

The automatic ticks use the extended method of Talbot, Lin and Hanrahan (2010), as
ggplot2 does: steps of 1, 2, 5, and also 2.5, 4 and 3 times a power of ten when they fit
the panel better. The step depends on the view's width alone, so panning moves the ticks
along without changing them.

## Fit the labels: `labels`, `angle`, `period`

Categories too long to sit side by side go on two lines, and when that doesn't fit, at 45
degrees. `labels=` chooses instead, and the other settings set the rest:

```python
plot.axis("x", labels="angle")      # angled, at 45 degrees
plot.axis("x", angle=90)            # upright (any angle above 0, up to 90)
plot.axis("x", labels="wrap")       # categories on two lines
plot.axis("x", labels="flat")       # side by side, those that don't fit left out
plot.axis("x", labels="every 2")    # every 2nd tick labelled; the ticks and grid stay
plot.axis("y", labels="none")       # the ticks alone, their room given to the panels
plot.axis("x", period=True)         # a time axis: each label in the middle of its month
```

Numbers and times can be angled too, for a dense axis. Labels read slower the more they
tilt, upright most of all (Wigdor and Balakrishnan, 2005), so try a wider `spacing` or
`"every 2"` first. `"every n"` counts from a fixed point, the value, the date or the
category, so panning keeps the same ticks labelled. A y axis's labels lie flat: it takes
`"flat"`, `"none"` and `"every n"`.

`period=True` puts a time axis's labels between its ticks: "Mar" under March, from the
tick where it starts to the one where it ends, as a calendar does. With `"every n"`, each
label's period runs to the next labelled tick, so with ticks every six months and every
2nd labelled, each year's label sits under its year:

```python exec="on" source="above" session="scales" html="true"
weather = load("seattle_weather")
plot = (
    Trellis(weather, panel_height=150, title="Seattle, daily high")
    .axis("x", period=True)
    .line(x="date", y="temp_max", width=0.8)
)
plot
print(plot.embed_html())  # markdown-exec: hide
```

## Minor ticks: `minor`

`minor=True` puts short, unlabelled ticks between the ticks, with fainter gridlines, as
many as suit the step: steps of 1, 2, 2.5, 3, 4 and 5 are cut into 5, 4, 5, 3, 4 and 5
parts (2 into 0.5s, 5 into 1s), a week into days, a day into 6 hours, a year into
quarters, six months into months. A number cuts each step into that many parts:

```python
plot.axis("y", minor=True)     # as many as suit the step
plot.axis("x", minor=4)        # each step in quarters
plot.axis("y", minor=False)    # none: a log axis's own too
```

Minor ticks closer than 5 px are left out, so zooming out drops them before they crowd.
A log axis has its own already, faint lines at 2 to 9 times each decade; sqrt and symlog
axes have none of their own, and category axes none at all.

```python exec="on" source="above" session="scales" html="true"
plot = (
    Trellis(weather, panel_height=150, title="Seattle, daily high")
    .axis("both", minor=True)
    .line(x="date", y="temp_max", width=0.8)
)
plot
print(plot.embed_html())  # markdown-exec: hide
```

### At positions of your own

A list, an array or a column puts them where you say: the points of an uneven grid, octave
bands, delivery dates. `ticks=` labels the few that matter:

```python exec="on" source="above" session="scales" html="true"
import numpy as np
import polars as pl

grid = np.array([-18.383, -14.2, -9.7, -5.1, -2.3, 0, 2.3, 5.1, 9.7, 14.2, 18.383])
profile = pl.DataFrame({"position": grid, "signal": np.cos(grid / 9)})
plot = (
    Trellis(profile, panel_height=200, title="Measured on an uneven grid")
    .axis("x", ticks={-18.383: "-18.3", 0: "0", 18.383: "18.3"}, minor=grid)
    .line(x="position", y="signal")
    .points(x="position", y="signal")
)
plot
print(plot.embed_html())  # markdown-exec: hide
```

Give the whole grid: where a labelled tick is, only that one is drawn. Positions are in the
axis's values (dates on a time axis) and work on number, time, log, sqrt and symlog axes; on
a log axis they replace its own. They don't widen the axis, and every panel gets the same.

Close positions are drawn as they are, so a cluster reads as a band. When the lines together
would cover over a fifth of the axis none is drawn, and they appear as you zoom in.

## Shared, free, or log?

When the panels' values differ by orders of magnitude, a [log scale](log.md) is often
better than free scales: the panels stay comparable, and each one's change still shows.
[How scales are shared](../explanation/scales.md) explains the trade-off.
