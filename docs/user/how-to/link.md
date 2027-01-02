# Link plots

`link(a, b, ...)` links separate plots: brush marks in one, and the others show the same rows. Points and lines of those rows stay bright while the rest fade, a
histogram's bars fill to the share of their count that is selected, and a box lights up
when any of its rows is. [Combine their selections](#combine-selections) to find the rows in
several at once, which is often called crossfiltering.

The plots on this page are linked: brush in one (**s**, then drag) and watch the others.
In a notebook Python passes the selection from plot to plot; on a page saved with
[`save_html`](#save-linked-plots-to-one-page), the page does. The Python results below were
made when the page was built.

## Plots of one table

Plots of the same table (the same object) select the same rows:

```python exec="on" source="above" session="link" html="true"
from anytrellis import Trellis, link
from anytrellis.datasets import load

cars = load("cars").drop_nulls(["mpg", "horsepower"])
scatter = Trellis(cars, panel_height=240, title="Weight and mileage")
scatter.points(x="weight", y="mpg", color="origin", size=5, tooltip=["name"])
power = Trellis(cars, wrap="origin", cols=3, panel_height=130, title="Horsepower")
power.hist(x="horsepower", binwidth=10)

both = link(scatter, power)
scatter
print(both.embed_html())  # markdown-exec: hide
```

Brush the heaviest cars in the scatter (**s**, then drag): the histograms
fill to the share of each bin those cars make up. A selection made in Python reaches the
other plots the same way, and `selected()` on any plot of the link gives the rows the
link's selection picks:

```python exec="on" source="above" result="python" session="link"
scatter.select(x=(4000, 5200))
print(power.selected().select("name", "horsepower", "weight").head())
```

A brush in another plot of the link replaces the first one, and a click or **Esc** in any
of them clears it. The brush updates the others as it moves.

## Combine selections

With `combine="all"`, each plot keeps its own selection, and every plot shows the rows in all
of them. Which cars weigh 3000 to 4000 pounds *and* have 80 to 120 horsepower?

```python exec="on" source="above" session="link" html="true"
weight = Trellis(cars, panel_height=200, title="Weight").points(x="weight", y="mpg", size=5)
horses = Trellis(cars, panel_height=160, title="Horsepower").hist(x="horsepower", binwidth=10)
origin = Trellis(cars, panel_height=160, title="Origin").box(x="origin", y="displacement")

narrowed = link(weight, horses, origin, combine="all")
weight.select(x=(3000, 4000))
horses.select(x=(85, 115))  # the bars from 80 to 120: a bar met is selected whole
weight
print(narrowed.embed_html())  # markdown-exec: hide
```

```python exec="on" source="above" result="python" session="link"
print(origin.selected().height, "cars in both")
```

Each selection stays where it was drawn. Move one, and the result follows; **Esc** or "Clear"
clears that plot's alone, and "Clear all" every one. The header says how many rows are in all
selections, also when there are none. In one plot, Shift+click still adds marks.

Whoever reads the plot can switch: the header of a plot with a selection has a "Combine"
button, or "Don't combine". In Python, `narrowed.combine = None` does the same, and keeps the
selection made last.

The panels of *one* plot combine in the same way, with
[`Trellis(link=, combine="all")`](../tutorials/select.md#3-follow-things-across-panels). Linked to
other plots, what is in all its panels' selections is the plot's selection; the "Combine" button
of such a plot then switches both.

Combining answers a question you have: which rows fit this description? To look around, a new
selection that replaces the last is handier, so that is the default.

## Plots of different tables: `on=`

A filtered copy, or a table of other things, is not the same table. Link it by a key
column with `on=`: selecting rows then selects every row sharing their key, in all the
linked plots.

```python exec="on" source="above" session="link" html="true"
gapminder = load("gapminder")
years = Trellis(gapminder, wrap="year", cols=6, panel_height=100, link="country",
                title="Fertility and life expectancy")
years.points(x="fertility", y="life_expect", color="region", size=4, tooltip=["country"])
lives = Trellis(gapminder, panel_height=220, title="Life expectancy")
lives.line(x="year", y="life_expect", color="region", group="country", tooltip=["country"])

by_country = link(years, lives, on="country")
years
print(by_country.embed_html())  # markdown-exec: hide
```

```python exec="on" source="above" result="python" session="link"
years.select(x=(7, 9), panel="1955")
print(sorted(lives.selected()["country"].unique()))
```

With `combine="all"` too, what is combined is the *keys*, not the rows: each selection picks
countries, and the countries in all of them are shown. That is another question, with another
answer:

```python exec="on" source="above" result="python" session="link"
many = Trellis(gapminder).points(x="year", y="fertility")
long = Trellis(gapminder).points(x="year", y="life_expect")
link(many, long, on="country", combine="all")
many.select(y=(6, 9))
long.select(y=(75, 90))
print(sorted(long.selected()["country"].unique()))  # each in some year
```

No country had six children per woman and lives of 75 years in the *same* year, but these had
each in some year. The header counts "values of country". For the same year as well, link by
both: `on=["country", "year"]`.

`link="country"` on `years` follows the brushed countries through its own panels;
`on="country"` shows the same countries in `lives`.

A plot reading a database a page at a time (`load="pages"`, see
[tables](tables.md#reading-a-page-at-a-time)) links with `on=` only: its rows are in the
database. Its selection is read as the keys chosen, and a selection elsewhere lights up
the rows of its pages read; its histograms fill to the share of the keys chosen, counted
by the database.

## Save linked plots to one page

`save_html` on the link writes its plots to one page, linked without Python: send it, put
it on a site, open it years later. Each mark carries the keys of its rows, and the page
highlights the marks whose keys a selection chooses, as Python would. `cols=2` puts the
plots side by side; a selection made in Python (`select()`) is saved with it.

```python
both = link(scatter, power)
scatter.select(x=(4000, 5200))
both.save_html("cars.html", cols=2)
html = both.to_html(title="Cars")  # the page as a string
```

Linked plots in a figure (`scatter | power`, see [one figure](figures.md)) stay linked in
its saved page too.

Plots reading a database a page at a time are saved with every panel, as `save_html` on
one of them does, reading a few panels' rows at a time, so the page links them by their
`on=` keys too. A summary's marks (a histogram's bars, boxes) get the keys of their rows
from the database. The page holds a key for each mark's row once per plot: a few bytes a
row beside the data it already has.

## Unlink

`link()` returns a `Link`. `unlink()` sets the plots apart again (each keeps its own
brush), and `clear()` clears the selection in all of them:

```python
connection = link(scatter, power)
connection.clear()
connection.unlink()
```

A plot is in one link at most. See [link and Link](../reference/link.md).
