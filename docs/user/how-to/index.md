# How-to guides

Steps for a task you already have in mind. Each guide starts from a plot like the one in
[Your first trellis plot](../tutorials/first-plot.md).

**Getting started**

- [Install anytrellis](install.md)
- [Plot your own tables](tables.md): Polars, pandas, PyArrow, DuckDB, Ibis or a dict of columns.

**Panels and scales**

- [Choose a facet layout](layout.md): a wrap or a grid, columns, height, titles.
- [Share or free the scales](scales.md): per row, per column, per panel.
- [Use a log, sqrt or symlog scale, or reverse one](log.md)

**Layers**

- [Draw lines, points and bars](marks.md)
- [Draw areas, bands, rects, segments and text](more-marks.md): ranges, heatmaps, contour lines,
  segments, labels, reference lines.
- [Show distributions](distributions.md): histograms, box plots, violins, densities, error
  bars, rugs, hexagonal bins and contours.
- [Plot every pair of columns](pairs.md): a scatterplot matrix, brushed across its panels.
- [Fit a smooth line](smooth.md): loess or least squares, with a confidence band.
- [Colours, legends and order](colours.md)
- [Make a plot readable by everyone](accessibility.md): a description for screen readers,
  shapes and dashes besides colour.

**Working with plots**

- [Link plots](link.md): one selection across separate plots.
- [Put different plots in one figure](figures.md): `a | b`, `a / b`, a grid; one page,
  one image.
- [Make a plot in one call](one-call.md): `at.line(df, x=, y=, wrap=)`, pandas'
  `df.plot`, and `df.trellis` on pandas and Polars tables.
- [Plot large data](large.md): millions of marks, hundreds of panels.
- [Page through many panels](pages.md): sort and filter them by each panel's statistics.
- [Change a plot from its settings panel](settings.md): columns, scales, colour and order,
  then *Copy as Python*.
- [Share a plot](share.md): a page that opens without Python.
- [Put live plots in your documentation](embed.md): many plots a page, their code once.
- [Use anytrellis in marimo](marimo.md)

**Coming from another library**

- [ggplot2 or seaborn](from-ggplot2-seaborn.md)
- [Altair or lattice](from-altair-lattice.md)

**When something goes wrong**

- [Fix a plot that doesn't show](troubleshooting.md)
