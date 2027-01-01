# Put live plots in your documentation

A documentation page, a report or a web app can hold any number of live plots: they zoom,
hover and select as in a notebook, without Python. The page needs two things.

**Each plot**: `embed_html()` gives it as a `<div>` that holds its data.

```python
print(plot.embed_html())
```

**The code that draws them, once**: `save_bundle()` writes `standalone.js` and `widget.css`
into a folder of your site, and returns their paths.

```python
import anytrellis as at

at.save_bundle("docs/assets/anytrellis")
```

```html
<link rel="stylesheet" href="assets/anytrellis/widget.css">
<script src="assets/anytrellis/standalone.js" defer></script>
```

For one plot in one file, `save_html()` is simpler: see [Share a plot](share.md).

## Material for MkDocs and Zensical

These docs are made this way. [markdown-exec](https://pawamoy.github.io/markdown-exec/)
runs a page's code blocks as the site is built:

````markdown
```python exec="on" source="above" html="true"
from anytrellis import Trellis
from anytrellis.datasets import load

plot = Trellis(load("cars"), wrap="origin").points(x="weight", y="mpg")
print(plot.embed_html())  # markdown-exec: hide
```
````

`source="above"` shows the code over the plot, and `# markdown-exec: hide` leaves the last
line out of it. Name the two files in the site's settings:

```yaml
# mkdocs.yml
extra_css: [assets/anytrellis/widget.css]
extra_javascript: [assets/anytrellis/standalone.js]
hooks: [docs_hooks.py]
```

```python
# docs_hooks.py: writes them before each build
import anytrellis as at


def on_pre_build(config):
    at.save_bundle("docs/assets/anytrellis")
```

Build with `mkdocs build --strict`: otherwise a block that raises leaves its error in the page
and the build passes. (The example's data, `load()`, needs Polars, pandas or PyArrow where the
site is built; your own plots need what they use.)

Zensical has no hooks: call `save_bundle()` in the script that builds the site, before it.

Plots follow the site's light and dark mode, and work with instant navigation
(`navigation.instant`).

## Another site or a web app

`embed_html()` is plain HTML on one line, so it goes wherever HTML does: a template
(marked safe, so it isn't escaped), or a raw HTML block. A plot added to the page later
starts by itself, and one taken off it frees its memory and its place on the GPU.

## Figures and linked plots

A [figure](figures.md) and a [link](link.md) have `embed_html()` too. Embed linked plots
with the link, or in one figure: on their own, each keeps its selection to itself.

```python
print((scatter | counts).embed_html())
print(at.link(scatter, counts).embed_html(cols=2))  # side by side
```

## Keep the code and the plots together

Write the bundle again whenever you build the site, as above. Plots made by a newer
anytrellis than the page's `standalone.js` may lack what is new in them: the browser's
console warns, and a plot the code can't read at all says so in its place. Plots made after
0.12 need a `standalone.js` from after 0.12; that one still draws the earlier plots.

## How heavy is a page?

The code is about 75 KB compressed, and the browser keeps it between pages. Each plot's data
is in the page, compressed: a few thousand rows are a hundred kilobytes or two, a million
points about 25 MB. [Summarise or sample](share.md#size) what a reader doesn't need. Plots start as they
come near the screen, so many on a page cost little until read.

If you commit the built pages: figures and links have a new identifier in each build, so
their HTML changes when nothing else did.
