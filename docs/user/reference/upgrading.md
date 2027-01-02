# Upgrading

What to change in your code when you upgrade anytrellis. While anytrellis is 0.x, a
minor version (0.1 to 0.2) may change the API; each change is listed here with the code
before and after.

## From 0.13 to 0.14

**A number facet with many values is split into ranges**, a panel each, where it had a panel
per value. It happens to columns with more than 12 different values, but not to whole numbers
with about as many rows each (lots, runs, years). For a panel per value:

```python
# 0.13
Trellis(df, wrap="depth")

# now: the same
Trellis(df, wrap="depth").as_category("depth")
```

**`compare()` in a grid takes a row or a column**, no longer a panel's joined name:

```python
# 0.13
t.compare("1931 · Morris")

# now: each panel against 1931's in its column, or as before against that one panel
t.compare(row="1931")
t.compare(row="1931", col="Morris")
```

`t.compared` is then `{"row": "1931", "col": "Morris"}`. A grid's saved views that had a compared
panel show no comparison until saved again. With `page=`, a panel is compared with the one in
that place on its own page, no longer with another page's. A wrap's `compare("Japan")` is the
same.

**`bars()` of several rows at one place is an error** where the longest bar hid the others: without
a category colour, or with `position="dodge"`. Say what the bar is, or that they overlap:

```python
# 0.13: of the two years' yields, only the larger showed
Trellis(barley, wrap="site").bars(x="variety", y="yield")

# now
Trellis(barley, wrap="site").bars(x="variety", y="yield", stat="mean")
Trellis(barley, wrap="site").bars(x="variety", y="yield", position="identity")  # as it was
```

**A time facet with more than 12 different times is split into periods** (months, say), where it
had a panel per time. For another step, such as a panel per day:

```python
Trellis(df, wrap=period("date", "day")).axis("x", share=True)
```

`share=True` matters with the same times along x: panels that are stretches of them no longer
share that axis. Nothing else needs changing. Some plots look different:

- **Missing categories are grey** and last in the legend; they had the palette's next colour.
  `palette={None: "#bd1f01"}` gives them a colour again. In those plots the built-in palettes
  use their own greys last, so the fourth category and later ones may change colour. To keep
  the old colours, list them: `palette=[...]`.
- **A note on rows that aren't shown** is in the header and in saved images, which are a line
  taller. `Trellis(..., left_out_note=False)` leaves it out.
- **More categories than colours** gives a warning and a note in the header.
- **Levels without rows**, which an enum or a pandas categorical declares, give a note in the
  header.
- **A DuckDB enum's levels** are in their declared order, no longer alphabetical.
- **Bars and areas drawn behind a panel's own** (`compare()`, `facet="exclude"`) have an outline
  on top. Layers less than half opaque (`opacity=0.4`) have none.
- **Images of a plot with `compare()`** name the panel under the plot, and are a line taller.

## 0.13.0

**A boolean column's groups are called `False` and `True`**, no longer `0` and `1`, as a
colour, a facet, a shape, a dash or a `group=`. Change the code that names them:

```python
# 0.12
Trellis(df, wrap="passed").order("passed", [1, 0])

# now
Trellis(df, wrap="passed").order("passed", [True, False])
```

The old form draws the panels in their usual order, with a warning. A boolean colour was a
gradient from 0 to 1 and is now two colours, which `palette={False: "grey", True: "red"}`
sets; for the gradient, make the column a number first. On axes, for sizes and in summaries
booleans are still 0 and 1.

**Opening a saved page** (`save_html()`) needs a browser from May 2023 or later, as its data
is compressed. Pages saved before still open as they did.

Nothing else needs changing. Some plots look different:

- A binned colour scale with `midpoint=` has its steps from the midpoint, with as many
  colours on each side; the midpoint was ignored.
- A value on the edge of a step or a bin always counts in the one above. Some bars of a
  histogram, and some colours of a binned scale, change by it.
- `select(color=(low, high))` on a binned or quantile scale leaves out the values at `high`
  when that is an edge between two steps.
- An image of more columns than fit its `width=` is wider than asked, with a warning,
  where its last columns were cut off.
- `order()` with a level that the data hasn't on panels is no longer an error.

## 0.12.0

Nothing needs changing. Two things look different:

