# Change a plot from its settings panel

You explore a plot by trying things: two columns instead of three, each panel's own y
scale, a log axis, another colour column, the panels by their median. Editing the cell and
running it again for each is slow. The settings panel does it in the plot, and gives back
the Python, so nothing done by hand is lost.

## Open it

The toolbar's settings button (or ++comma++) opens it. It offers what the plot has:

| Section | Setting | In Python |
| --- | --- | --- |
| Layout | Columns (a wrap) | `t.cols`, `Trellis(cols=)` |
| | Panel shape: auto, wide (2:1), 4:3, square, tall (2:3), banked to 45° (lines), equal units (numbers of like ranges on both axes) | `t.aspect`, `Trellis(aspect=)` |
| Scales | Share x, share y: shared, free, per row or column (a grid), per page (paged), sliced | `axis("x", share=)`, `axis("y", share=)` |
| | x scale, y scale (numbers): linear, log, square root, symlog | `axis("x", scale=)`, `axis("y", scale=)` |
| | x ticks, y ticks (not categories): fewer, auto, more | `axis("x", spacing=)`, `axis("y", spacing=)` |
| Data | Colour by: a column with a few categories, or numbers; none | `t.color` |
| | Order panels by: the median, mean, smallest or largest value of y (else x), the rows, or as the levels go | `order(..., by=, of=)` |

Each change draws the plot again, from Python. One the plot can't draw (bars on a log
axis) is refused with the reason, and the plot stays as it was.

A plot given `panel_height=` or `height=` has its panels' height set by it, and the panel
shape shows it (*200 px high*). Choosing a shape lets that height go: the shape sets the
panels' height from then on, and the code says `aspect=` instead. *200 px high* stays in
the list, to go back to.

Every menu works that way: a choice the plot has that the list doesn't offer is listed
too, and stays once you choose another, to go back to:

- a shape of its own (`aspect=0.8`, as *5:4*, width to height);
- sharing the list has no place for (`axis("y", share="row")` on a wrap: per row of the wrap);
- a colour column of many categories (`color="name"`);
- an order of its own: given levels, descending, or of another column, as *As given* or
  as what it is (*Median weight, descending*). Choosing it puts that order back. Setting `t.panel_height`
or `t.height` again takes over from the shape; the latest of the two decides.

## Read it back in Python

Every setting is a property or method, both ways: what the panel set, Python reads (the
scales in `t.code()`), and what Python sets, the panel shows. `t.title`, `t.subtitle`,
`t.caption`, `t.height` and `t.panel_height` redraw a shown plot too, and are in its code.

```python exec="on" source="above" session="settings" result="text"
from anytrellis import Trellis
from anytrellis.datasets import load

cars = load("cars")
t = Trellis(cars, wrap="origin").points(x="weight", y="mpg", color="cylinders")
t.axis("y", share="sliced")  # as the panel's "Share y: Sliced"
t.color = "origin"           # "Colour by: origin"
print(t.color)
print(t.code())
```

## Copy as Python

The panel's *Copy as Python* puts the plot's code on the clipboard, and shows it.
`t.code()` returns the same: the calls that made the plot, with every change made since
in the panel, the page bar (sort, filters, pins) and on a panel (compare) written in.
A table is written as the name it has in the notebook. One without a name is `data`, with
a comment above the code that says so.

```python exec="on" source="above" session="settings" result="text"
t.order("origin", by="median", of="mpg")
print(t.code())
```

Run, the code makes the same plot. A page saved with `save_html` keeps *Copy as Python*
(the plot as it was saved); its other settings need Python, so it leaves them out.

### Tables a plot function makes

A function of yours that prepares a table and returns a plot knows a table its caller has
never seen. `name_data()` says how `code()` writes it:

```python exec="on" source="above" session="name-data" result="text"
import polars as pl

from anytrellis import Trellis

def prepare(lines, x):
    return lines.with_columns(place=pl.col(x) * 25.4)

def profile(lines, x):
    table = prepare(lines, x)
    t = Trellis(table, wrap="site").line(x="place", y="height")
    return t.name_data(table, "my_library.prepare({lines}, x={x})", lines=lines, x=x)

scan = pl.DataFrame({"site": ["a", "a", "b", "b"], "x": [0, 1, 0, 1], "height": [1, 3, 2, 4]})
print(profile(scan, "x").code())
```

A blank in braces takes a value of the call: a table is written as its reader's own name for
it (here the page has none to go by, so `data`; in a notebook, `scan`), anything else as
Python. Name a layer's own table the same way, after adding the layer.

The code is written as you give it and never run, so test that it makes the same plot:

```python
def test_code():
    t = my_library.profile(scan, "x")
    names = {"Trellis": Trellis, "my_library": my_library, "data": scan}
    again = eval(t.code(), names)
    again.save_svg("again.svg"); t.save_svg("plot.svg")
    assert Path("again.svg").read_text() == Path("plot.svg").read_text()
```

## Leave it out

`Trellis(..., controls=False)` removes the settings button, for a page to publish.

The panel changes the layout, the scales, the colour column and the order. Adding marks
or changing the data stays in code.
