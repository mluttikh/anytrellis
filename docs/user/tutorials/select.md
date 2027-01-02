# Select data and use it in Python

In this tutorial you select marks with a brush, a lasso, a click and the legend, follow countries
through fifty years of panels, and get the selected rows back in Python. It takes about
ten minutes, and follows [Facets and scales](facets-and-scales.md).

!!! note "On this page, the plots are live but Python is not"

    The plots here zoom, brush and pick colours as they do in a notebook, but nothing on
    the page runs Python. The Python results below were made when the page was built. In
    your notebook, a brush you draw reaches Python as soon as you let go.

## 1. Brush some marks

Fifty years of fertility and life expectancy, a panel per year:

```python exec="on" source="above" session="select" html="true"
from anytrellis import Trellis
from anytrellis.datasets import load

gapminder = load("gapminder")
years = Trellis(gapminder, wrap="year", cols=4, panel_height=130)
years.points(x="fertility", y="life_expect", color="region", size=5, tooltip=["country"])
years
print(years.embed_html())  # markdown-exec: hide
```

Click the plot, press **s** (or the toolbar's select button), and drag across the top-left
corner of a panel: few children, long lives. The brush selects the marks inside it in
*every* panel, and the rest fade: the same range, compared across the years.

- Drag the brush to move it.
- A brush shaped mostly sideways selects a range of x only; mostly up or down, of y only.
- A click on no mark, or **Esc**, clears it.
- Press **s** again to go back to panning.

A brush is a box. For a group of marks no box fits round, press **l** (or the toolbar's
lasso button) and draw round them: the lasso selects the marks inside its outline, in every
panel as the brush does. Drag it from inside to move it. A bar or a tile is selected when
the lasso meets it, a line when one of its points is inside.

With either one on, a **click** on a mark selects that mark alone; Shift+click (or Cmd or
Ctrl) adds another, or takes away one already selected. A click selects in its own panel,
not in every panel.

## 2. Pick colours in the legend

Click **South Asia** in the legend: its marks stay, the others fade. Shift+click
**East Asia & Pacific** to add it. With a brush too, a mark must be in both: brush a range,
then pick a colour in it. Click the only chosen entry again to clear.

## 3. Follow things across panels

A brush in one year selects different countries in each panel. To follow the *same*
countries through the years, say which column identifies them with `link=`:

```python exec="on" source="above" session="select" html="true"
followed = Trellis(gapminder, wrap="year", cols=4, panel_height=130, link="country",
                   title="Fewer than three children per woman in 1955: where they went")
followed.points(x="fertility", y="life_expect", color="region", size=5, tooltip=["country"])
followed.select(x=(0, 3), panel="1955")
followed
print(followed.embed_html())  # markdown-exec: hide
```

Here Python made the selection: `select(x=(0, 3), panel="1955")` brushes fertility below
three in the 1955 panel, and `link="country"` grows it to every row of the same countries,
in all the panels. Draw a brush in another year to follow other countries.

Which countries had many children in 1955 *and* few in 2005? With `combine="all"`, each panel
keeps its own selection, and the countries in all of them stand out:

```python exec="on" source="above" session="select" html="true"
both = Trellis(gapminder, wrap="year", cols=4, panel_height=130, link="country", combine="all",
               title="From more than six children per woman to fewer than three")
both.points(x="fertility", y="life_expect", color="region", size=5, tooltip=["country"])
both.select(x=(6, 9), panel="1955")
both.select(x=(0, 3), panel="2005")
both
print(both.embed_html())  # markdown-exec: hide
```

Brush a third year to narrow them further, or drag a brush to move it. **Esc** clears the
selection of the panel the pointer is on (or else the last one made), and "Clear all" every one.
The button beside it, "Don't combine", goes back to one selection at a time; in the plot above
this one, "Combine" starts keeping them.

## 4. The selection in Python

`selection` says what is selected, whether you brushed it in the browser or called
`select()`:

```python exec="on" source="above" result="python" session="select"
print(followed.selection)
```

`selected()` gives the selected rows, as the same kind of table you gave the plot (here
Polars):

```python exec="on" source="above" session="select" html="true"
rows = followed.selected()
rows.head()
print(rows.head()._repr_html_())  # markdown-exec: hide
```

So the countries are a line of Polars away:

```python exec="on" source="above" result="python" session="select"
print(rows["country"].unique().sort().to_list())
```

`select()` with no arguments clears the selection, and `select(color=["South Asia"])`
picks colours as the legend does. A lasso and clicks have their Python forms too:

```python
years.select(lasso=[(1, 70), (3, 70), (3, 82), (1, 82), (0.5, 76)])  # its corners
years.select(at=[(1.9, 80.1)], panel="2005")  # the mark there, as a click
```

`selection` then has the lasso's corners (`"lasso"`) or the points clicked (`"at"`, each
with its panel), and the brush's `x` and `y` are the lasso's extent. With `combine="all"` it is a
list of these, one for each panel selected in, and `select(panel="1955")` clears that panel's.

## What you learned

- **s** and a drag brush marks in every panel, **l** draws a lasso, a click picks one
  mark; a legend click picks colours.
- `link="column"` follows the things that column names across panels, and `combine="all"` finds
  those selected in every panel you brushed.
- `select()` selects from Python; `selection` and `selected()` read what is selected,
  also when you selected it in the browser.

To share one selection between *separate* plots (a scatter and a histogram of the same
cars), see [Link plots](../how-to/link.md).