- `df.plot` (and `anytrellis.shortcuts.plot`) with several columns as series,
  `y=["mpg", "acceleration"]` or every number column, keeps them in the order given (or
  the table's) in the legend, the colours and a box plot's axis; they were sorted by
  name. So `mpg` now takes the first colour. To have them by name, sort the list, or call
  `.order("column", sorted(columns))` on the plot.
- `errorbar()` with several intervals (`level=(0.66, 0.95)`, or lists of ends) has no
  caps unless `cap=` asks for them. One interval still has caps of 0.25.

## 0.11.0

Nothing needs changing. One value reads differently now:

- `strip_label=` with braces is a template: `strip_label="{site}"` fills in each panel's
  `site`. A column whose own name has braces in it can't be named there any more: rename
  it (`df.rename({"{site}": "site"})`).

`jitter=` takes `"swarm"` as well as a number; any other string is refused.

## 0.10.0

Nothing needs changing: `tooltip=` still takes a list, and `opacity=` and `width=` still
take a number. Three things that were let through before are refused now, each with the
reason:

- `opacity=` outside 0 to 1 on `points`, `bars` and `rect` (`opacity=1.5`).
- `width=` of 0 or less on `line` and `segments`.
- `tooltip="country"`, one column as a string, which was read a letter at a time: give a
  list, `tooltip=["country"]`.

Size legends now write their values in full: 25,000 is "25k", not "2.5k", and 1972.5 is
"1972.5", not "1972".

## 0.9.0

**An axis's settings are one call, `axis()`.** The arguments, properties and methods that
set the scales and axes are gone; each is now an error that writes the call to use. Each
`axis()` call changes what it names and keeps the rest, so several old calls for one axis
become one:

```python
# 0.8
t = Trellis(cars, wrap="origin", share_y=False, x_scale="log", y_title="mpg")
t.limits(y=(0, None))
t.format(x=",.0f", y=".1f", color=".0f")

# now
t = Trellis(cars, wrap="origin")
t.axis("x", scale="log", format=",.0f")
t.axis("y", share=False, limits=(0, None), format=".1f", title="mpg")
t.legend(format=".0f")
```

| 0.8 | now |
| --- | --- |
| `Trellis(share_x=v)`, `t.share_x = v`, `t.share(x=v)` | `t.axis("x", share=v)` |
| `Trellis(share_y=v)`, `t.share_y = v`, `t.share(y=v)` | `t.axis("y", share=v)` |
| `Trellis(x_scale=v)`, `t.x_scale = v`, `t.scale(x=v)` | `t.axis("x", scale=v)` |
| `Trellis(y_scale=v)`, `t.y_scale = v`, `t.scale(y=v)` | `t.axis("y", scale=v)` |
| `Trellis(x_title=v)`, `Trellis(y_title=v)` | `t.axis("x", title=v)`, `t.axis("y", title=v)` |
| `t.limits(x=v)`, `t.limits(y=v)` | `t.axis("x", limits=v)`, `t.axis("y", limits=v)` |
| `t.limits(y=(None, None))`, `t.format(y="")` | `t.axis("y", limits="auto")`, `t.axis("y", format="auto")` |
| `t.format(x=v)`, `t.format(y=v)` | `t.axis("x", format=v)`, `t.axis("y", format=v)` |
| `t.format(color=v)` | `t.legend(format=v)` |
| `at.points(df, ..., share_y=v)`, `df.plot(..., share_y=v)` | `at.points(df, ...).axis("y", share=v)` |
| `print(t.share_y)`, `print(t.y_scale)` | `print(t.code())` |

**The automatic ticks are chosen differently.** Number axes now step by 1, 2, 5, and also
2.5, 4 and 3 times a power of ten (Talbot's extended method, as in ggplot2), and aim at
the spacing more closely, so many axes get different ticks than in 0.8. To pin the ticks
you relied on:

```python
t.axis("x", every=2)              # 0, 2, 4, ... as before on this axis
t.axis("y", ticks=[0, 10, 20])    # exactly these
t.axis("y", spacing=50)           # fewer of them
```

The figure's own sharing is unchanged: `concat(a, b, share_y=True)` and
`(a | b).share(y=True)` still share a range among plots. pandas' `logy=` and `ylabel=` on
`df.plot` still work.

Figures also look different:

**A figure's plots line up.** Plots side by side (`a | b`) or one under another
(`a / b`, `concat()`) have their panels lined up: the panels' edges in a column, their
tops in a row, and in a row the plots whose height is free as high as each other. Their
panels may move, or get narrower or higher than in 0.8. To keep the 0.8 layout:

```python
# 0.8: each plot laid out on its own
scatter | counts

# now: the same
concat(scatter, counts, align=False)
```

## 0.8.0

No code stops working. Two things a reader does work differently:

- **With select (or the new lasso) on, a click on a mark selects it**; a click on no mark
  still clears the selection, as before.
- **In a panel opened (or a plot of one panel), the arrow keys step through its marks**,
  showing each one's tooltip; in a grid they still move from panel to panel.

`save_png` takes `dpi=` for the printed size (`dpi=300`); `scale=` still works, but not
both together. `stats()` now gives the panels' statistics of any plot, not only of a paged
wrap.

## 0.7.0

No code stops working. Tooltips have a title line and a row a value, and in the minimal
and framed themes text is a pixel smaller in narrow panels and larger in an opened one
(`Theme(font_size=12)` keeps it at 12 px).

**Of a panel shape and a height set after the plot is made, the later one decides.** A
height given to the constructor still sets the panels' height over `aspect=` given with
it; but `t.aspect = 1` now lets a height go, and `t.panel_height = 200` lets a shape go,
as the new settings panel does:

```python
t = Trellis(cars, wrap="origin", panel_height=200)

# 0.6: the panels stay 200 px high
t.aspect = 1

# now: square panels; to keep the height, set it again
t.panel_height = 200
```

`t.title`, `t.subtitle`, `t.caption`, `t.height` and `t.panel_height` now redraw a shown
plot when set, and a height that isn't a positive number of pixels is refused
(`ValueError`).

## 0.6.0

No code stops working; the default look changes.

**Plots are drawn in the minimal theme.** Panels have no fill, strips read as titles, the
grid is fainter and runs across y only (across x too for points), the y title sits level
over the plot, a grid's row labels are level, a time axis has no title unless you give one,
and category colours come from Petroff's palette instead of tab10. To keep the old look, or
only its colours:

```python
# 0.5: filled panels and strips, a full grid, tab10
Trellis(cars, wrap="origin")

# now: the same
Trellis(cars, wrap="origin", theme="classic")

# the new look with the old colours
Trellis(cars, wrap="origin", palette="tab10")
```

## 0.5.0

No code stops working, and plots show what they did. New: `as_category()` reads a number
column as categories, so a column cast to text for that (`pl.col("year").cast(pl.String)`)
no longer needs to be.

## 0.4.0

No code stops working; one change in what a plot shows.

**Several facet columns get nested strips.** A plot faceted by a list of columns shows a
strip per column, each spanning the panels next to each other that share its level, not
one strip per panel naming the levels together. To keep the old strips:

```python
# 0.3: one strip per panel, "Adelie · Biscoe"
Trellis(penguins, wrap=["species", "island"])

# 0.4: the same
Trellis(penguins, wrap=["species", "island"], strips="joined")
```

## 0.3.0

No code stops working; two changes in what a plot shows, or when it reads its data.

**Long lines and dense points are drawn at the level of detail shown.** A panel of more
than 20,000 points of a line sends each series thinned to what its pixels show, and a
panel of more than 100,000 points is drawn as cells, coloured by the points in them. Zoom
in to see them in more detail, down to every point. Selections and `selected()` still use
every row; a saved page and an image show the detail shown
([Plot large data](../how-to/large.md)).

**A lazy table is read when the plot is first drawn**, not when the plot is made: a Polars
`LazyFrame`, a DuckDB relation or an Ibis table, with only the columns the plot uses. A
table that changes in between is drawn as it is then. To plot the rows as they are when
the plot is made, read them first:

```python
# 0.2: the rows as they were when the plot was made
Trellis(rel, wrap="station")

# 0.3: the same
Trellis(rel.pl(), wrap="station")   # a DuckDB relation, read (lazy.collect() for Polars)
```

Everything else in 0.3 is new: tables read a page at a time from a database
(`load="pages"`), a page per level of a column (`page=`), `pairs()` and `aspect=`. See the
[changelog](changelog.md).

## 0.2.0

One change in what a plot shows; no code stops working.

**A wrap of more than 100 panels pages.** It shows 6 by 4 panels at a time, with a bar to
turn the pages, sort and filter them ([Page through many panels](../how-to/pages.md)).
To draw every panel at once, as 0.1 did:

```python
# 0.1: all 300 panels in one grid
Trellis(df, wrap="station")

# 0.2: the same
Trellis(df, wrap="station", rows="all")
```

Everything else in 0.2 is new: images from the toolbar and from Python (`save_png`,
`save_svg`), violins, error bars, step lines and pages of panels. See the
[changelog](changelog.md).

## 0.1.0

The first release: nothing to change.
