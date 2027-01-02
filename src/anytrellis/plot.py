"""``Trellis``: a plot of panels, one per facet level, each drawn with the same layers.

The plot is a plain Python object: layers are added with methods that return the plot (so
calls chain), and its widget is made when it is first shown. Python owns the tables, the
facets, the scales and the geometry; it describes them in a small JSON spec plus binary
buffers, which the browser draws on the GPU.
"""

from __future__ import annotations

import copy
import datetime as dt
import html
import json
import math
import numbers
import warnings
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, Never, Self, cast

import numpy as np

from anytrellis.axes import (
    check_angle,
    check_every,
    check_labels,
    check_midpoint,
    check_midpoint_kind,
    check_min_span,
    check_minor,
    check_panels,
    check_period,
    check_side,
    check_spacing,
    check_ticks,
    every_spec,
    labels_spec,
    min_span_units,
    minor_spec,
    placement_spec,
    ticks_spec,
)
from anytrellis.bundle import bundle, package_version
from anytrellis.channels import (
    DASHES,
    OPACITY_RANGE,
    SIZE_RANGE,
    WIDTH_RANGE,
    Channels,
    dash_units,
    shape_code,
)
from anytrellis.channels import SHAPES as MARKERS
from anytrellis.code import (
    Call,
    Named,
    call_text,
    chained,
    literal,
    recorded,
    recorded_init,
    template,
    written,
)
from anytrellis.codec import Buffers, packed, refs_of, slim
from anytrellis.compared import (
    Reference,
    how_compared,
    how_shown,
    reference_name,
    reference_of,
    references,
    shown_as,
)
from anytrellis.data import (
    MEASURE,
    MISSING_LABEL,
    Table,
    column_values,
    is_column,
    number_label,
    repeated,
    stacked,
)
from anytrellis.describe import OWN, Axis, describe, facet_phrase, valued
from anytrellis.detail import (
    DENSE,
    START_WIDTH,
    THIN,
    Detail,
    LineDetail,
    PointDetail,
    Shown,
    shaded,
)
from anytrellis.difference import (
    SHOWS,
    SIGNED,
    SIZE,
    Difference,
    NoDifferenceError,
    Show,
    refusal,
    subtract,
)
from anytrellis.difference import stats as difference_stats
from anytrellis.equal import equal_shape, fit_equal, linked_panels
from anytrellis.facets import (
    DIRECTION_NAMES,
    Grid,
    Order,
    Panel,
    Summary,
    build_grid,
    direction_of,
    layout_places,
    missing_last,
    order_doubt,
    ordered_levels,
    place,
    reorder,
    strip_columns,
    strip_texts,
)
from anytrellis.formats import axis_format, number_format, time_format
from anytrellis.layers import (
    FACET_MODES,
    STACKED,
    STEPS,
    SUMMARIES,
    FacetMode,
    Geometry,
    Layer,
    Position,
    area_geometry,
    axis_values,
    band_geometry,
    bar_geometry,
    expand,
    hidden_bars,
    jittered,
    line_geometry,
    pinned,
    point_geometry,
    rect_geometry,
    segment_geometry,
    series_codes,
    step_of,
    tells_apart,
)
from anytrellis.left_out import NO_ROWS, LeftOut, absent_levels, counts, left_out, sentence
from anytrellis.left_out import spec as left_out_spec
from anytrellis.linking import Link, Masks, combine_of, highlight_message, values_of
from anytrellis.pages import (
    AUTO_PANELS,
    PAGE_COLS,
    PAGE_ROWS,
    Paging,
    Stat,
    builtin_stats,
    given_stats,
    page_labels,
    page_list,
    queried_stats,
    stat_label,
    trends,
)
from anytrellis.pages import order as panel_order
from anytrellis.periods import Period, Periods, find_periods, periods_note
from anytrellis.query import (
    always,
    among_labels,
    combos,
    distinct,
    drawn,
    in_polygon_expr,
    linked,
    never,
    panel_extents,
    panel_summaries,
    panel_trends,
    within,
)
from anytrellis.ranges import Cut, Ranges, find_ranges, ranges_note
from anytrellis.scales import PAD, AxisKind, Extent, Range, Share, domains, group_ids, share_mode
from anytrellis.selection import (
    Brush,
    brush_panel,
    brush_parts,
    ends_before,
    grow,
    in_polygon,
    legend_range,
    link_keys,
    range_in,
    range_out,
    row_mask,
    value_out,
    with_part,
)
from anytrellis.stats import COUNT, PANEL, Members, Part
from anytrellis.stats import parts as summary_parts
from anytrellis.styling import (
    CONTEXT_COLOR,
    MISSING_COLOR,
    NumberScale,
    beside_missing,
    built_in,
    is_color,
    rgba,
)
from anytrellis.summaries import counts as counts_of_rows
from anytrellis.summaries import linked_counts, saved_members
from anytrellis.summaries import parts as queried_parts
from anytrellis.summaries import selected as summaries_selected
from anytrellis.theme import Theme, theme_of
from anytrellis.transforms import SCALES, TRANSFORMS, forward, inverse, on_scale_expr, scalar

if TYPE_CHECKING:
    from anytrellis.compose import ColorJoin, Concat, Shared, SharedColors
    from anytrellis.widget import TrellisWidget

SPEC_VERSION = 2
"""What a page's code must read to draw a plot (versions.ts). 2: its data compressed."""
RENDERERS = ("auto", "webgpu", "webgl2", "canvas2d")
LEGENDS = ("auto", "top", "bottom", "right", "none")
BAR_STATS = ("identity", "count", "sum", "mean", "median")
STRIPS = ("nested", "joined")
EMPTY = ("draw", "blank", "levels")
SPACES = ("fixed", "free_x", "free_y", "free")
"""Panels sized by their range: ``free_x``, the columns by their x range; ``free_y``, the
rows by their y range; ``free``, both (as ggplot2's ``space=``)."""
MARGINS = (False, True, "row", "col")
LOADS = ("all", "pages")
PAGE_MARKS = ("points", "line", "text", "segment", "rug")
"""The marks ``load="pages"`` draws from the plot's data (a page's rows each)."""

END_GAP = 5
"""Room between a line's end and its name (px; labels.ts: END_GAP)."""


class Trellis:
    """A trellis of panels: one per level of the facet columns, each drawn with the same
    layers, on shared scales unless told otherwise.

    ```python
    from anytrellis import Trellis

    t = Trellis(df, wrap="station")                  # or row="site", col="year"
    t.line(x="time", y="temp", color="sensor")
    t                                                # scroll to zoom: shared axes zoom together
    ```

    Args:
        data: The table the layers draw (Polars, PyArrow, pandas, DuckDB, Ibis, or a dict
            of arrays). A layer may bring its own; a layer whose data lacks the facet
            columns is drawn in every panel, and one that has some of them in every panel
            that matches. A lazy table (a Polars ``LazyFrame``, a
            DuckDB relation, an Ibis table) is read in one query, with only the columns
            the plot uses, and computes the panels' summaries itself.
        row: Facet column(s) whose levels are the grid's rows. A number column that holds
            amounts (more than 12 different values, and not whole numbers with about as many
            rows each) is split into four ranges; ``cut("weight", 6)`` says which ranges, and
            ``as_category`` gives each value a panel. A time column with more than 12
            different times is split into periods, such as months;
            ``period("time", "week")`` says which. So for ``col``, ``wrap`` and ``page``.
        col: Facet column(s) whose levels are the grid's columns.
        wrap: Facet column(s) whose levels are panels wrapped into ``cols`` columns (not
            with ``row`` or ``col``).
        repeat: Number (or time) columns, a row of panels each, as stacked time series: the
            data is melted, the column's name in ``measure`` (the rows' facet column) and
            its value in ``value``, which the layers draw as ``y``:
            ``Trellis(weather, repeat=["temp_max", "wind"]).line(x="date", y="value")``.
            Each row has its own y scale (unless ``axis("y", share=)`` says otherwise), its strip
            names the column (by its label), and ``col`` and ``page`` still facet. Not with
            ``row`` or ``wrap``.
        cols: Columns of a wrap (default: about the square root of the panels; 6 a page).
        layout: A wrap's panels placed by hand (as geofacet's grids): a table with the wrap
            column(s) and ``row`` and ``col``, counted from 1, or a dict ``{level: (row,
            col)}``. Cells without a panel stay empty, so a map's shape keeps; a panel with
            no place is an error. Not with ``direction``, ``cols`` or paging (``rows``).
        direction: How a wrap fills its cells (as ggplot2's ``facet_wrap(dir=)``): ``"h"``,
            rows left to right from the top (as text reads); ``"v"``, columns top to bottom
            from the left; or two letters, the side each row or column starts at and the
            side the first one is at: ``"rt"`` (rows right to left, the first at the top, for
            text read right to left), ``"lb"`` (rows from the bottom, as lattice), ``"tl"``,
            ``"tr"``, ``"bl"``, ``"br"``, ``"rb"``. A paged wrap fills each page so.
        rows: Rows of panels a page of a wrap shows: a wrap of more than 100 panels shows 4
            at a time, and the reader turns the pages, sorts and filters the panels (by
            their statistics: see ``panel_stats``). ``rows=3`` pages any wrap; ``"all"``
            never pages. With ``page``: a page level with more panels than fit goes on
            several pages.
        page: Column(s) whose levels are pages: each page shows one level's grid (``row``,
            ``col``: the same rows and columns on every page) or wrap (its panels, sorted
            and filtered as any paged wrap's). The reader picks the page by its level.
        height: The plot's height in CSS pixels (default: from ``panel_height``).
        panel_height: Each panel's height in CSS pixels (default: from its width).
        space: Panels sized by their range (as ggplot2's ``space=``): ``"free_x"``, each
            column as wide as its x range takes of them all, so a unit (a category, a day)
            is as wide in every panel; ``"free_y"``, each row as high as its y range;
            ``"free"``, both; ``"fixed"``, every panel the same size. It goes with free
            scales: ``"free_x"`` needs ``axis("x", share="col")`` or ``False`` (a wrap: one
            row of panels), ``"free_y"`` ``axis("y", share="row")`` or ``False`` (a wrap:
            one column). A
            category axis's range is the levels from the panel's first to its last.
        aspect: Each panel's height as a multiple of its width (``1``: square), or
            ``"bank"``: the one showing the lines' median slope at 45 degrees, where
            changes are easiest to compare (Cleveland's banking; the ``smooth()`` fits', or
            without them the ``line()`` layers'), unless
            ``height`` or ``panel_height`` is given (default: about 0.62, between 90 and
            300 px). ``"equal"``: one unit of x as long as one of y (a map, x and y both in
            mm), however the plot is zoomed or sized: the panels take the data's shape, and
            a height given, or a zoom, widens a range instead. Both axes linear numbers.
        title: A title over the plot: what it shows, or better what it says.
        subtitle: A line or two under the title (what is plotted, the units, the period).
        caption: A note under the plot (the source, a footnote). Like the title and
            subtitle it is part of exported images.
        labels: Names to show for columns, ``{"mpg": "Fuel use (mpg)"}``: in the axis and
            legend titles, the tooltips, a page's title and the sort and filter menus
            (code still names columns as they are: ``pages(sort="mean mpg")``).
        palette: Colours for category colour columns: a list of colours, a name
            (``"petroff10"``, ``"okabe-ito"``, ``"observable10"``, ``"tab10"``, ...; default:
            the theme's), or a dict giving categories their colours, ``{"Europe":
            "#1f77b4"}``, so they keep them across plots (the others: the theme's colours
            that are left, in order). Number colour columns: ``colormap()``.
        legend: ``"auto"``: in a wrap's empty cells after its last panel when it fits there,
            under the plot otherwise; ``"bottom"``: always under the plot; ``"right"``: in
            a column right of the plot (under it when too tall); ``"none"``: no legend. Also
            ``legend()``.
        strips: With several facet columns, ``"nested"``: a strip per column, each spanning
            the panels of its level (the first column's outermost); ``"joined"``: one strip
            per panel, row or column naming its levels together (``"north · A"``).
        strip_label: A column whose value names each panel: every panel gets a strip of its
            own with it (a grid too), in place of the strips above. It must have one value
            per panel; a panel without one is named by its levels. Or a template naming
            columns in braces: ``"{site} · {year}"``, ``"Station {station} ({region})"``,
            each column with one value per panel (the facet columns have). Panel names in
            ``panels()`` and ``open()`` stay their levels.
        empty: A grid's cells without data: ``"draw"`` (empty panels, so a missing
            combination shows) or ``"blank"`` (left out, the others in their rows and
            columns: a triangle stays a triangle). With ``page=``: the cells without data
            on every page, so each page has the same cells. ``"levels"``: an empty panel
            too for each level without rows, of those the column's type declares (an enum,
            a pandas categorical) or ``order()`` lists; of a wrap too.
        margins: A grid's "(all)" panels, each of the rows of several panels (as ggplot2's
            ``facet_grid(margins=TRUE)``): ``"row"``, an (all) row under the rows, each
            panel the rows of its column; ``"col"``, an (all) column right of the columns,
            each panel the rows of its row; ``True``, both and a corner of every row. Every
            layer draws them, summaries (hist, box, smooth, ...) computed of their rows.
        fit_y: Start with y fitted to the data in view: zooming or panning x refits each y
            scale (shared ones to all their panels), until y is zoomed by hand. The ``y`` key
            and the toolbar switch it on and off.
        panel_buttons: Show a panel's buttons (open, pin, compare) when the pointer is on
            it. ``False`` leaves them out; double-click, Enter, ``p`` and ``c`` still do
            the same.
        left_out_note: Say in the plot's header, and under it in saved images, how many
            rows the layers couldn't draw and why (``left_out``). ``False`` leaves it to
            the description. The header's note on levels without rows goes with it.
        link: Column(s) that identify a thing across panels (a country, a station): a
            selection grows to every row sharing them, in all panels and layers that have
            the columns. Select a few countries in 1955 and see them in every year.
            (Separate plots sharing a selection: ``anytrellis.link``.)
        combine: With ``link``, what a selection does while another panel has one. None: it
            replaces that. ``"all"``: each panel keeps its own, and what is in all of them is
            selected: the countries here in 1955 *and* there in 2005. The reader can switch in
            the plot's header.
        load: How a lazy table's rows are read: ``"all"`` (every row, once) or ``"pages"``
            (a paged wrap: only the rows of the panels of the page shown and the pages either
            side of it, read again as the reader turns the pages; the panels' statistics,
            the axes' ranges and the colours' levels come from the database). For a table
            in a database: lines, points and text drawn from the plot's data (other layers
            bring their own); not with ``link``. ``save_html`` reads every panel's rows,
            a few panels at a time.
        theme: How the plot looks: ``"minimal"``, ``"framed"``, ``"classic"``, or an
            ``anytrellis.Theme`` changing any of their settings (default: ``"minimal"``, or
            what ``anytrellis.set_theme`` set). minimal: nothing behind the data but a faint
            grid (across y, and x for points), strips as titles at the left, the y title
            level over the plot (``"↑ temp"``), Petroff's colour-vision-tested palette.
            framed (after Observable Plot): a thin frame around each panel and more room
            between them, strips centred, the x title at its axis' end, d3's observable10.
            classic (the look before 0.6): grey panels and strips, a full grid, titles on
            their side, tab10. Every theme but classic leaves a time axis untitled unless
            ``axis("x", title=)`` gives one.
        renderer: ``"auto"`` (WebGPU, then WebGL2, then Canvas 2D), or one of them.
        redundant: A colour column also gives points their shapes and lines their dashes
            (a category column: one legend shows both), so colour doesn't carry it alone,
            for readers who don't tell the colours apart or print in grey. A layer's own
            ``shape=`` or ``dash=`` wins. Default: the theme's (``set_theme(redundant=True)``
            for every plot).
        controls: The settings panel (its toolbar button): the columns, the panels' shape,
            the scales and how they are shared, the colour column and the panels' order,
            each the property or method that sets it (``t.cols``, ``t.axis("y",
            share=)``), and "Copy as Python" (``code()``). ``False`` leaves it out (a page
            to publish).
        alt: The plot's description for screen readers, in place of the one made from what
            it shows ("Scatter of mpg against weight, one panel per origin (3), coloured by
            cylinders. 398 rows. ..."; ``description``). Saved images and pages carry it
            too.
    """

    _given: Call
    """The call that made the plot (``code``)."""
    _calls: list[Call]
    """The calls that built it since, as recorded."""
    _named: list[Named]
    """Its tables' code, as given (``name_data``)."""
    _recording: bool
    """Inside a recorded call: the calls it makes are not recorded."""

    if not TYPE_CHECKING:  # (hidden from type checkers: a typo stays an error there)

        def __getattr__(self, name: str) -> Any:
            if name in MOVED_ARGS or name in MOVED_METHODS:
                raise AttributeError(_moved_message(name))
            raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

        def __setattr__(self, name: str, value: Any) -> None:
            if name in MOVED_ARGS:
                raise AttributeError(_moved_message(name, value))
            object.__setattr__(self, name, value)

    @recorded_init
    def __init__(
        self,
        data: Any = None,
        *,
        row: str | Cut | Period | Sequence[str | Cut | Period] | None = None,
        col: str | Cut | Period | Sequence[str | Cut | Period] | None = None,
        wrap: str | Cut | Period | Sequence[str | Cut | Period] | None = None,
        repeat: Sequence[str] | None = None,
        cols: int | None = None,
        layout: Any = None,
        direction: str = "h",
        rows: int | str | None = None,
        page: str | Cut | Period | Sequence[str | Cut | Period] | None = None,
        height: int | None = None,
        panel_height: int | None = None,
        space: str = "fixed",
        aspect: float | str | None = None,
        title: str = "",
        subtitle: str = "",
        caption: str = "",
        labels: Mapping[str, str] | None = None,
        palette: str | Sequence[str] | Mapping[str, str] | None = None,
        legend: str = "auto",
        strips: str = "nested",
        strip_label: str | None = None,
        empty: str = "draw",
        margins: bool | str = False,
        fit_y: bool = False,
        panel_buttons: bool = True,
        left_out_note: bool = True,
        link: str | Sequence[str] | None = None,
        combine: Literal["all"] | None = None,
        load: str = "all",
        theme: str | Theme | None = None,
        renderer: str = "auto",
        redundant: bool | None = None,
        alt: str | None = None,
        controls: bool = True,
        **moved: Never,
    ) -> None:
        for name, value in moved.items():  # an axis's setting given here, as it was once
            if name in MOVED_ARGS:
                raise TypeError(_moved_message(name, value))
            raise TypeError(f"Trellis() got an unexpected keyword argument {name!r}")
        self.theme: Theme = theme_of(theme)
        self.redundant = bool(self.theme.redundant if redundant is None else redundant)
        self.alt = alt
        self.controls = bool(controls)
        named = _named_colors(palette)  # a dict: a colour per category
        if isinstance(palette, Mapping):
            palette = None
        elif palette is not None:
            Theme(palette=palette)  # an unknown name or colour raises here
        self._repeat = _names(repeat)
        if self._repeat:
            if data is None:
                raise ValueError("repeat= melts the plot's data: give data")
            if row is not None or wrap is not None:
                raise ValueError("repeat= makes the plot's rows: not with row= or wrap=")
            data = repeated(data, self._repeat)
            row = MEASURE  # (each column its own y scale, untitled: the strips name them)
        self._data = None if data is None else Table(data)
        if load not in LOADS:
            raise ValueError(f"load must be one of {LOADS}, got {load!r}")
        self._load = load
        self._page_tables: dict[int, Table] = {}
        """``load="pages"``: the layers drawing the plot's data, and the rows read of it."""
        self._read: _Read | None = None
        """``load="pages"``: the rows read last, of the panels around the page shown."""
        self._queried: dict[int, tuple[Any, list[Part], int, bool]] = {}
        """``load="pages"``: each summary layer's parts, every panel's (by the panels and
        log axes they were made for)."""
        self._cuts: dict[str, Cut | Period] = {}
        """Facet columns split as ``cut()`` and ``period()`` say."""
        self._ranges: dict[str, Ranges | Periods] = {}
        """Those split, as last built: as they say, or by the plot itself."""
        self._found_ranges: dict[Any, Ranges | Periods | int] = {}
        """Each facet column's ranges or periods, found once."""
        self._kept_values: dict[str, int] = {}
        """Number facet columns with a panel per value: how many."""
        self._by_period: dict[str, Periods] = {}
        """The axes whose times the panels are stretches of, as last built."""
        self._row = self._facet_names(row, "row")
        self._col = self._facet_names(col, "col")
        self._wrap = self._facet_names(wrap, "wrap")
        if self._wrap and (self._row or self._col):
            raise ValueError("use wrap= alone, or row= and/or col= (a grid), not both")
        self._page = self._facet_names(page, "page")
        both = set(self._page) & {*self._row, *self._col, *self._wrap}
        if both:
            raise ValueError(f"{sorted(both)}: a page column can't be a row, col or wrap one too")
        if self._page and rows == "all":
            raise ValueError("page= shows a page per level: not with rows='all'")
        if cols is not None and cols < 1:
            raise ValueError("cols must be at least 1")
        self._cols = cols
        self._direction = direction_of(direction)
        if self._direction != "lt" and (self._row or self._col):
            raise ValueError("direction= fills a wrap's cells: give wrap= (a grid's cells are "
                             "its rows' and columns')")  # fmt: skip
        if rows is not None and rows != "all" and (not isinstance(rows, int) or rows < 1):
            raise ValueError(f"rows must be at least 1, or 'all', got {rows!r}")
        if isinstance(rows, int) and (self._row or self._col or not (self._wrap or self._page)):
            raise ValueError("rows= pages a wrap: give wrap= (a grid shows all its cells)")
        if load == "pages" and not (self._wrap or self._page):
            raise ValueError("load='pages' reads a plot's pages: give wrap= or page=")
        if load == "pages" and rows == "all":
            raise ValueError("load='pages' reads a wrap a page at a time: not with rows='all'")
        self._rows = rows
        if space not in SPACES:
            raise ValueError(f"space must be one of {SPACES}, got {space!r}")
        self._space = space
        self._places = None if layout is None else self._layout_places(layout)
        self._given_stats: Table | None = None
        self._paging: Paging = {}
        self._views: dict[str, dict[str, Any]] = {}
        self._stats_cache: tuple[dict[str, Any], list[Stat]] | None = None
        self._start_zoom: dict[str, Any] | None = None
        """A view's zoom (``show_view``) the browser has not shown yet: sent when a view
        starts, and the zoom a saved page opens with."""
        self._stats: list[Stat] = []
        self._share: dict[str, Share | Literal["auto"]] = {"x": "auto", "y": "auto"}
        self._scales: dict[str, str] = {"x": "linear", "y": "linear"}
        self._reverse: dict[str, bool] = {"x": False, "y": False}
        self._titles: dict[str, str | None] = {"x": None, "y": None}
        """The axes' titles given (``axis(title=)``); None: the column's label."""
        self._shown: dict[str, bool] = {"x": True, "y": True}
        """The axes drawn (``axis(show=False)``: neither ticks, labels nor title)."""
        self._spacing: dict[str, Any] = {}
        """The px between an axis's ticks (``axis(spacing=)``); absent: 80 along x, 36 y."""
        self._every: dict[str, Any] = {}
        self._min_span: dict[str, Any] = {}
        self._midpoint: dict[str, Any] = {}
        """An axis's step (``axis(every=)``), as given."""
        self._ticks: dict[str, Any] = {}
        """An axis's ticks (``axis(ticks=)``), as given: values, or values to labels."""
        self._minor: dict[str, Any] = {}
        """An axis's minor ticks (``axis(minor=)``): True, False, a number of parts or positions."""
        self._panels: dict[str, Any] = {}
        """Which panels draw an axis (``axis(panels=)``)."""
        self._side: dict[str, Any] = {}
        """Where an axis goes (``axis(side=)``)."""
        self._labels: dict[str, Any] = {}
        """How an axis's labels are set (``axis(labels=)``); absent: as they fit."""
        self._angle: dict[str, Any] = {}
        """Angled labels' angle, degrees (``axis(angle=)``)."""
        self._period: dict[str, Any] = {}
        """A time axis's labels in the middle of their periods (``axis(period=True)``)."""
        self._orders: dict[str, Order] = {}
        self._checked_lines: dict[int, Table | None] = {}
        """The rows each layer's lines were checked with (``_check_lines``; None: it has
        warned)."""
        self._checked_colors: dict[str, tuple[int, int]] = {}
        """The categories and colours of each column warned of (``_find_repeats``)."""
        self._checked_orders: dict[str, Order] = {}
        """Those whose levels were compared with the data's (``_check_orders``)."""
        if self._repeat:  # the rows as the columns were given
            self._orders[MEASURE] = Order(levels=self._repeat)
        self._categories: frozenset[str] = frozenset()
        """Number columns read as categories (``as_category``)."""
        self._layers: list[Layer] = []
        self._tables: dict[int, Table] = {}
        self._height = _pixels("height", height)
        self._panel_height = _pixels("panel_height", panel_height)
        self._let_go: tuple[Any, Any] | None = None
        """The height and panel height a panel shape replaced, for the settings panel to
        offer again."""
        self._aspect_given = _aspect_of(aspect)
        self._kept: dict[str, list[tuple[Any, str]]] = {}
        """The settings panel's choices a plot had that its lists don't offer (share
        "row" on a wrap, a colour column of many levels), kept once shown, to go back to."""
        self._kept_orders: dict[str, Order | None] | None = None
        """The panels' order a plot had that the panel's list doesn't offer (given
        levels, descending, of another column), kept to go back to."""
        self._own_aspect: float | None = None
        """A panel shape given that the settings panel has no choice for (0.8), kept there
        as one once set."""
        self._keep_aspect()
        self._banked: float | None = None
        """``aspect="bank"`` with ``load="pages"``: the aspect banked from the rows read
        first, kept so that turning the pages doesn't change the panels' shape."""
        self._title = title
        self._subtitle = subtitle
        self._caption = caption
        self.labels: dict[str, str] = _labels(labels)
        self.palette: str | list[str] | None = (
            palette if isinstance(palette, str) else list(palette) if palette else None
        )
        self._named_colors: dict[str, str] = named or {}
        self._number_scale = NumberScale()
        if legend not in LEGENDS:
            raise ValueError(f"legend must be one of {LEGENDS}, got {legend!r}")
        self._legend: dict[str, Any] = {"position": legend, "title": None}
        self._limits: dict[str, tuple[Any, Any]] = {}
        self._joined: dict[str, tuple[float, float]] = {}
        """A figure's range for an axis, which every panel takes (``compose.Shared``)."""
        self._join_keys: dict[str, str] = {}
        """The names of the ranges in ``_joined``, which the plots sharing one zoom by
        together in the browser (the spec's axis ``joined``)."""
        self._sharing: dict[str, Shared | SharedColors] = {}
        """The plots it shares an axis's range with, or its colours (``"color"``), in the
        figure last shown or saved."""
        self._own: dict[str, Range] = {}
        """Its range on each axis over every panel, as last built (before ``_joined``)."""
        self._looked: dict[str, dict[str, Any]] = {}
        """Each shared axis's settings as last given it in a figure (``_axis_look``)."""
        self._joined_colors: dict[str, ColorJoin] = {}
        """A figure's scale for each colour column it shares (``compose.SharedColors``)."""
        self._formats: dict[str, str] = {}
        self._notes: list[dict[str, Any]] = []
        """``annotate()``'s notes, as given."""
        self._shares: str | None = None
        self._left_out: list[LeftOut] = []
        """The axis of shares (every mark ``position="fill"``), as last drawn."""
        if strips not in STRIPS:
            raise ValueError(f"strips must be one of {STRIPS}, got {strips!r}")
        self.strips = strips
        if empty not in EMPTY:
            raise ValueError(f"empty must be one of {EMPTY}, got {empty!r}")
        self._keep_empty = empty != "blank"
        self._every_level = empty == "levels"
        if margins not in MARGINS:
            raise ValueError(f"margins must be one of {MARGINS}, got {margins!r}")
        if margins is not False and not (self._row or self._col):
            raise ValueError("margins= adds an (all) row or column to a grid: give row= "
                             "or col=")  # fmt: skip
        # (an (all) row, an (all) column); True: those the grid has rows and columns for
        both = margins is True
        self._margins = (
            margins == "row" or (both and bool(self._row)),
            margins == "col" or (both and bool(self._col)),
        )
        if strip_label is not None and not (self._row or self._col or self._wrap or self._page):
            raise ValueError("strip_label= names facet panels: give row=, col= or wrap=")
        if strip_label is not None:
            strip_columns(strip_label)  # a template that can't be read: refused now
        self.strip_label = strip_label
        self.fit_y = bool(fit_y)
        self.panel_buttons = bool(panel_buttons)
        self.left_out_note = bool(left_out_note)
        self._link = _names(link)
        self._combine = self._combined_by(combine)
        self._selection: Brush | None = None
        self._axes: dict[str, tuple[AxisKind, list[str] | None, float]] = {}
        self._keys: dict[int, np.ndarray | None] = {}
        if renderer not in RENDERERS:
            raise ValueError(f"renderer must be one of {RENDERERS}, got {renderer!r}")
        self.renderer = renderer
        self._widget: TrellisWidget | None = None
        self._focus: str | None = None
        self._compare: Reference | None = None
        self._minus: Difference | None = None
        """What the plot as built subtracts (``compare(show="difference")``), or None."""
        self._view: dict[str, Any] | None = None
        """What the browser last showed: its width and each scale group's range (images)."""
        self._link_group: Link | None = None
        self._highlight: Masks | None = None
        """The rows another plot of the link selects (``anytrellis.link``), or None."""
        self._linked_keys: tuple[tuple[str, ...], list[tuple[Any, ...]]] | None = None
        """``load="pages"``: the keys another plot of the link selects (its ``on`` columns
        and their values), or None."""
        self._made: dict[int, tuple[Table, Geometry, Any]] = {}
        """``load="pages"``: per layer drawing a page's rows, the geometry made last, of
        which rows, and for which scales: a page turned keeps that of the panels still
        read."""
        self._linked_counts: dict[int, tuple[Any, dict[int, np.ndarray]]] = {}
        """``load="pages"``: per summary layer, its rows' counts of the rows of the keys
        chosen last (and what they were counted for): kept while the pages turn."""
        self._scene_cache: tuple[dict[str, Any], Buffers] | None = None
        self._geometry: list[tuple[Layer, Table, Geometry | None]] = []
        self._drawn: list[_Drawn] = []
        self._window: frozenset[int] | None = None
        """A paged plot's panels whose data the widget has (None: every panel's)."""
        self._full: list[_Sent] = []
        """Each spec layer's entry for every panel (``_sent``: the window's of it)."""
        self._start: list[_Sent] = []
        """``_full`` as the plot starts (a saved page's)."""
        self._full_scene_cache: tuple[dict[str, Any], Buffers] | None = None
        self._full_entries: list[tuple[Layer, _Sent]] | None = None
        """``load="pages"``, paged: each layer of ``_full_scene``'s spec as built, a chunk
        of panels at a time (their tables the rows the layers draw): a saved link's keys."""
        self._reads_on: tuple[str, ...] = ()
        """The ``on`` columns of the link of the plot it was copied from (``_alone``): read
        with the rows, for a saved link's keys."""
        self._chunk: frozenset[int] | None = None
        """``load="pages"``, a saved page's build: the panels read now, in place of those
        around the page shown (``_chunked_scene``)."""

    # ---- layers -------------------------------------------------------------------------

    @recorded
    def line(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        color: str | None = None,
        group: str | Sequence[str] | None = None,
        step: str | None = None,
        dash: str | Sequence[float] | None = None,
        label: str | None = None,
        width: float | str = 1.5,
        width_range: tuple[float, float] = WIDTH_RANGE,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        tooltip: Sequence[str] | Mapping[str, str | None] = (),
        name: str | None = None,
    ) -> Self:
        """Lines through the points of each series, sorted by x; or steps between them.

        ```python
        t = Trellis(gapminder, wrap="region")
        t.line(x="year", y="life_expect", group="country", width=1)
        t.line(x="time", y="state", step="post")    # each value holds until the next
        t.line(x="year", y="pop", color="scenario", dash="scenario")  # a dash each
        t.line(x="year", y="gdp", color="country", label="end")  # names, not a legend
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The x column.
            y: The y column.
            color: A colour column, or one colour. Categories: a line each. Numbers colour
                a line along its length and don't split it; for a line per value, give the
                column as ``group`` too: ``color="depth", group="depth"``.
            group: Column(s) whose combinations are separate lines (besides ``color``).
            step: Steps instead of slopes: ``"post"`` (each value holds until the next
                point: a level that changes at the points, as a counter or a state),
                ``"pre"`` (each value holds back to the point before) or ``"mid"`` (each
                holds to halfway between the points).
            dash: A category column (a line each, dashed by its level: solid, dashed,
                dotted, dot-dash, long dash, two-dash, then again), or one dash as dash and
                gap lengths in px (``(4, 3)``, as ``rule``'s). The same column as
                ``color``: one legend shows both.
            label: ``"end"``: each series' name (its colour's category, else its groups')
                at the end of its line, in its colour, in place of a legend (best for up to
                about seven lines). Each name once in the plot, in the panel where its line
                ends rightmost; at the last point in view as you zoom. Hovering a name shows
                its line in every panel, and a click selects it, as its legend entry would.
            width: Line width in CSS pixels, or a number column: each segment's width grows
                with its value (between two rows: their values' mean), from the thinnest of
                ``width_range`` to the thickest (a missing value: the thinnest).
            width_range: The thinnest and thickest (px) of a width column.
            opacity: 0 to 1.
            facet: ``"auto"`` (each row in its panel; every panel when the data has no facet
                columns), ``"include"``, ``"all"`` (every row in every panel) or
                ``"exclude"`` (each panel shows the other panels' rows: grey context).
            tooltip: Columns shown on hover, besides x and y.
                A dict gives each its format: ``{"pop": ".2s", "name": None}``.
            name: The layer's name.
        """
        if step not in (None, *STEPS):
            raise ValueError(f"step must be one of {STEPS} or None, got {step!r}")
        if label not in (None, "end"):
            raise ValueError(f'label must be "end" or None, got {label!r}')
        by = dash if isinstance(dash, str) else None
        widths = _width(width, width_range)
        pattern = [] if dash is None or isinstance(dash, str) else \
            dash_units(dash, widths["width"])  # fmt: skip
        layer = Layer("line", name or self._name("line"), data, x, y, color, _names(group),
                      facet, **widths, opacity=opacity, **_tips(tooltip),
                      step=step, dash=pattern, dash_by=by, label=label)  # fmt: skip
        return self._add(layer)

    @recorded
    def points(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        color: str | None = None,
        shape: str | None = None,
        size: float | str = 5.0,
        size_range: tuple[float, float] = SIZE_RANGE,
        opacity: float | str = 0.85,
        opacity_range: tuple[float, float] = OPACITY_RANGE,
        jitter: float | Literal["swarm"] = 0.0,
        position: Literal["identity", "dodge"] = "identity",
        facet: FacetMode = "auto",
        tooltip: Sequence[str] | Mapping[str, str | None] = (),
        name: str | None = None,
    ) -> Self:
        """A point per row.

        ```python
        t = Trellis(penguins, wrap="species")
        t.points(x="flipper_length_mm", y="body_mass_g", color="sex")
        t.box(x="species", y="body_mass_g").points(x="species", y="body_mass_g", jitter=0.4)
        t.points(x="species", y="body_mass_g", jitter="swarm")  # a beeswarm
        t.points(x="island", y="body_mass_g", color="sex", jitter="swarm", position="dodge")
        Trellis(gapminder, wrap="year").points(x="fertility", y="life_expect",
                                              color="region", size="pop")
        Trellis(penguins, wrap="island").points(x="bill_length_mm", y="bill_depth_mm",
                                                color="species", shape="species")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The x column.
            y: The y column.
            color: A colour column or one colour.
            shape: A category column (a shape a level: circle, square, triangle, diamond,
                plus, cross, triangle-down, then again), or one of those shapes. The same
                column as ``color``: one legend shows both, a second encoding that doesn't
                lean on colour alone.
            size: Diameter in CSS pixels, or a number column: each point's area grows
                with its value, from the smallest of ``size_range`` to the largest.
            size_range: The smallest and largest diameters (px) of a size column.
            opacity: 0 to 1, or a number column: each mark's opacity grows with its
                value, from the faintest of ``opacity_range`` to the most opaque (a missing
                value: the faintest).
            opacity_range: The faintest and most opaque marks of an opacity column.
            jitter: Spread the points of a category axis across their band, up to this
                fraction of its width (0 to 1; 0.4 is a strip plot's), so points with the
                same value don't hide each other. Each row keeps its place from draw to draw.
                ``"swarm"``: a beeswarm, each point side by side with the others instead,
                touching none, nearest the band's middle, so the spread reads as a shape
                (seaborn's swarmplot). Laid out at the panel's size; zooming in spreads
                the points apart. A band too full holds the rest at its edge.
            position: ``"dodge"``: each colour's points side by side in a slot of their
                own across the band (``color=`` a category column), as dodged boxes and
                bars; jittered or swarmed within it. ``"identity"`` (default): all in
                the band's middle.
            facet: As for ``line``.
            tooltip: Columns shown on hover, besides x and y.
                A dict gives each its format: ``{"pop": ".2s", "name": None}``.
            name: The layer's name.
        """
        swarmed = jitter == "swarm"
        if isinstance(jitter, str) and not swarmed:
            raise ValueError(f'jitter is a fraction of a category\'s band, 0 to 1, or "swarm"; '
                             f"got {jitter!r}")  # fmt: skip
        if not swarmed and not 0 <= float(jitter) <= 1:
            raise ValueError(f"jitter is a fraction of a category's band, 0 to 1; got {jitter!r}")
        if position not in ("identity", "dodge"):
            raise ValueError(f"position must be 'identity' or 'dodge', got {position!r}")
        lo, hi = (float(v) for v in size_range)
        if not 0 < lo <= hi:
            raise ValueError(f"size_range: the smallest and largest diameters (px), 0 < "
                             f"smallest <= largest; got {size_range!r}")  # fmt: skip
        by = size if isinstance(size, str) else None
        layer = Layer("points", name or self._name("points"), data, x, y, color, (),
                      facet, size=hi if by else float(size),
                      **_opacity(opacity, opacity_range), **_tips(tooltip),
                      jitter=0.0 if swarmed else float(jitter), swarm=swarmed,
                      position=position, shape=shape, size_by=by,
                      size_range=(lo, hi))  # fmt: skip
        return self._add(layer)

    @recorded
    def bars(
        self,
        data: Any = None,
        *,
        x: str | None = None,
        y: str | None = None,
        stat: str = "identity",
        color: str | None = None,
        position: Position | None = None,
        width: float = 0.8,
        opacity: float | str = 1.0,
        opacity_range: tuple[float, float] = OPACITY_RANGE,
        facet: FacetMode = "auto",
        tooltip: Sequence[str] | Mapping[str, str | None] = (),
        name: str | None = None,
    ) -> Self:
        """Bars from 0 to y at each x (categories, numbers or times); with a category y and
        x not, horizontal bars from 0 to x at each y. Or bars that summarise the rows at
        each position (``stat``): how many there are, or their values' sum, mean or median.

        Without ``stat``, bars of several rows at one position are an error where the longest
        would hide the others: give a ``stat``, a category ``color`` to stack them, or
        ``position="identity"``.

        ```python
        Trellis(barley, wrap="site").bars(x="variety", y="yield", color="year", position="dodge")
        Trellis(barley, wrap="site").bars(x="yield", y="variety", color="year")  # horizontal
        Trellis(barley, wrap="site").bars(x="variety", y="yield", color="year", position="fill")
        Trellis(cars, wrap="origin").bars(x="cylinders", stat="count")  # rows at each x
        Trellis(cars).bars(x="origin", y="mpg", stat="mean", color="cylinders")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The x column (horizontal bars: their lengths).
            y: The bar heights (horizontal bars: a category column, their positions).
            stat: ``"identity"`` (default: each row a bar, its height y), or a summary of
                the rows at each position (and colour): ``"count"`` (give x, or y for
                horizontal bars: how many rows), ``"sum"``, ``"mean"`` or ``"median"`` (of
                y, or of x along a category y). ``load="pages"``: the database's.
            color: A colour column or one colour (a summary: a category column, or one
                colour).
            position: With a category colour: ``"stack"`` (the default, but for a mean or
                a median), ``"fill"`` (stacked as shares of each stack, every stack as tall
                as 1: the composition, whatever the totals), ``"dodge"`` (side by side: a
                mean's or a median's default) or ``"identity"`` (over each other,
                the longest hiding the rest unless ``opacity`` is below 1).
            width: Bar width as a fraction of the step between positions.
            opacity: 0 to 1, or a number column: each mark's opacity grows with its
                value, from the faintest of ``opacity_range`` to the most opaque (a missing
                value: the faintest; not with a summary).
            opacity_range: The faintest and most opaque marks of an opacity column.
            facet: As for ``line``.
            tooltip: Columns shown on hover, besides x and y (not with a summary: its bars
                show their position, value and count).
                A dict gives each its format: ``{"pop": ".2s", "name": None}``.
            name: The layer's name.
        """
        if stat not in BAR_STATS:
            raise ValueError(f"stat must be one of {BAR_STATS}, got {stat!r}")
        averaged = stat in ("mean", "median")
        if position is None:
            position = "dodge" if averaged else "stack"
        if position not in ("stack", "fill", "dodge", "identity"):
            raise ValueError("position must be 'stack', 'fill', 'dodge' or 'identity', got "
                             f"{position!r}")  # fmt: skip
        if averaged and position in ("stack", "fill"):
            raise ValueError(f'bars(stat="{stat}"): {stat}s don\'t add up when stacked; '
                             'use position="dodge" (the default) or "identity"')  # fmt: skip
        if not 0 < width <= 1:
            raise ValueError("width must be in (0, 1]")
        if stat == "identity":
            if x is None or y is None:
                raise ValueError('bars() needs x and y; to count the rows at each x, '
                                 'bars(x=..., stat="count")')  # fmt: skip
            return self._add(Layer("bars", name or self._name("bars"), data, x, y, color, (),
                                   facet, **_opacity(opacity, opacity_range),
                                   position=position, bar_width=width,
                                   **_tips(tooltip)))  # fmt: skip
        if stat == "count" and (x is None) == (y is None):
            raise ValueError('bars(stat="count") counts the rows at each position: give x '
                             "(or y, for horizontal bars), not both")  # fmt: skip
        if stat != "count" and (x is None or y is None):
            raise ValueError(f'bars(stat="{stat}") needs x and y: the positions and the '
                             "values")  # fmt: skip
        if tooltip:
            raise ValueError(f'bars(stat="{stat}"): its bars show their position, value and '
                             "count; tooltip= is for bars of rows")  # fmt: skip
        if isinstance(opacity, str):
            raise ValueError(f'bars(stat="{stat}"): a bar summarises rows, so it has no one '
                             "value to fade by; opacity= a column is for bars of rows")  # fmt: skip
        args = {"stat": stat, "width": width}
        return self._add(Layer("barstat", name or self._name("bars"), data, x, y, color, (),
                               facet, opacity=opacity, position=position, bar_width=width,
                               stat_args=args))  # fmt: skip

    @recorded
    def area(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        color: str | None = None,
        group: str | Sequence[str] | None = None,
        position: Position = "stack",
        opacity: float = 0.8,
        facet: FacetMode = "auto",
        tooltip: Sequence[str] | Mapping[str, str | None] = (),
        name: str | None = None,
    ) -> Self:
        """Filled areas under the line of each series, down to 0.

        ```python
        Trellis(by_region).area(x="year", y="pop", color="region")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The x column.
            y: The y column.
            color: A colour column (one area per category; numbers don't split: see
                ``line``) or one colour.
            group: Column(s) whose combinations are separate areas (besides ``color``).
            position: ``"stack"`` (default: each series on the ones before it, at equal x),
                ``"fill"`` (stacked as shares of the total at each x, up to 1) or
                ``"identity"`` (each from 0, overlapping).
            opacity: 0 to 1.
            facet: As for ``line``.
            tooltip: Columns shown on hover, besides x and y.
                A dict gives each its format: ``{"pop": ".2s", "name": None}``.
            name: The layer's name.
        """
        if position not in ("stack", "fill", "identity"):
            raise ValueError(f"position must be 'stack', 'fill' or 'identity', got {position!r}")
        return self._add(Layer("area", name or self._name("area"), data, x, y, color,
                               _names(group), facet, opacity=opacity, position=position,
                               **_tips(tooltip)))  # fmt: skip

    @recorded
    def band(
        self,
        data: Any = None,
        *,
        x: str,
        ymin: str,
        ymax: str,
        color: str | None = None,
        group: str | Sequence[str] | None = None,
        opacity: float = 0.3,
        facet: FacetMode = "auto",
        tooltip: Sequence[str] | Mapping[str, str | None] = (),
        name: str | None = None,
    ) -> Self:
        """A band between two lines: from ``ymin`` to ``ymax`` along x (a range, an
        interval, an envelope), one per group (and colour).

        ```python
        Trellis(weather, wrap="year").band(x="date", ymin="temp_min", ymax="temp_max")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The x column.
            ymin: The lower line's column.
            ymax: The upper line's column.
            color: A colour column or one colour.
            group: Column(s) splitting the rows into separate bands.
            opacity: 0 to 1.
            facet: As for ``line``.
            tooltip: Columns shown on hover, besides x, ymin and ymax.
                A dict gives each its format: ``{"pop": ".2s", "name": None}``.
            name: The layer's name.
        """
        return self._add(Layer("band", name or self._name("band"), data, x, ymin, color,
                               _names(group), facet, opacity=opacity, y2=ymax,
                               **_tips(tooltip)))  # fmt: skip

    @recorded
    def smooth(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        color: str | None = None,
        method: str = "loess",
        se: bool = True,
        level: float = 0.95,
        span: float = 0.75,
        n: int = 80,
        fullrange: bool = False,
        width: float = 1.5,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        name: str | None = None,
    ) -> Self:
        """A smooth line through each panel's points (and each colour's), with a
        confidence band for its mean.

        ```python
        t = Trellis(cars, wrap="origin")
        t.points(x="horsepower", y="mpg").smooth(x="horsepower", y="mpg")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The x column (numbers or times).
            y: The y column.
            color: A category column (a fit per category) or one colour.
            method: ``"loess"`` (local linear regression, tricube weights) or
                ``"linear"`` (least squares).
            se: Draw the confidence band.
            level: The band's confidence level.
            span: Loess: the share of the points each local fit uses.
            n: Points along each line.
            fullrange: Draw each line over every panel's x range, not its own data's.
            width: Line width in CSS pixels.
            opacity: 0 to 1 (the band is lighter).
            facet: As for ``line``.
            name: The layer's name.
        """
        if method not in ("loess", "linear"):
            raise ValueError(f"method must be 'loess' or 'linear', got {method!r}")
        if not 0 < level < 1:
            raise ValueError("level must be between 0 and 1")
        if not span > 0:
            raise ValueError("span must be positive")
        if n < 2:
            raise ValueError("n must be at least 2")
        args = {"method": method, "se": se, "level": level, "span": span, "n": n,
                "fullrange": fullrange}  # fmt: skip
        return self._add(Layer("smooth", name or self._name("smooth"), data, x, y, color, (),
                               facet, width=width, opacity=opacity,
                               stat_args=args))  # fmt: skip

    @recorded
    def rect(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        x2: str | None = None,
        y2: str | None = None,
        color: str | None = None,
        width: float = 1.0,
        height: float = 1.0,
        opacity: float | str = 1.0,
        opacity_range: tuple[float, float] = OPACITY_RANGE,
        facet: FacetMode = "auto",
        tooltip: Sequence[str] | Mapping[str, str | None] = (),
        name: str | None = None,
    ) -> Self:
        """Rectangles: tiles centred on (x, y), one step of the data wide and high (a
        heatmap, with a number colour), or from (x, y) to (x2, y2).

        ```python
        Trellis(daily, wrap="year").rect(x="day", y="month", color="temp_max")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The x column (the tiles' centres, or their left with ``x2``).
            y: The y column (centres, or bottoms with ``y2``).
            x2: The tiles' right edges.
            y2: The tiles' tops.
            color: A colour column or one colour (numbers: a colormap, as a heatmap).
            width: A tile's width as a fraction of the step between x values.
            height: A tile's height as a fraction of the step between y values.
            opacity: 0 to 1, or a number column: each mark's opacity grows with its
                value, from the faintest of ``opacity_range`` to the most opaque (a missing
                value: the faintest).
            opacity_range: The faintest and most opaque marks of an opacity column.
            facet: As for ``line``.
            tooltip: Columns shown on hover, besides x and y (a number colour: shown).
                A dict gives each its format: ``{"pop": ".2s", "name": None}``.
            name: The layer's name.
        """
        if not (0 < width <= 1 and 0 < height <= 1):
            raise ValueError("width and height must be in (0, 1]")
        layer = Layer("rect", name or self._name("rect"), data, x, y, color, (), facet,
                      **_opacity(opacity, opacity_range), bar_width=width, **_tips(tooltip),
                      x2=x2, y2=y2, rect_height=height)  # fmt: skip
        return self._add(layer)

    @recorded
    def segments(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        x2: str | None = None,
        y2: str | None = None,
        color: str | None = None,
        width: float | str = 1.5,
        width_range: tuple[float, float] = WIDTH_RANGE,
        arrow: Literal["start", "end", "both"] | None = None,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        tooltip: Sequence[str] | Mapping[str, str | None] = (),
        name: str | None = None,
    ) -> Self:
        """A line segment a row, from (x, y) to (x2, y2): ranges, changes from one value to
        another (a dumbbell), or a lollipop's stick, apart from any other row.

        ```python
        Trellis(cars, wrap="origin").segments(x="name", y="mpg_1970", y2="mpg_1982")
        Trellis(moves).segments(x="x0", y="y0", x2="x1", y2="y1", arrow="end")  # a flow
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The start's x column.
            y: The start's y column.
            x2: The end's x column (default: ``x``, an upright segment).
            y2: The end's y column (default: ``y``, a level one).
            color: A colour column or one colour.
            width: Line width in CSS pixels, or a number column: each segment's width grows
                with its value, from the thinnest of ``width_range`` to the thickest
                (a missing value: the thinnest).
            width_range: The thinnest and thickest (px) of a width column.
            arrow: An arrowhead at each segment's ``"end"`` (x2, y2), ``"start"`` or
                ``"both"``: two strokes back from the tip, 6 px plus twice the line's
                width long (at most 0.6 of a short segment), the same size at any zoom.
            opacity: 0 to 1.
            facet: As for ``line``.
            tooltip: Columns shown on hover, besides x and y.
                A dict gives each its format: ``{"pop": ".2s", "name": None}``.
            name: The layer's name.
        """
        if arrow not in (None, "start", "end", "both"):
            raise ValueError(f'arrow is "end", "start", "both" or None, got {arrow!r}')
        if x2 is None and y2 is None:
            raise ValueError("segments(): give x2, y2 or both (where each segment ends)")
        layer = Layer("segment", name or self._name("segment"), data, x, y, color, (), facet,
                      **_width(width, width_range), opacity=opacity, **_tips(tooltip),
                      x2=x2, y2=y2, arrow=arrow)  # fmt: skip
        return self._add(layer)

    @recorded
    def rug(
        self,
        data: Any = None,
        *,
        x: str | None = None,
        y: str | None = None,
        color: str | None = None,
        length: float = 8.0,
        width: float = 1.0,
        opacity: float = 0.5,
        facet: FacetMode = "auto",
        name: str | None = None,
    ) -> Self:
        """A rug: a short tick at the panel's bottom edge for each row's x (or at its left
        edge for each y), however the panel is zoomed. It shows each value of a margin,
        beside a summary of them (a density, a histogram, a smooth fit).

        ```python
        Trellis(penguins, wrap="species").density(x="body_mass_g").rug(x="body_mass_g")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The column of values along the bottom edge.
            y: The column of values along the left edge (both: a rug at each).
            color: A colour column or one colour.
            length: The ticks' length in CSS pixels.
            width: Their width in CSS pixels.
            opacity: 0 to 1: lighter where few, darker where many overlap.
            facet: As for ``line``.
            name: The layer's name (both: the y rug's ends in ``"_y"``).

        A brush selects the rows whose values it covers along the rug's axis.
        """
        if x is None and y is None:
            raise ValueError("rug(): give x=, y= or both (the columns of values)")
        if not length > 0:
            raise ValueError("length must be positive")
        made = name or self._name("rug")
        for axis, column in (("x", x), ("y", y)):
            if column is None:
                continue
            called = made if axis == "x" or x is None else f"{made}_y"
            self._add(Layer("rug", called, data, column if axis == "x" else None,
                            column if axis == "y" else None, color, (), facet, width=width,
                            size=length, opacity=opacity))  # fmt: skip
        return self

    @recorded
    def text(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        text: str,
        color: str | None = None,
        size: float = 11.0,
        align: str = "center",
        dx: float = 0.0,
        dy: float = 0.0,
        repel: bool = False,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        name: str | None = None,
    ) -> Self:
        """A label per row: the ``text`` column's value at (x, y).

        ```python
        t.text(x="fertility", y="life_expect", text="country", align="left", dx=6)
        t.text(x="fertility", y="life_expect", text="country", repel=True)  # none overlap
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The x column.
            y: The y column.
            text: The column of labels.
            color: A colour column or one colour (default: the theme's text colour).
            size: Font size in CSS pixels.
            align: ``"left"``, ``"center"`` or ``"right"`` of the point.
            dx: Offset to the right, in CSS pixels.
            dy: Offset down, in CSS pixels.
            repel: Place each label where it covers no other label, nor a point labelled:
                beside its point, above, below or at a corner, farther out (with a line
                back) when those are taken. A label with no room is left out until zooming
                in makes room; the rows first in the table are placed first. ``dx``/``dy``:
                the distance from the point (``align`` is not used).
            opacity: 0 to 1.
            facet: As for ``line``.
            name: The layer's name.
        """
        if align not in ("left", "center", "right"):
            raise ValueError(f"align must be 'left', 'center' or 'right', got {align!r}")
        layer = Layer("text", name or self._name("text"), data, x, y, color, (), facet,
                      size=size, opacity=opacity, text=text, align=align,
                      dx=dx, dy=dy, repel=bool(repel))  # fmt: skip
        return self._add(layer)

    @recorded
    def hist(
        self,
        data: Any = None,
        *,
        x: str,
        color: str | None = None,
        bins: int | Sequence[Any] = 30,
        binwidth: Any = None,
        stat: str = "count",
        position: Position = "stack",
        width: float | None = None,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        name: str | None = None,
    ) -> Self:
        """A histogram in each panel: the rows counted in bins that every panel shares.

        ```python
        Trellis(penguins, wrap="species").hist(x="flipper_length_mm", binwidth=2, color="sex")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The column binned (numbers or times); a category column: its categories
                counted.
            color: A category column (its counts stacked or overlapping) or one colour.
            bins: The number of bins over the values' range, or the edges.
            binwidth: A bin width instead (a time axis: a timedelta, or ``"7D"``, ``"6h"``),
                the edges at its multiples.
            stat: ``"count"``, ``"percent"`` (of each panel's rows) or ``"density"`` (each
                panel's bars cover an area of 1).
            position: With a colour: ``"stack"`` (default), ``"fill"`` (each bin's colours as
                shares of it, up to 1) or ``"identity"`` (overlapping).
            width: Bar width as a fraction of the bin (default 1; categories 0.8).
            opacity: 0 to 1.
            facet: As for ``line``; ``"exclude"``: the other panels' histogram, in grey.
            name: The layer's name.
        """
        if stat not in ("count", "percent", "density"):
            raise ValueError(f"stat must be 'count', 'percent' or 'density', got {stat!r}")
        if position not in ("stack", "fill", "identity"):
            raise ValueError(f"position must be 'stack', 'fill' or 'identity', got {position!r}")
        if width is not None and not 0 < width <= 1:
            raise ValueError("width must be in (0, 1]")
        args = {"bins": bins, "binwidth": binwidth, "stat": stat, "width": width}
        return self._add(Layer("hist", name or self._name("hist"), data, x, None, color, (),
                               facet, opacity=opacity, position=position,
                               stat_args=args))  # fmt: skip

    @recorded
    def hexbin(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        bins: int | tuple[int, int] = 30,
        stat: str = "count",
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        name: str | None = None,
    ) -> Self:
        """Hexagonal bins in each panel: the rows counted in hexagons that every panel
        shares, each coloured by its count. Where points overlap into a blot, it shows
        where they are many and where few.

        ```python
        Trellis(diamonds, wrap="cut").hexbin(x="carat", y="price")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The x column (numbers or times).
            y: The y column (numbers or times).
            bins: Hexagons across x's range; up y, as many as make them regular in a panel
                of the plot's shape (``aspect=``; by default 0.62 high a unit wide). Or
                ``(nx, ny)``: across x and up y.
            stat: ``"count"`` (rows) or ``"percent"`` (of the panel's rows), the colour.
            opacity: 0 to 1.
            facet: As for ``line``; ``"exclude"``: the other panels' hexagons, in grey.
            name: The layer's name.

        The colours follow ``colormap()`` (``scale="quantile"`` shows a long tail of
        counts). ``load="pages"``: the database counts the hexagons.
        """
        if stat not in ("count", "percent"):
            raise ValueError(f"stat must be 'count' or 'percent', got {stat!r}")
        nx, ny = (bins, 1) if isinstance(bins, int) else bins
        if isinstance(nx, bool) or not isinstance(nx, int) or not isinstance(ny, int) or \
                nx < 1 or ny < 1:  # fmt: skip
            raise ValueError(f"bins must be a whole number, or (nx, ny), at least 1; got {bins!r}")
        args = {"bins": bins if isinstance(bins, int) else (nx, ny), "stat": stat}
        return self._add(Layer("hexbin", name or self._name("hexbin"), data, x, y, None, (),
                               facet, opacity=opacity, stat_args=args))  # fmt: skip

    @recorded
    def contour(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        z: str | None = None,
        color: str | None = None,
        levels: int | Sequence[float] | np.ndarray | None = None,
        bw_adjust: float = 1.0,
        gridsize: int = 100,
        fill: bool = False,
        label: bool | str | None = None,
        width: float = 1.0,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        name: str | None = None,
    ) -> Self:
        """Contour lines in each panel (and of each colour), at levels that every panel
        shares, so the panels compare: with ``z``, lines of equal value of a column on a
        grid of x and y, as a map's height lines; without, lines of equal density of the
        rows (a Gaussian kernel estimate), the shape of where points that overlap are.

        ```python
        Trellis(penguins, wrap="island").contour(x="bill_length_mm", y="bill_depth_mm",
                                                 color="species")
        Trellis(penguins).contour(x="bill_length_mm", y="bill_depth_mm", fill=True)
        Trellis(heights).rect(x="x", y="y", color="height").contour(x="x", y="y", z="height")
        Trellis(heights).contour(x="x", y="y", z="height", levels=[100, 150, 200])
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The x column (numbers or times).
            y: The y column (numbers or times).
            z: A number column: the lines of its values, one value at each x and y of a
                grid. Places without a value (missing, or no row) are left open.
            color: A category column (contours of each) or one colour. With ``z``, also
                ``z``'s own column: each line in its level's colour. Lines of values are
                in the text's colour by default.
            levels: How many levels (default 6): evenly spaced up to the highest density
                of any panel. With ``z``: about how many (default 10), at round values, as
                ``colormap(scale="binned", bins=)`` has its steps; or the values, a list.
            bw_adjust: The bandwidth, as a multiple of Scott's rule's (each way). Not
                with ``z``, whose values are drawn as they are.
            gridsize: Bins each way the rows are counted in before smoothing (not with
                ``z``).
            fill: Fill the bands between the levels instead of drawing lines: coloured
                by density on the plot's colour scale, or with ``color``, each group's
                colour, fainter in the lower bands. Not with ``z``: draw ``rect`` under
                the lines.
            label: With ``z``: each line's value written on it, where it runs straight and
                clear of the others; lines with no such place have none, until zooming makes
                room. On by default; ``False``: none; a format: how they are written, as
                ``axis(format=)`` (``".1f"``).
            width: Line width in CSS pixels.
            opacity: 0 to 1.
            facet: As for ``line``; ``"exclude"``: the other panels' contours, in grey.
            name: The layer's name.

        Each group's density covers a volume of 1, so a group of few rows has contours as
        high as one of many. ``load="pages"``: the database counts the rows in the bins;
        with ``z``, every panel's rows are read once.

        Lines of values run straight between neighbouring places, where the value between
        them, in proportion, is the level. They stand for no rows: a brush selects none.
        """
        if z is not None:
            return self._value_contour(
                Layer("contour", name or self._name("contour"), data, x, y, color, (), facet,
                      width=width, opacity=opacity, stat_args={"z": z, "levels": levels,
                                 "label": True if label is None else label}),
                smoothed=bw_adjust != 1.0 or gridsize != 100, fill=fill)  # fmt: skip
        if label:
            raise ValueError("contour(label=) writes the values of a column on its lines: give "
                             "the column as z=")  # fmt: skip
        if levels is None:
            levels = 6
        if not bw_adjust > 0:
            raise ValueError("bw_adjust must be positive")
        if isinstance(levels, bool) or not isinstance(levels, int) or levels < 1:
            raise ValueError(f"levels must be a whole number, at least 1; got {levels!r} (a "
                             "list of values is for contours of a column, z=)")  # fmt: skip
        if isinstance(gridsize, bool) or not isinstance(gridsize, int) or gridsize < 4:
            raise ValueError(f"gridsize must be a whole number, at least 4; got {gridsize!r}")
        args = {"levels": levels, "bw_adjust": bw_adjust, "gridsize": gridsize, "fill": bool(fill)}
        return self._add(Layer("contour", name or self._name("contour"), data, x, y, color, (),
                               facet, width=width, opacity=opacity,
                               stat_args=args))  # fmt: skip

    def _value_contour(self, layer: Layer, smoothed: bool, fill: bool) -> Self:
        """``contour(z=)``, checked."""
        z, levels = layer.stat_args["z"], layer.stat_args["levels"]
        if smoothed:
            raise ValueError("contour(z=) draws the column's values as they are: bw_adjust= and "
                             "gridsize= are for contours of a density, without z=")  # fmt: skip
        if fill:
            raise ValueError("contour(z=) draws lines, not filled bands. For colour between "
                             f"them, draw the values first: .rect(x={layer.x!r}, y={layer.y!r}, "
                             f"color={z!r}) with .colormap(scale='binned')")  # fmt: skip
        label = layer.stat_args["label"]
        if isinstance(label, str):
            number_format(label)
        elif not isinstance(label, bool):
            raise ValueError(f"label must be True, False or a number format, got {label!r}")
        if z in (layer.x, layer.y):
            raise ValueError(f"contour(z={z!r}): z is a column of its own, not x or y")
        if levels is not None and not isinstance(levels, int | np.integer):
            try:
                values = np.asarray(list(levels), dtype=np.float64)
            except (TypeError, ValueError):
                values = np.zeros(0)
            if not len(values) or not np.isfinite(values).all():
                raise ValueError("levels must be a whole number or a list of values (numbers); "
                                 f"got {levels!r}")  # fmt: skip
            layer.stat_args["levels"] = np.unique(values).tolist()
        elif isinstance(levels, bool) or (levels is not None and levels < 1):
            raise ValueError(f"levels must be at least 1, or a list of values; got {levels!r}")
        return self._add(layer)

    @recorded
    def ecdf(
        self,
        data: Any = None,
        *,
        x: str,
        color: str | None = None,
        stat: str = "proportion",
        complementary: bool = False,
        width: float = 1.5,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        name: str | None = None,
    ) -> Self:
        """The empirical cumulative distribution in each panel (and of each colour): a step
        line rising at each value, to the share of the rows at or below it. Distributions
        compare across panels without choosing bins, and medians and tails read off the
        y axis.

        ```python
        Trellis(penguins, wrap="island").ecdf(x="body_mass_g", color="species")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The column (numbers or times).
            color: A category column (a line each) or one colour.
            stat: ``"proportion"`` (0 to 1), ``"percent"`` or ``"count"`` (of rows).
            complementary: The share above each value instead (1 − the ECDF): survival.
            width: Line width in CSS pixels.
            opacity: 0 to 1.
            facet: As for ``line``; ``"exclude"``: the other panels' rows, in grey.
            name: The layer's name.

        A group with more than 1,000 distinct values steps at 1,000 of them, evenly spaced
        by rank. ``load="pages"``: the database counts the rows in 1,024 bins over the
        values, and the steps are at the bins' ends.
        """
        if stat not in ("proportion", "percent", "count"):
            raise ValueError(f"stat must be 'proportion', 'percent' or 'count', got {stat!r}")
        args = {"stat": stat, "complementary": bool(complementary)}
        return self._add(Layer("ecdf", name or self._name("ecdf"), data, x, None, color, (),
                               facet, width=width, opacity=opacity,
                               stat_args=args))  # fmt: skip

    @recorded
    def box(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        color: str | None = None,
        position: Position = "dodge",
        width: float = 0.8,
        whis: float = 1.5,
        outliers: bool = True,
        linewidth: float = 1.5,
        size: float = 4.0,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        tooltip: Sequence[str] | Mapping[str, str | None] = (),
        name: str | None = None,
    ) -> Self:
        """Box plots: a box per position (and colour) in each panel, from the first to the
        third quartile with a line at the median, whiskers to the furthest values within
        ``whis`` times the box's height of it, and the values beyond as points.

        ```python
        Trellis(penguins, wrap="island").box(x="body_mass_g", y="species")
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The positions (categories, or numbers), or the values for horizontal boxes.
            y: The values, or (a category column) the positions of horizontal boxes.
            color: A category column (its boxes side by side) or one colour.
            position: With a colour: ``"dodge"`` (default, side by side) or ``"identity"``.
            width: Box width as a fraction of the step between positions.
            whis: Whisker reach, in interquartile ranges (Tukey: 1.5).
            outliers: Draw the values beyond the whiskers.
            linewidth: The box's outline, median and whiskers, in CSS pixels.
            size: Outlier diameter in CSS pixels.
            opacity: 0 to 1 (the box's fill is lighter).
            facet: As for ``line``.
            tooltip: Columns shown when hovering an outlier.
                A dict gives each its format: ``{"pop": ".2s", "name": None}``.
            name: The layer's name.
        """
        if position not in ("dodge", "identity"):
            raise ValueError(f"position must be 'dodge' or 'identity', got {position!r}")
        if not 0 < width <= 1:
            raise ValueError("width must be in (0, 1]")
        if not whis >= 0:
            raise ValueError("whis must be at least 0")
        args = {"width": width, "whis": whis, "outliers": outliers}
        return self._add(Layer("box", name or self._name("box"), data, x, y, color, (), facet,
                               width=linewidth, size=size, opacity=opacity,
                               position=position, **_tips(tooltip),
                               stat_args=args))  # fmt: skip

    @recorded
    def density(
        self,
        data: Any = None,
        *,
        x: str,
        color: str | None = None,
        fill: bool = False,
        bw_adjust: float = 1.0,
        cut: float = 3.0,
        gridsize: int = 200,
        width: float = 1.5,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        name: str | None = None,
    ) -> Self:
        """A density curve in each panel (and for each colour): a Gaussian kernel density
        estimate, each curve covering an area of 1, on x values every panel shares.

        ```python
        Trellis(penguins, wrap="species").density(x="body_mass_g", color="sex", fill=True)
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The column (numbers or times).
            color: A category column (a curve per category) or one colour.
            fill: Fill the area under each curve too.
            bw_adjust: The bandwidth, as a multiple of Scott's rule's.
            cut: How far past the data each curve goes, in bandwidths.
            gridsize: Points along the shared x grid.
            width: Line width in CSS pixels.
            opacity: 0 to 1 (a fill is lighter).
            facet: As for ``line``.
            name: The layer's name.
        """
        if not bw_adjust > 0:
            raise ValueError("bw_adjust must be positive")
        if gridsize < 2:
            raise ValueError("gridsize must be at least 2")
        args = {"fill": fill, "bw_adjust": bw_adjust, "cut": cut, "gridsize": gridsize}
        return self._add(Layer("density", name or self._name("density"), data, x, None, color,
                               (), facet, width=width, opacity=opacity,
                               stat_args=args))  # fmt: skip

    @recorded
    def horizon(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        bands: int = 3,
        origin: float = 0.0,
        step: float | None = None,
        name: str | None = None,
    ) -> Self:
        """A horizon chart in each panel: a series in a short panel, its distance from
        ``origin`` cut into bands, each band laid over the one before in the panel's height
        and darker, blues above the origin and reds below it (folded up). A hundred series
        fit on a screen, and their highs and lows still show (Heer, Kong and Agrawala 2009).

        ```python
        Trellis(readings, wrap="station", cols=1, panel_height=24).horizon(
            x="time", y="temp", origin=10)
        ```

        The y axis shows the height within a band; the legend names each band's range.
        Each panel draws one series: give each x one y. Margins (``margins=``) are left
        empty, since each has several panels' series.

        Args:
            data: The layer's table (default: the plot's).
            x: The column along the panel (numbers or times).
            y: The values (numbers).
            bands: Bands on each side of the origin.
            origin: The value the bands start from.
            step: Each band's height in y's units (default: a round number, so the bands
                reach the farthest value from the origin in any panel; values past the
                last band fill it).
            name: The layer's name.
        """
        if not 1 <= bands <= 6:
            raise ValueError("horizon(): bands must be 1 to 6")
        if step is not None and not step > 0:
            raise ValueError("horizon(): step must be positive")
        args = {"bands": bands, "origin": float(origin), "step": step}
        return self._add(Layer("horizon", name or self._name("horizon"), data, x, y,
                               stat_args=args))  # fmt: skip

    @recorded
    def violin(
        self,
        data: Any = None,
        *,
        x: str,
        y: str,
        color: str | None = None,
        position: Position = "dodge",
        width: float = 0.8,
        scale: str = "area",
        inner: str | None = "quartiles",
        bw_adjust: float = 1.0,
        cut: float = 2.0,
        gridsize: int = 100,
        linewidth: float = 1.0,
        size: float = 3.0,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        tooltip: Sequence[str] | Mapping[str, str | None] = (),
        name: str | None = None,
    ) -> Self:
        """Violins: the values' distribution at each position (and colour) in each panel,
        as their density mirrored around the position, with the median and quartiles
        inside. Where a box plot shows five numbers, a violin shows the shape: two peaks,
        a long tail.

        ```python
        Trellis(penguins, wrap="island").violin(x="species", y="body_mass_g")
        Trellis(penguins).violin(x="body_mass_g", y="species", color="sex")  # horizontal
        ```

        Args:
            data: The layer's table (default: the plot's).
            x: The positions (categories, or numbers), or the values for horizontal violins.
            y: The values, or (a category column) the positions of horizontal violins.
            color: A category column (its violins side by side) or one colour.
            position: With a colour: ``"dodge"`` (default, side by side) or ``"identity"``.
            width: The widest violin's width, as a fraction of the step between positions.
            scale: ``"area"`` (every violin the same area), ``"count"`` (areas as the
                number of values) or ``"width"`` (every violin as wide).
            inner: ``"quartiles"`` (the median across it, the quartiles half way),
                ``"points"`` (the values, along its middle) or None.
            bw_adjust: The bandwidth, as a multiple of Scott's rule's.
            cut: How far past the values each violin goes, in bandwidths.
            gridsize: Points along each violin.
            linewidth: The outline's (and the quartiles') width in CSS pixels.
            size: The values' diameter in CSS pixels (``inner="points"``).
            opacity: 0 to 1 (the fill is lighter).
            facet: As for ``line``.
            tooltip: Columns shown when hovering a value (``inner="points"``).
                A dict gives each its format: ``{"pop": ".2s", "name": None}``.
            name: The layer's name.
        """
        from anytrellis.stats import VIOLIN_INNER, VIOLIN_SCALES

        if position not in ("dodge", "identity"):
            raise ValueError(f"position must be 'dodge' or 'identity', got {position!r}")
        if not 0 < width <= 1:
            raise ValueError("width must be in (0, 1]")
        if scale not in VIOLIN_SCALES:
            raise ValueError(f"scale must be one of {VIOLIN_SCALES}, got {scale!r}")
        if inner not in VIOLIN_INNER:
            raise ValueError(f"inner must be one of {VIOLIN_INNER}, got {inner!r}")
        if not bw_adjust > 0:
            raise ValueError("bw_adjust must be positive")
        if gridsize < 2:
            raise ValueError("gridsize must be at least 2")
        args = {"width": width, "scale": scale, "inner": inner, "bw_adjust": bw_adjust,
                "cut": cut, "gridsize": gridsize}  # fmt: skip
        return self._add(Layer("violin", name or self._name("violin"), data, x, y, color, (),
                               facet, width=linewidth, size=size, opacity=opacity,
                               position=position, **_tips(tooltip),
                               stat_args=args))  # fmt: skip

    @recorded
    def errorbar(
        self,
        data: Any = None,
        *,
        x: str | None = None,
        y: str | None = None,
        ymin: str | Sequence[str] | None = None,
        ymax: str | Sequence[str] | None = None,
        xmin: str | Sequence[str] | None = None,
        xmax: str | Sequence[str] | None = None,
        extent: str = "ci",
        level: float | Sequence[float] = 0.95,
        color: str | None = None,
        position: Position = "dodge",
        width: float = 0.8,
        cap: float | None = None,
        points: bool = True,
        linewidth: float = 1.5,
        size: float = 6.0,
        opacity: float = 1.0,
        facet: FacetMode = "auto",
        tooltip: Sequence[str] | Mapping[str, str | None] = (),
        name: str | None = None,
    ) -> Self:
        """Error bars: an interval at each position, with caps, and its centre as a point.

        From the values: the mean of each position's (and colour's) values with an
        interval around it (``extent``). Or as given: from ``ymin`` to ``ymax`` at each x
        (``xmin`` to ``xmax`` at each y: horizontal), centred on ``y`` (``x``) if given.

        ```python
        Trellis(penguins, wrap="island").errorbar(x="species", y="body_mass_g")  # mean, 95% CI
        Trellis(penguins).errorbar(x="species", y="body_mass_g", level=(0.66, 0.95))
        Trellis(fits, wrap="site").errorbar(x="dose", y="effect", ymin="lo", ymax="hi")
        ```

        Several levels (or several pairs of ends) draw an interval for each, one over the
        other: the narrowest thickest, the widest as thin as ``linewidth``.

        Args:
            data: The layer's table (default: the plot's).
            x: The positions; or the values (a category ``y``), or the centres (with
                ``xmin`` and ``xmax``).
            y: The values (a category or number ``x``); or the centres (with ``ymin`` and
                ``ymax``), or the positions (with ``xmin`` and ``xmax``).
            ymin: Each vertical bar's low end (with ``ymax``); or a list of them, one an
                interval, from the narrowest to the widest.
            ymax: Its high end (a list: as many as ``ymin``, in the same order).
            xmin: Each horizontal bar's low end (with ``xmax``), or a list of them.
            xmax: Its high end, or a list of them.
            extent: From the values: ``"ci"`` (the mean's ``level`` confidence interval),
                ``"se"`` (the mean ± its standard error), ``"sd"`` (± one standard
                deviation) or ``"range"`` (the lowest value to the highest). On a log axis,
                of the logs (the centre is the geometric mean).
            level: The confidence level of ``extent="ci"``, or several:
                ``(0.66, 0.95)`` draws a thick 66% interval over a thin 95% one.
            color: A category column (its bars side by side) or one colour.
            position: With a colour: ``"dodge"`` (default, side by side) or ``"identity"``.
            width: The room the bars of a position share (dodged), as a fraction of the
                step between positions.
            cap: The caps' width, as a fraction of each bar's room: the step between
                positions, or its share of it when dodged (0: no caps). Default: 0.25 for
                one interval; none for several (given, the widest has them).
            points: Draw the centre as a point.
            linewidth: In CSS pixels.
            size: The centre's diameter in CSS pixels.
            opacity: 0 to 1.
            facet: As for ``line``.
            tooltip: Columns shown on hover (bars as given).
                A dict gives each its format: ``{"pop": ".2s", "name": None}``.
            name: The layer's name.
        """
        from anytrellis.stats import EXTENTS

        ymin, ymax, xmin, xmax = (None if e is None else _names(e)
                                  for e in (ymin, ymax, xmin, xmax))  # fmt: skip
        vertical = ymin is not None or ymax is not None
        horizontal = xmin is not None or xmax is not None
        if vertical and horizontal:
            raise ValueError("errorbar(): give ymin and ymax, or xmin and xmax, not both")
        if (vertical and (ymin is None or ymax is None)) or (
                horizontal and (xmin is None or xmax is None)):  # fmt: skip
            raise ValueError("errorbar(): give both ends: ymin and ymax (or xmin and xmax)")
        if vertical and x is None:
            raise ValueError("errorbar(ymin=, ymax=): x gives the positions")
        if horizontal and y is None:
            raise ValueError("errorbar(xmin=, xmax=): y gives the positions")
        if not (vertical or horizontal) and (x is None or y is None):
            raise ValueError("errorbar(): x and y (the positions and the values), or the ends "
                             "with ymin and ymax (xmin and xmax)")  # fmt: skip
        lows, highs = (ymin, ymax) if vertical else (xmin, xmax)
        if lows is not None and not lows:
            raise ValueError("errorbar(): give both ends: ymin and ymax (or xmin and xmax)")
        if lows is not None and highs is not None and len(lows) != len(highs):
            raise ValueError(f"errorbar(): as many high ends as low ends ({len(lows)}), "
                             f"got {len(highs)}")  # fmt: skip
        if extent not in EXTENTS:
            raise ValueError(f"extent must be one of {EXTENTS}, got {extent!r}")
        levels = (level,) if isinstance(level, int | float) else tuple(level)
        if not levels or not all(0 < float(v) < 1 for v in levels):
            raise ValueError("level must be between 0 and 1 (or a list of such levels)")
        if len(set(levels)) != len(levels):
            raise ValueError(f"level: each level once, got {level!r}")
        if len(levels) > 1 and extent != "ci":
            raise ValueError(f"errorbar(): several levels are of extent='ci', not {extent!r}")
        intervals = len(lows) if lows is not None else len(levels)
        if cap is None:
            cap = 0.25 if intervals == 1 else 0.0
        if position not in ("dodge", "identity"):
            raise ValueError(f"position must be 'dodge' or 'identity', got {position!r}")
        if not 0 < width <= 1:
            raise ValueError("width must be in (0, 1]")
        if not cap >= 0:
            raise ValueError("cap must be at least 0")
        args: dict[str, Any] = {"extent": extent, "levels": tuple(sorted(map(float, levels))),
                                "width": width, "cap": cap, "points": points,
                                "horizontal": horizontal, "lo": lows, "hi": highs}  # fmt: skip
        if lows is not None and highs is not None:
            args[f"{'y' if vertical else 'x'}_columns"] = (*lows, *highs)
        return self._add(Layer("errorbar", name or self._name("errorbar"), data, x, y, color,
                               (), facet, width=linewidth, size=size, opacity=opacity,
                               position=position, **_tips(tooltip),
                               stat_args=args))  # fmt: skip

    @recorded
    def rule(
        self,
        data: Any = None,
        *,
        x: Any = None,
        y: Any = None,
        color: str = "#6b7480",
        width: float = 1.0,
        dash: Sequence[float] = (),
        name: str | None = None,
    ) -> Self:
        """Reference lines: vertical at ``x``, or horizontal at ``y``. A value or a list of
        values: across every panel. With a table, a column of it: a line per row, in the
        panel of its facet columns' values (a table without them: in every panel; with
        some of them: in every panel that matches), so each
        panel can have its own target, mean or limit.

        ```python
        t.rule(y=0, color="#888888", dash=(4, 3))
        targets = pl.DataFrame({"site": ["Crookston", "Morris"], "target": [40, 35]})
        Trellis(barley, wrap="site").points(x="yield", y="variety").rule(targets, x="target")
        ```

        Args:
            data: A table of the lines' positions (and the facet columns), or None.
            x: Position(s) of vertical lines; with ``data``, its column of them.
            y: Position(s) of horizontal lines; with ``data``, its column of them.
            color: Their colour.
            width: Line width in CSS pixels.
            dash: A dash pattern in pixels, e.g. ``(4, 3)``.
            name: The layer's name.
        """
        if (x is None) == (y is None):
            raise ValueError("give rule() x= or y=")
        axis = "x" if x is not None else "y"
        rgba(color)
        if data is not None:
            column = x if x is not None else y
            if not isinstance(column, str):
                raise ValueError(f"rule(data, {axis}=...): name the data's column of positions, "
                                 f"got {column!r}")  # fmt: skip
            layer = Layer("rule", name or self._name("rule"), data, x=x, y=y, axis=axis,
                          color=color, width=width, dash=list(dash))  # fmt: skip
            return self._add(layer)
        values = x if x is not None else y
        if is_column(values):
            values = column_values(values)
        values = list(values) if isinstance(values, list | tuple) else [values]
        layer = Layer("rule", name or self._name("rule"), axis=axis, values=values,
                      color=color, width=width, dash=list(dash))  # fmt: skip
        return self._add(layer)

    @recorded
    def annotate(
        self,
        text: str,
        *,
        x: Any = None,
        y: Any = None,
        panel: str | Sequence[str] | None = None,
        dx: float = 0.0,
        dy: float = 0.0,
        align: str | None = None,
        color: str | None = None,
        size: float | None = None,
    ) -> Self:
        """A note at a data position, in one panel or some (or every one), moved from the
        position by ``dx``, ``dy`` px with a line back to it: an event, a peak, an outlier,
        said where it is.

        ```python
        t = Trellis(weather, wrap="weather").line(x="date", y="temp_max")
        t.annotate("Heat wave", x="2015-06-27", y=32, panel="sun", dx=30, dy=-20)
        t.rule(x="2014-01-01").annotate("New sensor", x="2014-01-01")  # at the top
        ```

        Args:
            text: The note (``"\\n"``: a new line).
            x: Where, on x: a number, a time (a date or a string as ``"2015-06-27"``) or a
                category, as the axis holds. None: at the panel's left.
            y: Where, on y. None: at the panel's top.
            panel: The panel's name (``panels()``), or several; None: every panel.
            dx: The text's offset to the right of the position (px).
            dy: The text's offset down (px).
            align: ``"left"``, ``"center"`` or ``"right"`` of its place (default: away
                from the position: ``"left"`` with ``dx`` above 0, ``"right"`` below,
                else centred; ``"left"`` at the panel's left).
            color: The text's colour (default: the theme's).
            size: Font size (px; default: the plot's text size).
        """
        if align is None:
            align = "left" if dx > 0 or x is None else "right" if dx < 0 else "center"
        if align not in ("left", "center", "right"):
            raise ValueError(f"align must be 'left', 'center' or 'right', got {align!r}")
        if color is not None:
            rgba(color)
        panels = None if panel is None else [panel] if isinstance(panel, str) else list(panel)
        self._notes.append({"text": str(text), "x": x, "y": y, "panels": panels,
                            "dx": float(dx), "dy": float(dy), "align": align, "color": color,
                            "size": size})  # fmt: skip
        return self._changed()

    def _note_specs(
        self,
        spec: dict[str, Any],
        kinds: tuple[AxisKind, AxisKind],
        levels: tuple[list[str] | None, list[str] | None],
    ) -> list[dict[str, Any]]:
        """The notes in the spec: their positions in axis units (relative to the origins)
        and their panels' indices."""
        names = [_panel_name(p, i) for i, p in enumerate(spec["panels"])]
        out = []
        for note in self._notes:
            pos: dict[str, float | None] = {}
            for i, axis in enumerate(("x", "y")):
                value = note[axis]
                if value is None:
                    pos[axis] = None
                    continue
                try:
                    at = _scalar(value, kinds[i], levels[i])
                except (ValueError, TypeError) as e:
                    raise ValueError(f"annotate({axis}={value!r}): not a place on the {axis} "
                                     f"axis ({e})") from None  # fmt: skip
                pos[axis] = at - spec[axis]["origin"]
            panels = None
            if note["panels"] is not None:
                missing = [p for p in note["panels"] if p not in names]
                if missing:
                    shown = ", ".join(repr(n) for n in names[:8]) + \
                        (", ..." if len(names) > 8 else "")  # fmt: skip
                    raise ValueError(f"annotate(panel={missing[0]!r}): no such panel; the "
                                     f"panels are {shown}")  # fmt: skip
                panels = [names.index(p) for p in note["panels"]]
            size = note["size"] * self.theme.scale if note["size"] is not None else None
            color = None if note["color"] is None else list(rgba(note["color"]))
            out.append({**note, **pos, "panels": panels, "size": size, "color": color})
        return out

    @recorded
    def axis(
        self,
        axis: str = "both",
        *,
        limits: tuple[Any, Any] | str | None = None,
        min_span: float | str | dt.timedelta | None = None,
        midpoint: Any = None,
        scale: str | Sequence[str] | None = None,
        format: str | None = None,
        share: bool | str | None = None,
        spacing: float | str | None = None,
        every: float | str | dt.timedelta | None = None,
        ticks: Sequence[Any] | np.ndarray | Mapping[Any, str] | str | None = None,
        minor: bool | int | Sequence[Any] | np.ndarray | str | None = None,
        labels: str | None = None,
        angle: float | str | None = None,
        period: bool | str | None = None,
        panels: str | None = None,
        side: str | None = None,
        title: str | None = None,
        show: bool | None = None,
        reset: bool = False,
    ) -> Self:
        """Everything about an axis, in one place: its range, scale, ticks, labels' format,
        how panels share it, its title and whether it is drawn. Each call changes what it
        names and keeps the rest; ``"auto"`` puts one setting back as it starts, and
        ``reset=True`` all of them.

        ```python
        t.axis("y", limits=(0, None))          # y from 0, its top the data's
        t.axis("y", min_span=0.02)             # each panel's y at least 0.02 wide
        t.axis("y", midpoint=0)                # 0 in the middle of each y range
        t.axis("y", scale="log", format="~s")  # log10, labels 1k, 10k, 100k
        t.axis("x", format="%b %Y")            # Mar 2026
        t.axis("y", share="row")               # each row of panels its own y
        t.axis("both", share=False)            # every panel its own x and y
        t.axis("y", spacing=60)                # ticks about 60 px apart: fewer
        t.axis("x", every="1 month")           # a tick each month; every=5: each 5
        t.axis("y", ticks=[0, 50, 100])        # these ticks, or {50: "target"}
        t.axis("y", minor=True)                # unlabelled ticks between them
        t.axis("x", panels="all")              # an x axis under every panel
        t.axis("x", side="both")               # under the panels and over them
        t.axis("x", title="Weight (lb)")       # or "" for none
        t.axis("x", show=False)                # no x axis: neither ticks nor title
        t.axis("y", reset=True)                # y as it starts
        ```

        Args:
            axis: ``"x"``, ``"y"`` or ``"both"``.
            limits: The range, ``(low, high)``, either end ``None`` for the data's own:
                ``(0, None)`` starts at 0. Times as dates or datetimes (``("2026-03-01",
                None)``), a log axis's in its values. Zooming starts there and Reset comes
                back there.
            min_span: The least width a range starts with, in the axis's units (times:
                ``"1 day"``, ``"2 weeks"`` or a timedelta), so that with free scales a panel of
                noise doesn't look like one of signal. A narrower range is widened about its
                data's centre, a wider one left alone; an end at a bar's base or given by
                ``limits`` stays. It holds while y is fitted to the data in view; zooming in
                goes closer. Not on a log, sqrt, symlog or category axis.
            midpoint: The value in the middle of each range, which then reaches as far to
                both sides as its data do to one: ``0`` for coefficients, differences and
                errors, ``1`` on a log axis for ratios, a date on a time axis. Each group of
                panels that shares the axis has its own range, also when ``share`` changes.
                One end given by ``limits`` is mirrored; both given decide. It holds while
                y is fitted to the data in view, not as you zoom and pan. Not on a sqrt or
                category axis.
            scale: ``"linear"``; ``"log"`` (log10: values of 0 or less are left out; a
                histogram's bins and a density are computed on the log scale); ``"sqrt"``
                (the square root: sizes, counts; values of 0 and up); ``"symlog"``
                (log-like away from zero and linear near it, for values either side of
                0); ``"reverse"``, linear from high to low, or a scale and ``"reverse"``
                together, ``("log", "reverse")``: a rank, 1 at the top. Not ``"log"`` on
                a y of marks drawn from zero (bars, areas, histograms, densities).
            format: How values are written on the axis and in tooltips: a d3-format
                string for numbers (``",.0f"``: 1,235; ``".1%"``: 12.3%; ``".2s"``: 1.2k;
                ``"$,.2f"``) or a strftime string for times (``"%b %Y"``: Mar 2026;
                ``"%-d %b"``: 2 Mar; ``"%H:%M"``), in UTC as the axis is. A ``~`` before
                the letter cuts trailing zeros: 0 is ``0.00`` with ``".3g"`` (unlike in
                Python) and ``0`` with ``".3~g"``.
            share: How panels share it: ``True`` (all), ``"row"``, ``"col"``, ``"page"``
                (the panels of a page of ``page=``), ``False`` (each panel its own) or
                ``"sliced"`` (each its own range, all as wide as the widest, so a change of
                5 looks the same size in every panel). Panels that share it zoom together;
                a panel draws its axis where the cell beside it doesn't share it, so with
                ``False`` every panel is labelled. Default ``True`` (y with ``repeat=``:
                ``"row"``; where each panel is a stretch of the axis's own times, such as a
                month of them: ``"sliced"``, from the start of each).
            spacing: About how many px apart the ticks are, as panels grow and shrink and
                you zoom: more for fewer ticks. Default 80 along x, 36 along y; at least 8
                (closer gridlines mislead, Heer and Bostock 2010). Not on a category axis.
            every: A step between ticks in the axis's values (``5``: 0, 5, 10, ...; a sqrt
                or symlog axis's values too), or a time axis's step: ``"1 month"``,
                ``"2 weeks"``, ``"6 hours"``, ``"10 years"`` (units ms, second, minute,
                hour, day, week, month, quarter, year) or a timedelta. When zooming out
                would put ticks under 8 px apart, every 2nd, 5th, ... is kept. Not on a
                log axis (its ticks are its decades) or a category axis.
            ticks: The ticks themselves, ``[0, 50, 100]``, or with labels of their own,
                ``{0: "none", 50: "half", 100: "all"}``; times as dates or datetimes; a
                category axis's categories (the others' labels are left out). Labels not
                given are written by ``format``. Zoomed in to fewer than two of them, the
                automatic ticks fill in around them; ``[]``: no ticks.
            minor: Minor ticks between the ticks, short and unlabelled, with fainter
                gridlines: ``True`` (as many as suit the step: steps of 1, 2, 2.5, 3, 4, 5
                cut into 5, 4, 5, 3, 4, 5; a week into days, a day into 6 hours, a year into
                quarters), the parts each step is cut into (``4``: quarters), or ``False``.
                None closer than 5 px. A log axis has its own (2 to 9 times each decade, as
                its gridlines) unless ``False``; sqrt and symlog axes have none of their own.
                Or their positions, evenly spaced or not, as a list, an array or a column:
                ``[0, 2.3, 5.1, 9.7]``, dates on a time axis. One on a tick isn't drawn
                twice, and they don't widen the axis. Once they would cover over a fifth of
                the axis none is drawn, until you zoom in. Not on a category axis.
            labels: How the labels are set: ``"auto"`` (side by side; categories too long
                for that on two lines, else angled), ``"flat"`` (side by side, those that
                don't fit left out), ``"wrap"`` (categories on two lines), ``"angle"``,
                ``"none"`` (the ticks alone, their room given to the panels) or ``"every
                2"`` (every 2nd tick labelled, counted from a fixed point so panning keeps
                the same ones). A y axis's labels lie flat.
            angle: Angled labels' angle in degrees, above 0 and at most 90 (default 45);
                given, the labels are angled. Text read at 90 degrees is slower to read
                (Wigdor and Balakrishnan 2005): keep it for when nothing else fits.
            period: ``True``: a time x axis's labels in the middle of their periods (a
                month's name under its month, a day's under its day), the ticks between
                them marking where each starts.
            panels: Which panels draw the axis: ``"outer"`` (those on the plot's edge or
                next to an empty cell or another scale, as it starts), ``"ticks"`` (those,
                and the ticks alone on the others' inner edges), ``"all"`` (every panel)
                or ``"alternate"`` (the outer ones, columns' x axes in turn under and over
                the panels, rows' y axes left and right, so wide labels get twice the
                room). Free and sliced scales draw every panel's: each has its own.
            side: Where: x ``"bottom"``, ``"top"`` (between the strips and the panels) or
                ``"both"``; y ``"left"``, ``"right"`` or ``"both"``. With
                ``panels="alternate"``, the side the first goes on.
            title: Its title (default: the column's label or name; a time axis has none
                in every theme but classic); ``""``: none.
            show: ``False``: no axis at all (ticks, labels, title), its room given to the
                panels; the grid stays.
            reset: Every setting of the axis back as it starts, before those given.
        """
        if axis not in ("x", "y", "both"):
            raise ValueError(f'axis must be "x", "y" or "both", got {axis!r}')
        before = self._axis_state()
        try:
            self._set_axis(axis, limits, min_span, midpoint, scale, format, share, spacing,
                           every, ticks, minor, labels, angle, period, panels, side, title, show,
                           reset)  # fmt: skip
        except Exception:
            self._axis_restore(before)  # all or nothing
            raise
        return self._changed()

    def _axis_state(self) -> list[dict[str, Any]]:
        """Every axis setting, copied (``axis()`` puts them back when it refuses one)."""
        return [dict(d) for d in self._axis_settings()]

    def _axis_restore(self, state: list[dict[str, Any]]) -> None:
        for d, saved in zip(self._axis_settings(), state, strict=True):
            d.clear()
            d.update(saved)

    def _axis_settings(self) -> list[dict[str, Any]]:
        return [self._limits, self._min_span, self._midpoint, self._scales, self._reverse,
                self._formats, self._share, self._spacing, self._every, self._ticks,
                self._minor, self._labels, self._angle, self._period, self._panels,
                self._side, self._titles, self._shown]  # fmt: skip

    def _set_axis(self, axis: str, limits: Any, min_span: Any, midpoint: Any,
                  scale: Any, format: Any, share: Any,
                  spacing: Any, every: Any, ticks: Any, minor: Any, labels: Any, angle: Any,
                  period: Any, panels: Any, side: Any, title: Any, show: Any,
                  reset: bool) -> None:  # fmt: skip
        for name in ("x", "y") if axis == "both" else (axis,):
            if reset:
                self._axis_reset(name)
            if limits is not None:
                self._set_limits(name, limits)
            if scale is not None:
                self._scales[name], self._reverse[name] = _scale(
                    "linear" if scale == "auto" else scale)  # fmt: skip
            if format is not None:
                self._set_format(name, format)
            if share is not None:
                self._share[name] = "auto" if share == "auto" \
                    else share_mode(share)  # fmt: skip
            settings: tuple[tuple[dict[str, Any], Any, Callable[[str, Any], Any]], ...] = (
                (self._spacing, spacing, check_spacing),
                (self._every, every, check_every),
                (self._min_span, min_span, check_min_span),
                (self._midpoint, midpoint, check_midpoint),
                (self._ticks, ticks, check_ticks),
                (self._minor, minor, check_minor),
                (self._labels, labels, check_labels),
                (self._angle, angle, check_angle),
                (self._period, period, check_period),
                (self._panels, panels, check_panels),
                (self._side, side, check_side),
            )
            for setting, value, check in settings:
                off = setting is self._period and value is False  # period=False: as it starts
                if (isinstance(value, str) and value == "auto") or off:
                    setting.pop(name, None)
                elif value is not None:
                    setting[name] = check(name, value)
            if self._scales[name] == "log" and name in self._every:
                raise ValueError(f"axis({name!r}, every=...): a log axis's ticks are its "
                                 "decades, not even steps; choose them with "
                                 "ticks=[...]")  # fmt: skip
            if self._scales[name] != "linear" and name in self._min_span:
                raise ValueError(f"axis({name!r}, min_span=...): one width means something else "
                                 f"at each place of a {self._scales[name]} axis; set the range "
                                 "with limits=(low, high), or take it away with "
                                 "min_span='auto'")  # fmt: skip
            self._check_midpoint(name)
            placement_spec(name, self._panels.get(name), self._side.get(name))  # refused here
            if title is not None:
                if not isinstance(title, str):
                    raise TypeError(f"axis(title=...) is a string, got {title!r}")
                self._titles[name] = None if title == "auto" else title
            if show is not None:
                if not isinstance(show, bool):
                    raise TypeError(f"axis(show=...) is True or False, got {show!r}")
                self._shown[name] = show

    def _check_midpoint(self, axis: str) -> None:
        """Whether the axis's midpoint can be its middle, with its scale and limits."""
        if axis not in self._midpoint:
            return
        value, scale = self._midpoint[axis], self._scales[axis]
        if scale == "sqrt":
            raise ValueError(f"axis({axis!r}, midpoint=...): a sqrt axis has nothing below 0, so "
                             "a range can't reach as far to both sides of a value; use "
                             "scale='symlog', or take it away with midpoint='auto'")  # fmt: skip
        if scale == "log" and isinstance(value, int | float) and value <= 0:
            raise ValueError(f"axis({axis!r}, midpoint={value!r}): a log axis holds values above "
                             "0; ratios are centred on 1, midpoint=1")  # fmt: skip

    def _shared_as(self, axis: str) -> Share:
        """How the panels share an axis: as ``axis(share=)`` says, else by all of them (y with
        ``repeat``: by row). Where each panel is a stretch of the axis's own times, each has
        its own, all as long: shared, they would each fill a strip."""
        if self._minus_axis(axis):  # differences compare on one scale
            return "all"
        given = self._share[axis]
        if given != "auto":
            return given
        if axis == "y" and self._repeat:
            return "row"
        if axis in self._by_period:  # (an "(all)" panel has every stretch: longer)
            return "none" if any(self._margins) else "sliced"
        return "all"

    def _period_of(self, shown: Sequence[Layer], axis: str) -> Periods | None:
        """The stretches of time the panels are, when every layer has those times on an axis
        (of several, by year and by month, the shortest)."""
        columns = {getattr(lr, axis) for lr in shown if lr.mark != "rule"}
        found = [p for p in self._ranges.values()
                 if isinstance(p, Periods) and not p.repeats and columns == {p.source}]  # fmt: skip
        return min(found, key=lambda p: p.length, default=None)

    def _may_slice(self, axis: str) -> bool:
        """Whether the plot may share an axis otherwise than by all panels, by itself."""
        facets = (*self._page, *self._row, *self._col, *self._wrap)
        sources = {c.column if (c := self._cuts.get(n)) is not None else n for n in facets}
        return any(getattr(lr, axis) in sources for lr in self._layers if lr.mark != "rule")

    def _axis_reset(self, axis: str) -> None:
        """An axis's settings as the plot starts (``axis(reset=True)``)."""
        self._share[axis] = "auto"
        self._scales[axis], self._reverse[axis] = "linear", False
        self._limits.pop(axis, None)
        self._formats.pop(axis, None)
        self._titles[axis] = None
        self._shown[axis] = True
        for setting in (self._min_span, self._midpoint, self._spacing, self._every,
                        self._ticks, self._minor,
                        self._labels, self._angle, self._period, self._panels,
                        self._side):  # fmt: skip
            setting.pop(axis, None)

    def _set_limits(self, axis: str, value: Any) -> None:
        """``axis(limits=)``: ``(low, high)``, either end None; ``"auto"`` or ``(None,
        None)``: the data's range."""
        if value == "auto":
            self._limits.pop(axis, None)
            return
        if isinstance(value, str) or not isinstance(value, Sequence) or len(value) != 2:
            raise ValueError(f"axis({axis!r}, limits=...) is (low, high), either end None; "
                             f"got {value!r}")  # fmt: skip
        lo, hi = value
        numbers = all(isinstance(v, int | float) for v in (lo, hi))
        if numbers and not lo < hi:
            raise ValueError(f"axis({axis!r}, limits=...): low must be under high, "
                             f"got {value!r}")  # fmt: skip
        if lo is None and hi is None:
            self._limits.pop(axis, None)
        else:
            self._limits[axis] = (lo, hi)

    def _set_format(self, axis: str, spec: Any) -> None:
        """``axis(format=)``: a d3-format or strftime string; ``"auto"`` or ``""``: the
        automatic labels."""
        if spec in ("auto", ""):
            self._formats.pop(axis, None)
            return
        if not isinstance(spec, str):
            raise TypeError(f"axis({axis!r}, format=...) is a string, "
                            f"got {type(spec).__name__}")  # fmt: skip
        if _number_format_error(spec) and _time_format_error(spec):
            raise ValueError(f"axis({axis!r}, format={spec!r}): neither a d3-format string "
                             "(',.0f', '.1%', '.2s') nor a strftime one ('%b %Y')")  # fmt: skip
        self._formats[axis] = spec

    def _axis_given(self, axis: str) -> dict[str, Any]:
        """An axis's settings that differ from how it starts, as ``axis()`` takes them
        (``code()``)."""
        out: dict[str, Any] = {}
        if axis in self._limits:
            out["limits"] = self._limits[axis]
        if axis in self._min_span:
            out["min_span"] = self._min_span[axis]
        if axis in self._midpoint:
            out["midpoint"] = self._midpoint[axis]
        if self._scales[axis] != "linear" or self._reverse[axis]:
            out["scale"] = _scale_given(self._scales[axis], self._reverse[axis])
        if axis in self._formats:
            out["format"] = self._formats[axis]
        usual = "row" if axis == "y" and self._repeat else "all"
        share = self._share[axis]
        if share != "auto" and (share != usual or self._may_slice(axis)):
            out["share"] = _share_given(share)
        for key, setting in (("spacing", self._spacing), ("every", self._every),
                             ("ticks", self._ticks), ("minor", self._minor),
                             ("labels", self._labels),
                             ("angle", self._angle), ("period", self._period),
                             ("panels", self._panels), ("side", self._side)):  # fmt: skip
            if axis in setting:
                out[key] = setting[axis]
        if self._titles[axis] is not None:
            out["title"] = self._titles[axis]
        if not self._shown[axis]:
            out["show"] = False
        return out

    @recorded
    def legend(self, position: str | None = None, *,
               title: str | Mapping[str, str] | None = None,
               format: str | None = None) -> Self:  # fmt: skip
        """Where the legend goes, its title, and how a colour legend writes its numbers.

        Args:
            position: ``"auto"`` (in a wrap's empty cells when it fits, else under the
                plot), ``"top"`` (over the panels, under the title), ``"bottom"``,
                ``"right"`` (a column right of the plot; under it when too tall) or
                ``"none"``.
            title: The colour legend's title (default: the colour column's label or name);
                with several colour columns, a dict by column.
            format: How a number colour legend writes its values (its ends, its bins): a
                d3-format string (``".1f"``, ``".0%"``, ``".2s"``); ``"auto"`` or ``""``:
                the automatic ones.
        """
        if position is not None:
            if position not in LEGENDS:
                raise ValueError(f"legend must be one of {LEGENDS}, got {position!r}")
            self._legend["position"] = position
        if title is not None:
            if not isinstance(title, str | Mapping):
                raise TypeError(f"legend(title=...) is a string or a dict, got {title!r}")
            self._legend["title"] = title if isinstance(title, str) else dict(title)
        if format is not None:
            if format in ("auto", ""):
                self._formats.pop("color", None)
            elif not isinstance(format, str):
                raise TypeError(f"legend(format=...) is a string, got {type(format).__name__}")
            elif _number_format_error(format):
                raise ValueError(f"legend(format={format!r}): a colour legend's values are "
                                 "numbers; give a d3-format string")  # fmt: skip
            else:
                self._formats["color"] = format
        return self._changed()

    def _color_format(self, name: str) -> str | None:
        """How the legend of number column ``name`` writes its values: as given, else as the
        figure sharing the colours has it."""
        join = self._joined_colors.get(name)
        return self._formats.get("color") or (join.format if join is not None else None)

    def _legends(self, colors: _ColorScales) -> list[dict[str, Any]]:
        """The legends: a colour column's each (with its shapes and dashes, when the same
        column draws them), then the other shape, dash and size columns'. Each with its
        column's name (``select(color=...)``) and its title as shown."""
        shown = colors.legends(self._color_format)
        out = [{**lg, "name": lg["title"], "title": self._legend_title(i, lg["title"]),
                **({"format": self._color_format(lg["title"])} if lg["kind"] == "number" else {})}
               for i, lg in enumerate(shown)]  # fmt: skip
        for lg in out:  # its levels name the lines at their ends: no legend
            users = [lr for lr in self._layers if lr.color == lg["name"]]
            if lg["kind"] == "category" and users and \
                    all(lr.mark == "line" and lr.label == "end" for lr in users):  # fmt: skip
                lg["direct"] = True
        if colors.channels is not None:
            by_name: dict[str, dict[str, Any]] = {str(lg["name"]): lg for lg in out}
            more = colors.channels.legends(
                by_name,
                lambda lr: lr.color or colors.default(lr, self._plain.get(id(lr), 0)),
                self.theme.scale,
            )
            out += [{**lg, "name": lg["title"], "title": self._legend_title(len(out) + i,
                                                                            lg["title"])}
                    for i, lg in enumerate(more)]  # fmt: skip
        return out

    def _legend_title(self, index: int, name: str) -> str:
        """A legend's title: given with ``legend(title=)``, else its column's label."""
        own = self._own_legend_title(index, name)
        join = self._joined_colors.get(name)
        return own if join is None or own != name else join.title  # none given: the figure's

    def _own_legend_title(self, index: int, name: str) -> str:
        given = self._legend["title"]
        if isinstance(given, str) and index == 0:
            return given
        if isinstance(given, dict) and name in given:
            return given[name]
        return self._shown_label(name)

    def _look_settings(self) -> tuple[tuple[tuple[str, dict[str, Any]], ...], ...]:
        """The axis settings that change how an axis reads, by unit (labels and their angle
        go together): those plots sharing an axis in a figure share (``_axis_look``)."""
        return ((("format", self._formats),), (("spacing", self._spacing),),
                (("every", self._every),), (("ticks", self._ticks),), (("minor", self._minor),),
                (("labels", self._labels), ("angle", self._angle)),
                (("period", self._period),))  # fmt: skip

    def _axis_look(self, axis: str) -> dict[str, Any]:
        """How an axis reads (format, ticks, labels): its own settings, and each it doesn't
        give from the first plot sharing the axis with it in a figure that does
        (``concat(share_x=)``), so shared axes read alike."""
        group = self._sharing.get(axis)
        plots = [self, *(p for p in group.members() if p is not self)] if group else [self]
        out: dict[str, Any] = {}
        for k in range(len(self._look_settings())):
            for plot in plots:
                unit = plot._look_settings()[k]
                if any(axis in store for _, store in unit):
                    out.update({name: store[axis] for name, store in unit if axis in store})
                    break
        if self._minus_axis(axis):  # (ticks for the values, not their differences)
            out = {k: v for k, v in out.items() if k not in ("ticks", "every", "minor")}
            if self._minus is not None and self._minus.percent:
                out.pop("format", None)
        return out

    def _tick_spec(self, axis: str, kind: AxisKind, levels: list[str] | None, origin: float,
                   format: str | None) -> dict[str, Any]:  # fmt: skip
        """An axis's ``spacing``, ``every``, ``ticks``, minor ticks, labels and placement as
        the spec holds them, checked against what the axis holds."""
        look = self._axis_look(axis)
        out: dict[str, Any] = {}
        for key in ("spacing", "every"):
            if key in look and kind == "band":
                raise ValueError(f"axis({axis!r}, {key}=...): the {axis} axis holds categories, "
                                 "as many shown as their labels fit; choose them with "
                                 "ticks=[...]")  # fmt: skip
        if "spacing" in look:
            out["spacing"] = float(look["spacing"])
        if "every" in look:
            out["every"] = every_spec(axis, look["every"], kind)
        if "ticks" in look:
            out["ticks"] = ticks_spec(axis, look["ticks"], kind, levels, origin, format)
        out.update(minor_spec(axis, kind, look.get("minor"), origin))
        out.update(labels_spec(axis, kind, look.get("labels"), look.get("angle"),
                               look.get("period", False)))  # fmt: skip
        out.update(placement_spec(axis, self._panels.get(axis), self._side.get(axis)))
        return out

    def _share_format(self, axis: str) -> str | None:
        """A filled stack's value axis (``position="fill"``), unless a format is given: in
        percent, ``"40%"``."""
        return ".0%" if self._shares == axis else None

    # ---- settings (the settings panel's, by the same names) ---------------------------------

    @property
    def title(self) -> str:
        """The plot's title (``""``: none). Setting it redraws a shown plot."""
        return self._title

    @title.setter
    def title(self, title: str) -> None:
        self._title = title
        self._changed()

    @property
    def subtitle(self) -> str:
        """The line or two under the title. Setting it redraws a shown plot."""
        return self._subtitle

    @subtitle.setter
    def subtitle(self, subtitle: str) -> None:
        self._subtitle = subtitle
        self._changed()

    @property
    def caption(self) -> str:
        """The note under the plot. Setting it redraws a shown plot."""
        return self._caption

    @caption.setter
    def caption(self, caption: str) -> None:
        self._caption = caption
        self._changed()

    @property
    def height(self) -> int | None:
        """The whole plot's height in pixels, or None. It sets the panels' height over
        ``aspect``; setting it (not None) lets ``aspect`` go, so the latest of the two
        decides (``"equal"`` stays: a unit is as long on both axes at any height).
        Setting it redraws a shown plot."""
        return self._height

    @height.setter
    def height(self, height: int | None) -> None:
        self._height = _pixels("height", height)
        if height is not None:
            self._let_shape_go()
        self._changed()

    @property
    def panel_height(self) -> int | None:
        """Each panel's height in pixels, or None. It sets the panels' height over
        ``aspect``; setting it (not None) lets ``aspect`` go, so the latest of the two
        decides (``"equal"`` stays: a unit is as long on both axes at any height).
        Setting it redraws a shown plot."""
        return self._panel_height

    @panel_height.setter
    def panel_height(self, height: int | None) -> None:
        self._panel_height = _pixels("panel_height", height)
        if height is not None:
            self._let_shape_go()
        self._changed()

    @property
    def cols(self) -> int | None:
        """A wrap's columns (``None``: about the square root of the panels; 6 a page)."""
        return self._cols

    @cols.setter
    def cols(self, cols: int | None) -> None:
        if cols is not None and (not isinstance(cols, int) or isinstance(cols, bool) or cols < 1):
            raise ValueError(f"cols must be at least 1, got {cols!r}")
        self._cols = cols
        self._changed()

    def _layout_places(self, layout: Any) -> dict[tuple[str, ...], tuple[int, int]]:
        """A layout table's places, checked against the plot's other arguments."""
        if not self._wrap:
            raise ValueError("layout= places a wrap's panels: give wrap=")
        if self._cols is not None or self._direction != "lt":
            raise ValueError("layout= places every panel: not with cols= or direction=")
        if isinstance(self._rows, int):
            raise ValueError("layout= places every panel on one page: not with rows=")
        return layout_places(layout, self._wrap)

    def _space_spec(self, grid: Grid, pages: dict[str, Any] | None) -> dict[str, bool] | None:
        """``space``: the axes whose ranges size the panels, checked against how the scales
        are shared and the panels placed (None: every panel the same size)."""
        if self._space == "fixed":
            return None
        out = {"x": self._space in ("free_x", "free"), "y": self._space in ("free_y", "free")}
        for axis, line, many in (("x", "col", grid.rows), ("y", "row", grid.cols)):
            if not out[axis]:
                continue
            if self._shared_as(axis) not in (line, "none"):
                raise ValueError(f"space={self._space!r} sizes the panels by their {axis} "
                                 f"ranges: give axis({axis!r}, share={line!r}) "
                                 "or share=False")  # fmt: skip
            if pages and not pages.get("grid"):
                raise ValueError(f"space={self._space!r}: not with a paged wrap")
            if grid.kind == "wrap" and many > 1:
                one = "row (cols= the panels)" if axis == "x" else "column (cols=1)"
                raise ValueError(f"space={self._space!r} in a wrap needs one {one}: a "
                                 f"{'column' if axis == 'x' else 'row'} of a wrap holds "
                                 "panels of different ranges")  # fmt: skip
        return out

    @property
    def space(self) -> str:
        """``"fixed"``, ``"free_x"``, ``"free_y"`` or ``"free"``: whether the panels are
        sized by their range. Setting it redraws a shown plot."""
        return self._space

    @space.setter
    def space(self, space: str) -> None:
        if space not in SPACES:
            raise ValueError(f"space must be one of {SPACES}, got {space!r}")
        self._space = space
        self._changed()

    @property
    def direction(self) -> str:
        """How a wrap fills its cells: one of ``DIRECTIONS`` (``"lt"``: rows from the top
        left, ``"tl"``: columns from the top left, ...). Setting it (``"h"``, ``"v"`` too)
        redraws a shown plot."""
        return self._direction

    @direction.setter
    def direction(self, direction: str) -> None:
        d = direction_of(direction)
        if d != "lt" and (self._row or self._col):
            raise ValueError("direction= fills a wrap's cells: a grid has none to fill")
        if d != "lt" and self._places is not None:
            raise ValueError("direction= fills a wrap's cells: a layout table places them")
        self._direction = d
        self._changed()

    @property
    def aspect(self) -> float | str | None:
        """Each panel's height as a multiple of its width, ``"bank"``, ``"equal"`` (a unit
        as long on both axes), or ``None`` (as the plot's height and the panels fit)."""
        return self._aspect_given

    @aspect.setter
    def aspect(self, aspect: float | str | None) -> None:
        self._set_aspect(aspect)
        self._changed()

    def _set_aspect(self, aspect: Any) -> None:
        """A panel shape chosen: it sets the panels' height, so a height or panel height
        given before lets go (the settings panel's "Panel shape" does the same). Equal
        units hold at any height: it stays."""
        self._aspect_given, self._banked = _aspect_of(aspect), None
        self._keep_aspect()
        if aspect == "equal":
            return
        if self._height is not None or self._panel_height is not None:
            self._let_go = (self._height, self._panel_height)
        self._height = self._panel_height = None

    def _keep_aspect(self) -> None:
        """A shape the settings panel doesn't list kept, to offer as a choice."""
        a = self._aspect_given
        if isinstance(a, int | float) and a not in SHAPES:
            self._own_aspect = a

    def _set_height(self) -> None:
        """The height a panel shape replaced, chosen again in the settings panel."""
        if self._height is None and self._panel_height is None and self._let_go is not None:
            self._height, self._panel_height = self._let_go
        if self._height is not None or self._panel_height is not None:
            self._aspect_given, self._banked = None, None

    def _let_shape_go(self) -> None:
        """A height given: it decides instead of a shape (not of equal units, which hold at
        any height)."""
        if self._aspect_given != "equal":
            self._aspect_given, self._banked = None, None

    @property
    def color(self) -> str | None:
        """The colour column of the layers drawing the plot's data (their ``color=``), or
        None. Setting it recolours each of them that has no colour of its own (a layer
        given one colour, ``color="#888"``, keeps it); ``None``: none."""
        layers = self._recolored()
        return next((lr.color for lr in layers if lr.color is not None), None)

    @color.setter
    def color(self, column: str | None) -> None:
        table = self._data
        if column is not None and (table is None or column not in table):
            raise ValueError(f"color={column!r} is not a column of the plot's data")
        layers = self._recolored()
        if not layers:
            raise ValueError("no layer draws the plot's data in a colour column")
        for layer in layers:
            if layer.second:  # redundant: the shape or dash follows the colour
                layer.shape = column if layer.mark == "points" else layer.shape
                layer.dash_by = column if layer.mark == "line" else layer.dash_by
                layer.second = column is not None
            layer.color = column
            if column is not None and self.redundant and not layer.second:
                self._second(layer)
        self._changed()

    def _recolored(self) -> list[Layer]:
        """The layers ``color`` sets: drawing the plot's data, coloured by a column or not
        at all (not in one colour of their own)."""
        table = self._data
        if table is None:
            return []
        return [lr for lr in self._layers
                if lr.data is None and lr.mark not in ("rule", "horizon")
                and (lr.color is None or lr.color in table)]  # fmt: skip

    def _second(self, layer: Layer) -> None:
        """``redundant``: the colour column as the shape of points, the dash of lines (a
        layer's own shape or dash kept)."""
        if layer.mark == "points" and layer.shape is None:
            layer.shape, layer.second = layer.color, True
        elif layer.mark == "line" and layer.dash_by is None and not layer.dash:
            layer.dash_by, layer.second = layer.color, True

    def code(self) -> str:
        """The Python that makes this plot as it is now: the calls that made it, with what
        was changed by hand written in (in the settings panel, the page bar, on a panel).
        The settings panel's "Copy as Python" copies the same.

        A table is written as the name it has in the notebook, or as ``name_data`` says. One
        without a name is ``data`` (``data_2``, ... for others, or where the notebook has a
        ``data`` of its own), with a comment above the code that says so.

        ```python
        print(t.code())
        # (
        #     Trellis(cars, wrap="origin")
        #     .points(x="weight", y="mpg", color="cylinders")
        #     .axis("y", share="row")
        # )
        ```
        """
        return written(self._named, self._code)

    def name_data(self, table: Any, code: str, **values: Any) -> Self:
        """How ``code()`` writes one of the plot's tables: for a function that makes its
        table itself and returns a plot, whose readers don't have that table. Give the
        expression that makes it, with a blank in braces for each value only the call
        knows. A table in a blank is written as the name its reader gave it, any other
        value as Python (text with its quotes).

        ```python
        def profile(lines, x):  # in my_library
            table = prepare(lines, x)
            t = Trellis(table, wrap="site").line(x="place", y="y")
            return t.name_data(table, "my_library.prepare({lines}, x={x})", lines=lines, x=x)

        print(my_library.profile(scan, "x").code())
        # (
        #     Trellis(my_library.prepare(scan, x="x"), wrap="site")
        #     .line(x="place", y="y")
        # )
        ```

        The code is written as given and not run, so check in a test that it makes the
        same table. The plot keeps the values given. Called again for a table, the last
        one counts.

        Args:
            table: The table, as given to the plot or to one of its layers (the same
                object, so add that layer first).
            code: One Python expression. A brace that isn't a blank is doubled (``{{``).
            values: Each blank's value.
        """
        calls = [self._given, *self._calls]
        if not any(table is v for c in calls for v in (*c.args, *c.kwargs.values())):
            raise ValueError("name_data(table, ...): the plot has no such table; give the very "
                             "object given to Trellis() or a layer's data=, after adding "
                             "that layer")  # fmt: skip
        named = template(table, code, values)
        self._named = [*(n for n in self._named if n.table is not table), named]
        self._sync_code()
        return self

    def _code(self) -> str:
        """``code()`` without the notes on tables that have no name."""
        given = self._given
        if given.name == "Pairs":  # pairs(): made whole by its call, its texts as they are now
            from anytrellis.pairs import pairs

            now = {"height": self._height, "panel_height": self._panel_height,
                   "title": self._title, "subtitle": self._subtitle,
                   "caption": self._caption, "combine": self._combine}  # fmt: skip
            return call_text("pairs", given.args, _given_only(pairs, {**given.kwargs, **now}))
        kwargs = _given_only(Trellis.__init__, given.kwargs)
        settings = (
            ("height", self._height, None),
            ("panel_height", self._panel_height, None),
            ("title", self._title, ""),
            ("subtitle", self._subtitle, ""),
            ("caption", self._caption, ""),
            ("cols", self._cols, None),
            ("direction", _direction_given(self._direction), "h"),
            ("space", self._space, "fixed"),
            ("aspect", self._aspect_given, None),
            ("combine", self._combine, None),
        )
        for name, value, default in settings:
            if value == default:
                kwargs.pop(name, None)
            else:
                kwargs[name] = value
        head = call_text("Trellis", given.args, kwargs)  # (first: its table is ``data``)
        calls: list[str] = []
        if self._categories:
            calls.append(call_text("as_category", sorted(self._categories), {}))
        for c in self._calls:
            if c.name in ("axis", "order", "as_category"):
                continue  # written from what they set, above and below
            kw = dict(c.kwargs)
            layer = c.layer
            if layer is not None and layer.color != kw.get("color"):
                if layer.color is None:
                    kw.pop("color", None)
                else:
                    kw["color"] = layer.color
            calls.append(call_text(c.name, c.args, kw))
        calls += [call_text("axis", [axis], changed) for axis in ("x", "y")  # as they are now
                  if (changed := self._axis_given(axis))]  # fmt: skip
        for column, order in self._orders.items():
            if self._repeat and column == MEASURE and order.levels == self._repeat:
                continue  # (repeat='s own: the columns' order)
            if order.levels is not None:
                calls.append(call_text("order", [column, list(order.levels)], {}))
            else:
                kw = {"by": order.by, "of": order.of}
                if order.descending:
                    kw["descending"] = True
                calls.append(call_text("order", [column], {k: v for k, v in kw.items()
                                                           if v is not None}))  # fmt: skip
        if self.compared is not None:  # (before a sort by the differences)
            ref = self.compared
            kw = dict(ref) if isinstance(ref, dict) else {"panel": ref}
            named = [kw.pop("panel")] if "panel" in kw else []
            calls.append(call_text("compare", named, kw))
        paging = self._paging
        if paging.get("sort"):
            kw = {"descending": True} if paging.get("descending") else {}
            calls.append(call_text("sort_panels", [paging["sort"]], kw))
        where = {k: v for k, v in (paging.get("where") or {}).items() if v not in (None, "")}
        if paging.get("name") or where:
            args = [paging["name"]] if paging.get("name") else []
            if all(k.isidentifier() for k in where):
                calls.append(call_text("filter_panels", args, where))
            else:
                calls.append(
                    f"filter_panels({', '.join([*map(literal, args), '**' + literal(where)])})"
                )
        if paging.get("pinned"):
            calls.append(call_text("pin", list(paging["pinned"]), {}))
        for name, view in self._views.items():  # (what it leaves out: as the plot starts)
            kept = {k: v for k, v in view.items() if v not in (None, False, "", 0, [], {})}
            calls.append(call_text("save_view", [name, kept], {}))
        return chained(head, calls)

    def _sync_code(self) -> None:
        """The widget's copy of ``code()`` (the settings panel copies it at once)."""
        if self._widget is not None:
            self._widget._code = self.code()

    def _settings(
        self,
        spec: dict[str, Any],
        grid: Grid,
        pages: dict[str, Any] | None,
        levels: tuple[list[str] | None, list[str] | None],
    ) -> list[dict[str, Any]] | None:
        """The settings panel's sections and their settings, each by a name
        ``_apply_settings`` knows (a property's, or ``share_x``, ``x_scale`` for
        ``axis()``'s): its value, and the choices (value and label) it offers."""
        if not self.controls or self._given.name == "Pairs":
            return None

        def choice(
            name: str,
            label: str,
            value: Any,
            options: list[tuple[Any, str]],
            names: Callable[[Any], str] = str,
        ) -> dict[str, Any]:
            """A select: its options, and a value of the plot's own that they don't have,
            kept as an option from then on (named by ``names``)."""
            kept = self._kept.setdefault(name, [])
            if not _offered(value, options) and not _offered(value, kept):
                kept.append((value, names(value)))
            options = [*options, *(o for o in kept if not _offered(o[0], options))]
            return {"name": name, "label": label, "kind": "select", "value": value,
                    "options": [list(o) for o in options]}  # fmt: skip

        many = len(grid.panels) > 1
        layout: list[dict[str, Any]] = []
        sized = {"x": self._space in ("free_x", "free"), "y": self._space in ("free_y", "free")}
        if self._wrap and self._places is None and not any(sized.values()):
            cols = int(spec["grid"]["cols"])
            most = 12 if pages else max(1, len(grid.panels))
            layout.append({"name": "cols", "label": "Columns", "kind": "stepper",
                           "value": self._cols if self._cols is not None else cols,
                           "shown": cols, "min": 1, "max": most})  # fmt: skip
            if many:
                layout.append(choice("direction", "Fill", self._direction,
                                     list(DIRECTION_LABELS.items())))  # fmt: skip
        shapes: list[tuple[Any, str]] = [(None, "Auto"), *SHAPES.items()]
        if self._own_aspect is not None:  # the plot's own, in its place by height
            own = (self._own_aspect, _shape_label(self._own_aspect))
            at = 1 + sum(a < self._own_aspect for a in SHAPES)
            shapes.insert(at, own)
        if any(lr.mark in ("line", "smooth") for lr in self._layers):
            shapes.append(("bank", "Banked to 45°"))
        if self._aspect_given == "equal" or self._offers_equal(spec):
            shapes.append(("equal", "Equal units"))
        shape: Any = self._aspect_given
        height, panel_height = self._height, self._panel_height
        if shape != "equal" and (height is not None or panel_height is not None):
            shape = "fixed"  # their height set
        elif self._let_go is not None:  # replaced by a shape: offered again
            height, panel_height = self._let_go
        if height is not None or panel_height is not None:
            high = (f"{panel_height:g} px high" if panel_height is not None
                    else f"Plot {height:g} px high")  # fmt: skip
            shapes.insert(0, ("fixed", high))
        layout.append(choice("aspect", "Panel shape", shape, shapes))
        scales: list[dict[str, Any]] = []
        for axis, lv in zip(("x", "y"), levels, strict=True):
            if many:
                share: list[tuple[Any, str]] = [(True, "Shared"), (False, "Free")]
                if self._row or self._col:
                    share += [("row", "Per row"), ("col", "Per column")]
                if pages:
                    share.append(("page", "Per page"))
                if lv is None:
                    share.append(("sliced", "Sliced (one width)"))
                if sized[axis]:  # (space= sizes the panels by these ranges: theirs alone)
                    line = "col" if axis == "x" else "row"
                    share = [o for o in share if o[0] in (False, line)]
                scales.append(choice(f"share_{axis}", f"Share {axis}",
                                     _share_given(self._shared_as(axis)), share,
                                     lambda v: SHARE_NAMES.get(v, str(v))))  # fmt: skip
            if spec[axis]["kind"] not in ("band", "time"):  # numbers, on any scale
                options: list[tuple[Any, str]] = [
                    ("linear", "Linear"), ("log", "Log"), ("sqrt", "Square root"),
                    ("symlog", "Symlog"),
                ]  # fmt: skip
                scales.append(choice(f"{axis}_scale", f"{axis} scale", self._scales[axis], options))
            if spec[axis]["kind"] != "band" and self._shown[axis]:  # categories: as they fit
                auto = 80 if axis == "x" else 36  # px between ticks (figure.spacing_of)
                density: list[tuple[Any, str]] = [
                    (auto * 2, "Fewer"), (None, "Auto"), (round(auto * 0.6), "More"),
                ]  # fmt: skip
                scales.append(choice(f"{axis}_spacing", f"{axis} ticks",
                                     self._spacing.get(axis), density,
                                     lambda v: f"{v:g} px apart"))  # fmt: skip
        data: list[dict[str, Any]] = []
        table = self._data
        if table is not None and self._recolored():
            columns: list[tuple[Any, str]] = [(None, "None")]
            for name in table.names:
                kind = table.named_kind(name)
                # (a database's: listed without counting its levels)
                lazy = table.lazy is not None
                few = kind == "category" and (lazy or len(table.levels(name)) <= COLOR_LEVELS)
                if kind == "number" or few:
                    columns.append((name, self._label(name)))
            data.append(choice("color", "Colour by", self.color, columns, self._label))
        facets = [*self._wrap, *self._row, *self._col]
        if facets and self._places is None:  # (a layout table places the panels)
            first = next((lr for lr in self._layers if lr.mark != "rule"), None)
            numbers = {a: spec[a]["kind"] not in ("band", "time") for a in ("x", "y")}
            of = first.y if first is not None and first.y is not None and numbers["y"] \
                else (first.x if first is not None and numbers["x"] else None)  # fmt: skip
            orders: list[tuple[Any, str]] = [("levels", "As the levels go")]
            if of is not None:
                name = self._label(of)
                orders += [
                    (by, f"{by.capitalize()} {name}") for by in ("median", "mean", "min", "max")
                ]
            orders.append(("count", "Rows"))
            now = {c: self._orders.get(c) for c in facets}
            value = next((v for v, _ in orders if now == self._orders_by(v, of, facets)), None)
            if value is None:  # an order of the plot's own: kept, to go back to
                self._kept_orders = now
                value = "given"
            if self._kept_orders is not None:
                orders.append(("given", self._order_label(self._kept_orders)))
            data.append(choice("order", "Order panels by", value, orders) | {"of": of})
        sections = [{"title": t, "settings": s} for t, s in
                    (("Layout", layout), ("Scales", scales), ("Data", data)) if s]  # fmt: skip
        return sections or None

    def _apply_settings(self, changes: Mapping[str, Any]) -> None:
        """Changes from the settings panel, by name; all or none (a change the plot can't
        draw raises, and the plot is as it was)."""
        saved = (self._cols, self._direction, self._aspect_given, self._banked, self._height,
                 self._panel_height, self._let_go, self._own_aspect, self._kept_orders,
                 {k: list(v) for k, v in self._kept.items()}, dict(self._share),
                 dict(self._scales), dict(self._reverse), dict(self._orders),
                 dict(self._spacing),
                 [(lr, lr.color, lr.shape, lr.dash_by, lr.second)
                  for lr in self._layers])  # fmt: skip
        try:
            for name, value in changes.items():
                if name == "cols":
                    self._cols = None if value is None else int(value)
                elif name == "direction":
                    self._direction = direction_of(value)
                elif name == "aspect":
                    if value == "fixed":  # the height given (or replaced) chosen again
                        self._set_height()
                    else:
                        self._set_aspect(value)
                elif name in ("share_x", "share_y"):
                    self._share[name[-1]] = share_mode(value)
                elif name in ("x_scale", "y_scale"):
                    self._scales[name[0]], _ = _scale(value)
                elif name in ("x_spacing", "y_spacing"):  # tick density: axis(spacing=)
                    if value is None:
                        self._spacing.pop(name[0], None)
                    else:
                        self._spacing[name[0]] = check_spacing(name[0], value)
                elif name == "color":
                    self.color = value
                elif name == "order":
                    self._order_panels(value)
                else:
                    raise ValueError(f"no setting {name!r}")
            self._changed()
        except Exception:
            (self._cols, self._direction, self._aspect_given, self._banked, self._height,
             self._panel_height,
             self._let_go, self._own_aspect, self._kept_orders, self._kept, share, scales,
             reverse, orders, spacing, layers) = saved  # fmt: skip
            self._share, self._scales, self._reverse, self._orders = share, scales, reverse, orders
            self._spacing.clear()
            self._spacing.update(spacing)
            for lr, color, shape, dash_by, second in layers:
                lr.color, lr.shape, lr.dash_by, lr.second = color, shape, dash_by, second
            self._changed()
            raise

    def _order_panels(self, by: str) -> None:
        """Order every facet column's levels by a summary of the plot's value per level
        (``order(..., by=, of=)``), as they go (``"levels"``), or as the plot had them
        before (``"given"``)."""
        facets = [*self._wrap, *self._row, *self._col]
        if by == "given":
            chosen = self._kept_orders or {}
        else:
            settings = self._scene()[0].get("settings") or []
            of = next((s.get("of") for sec in settings for s in sec["settings"]
                       if s["name"] == "order"), None)  # fmt: skip
            chosen = self._orders_by(by, of, facets)
        for c in facets:
            order = chosen.get(c)
            if order is None:
                self._orders.pop(c, None)
            else:
                self._orders[c] = order

    @staticmethod
    def _orders_by(by: str, of: str | None, facets: Sequence[str]) -> dict[str, Order | None]:
        """Each facet column's order as the settings panel's choice ``by`` makes it."""
        if by == "levels":
            return dict.fromkeys(facets)
        if by == "given":  # (not one the panel makes)
            return {}
        order = Order(None, cast("Summary", by), None if by == "count" else of)
        return dict.fromkeys(facets, order)

    def _order_label(self, orders: Mapping[str, Order | None]) -> str:
        """An order the settings panel's list doesn't offer, named: by what, and how."""
        kinds = set(orders.values())
        if len(kinds) != 1:
            return "As given"
        order = kinds.pop()
        if order is None or order.by is None:
            return "As given"
        name = "Rows" if order.by == "count" else order.by.capitalize()
        if order.of is not None and order.by != "count":
            name += f" {self._label(order.of)}"
        return name + (", descending" if order.descending else "")

    @property
    def description(self) -> str:
        """The plot's description for screen readers: ``alt=``, else one made from what it
        shows (its marks, panels, colours, rows and ranges), and the panel compared with."""
        from anytrellis.figure import compared_with

        said = self._scene()[0]["description"]
        note = compared_with(self)
        return said if note is None else f"{said} {note}."

    def _describe(self, grid: Grid, pages: dict[str, Any] | None, spec: dict[str, Any],
                  spans: dict[str, tuple[float, float] | None],
                  levels: tuple[list[str] | None, list[str] | None]) -> str:  # fmt: skip
        """The description made from what the plot shows (describe.py)."""
        axes = []
        for axis, lv in zip(("x", "y"), levels, strict=True):
            a = spec[axis]
            span = spans[axis] if self._shares != axis else None
            fmt = axis_format(a["kind"], a["format"])
            several = len({p[f"{axis}g"] for p in spec["panels"]}) > 1  # (a figure may share it)
            own = OWN.get(self._shared_as(axis), "") if several else ""
            axes.append(Axis(a["title"], a["kind"], lv, *(span or (None, None)), fmt, own))
        per = pages["rows"] * pages["cols"] if pages and not pages.get("grid") else None

        def label(name: str) -> str:  # (repeat='s rows: a column each)
            return "column" if self._repeat and name == MEASURE else self._label(name)

        def facet(name: str) -> str:
            split = self._ranges.get(name)
            if isinstance(split, Periods):
                return f"{split.step} of {label(split.source)}"
            return label(name) if split is None else f"range of {label(name)}"

        facets = "" if grid.kind == "single" or not grid.panels else facet_phrase(
            facet, self._wrap, self._row, self._col, self._page,
            len(grid.panels), grid.rows, grid.cols, per)  # fmt: skip
        if grid.absent:
            facets += f", {absent_levels(grid.absent, self._label)['short']}"
        rows = self._rows_of_data()
        if rows is not None and self._repeat:  # the data's rows, not the melted ones
            rows //= len(self._repeat)
        return describe(self._layers, self._shown_label, facets, rows, axes[0], axes[1],
                        sentence(self._left_out, self._label, self._counted_as()))  # fmt: skip

    def _facet_names(self, given: str | Cut | Period | Sequence[str | Cut | Period] | None,
                     arg: str) -> tuple[str, ...]:  # fmt: skip
        """The facet columns' names, and how ``cut()`` and ``period()``
        split those they do."""
        names = []
        for one in (given,) if isinstance(given, str | Cut | Period) else given or ():
            if isinstance(one, str):
                names.append(one)
                continue
            name = key = one.column
            if isinstance(one, Period) and isinstance(self._cuts.get(name), Period):
                key = f"{name} ({one.step or 'period'})"  # (by year and by month of year)
            if key in self._cuts or one in self._cuts.values():
                call = "period" if isinstance(one, Period) else "cut"
                raise ValueError(f"{arg}={call}({name!r}): the column is a facet already")
            if self._data is not None and name in self._data:
                _check_cut(self._data, one)
            names.append(key)
            self._cuts[key] = one
        return tuple(names)

    def _keyed(self, names: Sequence[str]) -> tuple[str, ...]:
        """Facet columns as the grid has them: a number column split into ranges by its
        column of ranges."""
        return tuple(self._ranges[n].name if n in self._ranges else n for n in names)

    def _split(self) -> None:
        """Split the number facet columns into ranges and the time ones into periods, where
        ``cut()``, ``period()`` or their values say so, in every table that has them."""
        tables = [] if self._data is None else [self._data]
        tables += [self._tables[id(lr)] for lr in self._layers if id(lr) in self._tables]
        tables = list({id(t): t for t in tables}.values())
        found: dict[str, Ranges | Periods] = {}
        kept: dict[str, int] = {}
        for name in dict.fromkeys((*self._page, *self._row, *self._col, *self._wrap)):
            cut = self._cuts.get(name)
            source = name if cut is None else cut.column
            having = [t for t in tables if source in t.names]
            if not having or (cut is None and not self._may_split(having[0], name)):
                continue
            table = having[0]
            if cut is not None:
                _check_cut(table, cut)
            timed = isinstance(cut, Period) or table.named_kind(source) == "time"
            if timed:  # (a layer's own table may reach further in time)
                having = [t for t in having if t.named_kind(source) == "time"]
            if not having:
                continue
            key = (tuple(id(t) for t in having) if timed else id(table), name)
            if key not in self._found_ranges:
                if timed:
                    step = cut if isinstance(cut, Period) else None
                    self._found_ranges[key] = find_periods(having, source, step)
                else:
                    places = cut if isinstance(cut, Cut) else None
                    self._found_ranges[key] = find_ranges(
                        table, name, places, len(self._repeat) or 1
                    )
            ranges = self._found_ranges[key]
            if isinstance(ranges, int):
                if not timed:
                    kept[name] = ranges
            else:
                found[name] = ranges
        self._ranges, self._kept_values = found, kept
        for table in (*tables, *([] if self._given_stats is None else [self._given_stats])):
            table.cut(list(found.values()))

    def _may_split(self, table: Table, name: str) -> bool:
        """Whether the plot may split a facet column by itself: of numbers or times, and not
        one whose values the plot is given something for, one by one."""
        if name in self._categories or self._places is not None or self._given_stats is not None:
            return False
        order = self._orders.get(name)
        if order is not None and order.levels is not None:
            return False
        if self.strip_label is not None and set(strip_columns(self.strip_label)) != {name}:
            return False  # (named by another column: one value a panel)
        return table.named_kind(name) in ("number", "time")

    def _facet_title(self, names: Sequence[str]) -> str:
        """A grid's rows' or columns' title: the columns given, and by which period."""
        return " · ".join(
            f"{r.source} ({r.step})" if isinstance(r := self._ranges.get(n), Periods) else n
            for n in names)  # fmt: skip

    def _facet_orders(self) -> dict[str, Order]:
        """``order()``'s, those of a column split into ranges for the ranges."""
        ranged = {r.name: self._orders[n] for n, r in self._ranges.items() if n in self._orders}
        return {**self._orders, **ranged}

    def _rows_of_data(self) -> int | None:
        """The rows of the plot's data, counted (None: it has none of its own)."""
        return self._data.count() if self._data is not None else None

    def _nothing(self) -> bool:
        """Whether no layer has a row to draw: their tables are empty, or every row of them is
        left out."""
        tables = {id(t): t for lr in self._layers if lr.mark != "rule"
                  for t in (self._tables[id(lr)],) if t.count()}  # fmt: skip
        gone = [f for f in self._left_out if f.rows == f.total and not f.partly]
        drawn = any(lr.mark != "rule" for lr in self._layers)
        return drawn and len(gone) == len(tables)

    def _counted_as(self) -> str:
        """What ``left_out`` counts: rows, or with ``repeat=`` each column's values."""
        return "value" if self._repeat else "row"

    @property
    def left_out(self) -> dict[tuple[str, str], int]:
        """The rows that couldn't be drawn: how many, by column and reason. Empty when every
        row was.

        ```python
        t = Trellis(df).points(x="dose", y="response").axis("x", scale="log")
        t.left_out     # {("dose", "0 or less"): 189, ("response", "missing"): 22}
        ```

        The reasons are ``"missing"`` (null or NaN), ``"infinite"``, and what an axis's scale
        has no place for: ``"0 or less"`` (log), ``"below 0"`` (sqrt). A row counts once, at
        its first reason. Of a layer's own table too. With ``repeat=`` the values of the
        repeated columns are counted. Rows outside ``limits=`` are not: they are drawn, out
        of view."""
        self._scene()
        return counts(self._left_out)

    def _find_left_out(self, scales: Mapping[str, str]) -> list[LeftOut]:
        """The rows left out of the layers, a table at a time."""
        by: dict[int, tuple[str, Table, list[list[tuple[str, str]]]]] = {}
        for layer in self._layers:
            if layer.mark == "rule":
                continue
            table = self._tables[id(layer)]
            name = "" if layer.data is None else layer.name
            by.setdefault(id(table), (name, table, []))[2].append(
                _drawn_by(layer, table, scales))  # fmt: skip
        found = [left_out(name, table, checks,
                          lazily=self._load == "pages" and table is self._data)
                 for name, table, checks in by.values()]  # fmt: skip
        return [f for f in found if f is not None]

    def _axis_format(self, axis: str, kind: AxisKind) -> str | None:
        """An axis's format (``axis(format=)``, or a figure partner's: ``_axis_look``),
        checked against what the axis holds."""
        spec = self._axis_look(axis).get("format")
        if spec is None:
            return None
        if kind == "band":
            raise ValueError(f"axis({axis!r}, format={spec!r}): the {axis} axis holds categories, "
                             "which are written as they are")  # fmt: skip
        if kind == "time" and ("%" not in spec or _time_format_error(spec)):
            raise ValueError(f"axis({axis!r}, format={spec!r}): the {axis} axis holds times; "
                             "give a strftime string such as '%b %Y'")  # fmt: skip
        if kind != "time" and _number_format_error(spec):
            raise ValueError(f"axis({axis!r}, format={spec!r}): the {axis} axis holds numbers; "
                             "give a d3-format string such as ',.0f'")  # fmt: skip
        return spec

    @recorded
    def as_category(self, *columns: str) -> Self:
        """Read number columns as categories: their distinct values are the levels, in
        order (``-10, -2, 3``), labelled as numbers (``4``, not ``4.0``), rows without a
        value last. A colour then takes the palette's colours and a legend of the levels,
        an axis a band each, ``group=`` a series each, as a text column would. A boolean
        column needs it on an axis only (a band for ``False`` and one for ``True``): colours
        and facets read it so by themselves.

        ```python
        t.as_category("cylinders").points(x="weight", y="mpg", color="cylinders")
        t.as_category("cylinders").order("cylinders", [8, 6, 4])
        ```
        """
        self._categories = self._categories | set(columns)
        self._read = None  # rows read with the columns as numbers: read again
        return self._changed()

    @recorded
    def order(
        self,
        column: str,
        levels: Sequence[Any] | None = None,
        *,
        by: Summary | None = None,
        of: str | None = None,
        descending: bool = False,
    ) -> Self:
        """Order a category column's levels (a number column's too, read as categories:
        ``as_category``): as ``levels`` lists them (the rest after;
        those not in the data are ignored, so a domain's every level may be listed), or
        by a summary of a column per level (Cleveland's ordering by the median, for one),
        rather than alphabetically. This orders panels (facet columns), bands on an axis
        and colours alike.

        ```python
        t.order("site", by="median", of="yield")
        t.order("month", ["Jan", "Feb", "Mar"])
        ```
        """
        if by is None and levels is None:
            raise ValueError("order: give levels, or by= (with of=)")
        if by is not None and by not in ("median", "mean", "min", "max", "sum", "count"):
            raise ValueError(f"by must be median, mean, min, max, sum or count, got {by!r}")
        given = tuple(number_label(v) if isinstance(v, float) else str(v) for v in levels) \
            if levels is not None else None  # fmt: skip
        self._orders[column] = Order(given, by, of, descending)
        return self._changed()

    # ---- opening a panel ----------------------------------------------------------------

    def panels(self) -> list[str]:
        """The panels' names, in order: each panel's level of every facet column, joined by
        `` · `` (``"north · s1"`` in a grid of region by sensor)."""
        spec, _ = self._scene()
        return [_panel_name(p, i) for i, p in enumerate(spec["panels"])]

    def open(self, *panel: Any) -> Self:
        """Show one panel alone, on the whole plot (as a double-click on it does): by its
        name (see ``panels()``) or by its level of each facet column.

        ```python
        t.open("station 3")          # wrap="station"
        t.open("north", "s1")        # row="region", col="sensor"
        ```

        The zoom stays linked: back in the grid, the panels sharing its scales show what
        the opened panel showed. ``close()`` (or Backspace, Esc, a double-click) goes back.
        """
        self._set_focus(self._panel_named(panel, "open"))
        return self

    def _panel_named(self, panel: Sequence[Any], what: str) -> str:
        """A panel's name, from its name or its level of each facet column."""
        names = self.panels()
        if len(names) < 2:
            raise ValueError(f"this plot has one panel: there is nothing to {what}")
        name = " · ".join(str(k) for k in panel) if len(panel) != 1 else str(panel[0])
        if name not in names:
            shown = ", ".join(repr(n) for n in names[:8]) + (", ..." if len(names) > 8 else "")
            raise ValueError(f"no panel {name!r}; the panels are {shown}")
        return name

    def compare(self, *panel: Any, row: Any = None, col: Any = None,
                show: Show = "marks") -> Self:  # fmt: skip
        """Draw the marks of a reference faintly in the other panels (as a panel's Compare
        button, or ``c`` with it under the pointer, does): a panel of a wrap by its name, or
        in a grid a row or a column by its level. ``compare()`` (or Esc) stops it.

        ```python
        t.compare("Seattle")                 # wrap="city": Seattle's lines, grey, in every panel
        t.compare(row="1931")                # a grid: each panel against 1931's in its column
        t.compare(col="Morris")              # ... against Morris's in its row
        t.compare(row="1931", col="Morris")  # every panel against that one
        t.compare()                          # none
        ```

        A row or column of several facets takes a level of each: ``row=("1931", "north")``.
        With ``page=``, each page's panels are compared with those of the same page.

        ``show="difference"`` draws each panel less the reference instead: every value less
        the one at the same place, in the same colour and group, and ``"percent"`` that in
        percent of it.

        ```python
        t.compare(row="1931", show="difference")   # each year less 1931, at each site
        ```

        It works for lines, points, bars, heat maps (a colour from blue to red), histograms,
        error bars and smooths, the last two with the interval of the difference, which takes
        the panels' rows to be independent. Nothing is filled in between values: one without
        a counterpart is not drawn, and the plot says how many. Other layers are not shown.
        The values' axis starts from the differences, shared by every panel: its limits,
        ticks and ``share=`` are for the values.

        ``facet="exclude"`` on a layer draws all the other panels' rows so, from code.
        """
        if show not in SHOWS:
            raise ValueError(f"compare(): show is one of {SHOWS}, got {show!r}")
        if row is None and col is None:
            if panel and len(self.panels()) > 1 and self._grid.kind == "grid":
                raise ValueError(
                    "compare(): a grid's panels are compared with a row or a column: "
                    + " or ".join(f"{k}={v[0]!r}" for k, v in self._grid_levels().items())
                )
            if not panel and show != "marks":
                raise ValueError(f"compare(show={show!r}): give what to subtract, a panel's "
                                 "name or a grid's row= or col=")  # fmt: skip
            named = self._panel_named(panel, "compare") if panel else None
            self._set_compare(None if named is None else shown_as(named, show))
            return self
        if panel:
            raise ValueError("compare(): give a panel's name (a wrap's), or row= and col=")
        levels = self._grid_levels()
        ref: dict[str, str] = {}
        for side, value in (("row", row), ("col", col)):
            if value is None:
                continue
            if side not in levels:
                has = f"has {' and '.join(f'{k}=' for k in levels)}" if levels else "is not a grid"
                hint = "" if levels else ": give a panel's name, as panels() has them"
                raise ValueError(f"compare({side}=): this plot {has}{hint}")
            many = isinstance(value, list | tuple)
            name = " · ".join(map(str, value)) if many else str(value)
            if name not in levels[side]:
                shown = ", ".join(map(repr, levels[side][:8]))
                more = ", ..." if len(levels[side]) > 8 else ""
                raise ValueError(
                    f"compare({side}=): no {side} {name!r}; the {side}s are {shown}{more}"
                )
            ref[side] = name
        if len(self.panels()) < 2:
            raise ValueError("this plot has one panel: there is nothing to compare")
        self._set_compare(shown_as(ref, show))
        return self

    def _grid_levels(self) -> dict[str, list[str]]:
        """A grid's rows' and columns' names, of those it has (a wrap: none)."""
        self._scene()
        grid = self._grid
        if grid.kind != "grid":
            return {}
        return {k: v for k, v in (("row", grid.row_labels), ("col", grid.col_labels)) if v}

    @property
    def compared(self) -> Reference | None:
        """What the panels are compared with (``compare``, here or in the browser): a panel's
        name, or in a grid ``{"row": level}``, ``{"col": level}`` or both; or None. As a
        difference, a dict with ``"show"`` too, and a wrap's panel as ``"panel"``."""
        ref = self._compare if self._widget is None else self._widget.compare_panel
        return dict(ref) if isinstance(ref, dict) else ref

    def _set_compare(self, ref: Reference | None) -> None:
        was = self.compared
        self._compare = ref
        if self._widget is not None:
            self._widget.compare_panel = ref
        if how_shown(was) == how_shown(ref) == "marks":
            self._sync_code()
            self._send_detail()  # a panel of another page: its data
            return
        try:  # other values: the plot is another one
            self._changed()
            self._scene()
            self._forget_differences(was)
        except ValueError:
            self._compare = was
            if self._widget is not None:
                self._widget.compare_panel = was
            self._changed()
            raise

    def _compare_chosen(self, ref: Reference | None) -> None:
        """Compare as the reader chose in the browser; where there is no difference to show,
        the marks, and the plot says why."""
        try:
            self._widget_compare(ref)
        except ValueError as err:
            assert self._widget is not None
            assert ref is not None
            self._widget_compare(shown_as(ref, "marks"))
            self._widget.send({"type": "notice", "text": str(err)})

    def _widget_compare(self, ref: Reference | None) -> None:
        was, self._compare = self._compare, ref
        assert self._widget is not None
        self._widget.compare_panel = ref
        if how_shown(was) == how_shown(ref) == "marks":
            self._sync_code()
            self._send_detail()
        else:
            self._changed()
            self._forget_differences(was)

    _subtracts = True
    """Whether its panels hold the same quantities, to subtract (``pairs()``: not)."""

    def _can_subtract(self) -> bool:
        """Whether the panels may have differences, as far as the layers say."""
        layers = [lr for lr in self._layers if lr.mark != "rule"]
        return self._subtracts and any(refusal(lr, self._on_page(lr)) is None for lr in layers)

    def _difference_of(self, grid: Grid) -> Difference | None:
        """What to subtract, as ``compare(show=)`` says, or None."""
        ref = self.compared
        how = how_shown(ref)
        if ref is None or how == "marks":
            return None
        refs = references(grid, ref)
        if refs is None:  # (a panel the plot no longer has)
            return None
        if not self._subtracts:
            raise ValueError("compare(show=...): each panel holds other columns, which don't "
                             "subtract; use show='marks'")  # fmt: skip
        if any(self._margins):
            raise ValueError("compare(show=...): an (all) panel holds the others' rows, so it is "
                             "no independent group to subtract; leave margins= out")  # fmt: skip
        if isinstance(ref, str) or "panel" in ref:
            name = reference_name(grid, ref)
        else:
            name = " · ".join(ref[k] for k in ("row", "col") if k in ref)
        return Difference(np.array(refs, dtype=np.int64), how == "percent", name,
                          reference_of(grid, ref), tuple(grid.columns))  # fmt: skip

    def _minus_names(self) -> set[str]:
        """The columns drawn as differences."""
        return set() if self._minus is None else self._minus.names

    def _minus_axis(self, axis: str) -> bool:
        """Whether an axis (or ``"color"``) is of differences."""
        return self._minus is not None and self._minus.axis == axis

    def _shown_label(self, name: str) -> str:
        """A column's name in the plot: ``"yield minus 1931"`` where its differences are."""
        said = self._label(name)
        if self._minus is not None and name in self._minus.names:
            return self._minus.label(said)
        return said

    def pin(self, *panels: str) -> Self:
        """Keep panels first on every page of a paged wrap, whatever the sort and the
        filters (as the pin on a panel's strip, or ``p``, does): to compare the others with.
        As many as leave a place on a page for another.

        ```python
        t.pin("Seattle", "Phoenix")
        t.unpin("Phoenix")
        ```
        """
        spec = self._pages_spec()
        if spec is None or spec.get("grid"):
            why = "shows every page's cells in place" if spec else "does not page"
            raise ValueError(
                f"pin(): only a paged wrap's panels move to the front; this plot {why}"
            )
        names = [self._panel_named([p], "pin") for p in panels]
        have = list(self.paging.get("pinned") or [])
        return self._set_paging(pinned=have + [n for n in names if n not in have])

    def unpin(self, *panels: str) -> Self:
        """Let pinned panels go back to their places (none given: all of them)."""
        have = list(self.paging.get("pinned") or [])
        gone = set(panels) if panels else set(have)
        return self._set_paging(pinned=[n for n in have if n not in gone])

    @property
    def pinned(self) -> list[str]:
        """The pinned panels' names (``pin``, here or in the browser)."""
        names = self.panels()
        return [n for n in self.paging.get("pinned") or [] if n in names]

    def close(self) -> Self:
        """Back to all panels from an opened one."""
        self._set_focus(None)
        return self

    @property
    def focused(self) -> str | None:
        """The opened panel's name (opened here or in the browser), or ``None``."""
        if self._widget is not None:
            return self._widget.open_panel
        return self._focus

    def _set_focus(self, name: str | None) -> None:
        self._focus = name
        if self._widget is not None:
            self._widget.open_panel = name
        self._send_detail()  # an opened panel of another page: its data

    # ---- pages --------------------------------------------------------------------------

    @recorded
    def panel_stats(self, data: Any) -> Self:
        """Statistics of each panel, to sort and filter a paged wrap's panels by: a table
        with the facet columns and one row per panel; each other column is a statistic
        (numbers, or text). They join the ones the plot computes (``rows``, and the mean,
        median, min, max, sd and trend of the values drawn).

        ```python
        info = df.group_by("station").agg(pl.col("temp").quantile(0.9).alias("p90 temp"),
                                          pl.col("region").first())
        t.panel_stats(info)
        ```
        """
        table = Table(data)
        missing = [c for c in (*self._page, *self._wrap) if c not in table]
        if self._row or self._col or not (self._wrap or self._page):
            raise ValueError("panel_stats() is for a wrap (wrap=), whose pages it sorts")
        if missing:
            raise ValueError(f"panel_stats(): the table needs the facet columns {missing}")
        self._given_stats = table
        return self._changed()

    def stats(self) -> dict[str, list[Any]]:
        """The panels' statistics (a paged wrap's to sort and filter by; any plot's in its
        table view): ``{name: [a value per panel]}``, in the order of ``panels()``."""
        return {"panel": self.panels(), **{s.name: list(s.values) for s in self._all_stats()}}

    def _all_stats(self) -> list[Stat]:
        """The panels' statistics: a paged wrap's, else computed once for the plot as it
        is (the table view, ``stats()``)."""
        spec, _ = self._scene()
        if self._stats:
            return self._stats
        if self._stats_cache is None or self._stats_cache[0] is not spec:
            self._stats_cache = (spec, self._with_differences(self._panel_stats(self._grid),
                                                              self._grid))  # fmt: skip
        return self._stats_cache[1]

    def _table_view(self) -> dict[str, Any]:
        """The table view's data (the toolbar's Table, ``t``), every value as text: each
        panel's statistics (``stats()``), and the rows of the first layer's data when they
        are ``TABLE_ROWS`` or fewer (``note``: why not)."""
        stats = self._all_stats()
        names = self.panels()
        panels = {"columns": ["panel", *[s.label or s.name for s in stats]],
                  "rows": [[name or "all", *[s.text[i] for s in stats]]
                           for i, name in enumerate(names)]}  # fmt: skip
        rows, note = None, ""
        layer = next((lr for lr in self._layers if lr.mark not in ("rule", "text")), None)
        if layer is None:
            pass
        elif self._on_page(layer):
            note = "The rows are in the database, read a page at a time: not listed here."
        else:
            table = self._table(layer)
            if table.n > TABLE_ROWS:
                note = f"{table.n:,} rows: too many to list here (at most {TABLE_ROWS:,})."
            else:
                given = [*self._page, *self._row, *self._col, *self._wrap, layer.x, layer.y,
                         layer.x2, layer.y2, layer.color, *layer.group, layer.text,
                         *_tooltip_columns(layer, table)]  # fmt: skip
                cols = [c for c in dict.fromkeys(given) if c is not None and c in table]
                values = [table.raw(c) for c in cols]
                listed = [[_cell(v[r]) for v in values] for r in range(table.n)]
                rows = {"caption": f"Rows ({table.n:,})",
                        "columns": [self._label(c) for c in cols], "rows": listed}  # fmt: skip
        return {"panels": panels, "rows": rows, "note": note}

    def sort_panels(self, by: str | None = None, *, descending: bool = False) -> Self:
        """Sort a paged wrap's panels by a statistic (a name from ``stats()``), as the
        reader can in the browser; ``None``: as given (``order``). Panels without a value
        go last.

        ```python
        t.sort_panels("trend temp", descending=True)   # the steepest rise first

        t.compare("Seattle", show="difference")
        t.sort_panels("difference", descending=True)   # the least like Seattle first
        ```

        While the panels show their differences (``compare(show="difference")`` or
        ``"percent"``), ``"difference"`` is the mean size of a panel's and ``"mean
        difference"`` their mean, below 0 for a panel that is mostly lower.
        """
        self._sortable()
        if by is not None:
            self._stat_named(by)
        return self._set_paging(sort=by, descending=bool(descending), page=0)

    def filter_panels(self, name: str = "", **where: Any) -> Self:
        """Show only the panels whose name has every word of ``name``, and whose
        statistics are in the ranges given: ``(low, high)`` for numbers (``None``: open),
        a piece of text for text. ``filter_panels()`` shows them all again. A statistic's
        name with spaces goes in a dict: ``filter_panels(**{"mean temp": (20, None)})``.

        ```python
        t.filter_panels("north")
        t.filter_panels(rows=(100, None), region="Europe")
        ```
        """
        self._sortable()
        for key in where:
            self._stat_named(key)
        clean = {k: (list(v) if isinstance(v, tuple | list) else v) for k, v in where.items()}
        return self._set_paging(name=str(name), where=clean, page=0)

    def show_page(self, page: int | str) -> Self:
        """Turn to a page: by number (from 1), or by its name (see ``page_names``: a level
        of the page columns, the first of its pages).

        ```python
        t.show_page(3)
        t.show_page("Amsterdam")      # page="site"
        ```
        """
        return self._set_paging(page=self._page_index(page))

    def _page_index(self, page: int | str) -> int:
        """A page's index (from 0), of its number (from 1) or its name."""
        self._scene()
        if self._pages_spec() is None:
            raise ValueError("this plot does not page: give rows= (and wrap=), or page=")
        if isinstance(page, str):
            names = self.page_names
            level = [n.split(" (")[0] if n.endswith(")") else n for n in names]
            found = [k for k, n in enumerate(names) if n == page] or \
                [k for k, n in enumerate(level) if n == page]  # fmt: skip
            if not found:
                shown = ", ".join(repr(n) for n in names[:8]) + (", ..." if len(names) > 8 else "")
                raise ValueError(f"no page {page!r}; the pages are {shown}")
            return found[0]
        if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= self.pages:
            raise ValueError(f"page must be from 1 to {self.pages}, got {page!r}")
        return page - 1

    def _page_label(self, index: int) -> str:
        """What a page is called, as the browser's page bar says it: "Page 2 of 7", or its
        level of the page columns ("Site: Amsterdam (2 of 3)")."""
        name = self.page_names[index]
        if not name:
            return f"Page {index + 1} of {self.pages}"
        title = (self._pages_spec() or {}).get("title")
        return f"{title}: {name}" if title else name

    @property
    def pages(self) -> int:
        """The number of pages, with the panels the filters keep (1 when it does not page)."""
        return len(self._page_list())

    @property
    def page_names(self) -> list[str]:
        """Each page's name: its level of the page columns (``page=``), with "(2 of 3)"
        after it when the level has more pages; without page columns, ""."""
        spec = self._pages_spec()
        if spec is None:
            return [""]
        return page_labels(self._page_list(), spec.get("groups"), spec.get("levels") or [])

    def _page_list(self) -> list[list[int]]:
        """The panels of each page, in order (the panels the filters keep)."""
        spec = self._pages_spec()
        if spec is None:
            return [list(range(len(self.panels())))]
        return page_list(self._shown_order(), spec["rows"] * spec["cols"], spec.get("groups"),
                         self._pin_indices(spec))  # fmt: skip

    def _pin_indices(self, pages: dict[str, Any]) -> list[int]:
        """The pinned panels' indices (a grid's pages: none, each panel keeps its cell)."""
        if pages.get("grid"):
            return []
        names = self.panels()
        return [names.index(n) for n in self.paging.get("pinned") or [] if n in names]

    def _sortable(self) -> None:
        if self._page and (self._row or self._col):
            raise ValueError("a grid's pages show all its cells: they are not sorted or filtered")

    @property
    def page(self) -> int:
        """The page shown, from 1."""
        return min(int(self.paging.get("page", 0)), self.pages - 1) + 1

    @property
    def paging(self) -> Paging:
        """The page, sort and filters shown (set here or in the browser)."""
        if self._widget is not None:
            return dict(self._widget.paging)  # ty: ignore[invalid-return-type]
        return dict(self._paging)  # ty: ignore[invalid-return-type]

    def shown_panels(self) -> list[str]:
        """The names of the panels on the page shown, in order (all panels when it does not
        page)."""
        names = self.panels()
        return [names[i] for i in self._page_list()[self.page - 1]]

    def _shown_order(self) -> list[int]:
        return panel_order(self._stats, self.panels(), self.paging)

    def _pages_spec(self) -> dict[str, Any] | None:
        spec, _ = self._scene()
        return spec["pages"]

    def _stat_named(self, name: str) -> Stat:
        self._scene()
        for s in self._stats:
            if s.name == name:
                return s
        if self._pages_spec() is None:
            raise ValueError("this plot does not page: give rows= (and wrap=)")
        if name in (SIZE, SIGNED):
            raise ValueError(f"{name!r} is of the differences shown: first give what to subtract, "
                             "compare(..., show=\"difference\") (or \"percent\")")  # fmt: skip
        raise ValueError(f"no statistic {name!r}; there are {[s.name for s in self._stats]}")

    # ---- views ----------------------------------------------------------------------------

    def save_view(self, name: str, view: dict[str, Any] | None = None) -> Self:
        """Keep what the plot shows under a name: its page, sort, filters and pins, the
        panel opened and the one compared, and the zoom. ``show_view`` shows it again, and
        so does the reader, from the Views menu in a paged plot's bar (in a saved page too,
        or a link to it ending ``#view=<name>``). ``view``: one given instead, as ``views``
        has them (``code()`` writes them so).

        ```python
        t.sort_panels("trend temp", descending=True).filter_panels(rows=(100, None))
        t.save_view("warming")
        t.show_view("warming")
        ```
        """
        if not isinstance(name, str) or not name.strip():
            raise ValueError("save_view(): give the view a name")
        if view is None:
            view = self._view_now()
        elif not isinstance(view, dict) or set(view) - set(VIEW_KEYS):
            extra = sorted(set(view) - set(VIEW_KEYS)) if isinstance(view, dict) else view
            raise ValueError(f"save_view(): a view has {list(VIEW_KEYS)}, not {extra!r}")
        self._views = {**self._views, name.strip(): json.loads(json.dumps(view))}
        self._send_views()
        return self

    def show_view(self, name: str) -> Self:
        """Show a view kept with ``save_view`` (or saved by the reader in the browser): its
        page, sort, filters and pins, opened and compared panels, and zoom."""
        view = self._views.get(name)
        if view is None:
            raise ValueError(f"no view {name!r}; the views are {list(self._views)}")
        self._set_compare(view.get("compare"))  # (first: it may drop a sort by differences)
        self._put_paging({k: copy.deepcopy(view[k]) for k in Paging.__annotations__ if k in view})
        self._set_focus(view.get("open"))
        zoom = view.get("zoom") or {"x": [], "y": []}  # none: as the plot starts
        self._view = {**(self._view or {}), "x": zoom["x"], "y": zoom["y"]}  # images too
        self._start_zoom = zoom
        if self._widget is not None:
            self._widget.send({"type": "zoom", "zoom": zoom})
        return self

    def drop_view(self, name: str) -> Self:
        """Forget a view."""
        if name not in self._views:
            raise ValueError(f"no view {name!r}; the views are {list(self._views)}")
        self._views = {k: v for k, v in self._views.items() if k != name}
        self._send_views()
        return self

    @property
    def views(self) -> dict[str, dict[str, Any]]:
        """The views kept (``save_view``, or by the reader in the browser): ``{name: view}``,
        each with the keys ``page``, ``sort``, ``descending``, ``name``, ``where``,
        ``pinned``, ``open``, ``compare`` and ``zoom`` it has."""
        return copy.deepcopy(self._views)

    def _view_now(self) -> dict[str, Any]:
        """What the plot shows now, as a view."""
        out: dict[str, Any] = dict(self.paging)
        out["open"] = self.focused
        out["compare"] = self.compared
        shown = self._view or {}
        zoom = self._start_zoom
        if zoom is None and (shown.get("x") or shown.get("y")):
            zoom = {"x": shown.get("x") or [], "y": shown.get("y") or []}
        out["zoom"] = zoom if zoom and (zoom["x"] or zoom["y"]) else None
        return out

    def _send_views(self) -> None:
        if self._widget is not None:
            self._widget.views = copy.deepcopy(self._views)
        self._sync_code()

    def _set_paging(self, **changes: Any) -> Self:
        return self._put_paging({**self.paging, **changes})

    def _put_paging(self, state: dict[str, Any]) -> Self:
        self._paging = state  # ty: ignore[invalid-assignment]
        if self._widget is not None:
            self._widget.paging = state
        self._sync_code()
        self._send_detail()  # the data of the panels around the page shown
        return self

    def _pages(self, grid: Grid) -> dict[str, Any] | None:
        """A paged wrap's page size and its panels' statistics (None: it does not page), its
        panels placed on the first page."""
        n = len(grid.panels)
        self._stats = []
        if grid.page_of is not None:
            return self._level_pages(grid)
        if grid.kind != "wrap" or self._rows == "all" or grid.placed:
            return None
        if self._rows is None and n <= AUTO_PANELS:
            return None
        cols = max(1, min(self._cols or PAGE_COLS, n))
        rows = max(1, min(self._rows if isinstance(self._rows, int) else PAGE_ROWS,
                          -(-n // cols)))  # fmt: skip
        per = rows * cols
        grid.panels = [replace(p, row=r, col=c) for i, p in enumerate(grid.panels)
                       for r, c in [place(i % per, rows, cols, grid.direction)]]  # fmt: skip
        grid.rows, grid.cols = rows, cols
        self._stats = self._panel_stats(grid)
        return {"rows": rows, "cols": cols, "stats": [s.spec() for s in self._stats]}

    def _level_pages(self, grid: Grid) -> dict[str, Any]:
        """Pages of page columns: a grid's every cell on each (its rows and columns), or a
        wrap of each level's panels, as many rows as the largest needs (or ``rows``: more
        pages for a level with more panels)."""
        assert grid.page_of is not None
        levels = {"groups": grid.page_of.tolist(), "levels": grid.pages,
                  "title": " · ".join(self._label(c) for c in self._page)}  # fmt: skip
        if grid.kind == "grid" or grid.placed:  # every cell in its place on each page
            return {"rows": grid.rows, "cols": grid.cols, "stats": [], "grid": True, **levels}
        most = int(np.bincount(grid.page_of).max(initial=1))
        if isinstance(self._rows, int):
            cols = max(1, min(self._cols or PAGE_COLS, most))
            rows = max(1, min(self._rows, -(-most // cols)))
        else:
            cols, rows = grid.cols, grid.rows
        per = rows * cols
        placed = []
        at = 0
        for k, p in enumerate(grid.panels):
            if k and grid.page_of[k] != grid.page_of[k - 1]:
                at = 0  # a level's first panel
            r, c = place(at % per, rows, cols, grid.direction)
            placed.append(replace(p, row=r, col=c))
            at += 1
        grid.panels = placed
        grid.rows, grid.cols = rows, cols
        self._stats = self._panel_stats(grid)
        return {"rows": rows, "cols": cols, "stats": [s.spec() for s in self._stats], **levels}

    def _panel_stats(self, grid: Grid) -> list[Stat]:
        """The built-in statistics, of the first layer drawing numbers from rows (its y, or
        its x), and those given with ``panel_stats``, which replace any of the same name."""
        n = len(grid.panels)
        stats: list[Stat] = []
        for layer in self._layers:
            if layer.mark == "rule" or layer.facet == "exclude":
                continue
            table = self._table(layer)
            if self._on_page(layer):  # from the database: its rows are read a page at a time
                assert self._data is not None
                found_stats = self._page_stats(self._data, grid, layer)
                if found_stats is None:
                    continue
                stats = found_stats
                break
            if not grid.whole(table):  # (rows of every panel, or of several)
                continue
            panel_of = grid.assign(table)
            assert panel_of is not None
            numeric = [a for a in (layer.y, layer.x)
                       if a is not None and table.column(a).kind == "number"]  # fmt: skip
            if not numeric:
                continue
            name = numeric[0]
            x_name = None
            if name == layer.y and layer.x is not None and table.kind(layer.x) != "category":
                x_name = layer.x
            values = table.column(name).values
            x = None if x_name is None else table.column(x_name).values
            found = panel_summaries(table, grid.columns, name, x_name)
            if found is None:
                stats = builtin_stats(n, panel_of, values, name, x)
            else:  # the database's medians; the trend from the rows, without sorting them
                trend = None if x is None else trends(n, panel_of, values, x)
                stats = queried_stats(n, grid.assign, found, name, trend)
            break
        if self._given_stats is not None:
            where = grid.assign(self._given_stats)
            assert where is not None  # it has the facet columns
            given = given_stats(self._given_stats, where, n, (*grid.columns, *self._ranges))
            names = {s.name for s in given}
            stats = [s for s in stats if s.name not in names] + given
        return [replace(s, label=stat_label(s.name, self._label)) for s in stats]

    def _with_differences(self, stats: list[Stat], grid: Grid) -> list[Stat]:
        """The statistics with those of the panels' differences, of the first layer that has
        one (``compare(show="difference")``); ``panel_stats``' of the same name stay."""
        minus = self._minus
        if minus is None:
            return stats
        for d in self._drawn:
            name = d.layer.color if minus.axis == "color" else \
                d.layer.x if minus.axis == "x" else d.layer.y  # fmt: skip
            if d.layer.mark == "rule" or name is None or name not in minus.names:
                continue
            panel = grid.assign(d.table) if d.part is None else \
                d.table.column(PANEL).values.astype(np.int64)  # fmt: skip
            if panel is None:
                continue
            have = {s.name for s in stats}
            found = difference_stats(minus, len(grid.panels), panel, d.table.column(name).values)
            return stats + [s for s in found if s.name not in have]
        return stats

    def _forget_differences(self, was: Reference | None) -> None:
        """Drop a sort and filters by the panels' differences, when they are shown no longer;
        in another unit (percent or not), the filters."""
        now, before = how_shown(self.compared), how_shown(was)
        given = self._given_stats.names if self._given_stats is not None else ()
        names = {SIZE, SIGNED}.difference(given)
        if before in ("marks", now):
            return
        paging = self.paging
        where = {k: v for k, v in (paging.get("where") or {}).items() if k not in names}
        sort = None if now == "marks" and paging.get("sort") in names else paging.get("sort")
        if sort != paging.get("sort") or where != (paging.get("where") or {}):
            self._set_paging(sort=sort, where=where, page=0)

    def _page_stats(self, whole: Table, grid: Grid, layer: Layer) -> list[Stat] | None:
        """``load="pages"``: the built-in statistics of a layer, from the database (None:
        it draws no numbers)."""
        numeric = [a for a in (layer.y, layer.x) if a is not None and whole.kind(a) == "number"]
        if not numeric:
            return None
        name = numeric[0]
        x_name = None
        if name == layer.y and layer.x is not None and whole.kind(layer.x) != "category":
            x_name = layer.x
        keys = grid.columns
        found = whole.memo(("summaries", keys, name, x_name),
                           lambda: panel_summaries(whole, keys, name, x_name))  # fmt: skip
        if found is None:
            raise ValueError(
                "load='pages': the database could not compute the panels' statistics (the "
                f"mean, median, min, max and sd of {name!r}); use load='all'"
            )
        n = len(grid.panels)
        trend = None
        if x_name is not None:
            x = x_name  # (for the query's closure: a str)
            given = whole.memo(("trends", keys, name, x),
                               lambda: panel_trends(whole, keys, name, x))  # fmt: skip
            if given is not None:  # (a backend that can't: no trend)
                trend = np.full(n, np.nan)
                at = grid.assign(given)
                assert at is not None
                ok = at >= 0
                trend[at[ok]] = given.column("trend").values[ok]
        return queried_stats(n, grid.assign, found, name, trend)

    # ---- selecting ----------------------------------------------------------------------

    def select(self, x: Any = None, y: Any = None, *, lasso: Any = None, at: Any = None,
               color: Any = None, panel: Any = None) -> Self:  # fmt: skip
        """Select the marks in a range of x, of y or of both, as a brush drawn in the
        browser does: in every panel, or in ``panel`` alone (a name from ``panels()``, or a
        tuple of its levels); with ``link``, also every row sharing a key with them, in all
        panels. ``lasso``: the marks inside a polygon, its corners ``[(x, y), ...]``, as the
        lasso draws it. ``at``: the marks at these points ``[(x, y), ...]``, as clicking
        them does (in ``panel``, or in every panel). ``color``: only the marks of these
        colours, as clicking legend entries does (a number colour: a range of it, ``(low,
        high)``, as dragging on its legend does; an end None: no end). ``select()`` clears the
        selection.

        With ``combine="all"``, a selection in a panel (or in all of them) joins those in
        others, and what is in all is selected; ``select(panel=...)`` alone clears that
        panel's, and ``color`` narrows them all.

        ```python
        t.select(x=("2026-03-05", "2026-03-08"))   # a time axis: dates, datetimes
        t.select(x=(2, 4), y=(60, 80))             # numbers
        t.select(x=["Europe", "Asia"])             # a category axis: its categories
        t.select(x=(0, 3), panel="1955")           # with link="country": follow them
        t.select(lasso=[(1, 40), (7, 40), (4, 80)])  # inside a triangle
        t.select(at=[(2.1, 75.3)], panel="1955")   # the mark there
        t.select(color=["Asia", "Africa"])         # a colour column's categories
        t.select(color=(1e6, 5e7))                 # a number colour: a range
        ```
        """
        self._scene()
        brush: Brush | None = None
        if lasso is not None and (x is not None or y is not None or at is not None):
            raise ValueError("select(lasso=...): not with x=, y= or at=")
        if at is not None and (x is not None or y is not None):
            raise ValueError("select(at=...): not with x= or y=")
        index = None
        if panel is not None:
            keys = panel if isinstance(panel, tuple) else (panel,)
            name = " · ".join(str(k) for k in keys)
            names = self.panels()
            if name not in names:
                raise ValueError(f"no panel {name!r}; the panels are {names[:8]}")
            index = names.index(name)
        if any(v is not None for v in (x, y, lasso, at, color)):
            brush = {"x": self._range_in("x", x), "y": self._range_in("y", y), "panel": None}
            if color is not None:
                brush["legend"] = self._legend_in(color)
            if lasso is not None:
                corners = [self._corner(c, "lasso") for c in lasso]
                if len(corners) < 3:
                    raise ValueError("select(lasso=...): a polygon has three corners or more")
                xs, ys = zip(*corners, strict=True)
                brush.update(lasso=[list(c) for c in corners], x=[min(xs), max(xs)],
                             y=[min(ys), max(ys)])  # fmt: skip
            if at is not None:
                points = [self._corner(c, "at") for c in at]
                if not points:
                    raise ValueError("select(at=...): give a point or more")
                brush["at"] = [[px, py, index] for px, py in points]
                brush["near"] = self._near()
            else:
                brush["panel"] = index
        if self._combine is not None and (brush is not None or panel is not None):
            brush = self._joined_brush(brush, index)
        self._set_selection(brush)
        return self

    def _joined_brush(self, brush: Brush | None, panel: int | None) -> Brush | None:
        """``combine="all"``: the selection with this brush in its panel (None: none there)."""
        now = self._current_selection()
        if brush is None:
            return with_part(now, None, panel)
        if not (brush.get("x") or brush.get("y") or brush.get("at")):  # colours: of them all
            return brush if now is None else {**now, "legend": brush["legend"]}
        if now is not None and "legend" not in brush:
            brush = {**brush, "legend": now.get("legend")}
        return with_part(now, brush, panel)

    def _combined_by(self, value: Any) -> Literal["all"] | None:
        value = combine_of(value, "panel")
        if value is not None and not self._link:
            raise ValueError(
                'combine="all" needs link=: the column(s) that say what is the same thing in '
                "two panels (a row is in one panel only)"
            )
        return value

    @property
    def combine(self) -> Literal["all"] | None:
        """With ``link=``, what selections in several panels do: ``"all"`` (what is in all of
        them) or None (a new one replaces the last). Set it to switch, as the button in the
        header does; from ``"all"`` to None, the selection made last stays."""
        return self._combine

    @combine.setter
    def combine(self, value: Literal["all"] | None) -> None:
        self._combine = self._combined_by(value)
        if self._widget is not None:
            self._widget.combine = self._combine
        self._combine_changed()

    def _combine_changed(self) -> None:
        """The switch turned (here or in the browser)."""
        brush = self._current_selection()
        if self._combine is None and brush is not None and brush.get("and"):
            self._set_selection(brush_parts(brush)[-1])
        self._sync_code()

    def _corner(self, point: Any, what: str) -> tuple[float, float]:
        """A point ``(x, y)`` from Python in axis units relative to the origins (a category
        axis: a category, or a position, 0 the first)."""
        if isinstance(point, str) or not isinstance(point, Sequence) or len(point) != 2:
            raise ValueError(f"select({what}=...): each point is (x, y); got {point!r}")
        out = []
        for axis, v in zip(("x", "y"), point, strict=True):
            kind, levels, origin = self._axes[axis]
            number = isinstance(v, int | float | np.number) and not isinstance(v, bool)
            out.append(float(v) if kind == "band" and number else
                       _scalar(v, kind, levels) - origin)  # fmt: skip
        return out[0], out[1]

    def _near(self) -> list[float]:
        """How far from a point given to ``select(at=...)`` a mark may be: a hundred-
        thousandth of each axis (the browser's marks are 32-bit floats)."""
        spec, _ = self._scene()
        out = []
        for axis in ("x", "y"):
            spans = [abs(p[axis][1] - p[axis][0]) for p in spec["panels"]] or [1.0]
            out.append(max(spans) * 1e-5)
        return out

    @property
    def selection(self) -> Any:
        """The selection (made here or in the browser): ``{"x": ..., "y": ..., "color": ...,
        "panel": ...}``, each axis a ``(low, high)`` range (times as ``datetime64``; a
        category axis: the categories in it) or None for any, the colours chosen in the
        legend (a list of categories; a number colour: a ``(low, high)`` range, an end
        infinite when it takes in all beyond ``colormap(limits=)``) or None for
        any, and the panel it was drawn in (a linked plot) or None for all; None when
        nothing is selected. With ``combine="all"``: a list of them, one per panel selected
        in, the one made last at the end."""
        brush = self._current_selection()
        if brush is None:
            return None
        self._scene()
        if self._combine is not None:
            return [self._selection_out(part) for part in brush_parts(brush)]
        return self._selection_out(brush)

    def _selection_out(self, brush: Brush) -> dict[str, Any]:
        """A brush as ``selection`` says it: in the data's values."""
        out = {axis: range_out(brush.get(axis), *self._axes[axis]) for axis in ("x", "y")}
        legend = self._legend_out(brush)
        out["color"] = None if legend is None else legend[1]
        panel = brush.get("panel")
        out["panel"] = None if panel is None else self.panels()[int(panel)]
        names = self.panels()

        def point(c: Sequence[float]) -> tuple[Any, Any]:
            x, y = (value_out(v, *self._axes[axis]) for axis, v in zip("xy", c[:2], strict=True))
            return x, y

        if brush.get("lasso"):
            out["lasso"] = [point(c) for c in brush["lasso"]]
        if brush.get("at"):
            out["at"] = [(*point(c), None if c[2] is None else names[int(c[2])])
                         for c in brush["at"]]  # fmt: skip
        return out

    def selected(self, layer: str | int | None = None) -> Any:
        """The selected rows of a layer's data (default: the first layer), as the same kind
        of table (Polars, pandas, PyArrow, ...); none selected: no rows. In a linked plot
        (``anytrellis.link``) without a brush of its own: the rows another plot selects; with
        ``link(combine="all")``, the rows in every plot's selection."""
        self._scene()
        user = self._user_layer(layer)
        if self._on_page(user):
            return self._selected_rows_query(user)
        return self._table(user).take(np.flatnonzero(self._selected_mask(user)))

    def _selected_mask(self, user: Layer) -> np.ndarray:
        """The rows of a layer's data selected: by its brush, and in the link's other plots."""
        own = self._current_selection() is not None
        linked = None if self._highlight is None else self._highlight.get(id(user))
        if not isinstance(linked, np.ndarray):  # (its data isn't linked)
            linked = None
        if own:
            mask = self._source_mask(user)
            return mask if linked is None else mask & linked
        return np.zeros(self._table(user).n, dtype=bool) if linked is None else linked

    def _selected_rows_query(self, user: Layer) -> Any:
        """``load="pages"``: the rows selected, by its brush and in the link's other plots, as
        a query of the database: not yet read."""
        import narwhals as nw

        own = self._current_selection() is not None
        if self._linked_keys is None:
            return self._own_query(user)
        assert self._data is not None
        on, keys = self._linked_keys  # the keys the others select
        rows = nw.from_native(self._own_query(user)).lazy() if own else self._data.lazy
        picked = rows.filter(combos(self._data, on, keys))
        return nw.to_native(picked if own else self._data.given(picked))

    def _own_query(self, user: Layer) -> Any:
        """``load="pages"``: the rows the plot's own brush selects, as a query."""
        return self._summary_query(user) if user.mark in SUMMARIES else self._selected_query(user)

    def _selected_query(self, user: Layer) -> Any:
        """``load="pages"``: the rows of the plot's data the brush selects, in every panel
        (not only those read), as a query of the database: not yet read."""
        import narwhals as nw

        whole = self._data
        assert whole is not None
        brush = self._current_selection()
        parts = [None] if brush is None else brush_parts(brush)
        wheres = [self._brush_expr(user, part) for part in parts]
        if not self._link or brush is None:
            return nw.to_native(whole.given(whole.lazy.filter(wheres[0])))
        # link=: the rows sharing a key with those selected, here or in a layer's own data
        rows = []
        for part, where in zip(parts, wheres, strict=True):
            own = self._own_keys(part)
            rows.append(whole.lazy.filter(where | combos(whole, self._link, own) if own
                                          else where))  # fmt: skip
        return nw.to_native(whole.given(linked(whole, rows, self._link)))

    def _brush_expr(self, user: Layer, brush: Brush | None) -> Any:
        """``load="pages"``: the rows of the plot's data whose marks meet one brush, as a
        query's condition (without ``link=``'s)."""
        import narwhals as nw

        whole = self._data
        assert whole is not None
        pin = pinned(user)  # a rug: its values' axis alone
        # the ends of each row's mark: a segment's two, else one (a rug's: of one axis)
        ends = [(None if pin == "x" else user.x, None if pin == "y" else user.y)]
        if user.mark == "segment":
            ends.append((user.x2 or user.x, user.y2 or user.y))
        named = [n for end in ends for n in end if n is not None]
        if brush is None or (pin and brush.get("at")):  # (a rug is not clicked)
            return never(named[0])
        where = drawn(whole, named[0])
        for end in ends:
            for axis, name in zip(("x", "y"), end, strict=True):
                if name is None:
                    continue
                kind = self._axes[axis][0]
                scale = kind if kind in TRANSFORMS else ""
                domain = on_scale_expr(scale, nw.col(name)) if scale else None
                where = where & drawn(whole, name)
                if domain is not None:  # values off the scale (0 on a log axis): not drawn
                    where = where & domain

        def box(end: tuple[str | None, str | None], xr: tuple[float, float] | None,
                yr: tuple[float, float] | None, bands: bool = False) -> Any:  # fmt: skip
            """The rows whose end is in the ranges (absolute; None: any): on a category
            axis, the categories whose centre is in them (``bands``: whose band meets
            them, as a click on a jittered point does)."""
            here = always(named[0])
            for axis, name, r in (("x", end[0], xr), ("y", end[1], yr)):
                if name is None or r is None:
                    continue
                kind, levels, _ = self._axes[axis]
                scale = kind if kind in TRANSFORMS else ""
                lo, hi = sorted(r)
                if kind == "band":
                    pad = 0.5 if bands else 0.0
                    chosen = [lv for i, lv in enumerate(levels or [])
                              if lo <= i + pad and i - pad <= hi]  # fmt: skip
                    here = here & among_labels(whole, name, chosen)
                else:
                    here = here & within(whole, name, lo, hi, kind, scale=scale)
            return here

        lasso, at, near = self._shapes(brush)
        inside = None  # any end in the brush (a segment's start or its end)
        if at is not None:  # the marks clicked: each within near of a point, in its panel
            for px, py, p in at:
                xr, yr = (px - near[0], px + near[0]), (py - near[1], py + near[1])
                here = None
                for end in ends:
                    one = box(end, xr, yr, bands=True)
                    here = one if here is None else here | one
                assert here is not None
                if p is not None:
                    here = here & self._panels_filter(self._grid, [p])
                inside = here if inside is None else inside | here
        else:
            xr = self._absolute("x", brush.get("x"))
            yr = self._absolute("y", brush.get("y"))
            for end in ends:
                here = box(end, xr, yr)
                if lasso is not None and end[0] is not None and end[1] is not None:
                    here = here & self._lasso_expr(end[0], end[1], lasso, xr, yr)
                inside = here if inside is None else inside | here
        assert inside is not None
        where = where & inside
        if brush.get("panel") is not None and at is None:
            where = where & self._panels_filter(self._grid, [int(brush["panel"])])
        legend = self._legend_out(brush)
        if legend is not None:  # only the chosen colours (another column's: none)
            name, chosen = legend
            want = "number" if isinstance(chosen, tuple) else "category"
            if user.color != name or name not in whole or whole.named_kind(name) != want:
                where = never(named[0])
            elif isinstance(chosen, tuple):
                # no high end: still not NaN, which databases order above every number
                high = min(chosen[1], float(np.finfo(np.float64).max))
                where = where & within(whole, name, chosen[0], high, "number",
                                       open_hi=self._legend_short(brush))  # fmt: skip
            else:
                where = where & among_labels(whole, name, chosen)
        return where

    def _lasso_expr(self, xn: str, yn: str, poly: np.ndarray, xr: tuple[float, float] | None,
                    yr: tuple[float, float] | None) -> Any:  # fmt: skip
        """``load="pages"``: the rows whose (``xn``, ``yn``) is inside the lasso (absolute
        axis units), as a query's condition: a category axis by each category's position
        (those in the lasso's extent ``xr``, ``yr``)."""
        import narwhals as nw

        from anytrellis.summaries import _value_expr

        whole = self._data
        assert whole is not None
        sides = []
        for axis, name, r in (("x", xn, xr), ("y", yn, yr)):
            kind, levels, _ = self._axes[axis]
            if kind == "band":
                lo, hi = sorted(r) if r is not None else (-np.inf, np.inf)
                sides.append([(i, among_labels(whole, name, [lv]))
                              for i, lv in enumerate(levels or []) if lo <= i <= hi])  # fmt: skip
            else:
                scale = kind if kind in TRANSFORMS else ""
                sides.append(_value_expr(whole, name, scale))
        bx, by = sides
        if isinstance(bx, list) and isinstance(by, list):  # two category axes: each cell

            def inside(i: int, j: int) -> bool:
                return bool(in_polygon(np.array([i], float), np.array([j], float), poly)[0])

            cells = [cx & cy for i, cx in bx for j, cy in by if inside(i, j)]
            out = nw.lit(value=False)
            for cell in cells:
                out = out | cell
            return out
        if isinstance(bx, list):
            out = nw.lit(value=False)
            for i, cond in bx:
                out = out | (cond & in_polygon_expr(float(i), by, poly))
            return out
        if isinstance(by, list):
            out = nw.lit(value=False)
            for j, cond in by:
                out = out | (cond & in_polygon_expr(bx, float(j), poly))
            return out
        return in_polygon_expr(bx, by, poly)

    def _own_keys(self, brush: Brush | None) -> list[tuple[Any, ...]]:
        """``load="pages"``, ``link=``: the keys of the rows a brush selects in the layers
        with data of their own (in memory)."""
        out: dict[tuple[Any, ...], None] = {}
        for d, (lay, table, geom) in zip(self._drawn, self._geometry, strict=True):
            if geom is None or d.part is not None or self._on_page(d.user):
                continue
            if not all(name in table for name in self._link):
                continue
            hit = np.flatnonzero(self._row_mask(lay, table, geom, brush))
            if len(hit):
                values = [np.asarray(table.values(name), dtype=object)[hit] for name in self._link]
                out.update(dict.fromkeys(zip(*values, strict=True)))
        return list(out)

    def _summary_query(self, user: Layer) -> Any:
        """``load="pages"``: the rows of the plot's data that the summaries a brush selects
        stand for (a histogram's bins, a box's groups, a curve's pieces), in every panel, as
        a query of the database: not yet read."""
        import narwhals as nw

        whole = self._data
        assert whole is not None
        wheres = []
        if self._current_selection() is not None:
            for d, (lay, table, geom) in zip(self._drawn, self._geometry, strict=True):
                if d.user is not user or d.part is None or d.part.where is None:
                    continue
                assert geom is not None
                hit = np.flatnonzero(self._row_mask(lay, table, geom))
                if len(hit):
                    wheres.append(d.part.where.take(hit))
        grid = self._grid
        cond = summaries_selected(whole, wheres, lambda ps: self._panels_filter(grid, ps))
        return nw.to_native(whole.given(whole.lazy.filter(cond)))

    def _source_mask(self, user: Layer) -> np.ndarray:
        """The rows of a layer's data its brush selects."""
        entries = [i for i, d in enumerate(self._drawn) if d.user is user]
        if not entries:  # a layer without a difference (compare(show=)): not drawn
            return np.zeros(self._table(user).n, dtype=bool)
        if self._drawn[entries[0]].part is None:
            lay, table, geom = self._geometry[entries[0]]
            assert geom is not None
            return self._row_mask(lay, table, geom)
        # a summary: the rows its selected bins, boxes or curve pieces stand for
        mask = np.zeros(self._table(user).n, dtype=bool)
        for i in entries:
            lay, table, geom = self._geometry[i]
            part = self._drawn[i].part
            assert geom is not None
            assert part is not None
            mask[part.members.of(self._row_mask(lay, table, geom))] = True
        return mask

    def _mark_layers(self) -> list[Layer]:
        """The layers with rows (not rules), as given."""
        return [lr for lr in self._layers if lr.mark != "rule"]

    def _selected_masks(self) -> list[tuple[Table, np.ndarray]]:
        """Each layer's data and the rows of it the brush selects (context layers: none;
        ``load="pages"``, the plot's data: see ``_selected_queries``)."""
        self._scene()
        return [(self._table(lr), self._source_mask(lr)) for lr in self._mark_layers()
                if lr.facet != "exclude" and not self._on_page(lr)]  # fmt: skip

    def _selected_queries(self) -> list[tuple[Table, Any]]:
        """``load="pages"``: the plot's data and the rows the brush selects of it, as a
        query, per layer drawing it."""
        self._scene()
        assert self._data is not None or not any(map(self._on_page, self._layers))
        return [(self._data, self._own_query(lr)) for lr in self._mark_layers()
                if self._on_page(lr) and self._data is not None]  # fmt: skip

    def _linked_summary(self, layer: Layer, on: tuple[str, ...],
                        keys: list[tuple[Any, ...]]) -> dict[int, np.ndarray] | None:  # fmt: skip
        """``load="pages"``: how many rows of the keys another plot of the link selects each
        of a summary's rows stands for, per part, counted by the database (None: the data
        has no ``on`` columns)."""
        import narwhals as nw

        whole = self._data
        assert whole is not None
        if not all(name in whole for name in on):
            return None
        self._scene()
        parts = [(d.part, d.part.where) for d in self._drawn if d.user is layer
                 and d.part is not None and d.part.where is not None]  # fmt: skip
        if not keys:
            return {id(part): np.zeros(len(where.panel), dtype=np.int64)
                    for part, where in parts}  # fmt: skip
        asked = (on, tuple(keys), tuple(id(part) for part, _ in parts))
        last = self._linked_counts.get(id(layer))
        if last is not None and last[0] == asked:  # the same keys (a page turned)
            return last[1]
        keep = combos(whole, on, keys)
        out: dict[int, np.ndarray] = {}
        rows: tuple[Table, np.ndarray] | None = None
        for part, where in parts:
            found = linked_counts(part, whole, self._grid, keep)
            if found is None:  # the backend can't count them: the rows of the keys, read
                if rows is None:
                    names = tuple(n for n in dict.fromkeys([*self._grid.columns,
                                                            *_layer_columns(layer)])
                                  if n is not None and n in whole)  # fmt: skip
                    read = Table(nw.to_native(whole.lazy.filter(keep).select(*names).collect()))
                    read.whole = whole
                    panel_of = self._grid.assign(read) if read.n else np.zeros(0, dtype=np.int64)
                    assert panel_of is not None
                    rows = (read, panel_of)
                found = counts_of_rows(where, *rows)
            out[id(part)] = found
        self._linked_counts[id(layer)] = (asked, out)
        return out

    def _kept_geometry(self, layer: Layer, read: _Read, made_for: Any) -> _Kept | None:
        """``load="pages"``, a page turned: the layer's geometry made last, if made of the
        rows kept now and for the same scales (None: made again, whole)."""
        last = self._made.get(id(layer))
        if last is None or read.moved is None:
            return None
        table, geom, was_for = last
        before, now = read.moved
        if table is not before or was_for != made_for:
            return None
        return _Kept(geom, now, int((now >= 0).sum()))

    def _read_link_columns(self) -> None:
        """``load="pages"``: linked by the values of columns not read with the pages (it was
        drawn before): read the pages' rows again, with them (the database's summaries
        kept)."""
        if self._load != "pages" or self._scene_cache is None:
            return
        names = self._page_names()
        if all(name in table for table in self._page_tables.values() for name in names):
            return
        self._scene_cache = None
        if self._widget is not None:
            spec, _ = self._scene()
            self._widget._spec = spec

    def _row_mask(self, layer: Layer, table: Table, geom: Geometry,
                  brush: Brush | None = None) -> np.ndarray:  # fmt: skip
        """The rows of a drawn layer's table that ``brush`` selects (default: the plot's):
        with ``link=``, every row sharing a key with them. Several combined: those in all."""
        brush = brush or self._current_selection()
        if brush is None:
            return np.zeros(table.n, dtype=bool)
        if brush.get("and"):
            return np.logical_and.reduce([self._row_mask(layer, table, geom, part)
                                          for part in brush_parts(brush)])  # fmt: skip
        x = self._absolute("x", brush.get("x"))
        y = self._absolute("y", brush.get("y"))
        panel = None if brush.get("panel") is None else int(brush["panel"])
        legend, short = self._legend_out(brush), self._legend_short(brush)
        lasso, at, near = self._shapes(brush)

        def hit(lay: Layer, tb: Table, gm: Geometry) -> np.ndarray:
            pin = pinned(lay)  # a rug: its values' axis only (by a lasso's extent; not clicked)
            if pin and at is not None:
                return np.zeros(tb.n, dtype=bool)
            mask = row_mask(lay.mark, gm, tb.n, None if pin == "x" else x,
                            None if pin == "y" else y, panel, None if pin else lasso, at,
                            near)  # fmt: skip
            if legend is not None:  # only the chosen colours (another column's: none)
                name, chosen = legend
                want = "number" if isinstance(chosen, tuple) else "category"
                if lay.color != name or name not in tb or tb.named(name).kind != want:
                    return np.zeros(tb.n, dtype=bool)
                values = tb.named(name).values
                if isinstance(chosen, tuple):
                    with np.errstate(invalid="ignore"):
                        mask &= values >= chosen[0]
                        mask &= (values < chosen[1]) if short else (values <= chosen[1])
                else:
                    mask &= np.isin(values, chosen)
            return mask

        mask = hit(layer, table, geom)
        keys = self._keys.get(id(layer))
        if keys is None:
            return mask
        # the keys selected in any linked layer
        chosen: list[np.ndarray] = []
        for other, other_table, other_geom in self._geometry:
            other_keys = self._keys.get(id(other))
            if other_geom is None or other_keys is None or other.facet == "exclude":
                continue
            m = mask if other is layer else hit(other, other_table, other_geom)
            chosen.append(other_keys[m])
        return grow(mask, keys, np.unique(np.concatenate(chosen)) if chosen else np.array([]))

    def _user_layer(self, layer: str | int | None) -> Layer:
        """A layer with rows, by name, by index in the spec's layers, or the first."""
        marks = [lr for lr in self._layers if lr.mark != "rule"]
        if not marks:
            raise ValueError("this plot has no layers with marks")
        if layer is None:
            plain = [lr for lr in marks if lr.facet != "exclude"]
            return (plain or marks)[0]
        if isinstance(layer, int):
            drawn = self._drawn[layer]
            if drawn.layer.mark == "rule":
                raise ValueError(f"layer {layer} is a rule: it has no rows to select")
            return drawn.user
        for lr in marks:
            if lr.name == layer:
                return lr
        raise ValueError(f"no layer {layer!r}; the layers are {[lr.name for lr in marks]}")

    def _legend_in(self, color: Any) -> dict[str, Any] | None:
        """``select(color=...)``: the category legend with these levels, and their indices;
        a ``(low, high)`` of numbers (an end None or infinite: none): the number legend, and
        the range."""
        if color is None:
            return None
        legends = self._scene()[0]["legends"]
        if (
            isinstance(color, tuple)
            and len(color) == 2
            and all(v is None or (isinstance(v, int | float) and not isinstance(v, bool))
                    for v in color)
            and color != (None, None)
        ):  # fmt: skip
            for index, lg in enumerate(legends):  # fmt: skip
                if lg["kind"] in ("number", "bins"):
                    ends = [v if np.isfinite(v) else None for v in legend_range(color)]
                    return {"index": index, "levels": [], "range": ends}
            raise ValueError("select(color=(low, high)) needs a number colour column (a "
                             "gradient legend)")  # fmt: skip
        wanted = [str(c) for c in ([color] if isinstance(color, str | bool) else list(color))]
        for index, lg in enumerate(legends):
            labels = lg.get("labels") or []
            if lg["kind"] == "category" and all(w in labels for w in wanted):
                return {"index": index, "levels": sorted({labels.index(w) for w in wanted})}
        known = {lg.get("name", lg["title"]): lg.get("labels") for lg in legends
                 if lg["kind"] == "category"}  # fmt: skip
        if not known:
            raise ValueError("select(color=...) needs a category colour column (a legend)")
        raise ValueError(f"no colour legend has all of {wanted}; the legends are {known}")

    def _legend_short(self, brush: Brush) -> bool:
        """Whether the brush's legend range stops short of its high end (``ends_before``)."""
        legend = brush.get("legend")
        legends = self._scene()[0]["legends"]
        return bool(legend and legend.get("range") and legend["index"] < len(legends)
                    and ends_before(legends[legend["index"]], legend["range"]))  # fmt: skip

    def _legend_out(self, brush: Brush) -> tuple[str, list[str] | tuple[float, float]] | None:
        """The brush's chosen legend entries: the colour column and its categories, or (a
        number colour) the range of it."""
        legend = brush.get("legend")
        if not legend:
            return None
        legends = self._scene()[0]["legends"]
        index = int(legend.get("index", -1))
        if not 0 <= index < len(legends):
            return None
        name = legends[index].get("name", legends[index]["title"])
        if legend.get("range") and legends[index]["kind"] in ("number", "bins"):
            return name, legend_range(legend["range"])
        if not legend.get("levels") or legends[index]["kind"] != "category":
            return None
        labels = legends[index]["labels"]
        chosen = [labels[i] for i in legend["levels"] if 0 <= i < len(labels)]
        return name, chosen

    def _range_in(self, axis: str, value: Any) -> list[float] | None:
        kind, levels, origin = self._axes[axis]
        return range_in(value, kind, levels, origin, _scalar)

    def _shapes(self, brush: Brush) -> tuple[np.ndarray | None,
                                             list[tuple[float, float, int | None]] | None,
                                             tuple[float, float]]:  # fmt: skip
        """A brush's lasso (its corners) and the points clicked, in absolute axis units, and
        how far from those a mark may be."""
        ox, oy = self._axes["x"][2], self._axes["y"][2]
        lasso = None
        if brush.get("lasso"):
            lasso = np.array([[float(a) + ox, float(b) + oy] for a, b in brush["lasso"]])
        at = None
        if brush.get("at"):
            at = [(float(c[0]) + ox, float(c[1]) + oy, None if c[2] is None else int(c[2]))
                  for c in brush["at"]]  # fmt: skip
        near = brush.get("near") or (0.0, 0.0)
        return lasso, at, (abs(float(near[0])), abs(float(near[1])))

    def _absolute(self, axis: str, r: list[float] | None) -> tuple[float, float] | None:
        if r is None:
            return None
        origin = self._axes[axis][2]
        return (float(r[0]) + origin, float(r[1]) + origin)

    def _current_selection(self) -> Brush | None:
        if self._widget is not None:
            return self._widget.selection or None
        return self._selection

    def _set_selection(self, brush: Brush | None) -> None:
        self._selection = brush
        if self._widget is not None:
            self._widget.selection = brush  # ty: ignore[invalid-assignment]  # allow_none
        else:
            self._selection_changed()  # with a widget: when its trait changes

    def _link_noun(self) -> str:
        """What ``link=`` follows, in words."""
        return values_of(self._link)

    def _selection_changed(self) -> None:
        """The brush changed (here or in the browser): a link shows it in its other plots."""
        brush = self._current_selection()
        if self._link and brush is not None and self._window is not None \
                and not self._brushed_panels(brush) <= set(self._window):  # fmt: skip
            self._send_detail()  # a panel of another page: its keys select the marks here
        if self._link_group is not None:
            self._link_group._changed(self)

    def _clear_link(self) -> None:
        """The browser clears the link: every plot's selection goes."""
        if self._link_group is not None:
            self._link_group.clear()

    def _set_highlight(self, masks: Masks | None) -> None:
        if masks is None and self._highlight is None:
            return
        self._highlight = masks
        self._send_highlight()

    def _send_shown(self) -> None:
        """A view started, from the spec: the layers shown otherwise now (another page, a
        panel opened, pinned or compared from another, more detail), as a ``detail``
        message. A page turned before the plot was first shown reaches it so."""
        if self._widget is None or self._scene_cache is None:
            return
        spec, _ = self._scene()
        layers = [{"index": i, "of": base["coords"]["id"], "layer": shown}
                  for i, (base, shown) in enumerate(zip(spec["layers"], self._shown_layers,
                                                        strict=True))
                  if shown is not base and base.get("coords")]  # fmt: skip
        if layers:
            self._widget.send({"type": "detail", "layers": layers})

    def _send_highlight(self) -> None:
        """Tell the browser which marks the link highlights (it asks when it starts)."""
        if self._widget is None:
            return
        entries: list[tuple[Layer, Any, Any]] = []
        if self._highlight is not None:
            entries = self._highlight_entries()
        message, buffers = highlight_message(entries, self._highlight)
        if message.get("layers"):  # as sent: the browser leaves a mask for other data alone
            for entry, of in zip(message["layers"], self._shown_ids(), strict=True):
                if entry is not None:
                    entry["of"] = of
        self._widget.send(message, buffers=buffers)

    def _combine_link(self, combine: Any) -> None:
        """The header's button: the link's selections combined, or the newest alone."""
        if self._link_group is not None:
            self._link_group.combine = combine

    def _linked_state(self) -> dict[str, Any] | None:
        """What the header says of the link (``Link._state``), or None: not linked."""
        return None if self._link_group is None else self._link_group._state(self)

    def _show_linked(self) -> None:
        if self._widget is not None:
            self._widget._linked = self._linked_state()  # ty: ignore[invalid-assignment]

    # ---- showing ------------------------------------------------------------------------

    @property
    def widget(self) -> TrellisWidget:
        """The widget that shows the plot: made the first time the plot is shown or this is
        read, then the same one."""
        if self._widget is None:
            from anytrellis.widget import TrellisWidget

            spec, _ = self._scene()
            state = {"_spec": spec, "renderer": self.renderer, "open_panel": self._focus,
                     "compare_panel": self._compare, "_code": self.code(),
                     "selection": self._selection, "combine": self._combine,
                     "paging": dict(self._paging),
                     "views": copy.deepcopy(self._views),
                     "_linked": self._linked_state()}  # fmt: skip
            self._widget = TrellisWidget(self, state)
        return self._widget

    def _repr_mimebundle_(self, **kwargs: Any) -> Any:
        return self.widget._repr_mimebundle_(**kwargs)

    def __or__(self, other: Trellis | Concat) -> Concat:
        """``a | b``: the plots side by side, in one figure (``anytrellis.concat``)."""
        from anytrellis.compose import beside

        return beside(self, other)

    def __truediv__(self, other: Trellis | Concat) -> Concat:
        """``a / b``: ``a`` over ``b``, in one figure (``anytrellis.concat``)."""
        from anytrellis.compose import under

        return under(self, other)

    def _display_(self) -> Any:
        """What marimo shows: the widget."""
        import marimo as mo

        return mo.ui.anywidget(self.widget)

    def _embed_html(self, link: dict[str, Any] | None = None,
                    figure: dict[str, Any] | None = None) -> str:  # fmt: skip
        """The plot's data in a ``<div class="anytrellis-embed">``, for a page that loads
        ``standalone.js`` and ``widget.css`` once (the documentation's pages); ``link``:
        its marks' keys in a link saved with it (``Link.to_html``); ``figure``: its place
        in a figure that lines up its plots (``Concat._cell``)."""
        spec, buffers = self._full_scene()
        payload = {
            "spec": spec,
            "buffers": {k: packed(v) for k, v in buffers.data.items()},
            "renderer": self.renderer,
            "focus": self.focused,
            "compare": self.compared,
            "code": self.code() if self.controls else None,
            "selection": self._current_selection(),
            "combine": self._combine,
            "paging": self.paging,
            "views": self._views,
            "zoom": self._start_zoom,
            "table": self._table_view(),
            "link": link,
            "figure": figure,
        }
        # in an attribute: a site's instant navigation runs every <script> again, whatever its
        # type, and its search reads the text of every other element
        data = json.dumps(payload)
        for char, entity in (("&", "&amp;"), ("'", "&#39;"), ("<", "&lt;"), (">", "&gt;")):
            data = data.replace(char, entity)
        return f"<div class='anytrellis-embed' data-plot='{data}'></div>"

    def embed_html(self) -> str:
        """The plot as an HTML ``<div>`` to put in a page of your own (documentation, a
        report, a web app), on one line: its data, drawn by the code ``save_bundle`` writes,
        which the page loads once for all its plots.

        ```python
        print(plot.embed_html())    # in a code block your documentation runs
        ```

        ``to_html()`` is a whole page, with the code inside. Plots linked with ``link()``
        stay linked with ``Link.embed_html()``.
        """
        return self._embed_html()

    def to_html(self, *, title: str | None = None) -> str:
        """The plot as a standalone HTML page: data and code inside, no kernel needed."""
        return page_html(self._embed_html(), title or self.title or "anytrellis")

    def save_html(self, path: str | Path, *, title: str | None = None) -> Path:
        """Write ``to_html`` to a file; returns its path."""
        out = Path(path)
        out.write_text(self.to_html(title=title), encoding="utf-8")
        return out

    def _image_svg(self, width: float | str | None, height: float | str | None,
                   theme: str) -> tuple[str, str | None]:  # fmt: skip
        """The plot's SVG at a size in CSS pixels or a length (``"180mm"``), and the unit
        for print it was given in (None: pixels)."""
        from anytrellis.figure import figure_svg, length, note_widened

        w, w_unit = length(width, "width")
        h, h_unit = length(height, "height")
        svg = figure_svg(self, width=w, height=h, theme=theme)
        note_widened(svg, w)
        return svg, w_unit or h_unit

    def save_svg(self, path: str | Path, *, width: float | str | None = None,
                 height: float | str | None = None, theme: str = "light") -> Path:  # fmt: skip
        """Write the plot as an SVG image, drawn in Python (no browser needed: a script, a
        CI job); returns its path. It is the plot as shown: the zoom it was last shown with,
        the selection and an opened panel, every mark, axis and label a vector element.

        ```python
        t.save_svg("temperatures.svg")
        t.save_svg("slide.svg", width=1200, height=600, theme="dark")
        t.save_svg("figure-2.svg", width="180mm")  # a journal's page width
        ```

        Args:
            path: The file to write.
            width: The image's width in CSS pixels (default: the width the plot was last
                shown at, else 800), or a length for print: ``"180mm"``, ``"18cm"``,
                ``"7in"``, ``"500pt"``. A CSS pixel is 1/96 inch, so 12 px text prints at
                9 pt; a length is written as the image's printed size. An image is wider
                than this, with a warning, when its columns need more (24 px a panel).
            height: The image's height, as ``width`` (default: as the plot lays out);
                panels with an ``aspect`` keep their shape within it.
            theme: ``"light"`` or ``"dark"``.
        """
        from anytrellis.figure import print_size

        svg, unit = self._image_svg(width, height, theme)
        out = Path(path)
        out.write_text(print_size(svg, unit), encoding="utf-8")
        return out

    def save_png(self, path: str | Path, *, width: float | str | None = None,
                 height: float | str | None = None, theme: str = "light",
                 scale: float | None = None, dpi: float | None = None) -> Path:  # fmt: skip
        """Write the plot as a PNG image, drawn in Python as ``save_svg`` draws it; returns
        its path. Needs ``resvg-py``: ``pip install "anytrellis[png]"``.

        ```python
        t.save_png("temperatures.png")
        t.save_png("thumbnail.png", width=400, scale=1)
        t.save_png("figure-2.png", width="180mm", dpi=300)  # 2125 pixels wide
        ```

        Args:
            path: The file to write.
            width: As ``save_svg``'s: CSS pixels or a length (``"180mm"``).
            height: As ``save_svg``'s.
            theme: ``"light"`` or ``"dark"``.
            scale: Pixels per CSS pixel (default 2: sharp on slides and high-density
                screens).
            dpi: Pixels per inch instead (``dpi / 96`` per CSS pixel). The PNG records
                it, so a document places it at its size.
        """
        from anytrellis.figure import THEMES, png_scale, svg_to_png

        zoom = png_scale(scale, dpi)
        svg, _ = self._image_svg(width, height, theme)
        out = Path(path)
        out.write_bytes(svg_to_png(svg, zoom, THEMES[theme]["bg"]))
        return out

    def save_pdf(self, path: str | Path, *, width: float | str | None = None,
                 height: float | str | None = None, theme: str = "light",
                 pages: str | Sequence[int | str] | None = None) -> Path:  # fmt: skip
        """Write the plot as a vector PDF, drawn in Python as ``save_svg`` draws it: its
        text kept as text, its fonts embedded, a page the plot's size (a CSS pixel 0.75
        pt); returns its path. Needs ``vl-convert-python`` (and for ``pages``, ``pypdf``):
        ``pip install "anytrellis[pdf]"``.

        ```python
        t.save_pdf("figure-2.pdf", width="180mm")
        t.save_pdf("stations.pdf", pages="all")       # a paged plot: each page on one
        t.save_pdf("two-sites.pdf", pages=["Amsterdam", "Utrecht"])   # page="site"
        ```

        Args:
            path: The file to write.
            width: As ``save_svg``'s: CSS pixels or a length (``"180mm"``).
            height: As ``save_svg``'s.
            theme: ``"light"`` or ``"dark"``.
            pages: A paged plot's pages, each a page of the PDF: ``"all"`` (in the order
                shown: sorted and filtered as it is), or a list of their numbers (from 1)
                or names (``page_names``). Each is the grid of that page (not a panel
                opened), says under the title which page it is, and is a bookmark of the
                PDF. Default: the plot as shown, one page. With ``load="pages"``, the rows
                are read a page at a time.
        """
        from anytrellis.figure import figure_svg, length, note_widened, pdf_pages, svg_to_pdf

        out = Path(path)
        paged = self._scene()[0].get("pages") is not None
        if pages is None or (pages == "all" and not paged):
            svg, _ = self._image_svg(width, height, theme)
            out.write_bytes(svg_to_pdf(svg))
            return out
        if isinstance(pages, str) and pages != "all":
            raise ValueError(f"pages must be 'all' or a list of pages, got {pages!r}")
        chosen = list(range(self.pages)) if pages == "all" else \
            [self._page_index(p) for p in pages]  # fmt: skip
        if not chosen:
            raise ValueError("pages is empty: give 'all' or the pages to save")
        w, _ = length(width, "width")
        h, _ = length(height, "height")
        turner = self._alone()  # (the plot shown stays on its page)
        turner._focus = None
        drawn: list[tuple[str, bytes]] = []
        for k in chosen:
            turner._paging = {**turner._paging, "page": k}
            turner._send_detail()  # (turned: the page's rows read, with load="pages")
            label = self._page_label(k)
            svg = figure_svg(turner, width=w, height=h, theme=theme, page_label=label)
            note_widened(svg, w, stacklevel=3)
            drawn.append((label, svg_to_pdf(svg)))
        out.write_bytes(pdf_pages(drawn))
        return out

    def __repr__(self) -> str:
        parts = [f"{layer.name}: {layer.mark}" for layer in self._layers]
        facets = []
        if self._row:
            facets.append(f"row={list(self._row)}")
        if self._col:
            facets.append(f"col={list(self._col)}")
        if self._wrap:
            facets.append(f"wrap={list(self._wrap)}")
        return f"Trellis({', '.join(facets) or 'one panel'}; {', '.join(parts) or 'no layers'})"

    # ---- internals ----------------------------------------------------------------------

    def _name(self, mark: str) -> str:
        taken = {layer.name for layer in self._layers}
        n = 1
        while f"{mark}{n if n > 1 else ''}" in taken:
            n += 1
        return f"{mark}{n if n > 1 else ''}"

    def _add(self, layer: Layer) -> Self:
        if layer.name in {existing.name for existing in self._layers}:
            raise ValueError(f"a layer is already named {layer.name!r}")
        if layer.facet not in FACET_MODES:
            raise ValueError(f"facet must be one of {FACET_MODES}, got {layer.facet!r}")
        if layer.mark == "rule" and layer.data is not None:  # a line per row
            table = Table(layer.data)
            column = layer.x if layer.axis == "x" else layer.y
            assert column is not None
            table.check(column)
            self._tables[id(layer)] = table
        elif layer.mark != "rule":
            table = self._data if layer.data is None else Table(layer.data)
            if table is None:
                raise ValueError(f"{layer.mark}() needs data: give the plot or the layer a table")
            ends = _stat_columns(layer)
            for name in [layer.x, layer.y, layer.x2, layer.y2, *layer.group, *layer.tooltip,
                         *ends]:  # fmt: skip
                if name is not None:
                    table.check(name)
            if layer.color is not None and layer.color not in table and not is_color(layer.color):
                raise ValueError(f"color={layer.color!r} is neither a column nor a colour")
            self._tables[id(layer)] = table
            if self.redundant and layer.color is not None and layer.color in table:
                self._second(layer)  # shape or dash too (Channels: when it holds categories)
        if layer.data is not None:
            self._check_facet_names(layer)
        self._layers.append(layer)
        return self._changed()

    def _check_facet_names(self, layer: Layer) -> None:
        """Warn when a layer's own table lacks a facet column but has one of that name in
        other case: its rows are drawn for every level, which a misspelling may not mean."""
        table = self._tables[id(layer)]
        names = {name.casefold(): name for name in table.names}
        facets = (*self._page, *self._row, *self._col, *self._wrap)
        for column in facets:
            near = names.get(column.casefold())
            if column not in table and near is not None and near not in facets:
                warnings.warn(
                    f"{layer.name}: its table has no facet column {column!r}, so its rows are "
                    f"drawn for every {column!r}. It has {near!r}: rename that to {column!r} "
                    "if it is meant",
                    stacklevel=5,
                )

    def _changed(self) -> Self:
        self._scene_cache = None
        self._queried = {}
        self._made = {}
        if self._widget is not None:
            spec, _ = self._scene()
            self._widget._spec = spec
            self._sync_code()
            for shared in set(self._sharing.values()):  # its range may have changed
                shared.apply()
        if self._link_group is not None:
            self._link_group._redrawn()
        return self

    def _table(self, layer: Layer) -> Table:
        rows = self._page_tables.get(id(layer))
        return rows if rows is not None else self._tables[id(layer)]

    def _on_page(self, layer: Layer) -> bool:
        """``load="pages"``: a layer drawing the plot's data, a page's rows at a time."""
        return self._load == "pages" and layer.mark != "rule" and layer.data is None

    def _check_pages(self) -> None:
        """``load="pages"``: a lazy table, and layers drawing a page's rows each."""
        if self._data is None or self._data.lazy is None:
            raise ValueError(
                "load='pages' reads a lazy table a page at a time (a DuckDB relation, an Ibis "
                "table, a Polars LazyFrame): give one as data, or use load='all'"
            )
        for layer in self._layers:
            if not self._on_page(layer):
                continue
            if layer.mark not in (*PAGE_MARKS, *SUMMARIES):
                raise ValueError(
                    "load='pages' draws lines, points, segments, rugs, text and summaries "
                    f"(hist, box, ...) from the plot's data; {layer.mark}() needs more rows "
                    "than a page's: give it its own data, or use load='all'"
                )
            if layer.facet in ("all", "exclude"):
                raise ValueError(f"load='pages': {layer.name} draws every panel's rows "
                                 f"(facet={layer.facet!r}): give it its own data")  # fmt: skip
        if any(self._margins):
            raise ValueError("margins= draws the rows of several panels in each (all) "
                             "panel: use load='all'")  # fmt: skip

    def _facets(self) -> Table:
        """``load="pages"``: the combinations of the facet columns, from the database."""
        whole = self._data
        assert whole is not None

        columns = self._keyed((*self._page, *self._row, *self._col, *self._wrap))
        # each combination's strip text with it
        named = [] if self.strip_label is None else strip_columns(self.strip_label)
        columns = (*columns, *(n for n in self._keyed(named) if n in whole and n not in columns))

        def combinations() -> Table:
            found = distinct(whole, columns)
            for name in columns:  # their levels too, without asking again
                if found.named_kind(name) == "category":
                    column = whole.in_order(found.named(name))
                    whole.memo(("levels", name), lambda column=column: column.levels)
            found.forget()  # read again in that order
            found.whole = whole
            return found

        return whole.memo(("facets", columns), combinations)

    def _panels_filter(self, grid: Grid, panels: Sequence[int]) -> Any:
        """``load="pages"``: a query's condition for the rows of these panels: their page
        columns' levels (``page=``) when they are whole levels, else each panel's values of
        the facet columns."""
        whole = self._data
        assert whole is not None
        facets = self._facets()
        at = grid.assign(facets)
        assert at is not None
        inside = np.zeros(len(grid.panels) + 1, dtype=bool)
        inside[list(panels)] = True
        names = grid.columns
        if grid.page_of is not None:  # whole levels: by them alone (site = 'B')
            levels = np.isin(grid.page_of, grid.page_of[list(panels)])
            if inside[np.flatnonzero(levels)].all():
                names = self._keyed(self._page)
        picked = np.flatnonzero(inside[at])  # at −1: the last, never inside
        values = [facets.values(name) for name in names]
        wanted = dict.fromkeys(tuple(v[i] for v in values) for i in picked)
        return combos(whole, names, list(wanted))

    def _rows_of(self, grid: Grid, window: frozenset[int] | None) -> Table:
        """``load="pages"``: the rows of the window's panels (None: every row), with the
        columns the plot draws: those of the panels read last kept, the others read in one
        query."""
        import narwhals as nw

        whole = self._data
        assert whole is not None
        names = self._page_names()
        if window is None:
            self._read = None
            return self._query_rows(grid, None, names)
        keys = [p.keys for p in grid.panels]
        last = self._read
        if last is None or last.names != names or last.keys != keys:
            last = None  # other columns, or other panels: none kept
        kept = frozenset() if last is None else last.panels & window
        if last is not None and kept == window == last.panels:
            return last.rows
        parts = []
        moved: tuple[Table, np.ndarray] | None = None
        if last is not None and kept:
            keep = np.flatnonzero(np.isin(last.panel_of, list(kept)))
            parts.append(last.rows._frame[keep])
            now = np.full(last.rows.n, -1, dtype=np.int64)
            now[keep] = np.arange(len(keep))
            moved = (last.rows, now)  # each row read before: its row now
        if window - kept or not parts:
            parts.append(nw.from_native(self._query_rows(grid, window - kept, names).native))
        frame = parts[0] if len(parts) == 1 else nw.concat(parts, how="vertical")
        rows = Table(nw.to_native(frame))
        rows.whole = whole
        panel_of = grid.assign(rows)
        assert panel_of is not None
        self._read = _Read(names, keys, window, rows, panel_of, moved)
        return rows

    def _page_names(self) -> tuple[str, ...]:
        """``load="pages"``: the columns read of the panels around the page shown: those
        the layers drawing their rows draw (a summary's come from the database), the facet
        columns, and those of linked rows (``link=``, and a link's ``on=``) and orders."""
        whole = self._data
        assert whole is not None
        on = self._link_group.on if self._link_group is not None else self._reads_on
        facets = (*self._page, *self._row, *self._col, *self._wrap)
        names: list[str | None] = [*self._keyed(facets),
                                   *self._link, *on]  # fmt: skip
        for name, order in self._orders.items():
            names += [*self._keyed((name,)), order.of]
        for layer in self._layers:
            if self._on_page(layer) and layer.mark not in SUMMARIES:
                names += _layer_columns(layer)
        return tuple(n for n in dict.fromkeys(names) if n is not None and n in whole)

    def _strip_names(self, grid: dict[str, Any]) -> dict[str, Any]:
        """The grid's spec as its strips show it (a pairs plot: its columns' labels)."""
        return grid

    @recorded
    def colormap(self, colormap: str | Sequence[str] | None = None, *, scale: str | None = None,
                 midpoint: float | str | None = None, bins: int | None = None,
                 limits: tuple[float | None, float | None] | str | None = None,
                 ) -> Self:  # fmt: skip
        """How number colour columns take their colours.

        ```python
        t.colormap("cividis")                              # another colormap
        t.colormap(scale="diverging", midpoint=0)          # change from zero: RdBu, red high
        t.colormap("Blues", scale="binned", bins=6)        # about six steps of round width
        t.colormap(scale="binned", midpoint=0)             # steps either side of zero
        t.colormap(scale="quantile", bins=4)               # four steps, as many values each
        t.colormap(scale="diverging", limits=(-2, 2))      # the same colours in every plot
        ```

        Args:
            colormap: ``"viridis"`` (the default), ``"cividis"``, ``"magma"``, ``"Blues"``,
                ``"RdBu"``, ``"PuOr"``, each reversed with ``"_r"``, or a list of colours,
                low to high.
            scale: ``"linear"`` (the default): lowest to highest along the colormap;
                ``"diverging"``: both sides of ``midpoint`` equally deep, the colormap's
                middle at it (default colormap: ``"RdBu_r"``); ``"binned"``: steps of
                round width, a colour each, read back from the legend's ranges;
                ``"quantile"``: steps holding as many values each.
            midpoint: The value a diverging scale centres on (default 0). Given, a binned
                scale centres on it too: steps from it, both sides equally deep (default
                colormap: ``"RdBu_r"``); a linear or quantile scale has none. ``"auto"``:
                as if not given.
            bins: About how many steps a binned scale has, and how many a quantile one
                has (2 to 20, default 5). A binned scale with both ``limits`` has exactly
                this many, of even width.
            limits: The values at the scale's two ends, ``(low, high)``, in place of the
                data's lowest and highest; either None for the data's own. Values outside
                take the end colours, and the legend marks those ends (``≤ -2``, ``≥ 2``).
                For a plot with one number colour column, and not a quantile scale.
                ``"auto"``: the data's range again.
        """
        old = self._number_scale
        self._number_scale = NumberScale(
            colormap=old.colormap if colormap is None else
            (colormap if isinstance(colormap, str) else tuple(colormap)),
            scale=old.scale if scale is None else scale,
            midpoint=old.midpoint if midpoint is None else
            (None if midpoint == "auto" else float(midpoint)),
            bins=old.bins if bins is None else bins,
            limits=old.limits if limits is None else _color_limits(limits),
        )  # fmt: skip
        return self._changed()

    def _label(self, name: str) -> str:
        """A column's name as shown: its label (``labels=``), else the name."""
        for key, ranges in self._ranges.items():
            if name == ranges.name:
                name = key
            if name == key != ranges.source and isinstance(ranges, Periods):
                return f"{self.labels.get(ranges.source, ranges.source)} ({ranges.step})"
        return self.labels.get(name, name)

    def _palette(self) -> list[str]:
        """The category colours: ``palette=``'s, else the theme's."""
        if self.palette is None:
            return self.theme.colors()
        return Theme(palette=self.palette).colors()

    def _aspect(self, drawn: list[_Drawn], grid: Grid, xd: list[tuple[float, float]],
                yd: list[tuple[float, float]], x_levels: list[str] | None,
                y_levels: list[str] | None) -> float | None:  # fmt: skip
        """The panels' height as a multiple of their width: ``aspect``, or (``"bank"``) the
        one banking the plot's lines to 45 degrees, or (``"equal"``) the one of the
        data's ranges."""
        if self._aspect_given == "equal":
            self._check_equal()
            return equal_shape(xd, yd, BANK_LIMITS)
        if not isinstance(self._aspect_given, str):
            return self._aspect_given
        if self._banked is not None:
            return self._banked
        # the smooths' fits (a trend, not the noise around it); without them, the lines
        lines = [d for d in drawn if d.layer.mark == "line" and d.layer.stat == "smooth"] or \
            [d for d in drawn if d.layer.mark == "line" and d.part is None]  # fmt: skip
        if not lines:
            raise ValueError("aspect='bank' shapes the panels for the lines' slopes: draw a "
                             "line() or smooth(), or give aspect a number")  # fmt: skip
        slopes = []
        for d in lines:
            layer, table = d.layer, d.table
            assert layer.x is not None
            assert layer.y is not None
            if d.part is not None:  # a summary's rows: each its panel's
                panel_of = table.column(PANEL).values.astype(np.int64)
            else:
                panel_of = grid.assign(table)
            if panel_of is None:  # in every panel alike: banked in the first (and so are
                # those of a table with some of the facet columns: in their first)
                panel_of = np.zeros(table.n, dtype=np.int64)
            x = axis_values(table.column(layer.x), x_levels)
            y = axis_values(table.column(layer.y), y_levels)
            series = _series(layer, table, panel_of, len(grid.panels))
            slopes.append(bank_slopes(panel_of, series, x, y, np.asarray(xd), np.asarray(yd)))
        aspect = banked_aspect(np.concatenate(slopes))
        if self._load == "pages":
            self._banked = aspect
        return aspect

    def _offers_equal(self, spec: dict[str, Any]) -> bool:
        """Whether the settings panel lists equal units: numbers on both axes, of ranges
        alike enough to be of one unit (not weight and miles per gallon, in a sliver)."""
        if not spec["x"]["kind"] == spec["y"]["kind"] == "number" or self.fit_y \
                or self._space != "fixed":  # fmt: skip
            return False
        shape = equal_shape(*([p[a] for p in spec["panels"]] for a in ("x", "y")), (0.0, math.inf))
        return EQUAL_OFFERED[0] <= shape <= EQUAL_OFFERED[1]

    def _check_equal(self) -> None:
        """Equal units need units of one kind, on axes free to follow each other."""
        for axis in ("x", "y"):
            kind = self._axes[axis][0]
            if kind != "number":
                what = {"band": "categories", "time": "times"}.get(kind, f"a {kind} scale")
                raise ValueError(f"aspect='equal' makes a unit of x as long as one of y: both "
                                 "must be numbers on a linear scale; "
                                 f"{axis} has {what}")  # fmt: skip
        if self._space != "fixed":
            raise ValueError(f"space={self._space!r} sizes the panels by their ranges and "
                             "aspect='equal' by their units: give one of them")  # fmt: skip
        if self.fit_y:
            raise ValueError("fit_y=True fits y alone, which aspect='equal' doesn't let it: "
                             "give one of them")  # fmt: skip

    def _subtractable(self, minus: Difference | None) -> list[Layer]:
        """The layers to draw: of a difference, those that have one."""
        if minus is None:
            return self._layers
        out = []
        for layer in self._layers:
            why = refusal(layer, self._on_page(layer)) if layer.mark != "rule" else None
            if why is None:
                out.append(layer)
            else:
                minus.left.append((layer.name, why))
        return out

    def _with_zero(self, drawn: list[_Drawn], minus: Difference) -> list[_Drawn]:
        """The layers of a difference, with a line at 0 under them, and without the lines
        drawn at values; an error when none has a difference."""
        if minus.axis is None:
            why = "; ".join(f"{name}: {reason}" for name, reason in minus.left)
            raise ValueError("compare(show=...): no layer of this plot has a difference"
                             + (f" ({why})" if why else ""))  # fmt: skip
        if self._scales.get(minus.axis, "linear") != "linear":
            raise ValueError(f"compare(show=...): {minus.axis} is on a {self._scales[minus.axis]} "
                             "axis, where a difference has no place; use a linear one")  # fmt: skip
        if minus.axis == "color":
            return drawn
        out = []
        for d in drawn:
            if d.layer.mark == "rule" and d.layer.axis == minus.axis:
                minus.left.append((d.layer.name, "it marks a value"))
            else:
                out.append(d)
        zero = Layer("rule", "zero (difference)", axis=cast("Any", minus.axis), values=[0.0],
                     color="#6b7480", width=1.0)  # fmt: skip
        return [_Drawn(zero, zero, Table({}), None), *out]

    def _page_summary(self, layer: Layer, grid: Grid, scales: dict[str, str]) -> list[Part]:
        """``load="pages"``: a summary layer's parts, every panel's: from the database, or
        (a summary it doesn't compute) from every row of the columns it draws, read once."""
        minus = self._minus
        key = (tuple(p.keys for p in grid.panels), tuple(sorted(scales.items())),
               layer.stat_args.get("shape"), None if minus is None else minus.key())  # fmt: skip
        made = self._queried.get(id(layer))
        if made is not None and made[0] == key:
            if minus is not None:  # (what making it said of the differences)
                minus.alone += made[2]
                minus.intervals |= made[3]
            return made[1]
        before = 0 if minus is None else minus.alone
        whole = self._data
        assert whole is not None
        _check_log(layer, scales)
        whole = _split_along(layer, whole)
        found = queried_parts(_less(layer, minus), whole, grid, _input_scales(layer, scales, whole))
        if found is None:
            names = tuple(n for n in dict.fromkeys([*grid.columns, *_layer_columns(layer)])
                          if n is not None and n in whole)  # fmt: skip
            rows = whole.memo(("rows", names), lambda: self._query_rows(grid, None, names))
            table = _split_along(layer, _scaled(layer, rows, scales))
            found = summary_parts(_less(layer, minus), table, grid.assign(table),
                                  len(grid.panels))  # fmt: skip
        alone, intervals = (0, False) if minus is None else \
            (minus.alone - before, minus.intervals)  # fmt: skip
        self._queried[id(layer)] = (key, found, alone, intervals)
        return found

    def _query_rows(self, grid: Grid, panels: frozenset[int] | None,
                    names: tuple[str, ...]) -> Table:  # fmt: skip
        """``load="pages"``: the rows of these panels (None: every row), in one query."""
        import narwhals as nw

        whole = self._data
        assert whole is not None
        query = whole.lazy
        if panels is not None:
            query = query.filter(self._panels_filter(grid, sorted(panels)))
        rows = Table(nw.to_native(query.select(*names).collect()))
        rows.whole = whole
        return rows

    def _page_extents(self, grid: Grid, extents: dict[str, Extent],
                      scales: dict[str, str]) -> None:  # fmt: skip
        """``load="pages"``: each panel's range of x and y, of all its rows, from the
        database (the rows read are a few pages')."""
        whole = self._data
        assert whole is not None
        keys = grid.columns
        for layer in self._layers:
            if not self._on_page(layer) or layer.mark in SUMMARIES:
                continue  # (a summary's: of its parts, every panel's)
            pin = pinned(layer)  # (a rug: its values' axis only)
            x = () if pin == "x" or layer.x is None else (layer.x, *_ends(layer, "x"))
            y = () if pin == "y" or layer.y is None else (layer.y, *_ends(layer, "y"))
            key = ("extents", keys, x, y, tuple(sorted(scales.items())))
            found = whole.memo(key, lambda x=x, y=y: panel_extents(whole, keys, x, y, scales))
            if not found.names:
                continue
            at = grid.assign(found)
            assert at is not None
            ok = at >= 0
            for axis in ("x", "y"):
                if f"{axis}_lo" not in found:
                    continue
                for end in ("lo", "hi"):
                    values = found.column(f"{axis}_{end}").values[ok]
                    if axis in scales:
                        values = forward(scales[axis], values)
                    extents[axis].add(at[ok], values)

    def _scene(self) -> tuple[dict[str, Any], Buffers]:
        if self._scene_cache is None:
            self._scene_cache = self._build()
        return self._scene_cache

    def _given_orders(self, tables: list[Table]) -> dict[str, tuple[str, ...]]:
        """The order of each ordered category column (axes and colours; facets order
        themselves): given levels as they are; by a summary, ranked over the tables."""
        out: dict[str, tuple[str, ...]] = {}
        for name, order in self._orders.items():
            if order.by is None:
                if order.levels is not None:
                    out[name] = order.levels
                continue
            having = [t for t in tables if name in t]
            if having and (name not in self._ranges or name in self._categories):
                out[name] = tuple(ordered_levels(name, order, having))
        return out

    def _check_orders(self, grid: Grid, tables: list[Table]) -> None:
        """Warn of levels listed in ``order()`` that are likely a mistake (``order_doubt``),
        once for each call: others that the data hasn't are ignored."""
        for name, order in self._orders.items():
            if order.levels is None or self._checked_orders.get(name) is order:
                continue
            self._checked_orders[name] = order
            (key,) = self._keyed((name,))
            if key in grid.columns:
                levels = grid.levels_of(key)
            else:  # (load="pages": the table's levels from a query, its rows not read)
                having = [t for t in tables if name in t and t.named_kind(name) == "category"]
                levels = list(dict.fromkeys(
                    v for t in having for v in
                    (t.levels(name) if self._load == "pages" else t.named(name).levels)
                ))  # fmt: skip
            doubt = order_doubt(name, order.levels, levels)
            if doubt is not None:
                _warn_user(doubt)

    def _check_lines(self, layer: Layer, table: Table, grid: Grid) -> None:
        """Warn, once a layer, when lines (areas, bands) that a number colour tells apart
        are joined as one: a number colours a line along it, and doesn't split it."""
        name, key = layer.color, id(layer)
        if layer.mark not in ("line", "area", "band") or name is None or name not in table \
                or table.named(name).kind != "number" or layer.x is None:  # fmt: skip
            return
        rows = self._table(layer)
        if key in self._checked_lines and self._checked_lines[key] in (None, rows):
            return
        self._checked_lines[key] = rows
        x = table.column(layer.x)
        at = x.level_codes().astype(np.float64) if x.kind == "category" else x.values
        series = _series(layer, table, grid.assign(table), len(grid.panels))
        if tells_apart(series, at, table.column(name).values):
            self._checked_lines[key] = None
            each = {"line": "a line", "area": "an area", "band": "a band"}[layer.mark]
            group = [*layer.group, name] if layer.group else name
            _warn_user(f"{layer.name}: color={name!r} holds numbers, which colour {each} along "
                       f"its length, and don't split it: rows of several values of {name!r} at "
                       f"one {layer.x!r} are joined. Add group={group!r} for {each} per "
                       "value")  # fmt: skip

    def _find_repeats(self, colors: _ColorScales, grid: Grid) -> dict[str, str] | None:
        """A colour column with more categories than the palette has colours, for the header
        (``short``, ``text``), with a warning once: None when there is none, or when what has
        a colour is told apart otherwise (by its panel, its place on an axis, its name at the
        line's end, or its shape or dash)."""
        if self._legend["position"] == "none":  # no legend to look a colour up in
            return None
        for name in colors.order:
            found = colors.repeated(name)
            layers = [lr for lr in self._layers if lr.color == name]
            if found is None or name in grid.columns or all(
                name in (lr.x, lr.y) or lr.label == "end" for lr in layers
            ):  # fmt: skip
                continue
            n, k = found
            codes = [len(MARKERS) if lr.shape == name else len(DASHES) if lr.dash_by == name else 1
                     for lr in layers]  # fmt: skip
            if n <= math.lcm(k, min(codes)):
                continue
            lines = any(lr.mark in ("line", "area", "band") for lr in layers)
            what = (f"wrap={name!r} gives each a panel"
                    + (f", group={name!r} without color= draws lines in one colour" if lines
                       else "") + ", or join the small ones in one category")  # fmt: skip
            if self._checked_colors.get(name) != found:
                self._checked_colors[name] = found
                _warn_user(f"color={name!r} has {n} categories and the palette {k} colours, so "
                           f"several share one. Instead: {what}. To repeat colours "
                           "on purpose, give them: palette=[...]")  # fmt: skip
            return {"short": f"{n} categories share {k} colours",
                    "text": f"{self._label(name)} has {n} categories and the palette {k} "
                            f"colours, so several share one. In Python: {what}."}  # fmt: skip
        return None

    def _want_columns(self) -> None:
        """Tell each lazy table the columns the plot reads, so it reads them in one query."""
        named = [] if self.strip_label is None else strip_columns(self.strip_label)
        facets = (*self._page, *self._row, *self._col, *self._wrap)
        shared: list[str | None] = [*facets, *self._keyed(facets), *self._link, *named]  # fmt: skip
        for name, order in self._orders.items():
            shared += [name, order.of]
        tables = [] if self._data is None else [self._data]
        for layer in self._layers:
            if layer.mark == "rule":
                if layer.data is not None:
                    tables.append(self._tables[id(layer)])
                    self._tables[id(layer)].want(layer.x, layer.y)
                continue
            table = self._tables[id(layer)]
            tables.append(table)
            ends = _stat_columns(layer)
            table.want(layer.x, layer.y, layer.x2, layer.y2, layer.color, layer.text,
                       layer.shape, layer.size_by, layer.dash_by, layer.opacity_by,
                       layer.width_by, *layer.group, *layer.tooltip, *ends)  # fmt: skip
        for table in tables:
            table.want(*shared, *self._categories)
            table.categories = frozenset(n for n in self._categories if n in table)
        for name in self._categories:
            having = [t for t in tables if name in t]
            if not having:
                raise ValueError(f"as_category({name!r}): no data has this column")
            if any(t.kind(name) == "time" for t in having):
                raise ValueError(f"as_category({name!r}): a time column; it reads number "
                                 "columns as categories")  # fmt: skip

    def _build(self, turning: bool = False) -> tuple[dict[str, Any], Buffers]:
        """The spec and buffers (``turning``: a page turned, ``load="pages"``: the layers'
        geometry only, which ``_detail`` sends; the spec's layers are left out)."""
        self._page_tables = {}
        self._minus = None
        self._split()
        self._want_columns()
        paged = self._load == "pages"
        if paged:
            self._check_pages()
        marks = [layer for layer in self._layers if layer.mark != "rule"]
        own = [self._table(layer) for layer in marks if not self._on_page(layer)]
        tables = [self._table(layer) for layer in marks]
        if self._data is not None:
            tables.insert(0, self._data)
        # load="pages": the panels from the facet columns' combinations in the database
        grid = build_grid([self._facets(), *own] if paged else tables, row=self._keyed(self._row),
                          col=self._keyed(self._col), wrap=self._keyed(self._wrap),
                          cols=self._cols, orders=self._facet_orders(), keep_empty=self._keep_empty,
                          page=self._keyed(self._page), margins=self._margins,
                          direction=self._direction, places=self._places,
                          every=self._every_level)  # fmt: skip
        if self._ranges and grid.kind == "grid":  # (titled by the columns given)
            grid.row_title = self._facet_title(self._row)
            grid.col_title = self._facet_title(self._col)
        if self._repeat:  # the rows' strips: the columns' labels
            grid.row_labels = [self._label(name) for name in grid.row_labels]
            grid.row_keys = [tuple(self._label(k) for k in keys) for keys in grid.row_keys]
            grid.row_title = ""
        npanels = len(grid.panels)
        texts = None
        paged_keys = len(self._page) if self._row or self._col or self._wrap else 0
        if self.strip_label is not None:
            texts = strip_texts(grid, [self._facets(), *own] if paged else tables,
                                self.strip_label,
                                {n: r.name for n, r in self._ranges.items()})  # fmt: skip
        pages = self._pages(grid)
        self._grid = grid
        self._minus = minus = self._difference_of(grid)
        window: frozenset[int] | None = None
        if paged:  # the rows of the panels around the page shown
            if pages is not None:
                names = [_panel_name({"keys": p.keys, "label": p.label}, i)
                         for i, p in enumerate(grid.panels)]  # fmt: skip
                window = self._wanted_of(pages, names)
            reading = [lr for lr in marks if self._on_page(lr) and lr.mark not in SUMMARIES]
            if reading:
                rows = self._rows_of(grid, window)
                self._page_tables = {id(lr): rows for lr in reading}
                tables = [rows, *own]
            else:  # summaries only: from the database, every panel's
                tables = [self._data, *own] if self._data is not None else own
        given = self._given_orders(tables)
        self._check_orders(grid, tables)
        # every layer as the plain layers it draws: a summary (hist, box, ...) as its parts
        drawn: list[_Drawn] = []
        scales = {axis: s for axis, s in self._scales.items() if s in TRANSFORMS}
        shape = None if self._aspect_given == "bank" else self._aspect_given
        for layer in self._subtractable(minus):
            if layer.mark == "hexbin":  # hexagons regular in panels of the plot's shape
                layer.stat_args["shape"] = shape
            if layer.mark == "rule":
                table = (self._data or Table({})) if layer.data is None else \
                    _scaled(layer, self._tables[id(layer)], scales)  # fmt: skip
                drawn.append(_Drawn(layer, layer, table, None))
                continue
            if paged and self._on_page(layer) and layer.mark in SUMMARIES:
                made = self._page_summary(layer, grid, scales)
            else:
                table = _scaled(layer, self._table(layer), scales)
                if layer.mark not in SUMMARIES and minus is not None:
                    try:
                        less = subtract(layer, table, grid.assign(table), minus, self._label)
                    except NoDifferenceError as err:
                        minus.left.append((layer.name, str(err)))
                        continue
                    drawn.append(_Drawn(layer, *less, None))
                    continue
                if layer.mark not in SUMMARIES:
                    drawn.append(_Drawn(layer, layer, table, None))
                    continue
                table = _split_along(layer, table)
                made = summary_parts(
                    _less(layer, minus),
                    table,
                    grid.assign(table),
                    npanels,
                    grid.also_of(table, margins=layer.mark != "horizon"),
                )
            if minus is not None and not _summary_less(minus, layer, made):
                continue
            for part in made:
                part.layer.stat = layer.mark
                drawn.append(_Drawn(layer, part.layer, part.table, part))
        if minus is not None:
            drawn = self._with_zero(drawn, minus)
            scales = {axis: s for axis, s in scales.items() if axis != minus.axis}
        self._drawn = drawn
        if pages is not None and not pages.get("grid"):
            self._stats = self._with_differences(self._stats, grid)
            pages["stats"] = [s.spec() for s in self._stats]
        table_of = {id(d.layer): d.table for d in drawn}.__getitem__
        shown = [d.layer for d in drawn if d.layer.mark != "rule"]
        x_kind, x_levels = _axis(shown, lambda lr: table_of(id(lr)), "x", given)
        y_kind, y_levels = _axis(shown, lambda lr: table_of(id(lr)), "y", given)
        if "x" in scales:
            x_kind = cast("AxisKind", scales["x"])
        if "y" in scales:
            y_kind = cast("AxisKind", scales["y"])
        horizontal = _horizontal(x_levels, y_levels)
        if horizontal and scales.get("x") == "log" and any(lr.mark == "bars" for lr in shown):
            raise ValueError("bars along y draw from zero, which a log x axis has no place "
                             "for; use points, or a linear x")  # fmt: skip
        for lr in shown:
            if lr.swarm and (x_levels is None) == (y_levels is None):
                raise ValueError(f"{lr.name}: a swarm lays points out across a category's band "
                                 "along numbers: one axis of categories, the other of numbers "
                                 "(as_category() makes a number column categories)")  # fmt: skip
            if lr.mark == "points" and lr.position == "dodge" and lr.stat is None:
                if x_levels is None and y_levels is None:
                    raise ValueError(f"{lr.name}: position='dodge' sets colours side by side "
                                     "across a category's band; neither axis holds "
                                     "categories")  # fmt: skip
                col = lr.color
                if col is None or col not in table_of(id(lr)) or \
                        table_of(id(lr)).named(col).kind != "category":  # fmt: skip
                    raise ValueError(f"{lr.name}: position='dodge' sets each colour's points "
                                     "side by side: color= must be a column of "
                                     "categories")  # fmt: skip
            if lr.jitter and x_levels is None and y_levels is None:
                raise ValueError(f"{lr.name}: jitter spreads points across a category's band; "
                                 "neither axis holds categories (as_category() makes a "
                                 "number column one)")  # fmt: skip
        numbers, joined = self._number_scale, self._joined_colors
        if minus is not None and minus.axis == "color":  # (its own either side of 0)
            numbers = NumberScale(
                numbers.colormap if numbers.scale == "diverging" or numbers.midpoint is not None
                else None, "binned" if numbers.scale == "binned" else "diverging", 0.0,
                numbers.bins)  # fmt: skip
            joined = {n: j for n, j in joined.items() if n not in minus.names}
        colors = _ColorScales(shown, lambda lr: table_of(id(lr)), self._palette(), given,
                              self._named_colors, numbers, joined)  # fmt: skip
        colors.channels = Channels(shown, lambda lr: table_of(id(lr)), given, reorder)
        for scale in (colors.channels.shapes, colors.channels.dashes):  # as its colours
            scale.update({n: colors.levels[n] for n in colors.joined
                          if n in scale and n in colors.levels})  # fmt: skip
        extents = {"x": Extent.empty(npanels), "y": Extent.empty(npanels)}
        plain = [d.layer for d in drawn if d.part is None and d.layer.mark != "rule"]
        bars_step = step_of([axis_values(table_of(id(lr)).column(lr.x), x_levels)  # ty: ignore[invalid-argument-type]
                             for lr in plain if lr.mark == "bars"])  # fmt: skip
        steps = {
            "bars": bars_step,
            "rect_x": 1.0 if x_levels is not None else step_of(
                [axis_values(table_of(id(lr)).column(lr.x), x_levels)  # ty: ignore[invalid-argument-type]
                 for lr in plain if lr.mark == "rect" and lr.x2 is None]),
            "rect_y": 1.0 if y_levels is not None else step_of(
                [axis_values(table_of(id(lr)).column(lr.y), y_levels)  # ty: ignore[invalid-argument-type]
                 for lr in plain if lr.mark == "rect" and lr.y2 is None]),
        }  # fmt: skip
        built: list[tuple[Layer, Table, Geometry | None]] = []
        rule_values: dict[str, tuple[list[float], list[int] | None]] = {}
        self._plain = _plain_indices(drawn)
        self._colors = colors
        details: list[tuple[int, Detail]] = []
        sent: dict[int, _Sent] = {}
        with_cells: list[_Drawn] = []
        for d in drawn:
            layer = d.layer
            with_cells.append(d)
            if layer.mark == "rule":
                kind = x_kind if layer.axis == "x" else y_kind
                levels = x_levels if layer.axis == "x" else y_levels
                if layer.data is None:
                    values = [_scalar(v, kind, levels) for v in layer.values]
                    rule_values[layer.name] = (values, None)
                    extents[layer.axis].add_everywhere(values)
                else:
                    rule_values[layer.name] = _rules_of(layer, d.table, grid, kind, levels,
                                                        extents[layer.axis])  # fmt: skip
                built.append((layer, d.table, None))
                continue
            table = d.table
            detail: Detail | None = None
            if d.part is None:
                self._check_lines(d.user, table, grid)
            if d.part is not None:
                geom = d.part.build(x_levels, y_levels, colors.levels)
                _paint(layer, table, geom, colors)
            else:
                paged_points = window is not None and self._on_page(d.user)
                read = self._read if paged and table is self._page_tables.get(id(d.user)) \
                    else None  # fmt: skip
                made_for = (x_levels, y_levels, tuple(steps.items()), colors.key())
                kept = None
                if read is not None and turning:
                    kept = self._kept_geometry(layer, read, made_for)
                geom, detail = _geometry(layer, table, grid, x_levels, y_levels, colors, steps,
                                         self._cell_colors(layer, table), paged_points,
                                         None if read is None else read.panel_of, kept)  # fmt: skip
                if read is not None:
                    self._made[id(layer)] = (table, geom, made_for)
            # a mark drawn from zero on a sqrt or symlog axis: stacked or counted in values,
            # then transformed (a summary's parts: a histogram's or a density's, on y)
            if d.part is None:
                value = _value_axis(d.user, table)
            elif d.user.mark == "barstat":  # its bars' values: along y, or x when horizontal
                value = _value_axis(layer, table)
            else:
                value = "y" if d.user.mark in FROM_ZERO else None
            if value is not None and scales.get(value) in ("sqrt", "symlog"):
                geom = _transformed(geom, value, scales[value])
            more = None if d.part is None else d.part.extent
            if more is not None:
                for axis, lo, hi in (("x", more.x0, more.x1), ("y", more.y0, more.y1)):
                    extents[axis].add(more.panel, lo)
                    extents[axis].add(more.panel, hi)
            pin = pinned(layer)  # a rug's pixels from the edge: not the axis's
            if pin != "x":
                extents["x"].add(geom.panel, geom.x0)
                extents["x"].add(geom.panel, geom.x1)
            if pin != "y":
                extents["y"].add(geom.panel, geom.y0)
                extents["y"].add(geom.panel, geom.y1)
            if geom.base0 is not None and geom.base1 is not None:
                extents["y"].add(geom.panel, geom.base0)
                extents["y"].add(geom.panel, geom.base1)
            built.append((layer, table, geom))
            if detail is None:
                continue
            index = len(built) - 1
            details.append((index, detail))
            if isinstance(detail, LineDetail):
                sent.update(self._sent_of(index, layer, table, detail))
            else:  # its dense panels' cells, a layer after it: once the panels' sizes are known
                none = Table({"points": np.zeros(0)})
                cells = _cells_layer(layer, none)
                with_cells.append(_Drawn(d.user, cells, none, None, cells=True))
                built.append((cells, none, _no_geometry()))
        if (
            window is not None and minus is None
        ):  # each panel's range of all its rows, not only those read
            self._page_extents(grid, extents, scales)
        drawn = with_cells
        self._drawn = drawn
        self._geometry = built
        self._details = details
        # bars' and areas' base: 0 on their value axis, unpadded
        zero = any((lr.mark == "bars" and not horizontal) or lr.mark == "area"
                   or lr.stat == "density" for lr in shown)  # fmt: skip
        zero_x = horizontal and any(lr.mark == "bars" for lr in shown)
        # every mark filled ("fill"): the value axis reads as shares, in percent
        filled = bool(shown) and all(lr.position == "fill" and lr.mark in ("bars", "area")
                                     for lr in shown)  # fmt: skip
        self._shares = ("x" if horizontal else "y") if filled else None
        for axis, kind in (("x", x_kind), ("y", y_kind)):
            if self._shared_as(axis) == "sliced" and kind == "band":
                raise ValueError(
                    f"axis({axis!r}, share='sliced'): {axis} has categories, which have no "
                    "width to share; use False to give each panel its own"
                )
        self._by_period = {} if grid.kind == "single" else {
            axis: found for axis, kind in (("x", x_kind), ("y", y_kind))
            if kind == "time" and (found := self._period_of(shown, axis)) is not None}  # fmt: skip
        share = {axis: self._shared_as(axis) for axis in ("x", "y")}
        # (an axis of differences: none of what was given for the values)
        limits, min_span, midpoints = (
            {axis: v for axis, v in store.items() if not self._minus_axis(axis)}
            for store in (self._limits, self._min_span, self._midpoint)
        )
        xg = group_ids(grid, share["x"])
        yg = group_ids(grid, share["y"])
        spans = {axis: _span(extents[axis], scales.get(axis)) for axis in ("x", "y")}
        horizons = bool(shown) and all(lr.stat == "horizon" for lr in shown)
        room = self._end_room(shown, table_of, colors, grid.cols) \
            if x_kind != "band" and "x" not in limits else 0.0  # fmt: skip

        least = {axis: min_span_units(axis, min_span[axis], kind)
                 for axis, kind in (("x", x_kind), ("y", y_kind))
                 if axis in min_span}  # fmt: skip

        middle: dict[str, float] = {}
        for axis, kind in (("x", x_kind), ("y", y_kind)):
            if axis in midpoints:
                check_midpoint_kind(axis, midpoints[axis], kind)
                middle[axis] = _scalar(midpoints[axis], kind, None)
        if horizons and "y" in middle:
            raise ValueError("axis('y', midpoint=...): a horizon plot's y is the height in a "
                             "band, from 0; horizon(origin=) is the value its bands "
                             "start from")  # fmt: skip

        def ranges(axis: str, groups: list[int], sliced: bool) -> list[tuple[float, float]]:
            """Each panel's range on ``axis``: its group's data, padded, as ``axis(limits=,
            min_span=, midpoint=)`` give."""
            kind, levels = (x_kind, x_levels) if axis == "x" else (y_kind, y_levels)
            out = domains(extents[axis], groups, kind, band_size=len(levels or []),
                          zero_base=zero_x if axis == "x" else zero, sliced=sliced,
                          min_span=least.get(axis), midpoint=middle.get(axis))  # fmt: skip
            if sliced and axis in self._by_period:
                out = _period_domains(grid, self._by_period[axis], extents[axis], out)
            if axis == "y" and horizons:  # the bands' height, unpadded
                top = float(np.nanmax(extents["y"].hi, initial=0.0)) or 1.0
                out = [(0.0, top)] * len(out)
            if axis == "x" and room:
                low = room if "x" in middle else 0.0  # the middle stays in the middle
                out = [(lo - low * (hi - lo), hi + room * (hi - lo)) for lo, hi in out]
            return _limited(out, limits.get(axis), kind, levels, axis, least.get(axis),
                            middle.get(axis))  # fmt: skip

        xd = ranges("x", xg, share["x"] == "sliced")
        yd = ranges("y", yg, share["y"] == "sliced")
        # its range over every panel, for a figure to share (compose.Shared); then the
        # figure's, given every panel, which share it as one group
        npan = len(grid.panels)
        self._own = {
            "x": Range(x_kind, tuple(x_levels or ()), *ranges("x", [0] * npan, False)[0]),
            "y": Range(y_kind, tuple(y_levels or ()), *ranges("y", [0] * npan, False)[0]),
        } if npan else {}  # fmt: skip
        if minus is not None:  # (differences share no range with a figure's values)
            self._own.pop(minus.axis or "", None)
        if self._is_joined("x"):
            xd, xg = [self._joined["x"]] * npan, [0] * npan
        if self._is_joined("y"):
            yd, yg = [self._joined["y"]] * npan, [0] * npan
        x_origin = _origin(xd, x_kind)
        y_origin = _origin(yd, y_kind)
        self._axes = {"x": (x_kind, x_levels, x_origin), "y": (y_kind, y_levels, y_origin)}
        self._keys = {}
        if self._link:
            mark_entries = [(lr, tb) for lr, tb, g in built if g is not None]
            keys = link_keys([tb for _, tb in mark_entries], self._link)
            if all(k is None for k in keys):
                raise ValueError(f"link={list(self._link)}: no layer's data has these columns")
            self._keys = {id(lr): k for (lr, _), k in zip(mark_entries, keys, strict=True)}
        first = next((lr for lr in shown if lr.mark != "rule"), None)
        given = self._titles
        x_title = given["x"] if given["x"] is not None \
            else self._shown_label(first.x or "" if first else "")  # fmt: skip
        if given["x"] is None and x_kind == "time" and self.theme.base != "classic":
            x_title = ""  # dates say what they are
        y_title = given["y"] if given["y"] is not None \
            else "" if self._repeat or first is None \
            else self._shown_label(first.y or "")  # fmt: skip
        if minus is not None:  # a title given is the values'
            x_title = minus.label(x_title) if given["x"] and minus.axis == "x" else x_title
            y_title = minus.label(y_title) if given["y"] and minus.axis == "y" else y_title
        x_title = x_title if self._shown["x"] else ""
        y_title = y_title if self._shown["y"] else ""
        x_format = self._axis_format("x", x_kind) or self._share_format("x")
        y_format = self._axis_format("y", y_kind) or self._share_format("y")
        spec = {
            "version": SPEC_VERSION,
            "package_version": package_version(),
            "title": self.title,
            "subtitle": self.subtitle,
            "caption": self.caption,
            "grid": self._strip_names(
                {**grid.spec(), "strips": self.strips, "strip_label": texts is not None}
            ),
            "panels": [
                {
                    "row": p.row,
                    "col": p.col,
                    "label": p.label,
                    "keys": list(p.keys),
                    **({} if texts is None else {"strip": _strip_text(texts[i], p, paged_keys)}),
                    "x": [xd[i][0] - x_origin, xd[i][1] - x_origin],
                    "y": [yd[i][0] - y_origin, yd[i][1] - y_origin],
                    "xg": xg[i],
                    "yg": yg[i],
                }
                for i, p in enumerate(grid.panels)
            ],
            "x": {
                **_axis_spec(
                    x_kind, x_levels, x_origin, self._shared("x"), x_title, self._reverse["x"]
                ),
                **self._joined_spec("x"),
                "format": x_format,
                **({} if self._shown["x"] else {"show": False}),
                **self._tick_spec("x", x_kind, x_levels, x_origin, x_format),
            },
            "y": {
                **_axis_spec(
                    y_kind, y_levels, y_origin, self._shared("y"), y_title, self._reverse["y"]
                ),
                **self._joined_spec("y"),
                "format": y_format,
                **({} if self._shown["y"] else {"show": False}),
                **({"min_span": least["y"]} if "y" in least else {}),
                **({"midpoint": middle["y"] - y_origin} if "y" in middle else {}),
                **self._tick_spec("y", y_kind, y_levels, y_origin, y_format),
            },
            "layers": [],
            **({"subtracts": True} if self._can_subtract() else {}),
            # (selections in several panels can be combined: counted in these)
            **({"link_noun": self._link_noun()} if self._link and npan > 1 else {}),
            **(
                {}
                if minus is None
                else {"difference": {"text": minus.note(int((minus.refs < 0).sum()))}}
            ),
            # each with its column's name (select(color=...)) and its title as shown
            "legends": self._legends(colors),
            "height": self.height,
            "panel_height": self.panel_height,
            "aspect": self._aspect(drawn, grid, xd, yd, x_levels, y_levels),
            **({"equal": True} if self._aspect_given == "equal" else {}),
            "space": self._space_spec(grid, pages),
            "legend_position": self._legend["position"],
            "fit_y": self.fit_y,
            "panel_buttons": self.panel_buttons,
            "pages": pages,
            "theme": self.theme.spec(),
        }
        self._left_out = self._find_left_out(scales)
        if self._left_out and self.left_out_note:
            spec["left_out"] = left_out_spec(self._left_out, self._label, self._counted_as())
        if self._nothing():
            spec["empty"] = NO_ROWS
        elif grid.absent and self.left_out_note:
            spec["levels_absent"] = absent_levels(grid.absent, self._label)
        numbers = {n: r for n, r in self._ranges.items() if isinstance(r, Ranges)}
        times = {n: r for n, r in self._ranges.items() if isinstance(r, Periods)}
        split = [s for s in (ranges_note(numbers, self._kept_values, self._label),
                             periods_note(times, self._label)) if s is not None]  # fmt: skip
        if split:
            spec["ranges"] = {"short": ", ".join(s["short"] for s in split),
                              "text": " ".join(s["text"] for s in split)}  # fmt: skip
        repeats = self._find_repeats(colors, grid)
        if repeats is not None:
            spec["colors_repeat"] = repeats
        spec["description"] = self.alt if self.alt is not None else self._describe(
            grid, pages, spec, spans, (x_levels, y_levels))  # fmt: skip
        spec["settings"] = self._settings(spec, grid, pages, (x_levels, y_levels))
        spec["notes"] = self._note_specs(spec, (x_kind, y_kind), (x_levels, y_levels))
        # dense points' cells: over each panel's domain, sized for the panel's pixels
        cell_details = [(i, dt) for i, dt in details if isinstance(dt, PointDetail)]
        if cell_details:
            from anytrellis.figure import layout

            boxes = {b.index: (b.rect.w, b.rect.h) for b in layout(spec, START_WIDTH).panels}
            size = next(iter(boxes.values()), (START_WIDTH, START_WIDTH / 2))
            sizes = [boxes.get(i, size) for i in range(npanels)]
            doms = [(*xd[i], *yd[i]) for i in range(npanels)]
            for index, detail in cell_details:
                assert isinstance(detail, PointDetail)
                detail.start_at(doms, sizes)
                layer, table = drawn[index].layer, drawn[index].table
                sent.update(self._sent_of(index, layer, table, detail))
                cells, cells_table, cells_geom, cells_part = sent[index + 1]
                drawn[index + 1] = replace(drawn[index + 1], layer=cells, table=cells_table,
                                           part=cells_part)  # fmt: skip
                built[index + 1] = (cells, cells_table, cells_geom)
        buffers = Buffers()
        layers_spec = []
        self._npanels = npanels
        self._sent = []
        self._full = []
        self._full_scene_cache = None
        self._full_entries = None
        self._window = self._wanted(spec)  # a paged plot: the pages around the one shown
        for i, (d, (layer, _table, geom)) in enumerate(zip(drawn, built, strict=True)):
            if geom is None:
                origin = x_origin if layer.axis == "x" else y_origin
                layers_spec.append(self._scaled(_rule_spec(layer, *rule_values[layer.name],
                                                           origin)))  # fmt: skip
                self._full.append((layer, _table, None, None))
                self._sent.append((layer, _table, None, None))
                continue
            full = (layer, _table, geom, None) if layer.mark == "text" else \
                sent.get(i, (layer, _table, geom, d.part))  # fmt: skip
            self._full.append(full)
            entry = self._windowed(full)
            self._sent.append(entry)
            if not turning:
                layers_spec.append(self._layer_spec(d, entry, buffers, self._window))
        self._start = list(self._full)
        if turning:  # the layers shown, their buffers and tooltips: as they were, till sent
            return spec, buffers
        # what each layer shows (zoomed in: in more detail), and its tooltips by coords
        self._shown_layers = list(layers_spec)
        self._detail_buffers = Buffers()
        self._history = {}
        for i, spec_layer in enumerate(layers_spec):
            self._remember(i, spec_layer)
        spec["layers"] = layers_spec
        return spec, buffers

    def _layer_spec(self, d: _Drawn, entry: _Sent, buffers: Buffers,
                    panels: frozenset[int] | None = None) -> dict[str, Any]:  # fmt: skip
        """A text or mark layer in the spec, as sent; ``panels``: the only ones it has data
        of (a paged plot's window)."""
        layer, table, geom, _ = entry
        if layer.mark != "text":
            out = self._mark_spec(d, entry, buffers)
        else:
            assert geom is not None
            out = _text_spec(layer, table, geom, self._npanels, buffers, self._axes["x"][2],
                             self._axes["y"][2])  # fmt: skip
        if panels is not None:
            out["panels"] = sorted(panels)
        return self._scaled(out)

    def _scaled(self, layer: dict[str, Any]) -> dict[str, Any]:
        """A layer's line width and point or text size, scaled by the theme's context."""
        k = self.theme.scale
        if k != 1:
            for name in ("width", "size"):
                if isinstance(layer.get(name), int | float):
                    layer[name] = layer[name] * k
        return layer

    def _wanted(self, spec: dict[str, Any]) -> frozenset[int] | None:
        """The panels whose data a paged plot sends (None: it does not page): those of the
        page shown and of the pages either side of it (turned to at once), and an opened
        panel."""
        pages = spec.get("pages")
        if pages is None:
            return None
        return self._wanted_of(pages, [_panel_name(p, i) for i, p in enumerate(spec["panels"])])

    def _wanted_of(self, pages: dict[str, Any], names: list[str]) -> frozenset[int]:
        """``_wanted``, of a paged wrap's page size and its panels' names."""
        if self._chunk is not None:  # a saved page's build: a chunk of panels
            return self._chunk
        paging = self.paging
        shown = panel_order(self._stats, names, paging)
        pins = [] if pages.get("grid") else \
            [names.index(n) for n in paging.get("pinned") or [] if n in names]  # fmt: skip
        listed = page_list(shown, pages["rows"] * pages["cols"], pages.get("groups"), pins)
        page = min(max(int(paging.get("page", 0)), 0), len(listed) - 1)
        want = {i for k in range(max(0, page - 1), page + 2) if k < len(listed) for i in listed[k]}
        if self.focused in names:
            want.add(names.index(self.focused))
        refs = references(self._grid, self.compared)
        if refs is not None:  # its marks, faint in the others
            want |= {refs[p] for p in want if refs[p] >= 0}
        brush = self._current_selection()
        if self._link and brush is not None:  # its keys select the marks of the pages turned to
            want |= self._brushed_panels(brush)
        return frozenset(want)

    @staticmethod
    def _brushed_panels(brush: Brush) -> set[int]:
        return {p for part in brush_parts(brush) if (p := brush_panel(part)) is not None}

    def _windowed(self, entry: _Sent) -> _Sent:
        """A layer's entry with only the instances of the window's panels."""
        layer, table, geom, part = entry
        if self._window is None or geom is None:
            return entry
        inside = np.zeros(self._npanels, dtype=bool)
        inside[list(self._window)] = True
        here = inside[geom.panel]
        if here.all():  # (load="pages": the rows read are the window's)
            return entry
        return (layer, table, geom.take(np.flatnonzero(here)), part)

    def _mark_spec(self, d: _Drawn, entry: _Sent, buffers: Buffers) -> dict[str, Any]:
        """A mark layer in the spec, as sent (``entry``: zoomed in, in more detail)."""
        layer, table, geom, part = entry
        assert geom is not None
        _, _, x_origin = self._axes["x"]
        _, _, y_origin = self._axes["y"]
        spec_layer = _layer_spec(layer, geom, self._npanels, buffers, self._colors, x_origin,
                                 y_origin, self._plain[id(d.user)])  # fmt: skip
        spec_layer["tooltip"] = bool(_tooltip_columns(layer, table))
        keys = self._keys.get(id(layer))
        spec_layer["link"] = (
            None if keys is None else buffers.add(keys[geom.rows].astype(np.uint32), "uint32")
        )
        spec_layer["hide"] = (
            list(part.hide) if part is not None else ["y"] if layer.mark == "band" else []
        )  # a band's y: its ymin and ymax, from Python
        family = part is not None and part.family
        # a summary's parts drawing the same rows (a box's body and lines) select together
        spec_layer["family"] = self._layers.index(d.user) if family else None
        spec_layer["groups"] = (
            buffers.add(geom.rows.astype(np.uint32), "uint32") if family else None
        )
        # its tooltip columns: in the spec (saved pages show them), unless too many
        spec_layer.update(_inline_tips(layer, table, geom, buffers, self._shown_label))
        if "tips" not in spec_layer and spec_layer["color"].get("values"):
            spec_layer["color"]["tip"] = _color_tip(layer, table, self._shown_label)
        spec_layer["end_labels"] = self._end_labels(layer, table, geom, buffers)
        spec_layer["line_labels"] = _line_labels(layer, table, geom, buffers)
        return spec_layer

    def _shared(self, axis: str) -> Share:
        """How the axis is shared among the panels: as ``axis(share=)`` says, or one range for
        all when a figure shares it."""
        return "all" if self._is_joined(axis) else self._shared_as(axis)

    def _is_joined(self, axis: str) -> bool:
        """Whether a figure gives the axis its range (not one of differences)."""
        return axis in self._joined and not self._minus_axis(axis)

    def _joined_spec(self, axis: str) -> dict[str, str]:
        """``joined``: the name of the range a figure gives the axis, by which its plots
        zoom together (figurezoom.ts); none when it has its own."""
        key = self._join_keys.get(axis)
        return {"joined": key} if key is not None and self._is_joined(axis) else {}

    def _end_room(self, shown: list[Layer], table_of: Callable[[int], Table],
                  colors: _ColorScales, cols: int) -> float:  # fmt: skip
        """The room for the names at the lines' ends, past the data on x: a share of the x
        range, from the longest name (estimated: 0.55 em a character) and the panels' width
        (estimated: as the plot's starting width splits)."""
        longest = 0
        for lr in shown:
            if lr.mark != "line" or lr.label != "end":
                continue
            table = table_of(id(lr))
            names: Iterable[str]
            if lr.color is not None and lr.color in colors.levels:
                names = [str(v) for v in colors.levels[lr.color]]
            elif groups := [g for g in lr.group if g in table]:
                names = {" · ".join(_text(v) for v in row)
                         for row in zip(*(table.raw(g) for g in groups), strict=True)}  # fmt: skip
            else:
                names = [self._shown_label(lr.y or "")]
            longest = max(longest, max((len(n) for n in names), default=0))
        if not longest:
            return 0.0
        text = 0.55 * 12 * self.theme.scale * longest + END_GAP + 4
        panel = max(START_WIDTH / max(cols, 1) - 50, 2 * text)
        return min(0.6, text / (panel - text))

    def _end_labels(self, layer: Layer, table: Table, geom: Geometry,
                    buffers: Buffers) -> dict[str, Any] | None:  # fmt: skip
        """A line labelled at its ends: its series' names (its colour's categories, else its
        groups', else its y column's label), each instance's series, and the colour legend
        the names are levels of."""
        if layer.mark != "line" or layer.label != "end":
            return None
        colors = self._colors
        name = layer.color
        if name is not None and name in table and table.named(name).kind == "category" \
                and geom.codes is not None:  # fmt: skip
            return {"names": list(colors.levels[name]),
                    "series": buffers.add(geom.codes.astype(np.uint16), "uint16"),
                    "legend": colors.order.index(name)}  # fmt: skip
        groups = [g for g in layer.group if g in table]
        if not groups:
            return {"names": [self._shown_label(layer.y or "")],
                    "series": buffers.add(np.zeros(geom.count, np.uint16), "uint16"),
                    "legend": None}  # fmt: skip
        raw = [table.raw(g) for g in groups]
        rows, inverse = np.unique(geom.rows, return_inverse=True)
        keys = [" · ".join(_text(col[r]) for col in raw) for r in rows.tolist()]
        names, codes = np.unique(np.array(keys, dtype=object), return_inverse=True)
        return {"names": [str(n) for n in names],
                "series": buffers.add(codes[inverse].astype(np.uint16), "uint16"),
                "legend": None}  # fmt: skip

    def _cell_colors(self, layer: Layer, table: Table) -> Any:
        """RGBA of a points layer's cells, from their colour levels and mean numbers."""
        colors = self._colors
        name = layer.color

        def paint(n: int, mix: np.ndarray | None, means: np.ndarray | None) -> np.ndarray:
            if name is not None and name in table:
                if mix is not None:  # the levels' colours in proportion
                    palette = np.array([rgba(c) for c in colors.colors(name)], dtype=np.float64)
                    rgb = mix @ palette[:, :3] / np.maximum(mix.sum(axis=1), 1)[:, None]
                    out = np.full((n, 4), 255, dtype=np.uint8)
                    out[:, :3] = np.round(rgb).astype(np.uint8)
                    return out
                assert means is not None
                return colors.paint(name, means)
            solid = name if name is not None else colors.default(layer, self._plain[id(layer)])
            return np.tile(np.array(rgba(solid), dtype=np.uint8), (n, 1))

        return paint

    def _sent_of(self, index: int, layer: Layer, table: Table,
                 detail: Detail) -> dict[int, _Sent]:  # fmt: skip
        """What a layer in detail sends, at its windows: a line thinned; points, and the
        cells of its dense panels (the layer after it)."""
        if isinstance(detail, LineDetail):
            return {index: (layer, table, detail.geometry(), None)}
        cells_table, cells_geom, starts, rows = detail.cells()
        cells = _cells_layer(layer, cells_table)
        part = Part(cells, cells_table, _no_build, Members(starts, rows))
        return {index: (layer, table, detail.points(), None),
                index + 1: (cells, cells_table, cells_geom, part)}  # fmt: skip

    def _remember(self, index: int, spec_layer: dict[str, Any]) -> None:
        """Keep what spec layer ``index`` sent, by its coords: a tooltip asked for as the
        browser showed it finds it (the last ``TIP_HISTORY``)."""
        coords = spec_layer.get("coords")
        if coords is None:
            return
        self._history[(index, coords["id"])] = self._sent[index]
        while len(self._history) > TIP_HISTORY + len(self._sent):
            del self._history[next(iter(self._history))]

    def _shown_ids(self) -> list[str | None]:
        """The coords of each spec layer as shown."""
        return [(lr.get("coords") or {}).get("id") for lr in self._shown_layers]

    def _detail(self, view: dict[str, Any] | None) -> dict[str, Any] | None:
        """The layers to show in more (or less) detail for a view the browser reports, as a
        ``detail`` message; None: none changed."""
        spec, _ = self._scene()
        changed: set[int] = set()
        window = self._wanted(spec)
        if window != self._window:  # another page: its panels' data, and its neighbours'
            if self._page_tables:  # load="pages": their rows, read
                self._turn_page()
            self._window = window
            changed |= {i for i, entry in enumerate(self._full) if entry[2] is not None}
        if self._details and view and view.get("panels"):
            shown = self._shown_panels(spec, view)
            for index, detail in self._details:
                if not detail.update(shown):
                    continue
                user = self._drawn[index].user
                for i, entry in self._sent_of(index, user, self._full[index][1], detail).items():
                    self._full[i] = entry
                    d = self._drawn[i]
                    if d.cells:  # the drawn layer's table and part: the cells', for selection
                        self._drawn[i] = replace(d, layer=entry[0], table=entry[1],
                                                 part=entry[3])  # fmt: skip
                    changed.add(i)
        layers: list[dict[str, Any]] = []
        for i in sorted(changed):
            entry = self._windowed(self._full[i])
            self._sent[i] = entry
            spec_layer = self._layer_spec(self._drawn[i], entry, self._detail_buffers,
                                          self._window)  # fmt: skip
            self._shown_layers[i] = spec_layer
            self._remember(i, spec_layer)
            of = spec["layers"][i]["coords"]["id"]
            layers.append({"index": i, "of": of, "layer": spec_layer})
        if not layers:
            return None
        # keep the buffers of the layers shown
        live = {ref for lr in self._shown_layers for ref in _buffer_ids(lr)}
        for buffer_id in [b for b in self._detail_buffers.data if b not in live]:
            del self._detail_buffers.data[buffer_id]
        return {"type": "detail", "layers": layers}

    def _turn_page(self) -> None:
        """``load="pages"``: the layers built again from the rows of the panels around the
        page shown. The spec the browser has stays (the same panels, scales, legends and
        statistics, from the database): ``_detail`` sends the layers."""
        scene = self._scene_cache
        self._build(turning=True)
        self._scene_cache = scene

    def _shown_panels(self, spec: dict[str, Any], view: dict[str, Any]) -> dict[int, Shown]:
        """The panels a view shows: their ranges (axis units) and sizes."""
        _, _, x_origin = self._axes["x"]
        _, _, y_origin = self._axes["y"]
        xs = {int(g): r for g, r in view.get("x") or []}
        ys = {int(g): r for g, r in view.get("y") or []}
        out: dict[int, Shown] = {}
        sizes = {int(p): (float(w), float(h)) for p, w, h in view.get("panels") or []
                 if 0 <= int(p) < len(spec["panels"])}  # fmt: skip
        of = [spec["panels"][p] for p in sizes]
        ranges = [(xs.get(p["xg"], p["x"]), ys.get(p["yg"], p["y"])) for p in of]
        if spec.get("equal"):
            links = linked_panels(spec)
            ranges = fit_equal([links[p] for p in sizes], ranges, list(sizes.values()))
        for (p, (w, h)), (x, y) in zip(sizes.items(), ranges, strict=True):
            out[p] = Shown(min(x) + x_origin, max(x) + x_origin, min(y) + y_origin,
                           max(y) + y_origin, w, h)  # fmt: skip
        return out

    def _send_detail(self) -> None:
        """Send the layers in detail for the view the browser reported, and a paged plot's
        panels around the page shown, if any changed (without a widget: for the images)."""
        if self._scene_cache is None:  # not built yet: it starts as it is now
            return
        message = self._detail(self._view)
        if message is not None and self._widget is not None:
            self._widget.send(message)
        if message is not None and self._highlight is not None:  # for the layers sent now
            group = self._link_group
            if self._page_tables and group is not None:
                group._show_in(self)  # (the rows read are others: their highlight too)
            else:
                self._send_highlight()

    def _shown_scene(self) -> tuple[dict[str, Any], Buffers]:
        """The spec and buffers as shown: layers zoomed in, in their detail (images)."""
        spec, buffers = self._scene()
        if not self._details and self._window is None:
            return spec, buffers
        both = Buffers()
        both.data = {**buffers.data, **self._detail_buffers.data}
        return {**spec, "layers": list(self._shown_layers)}, both

    def _full_scene(self) -> tuple[dict[str, Any], Buffers]:
        """The spec and buffers with every panel's data, as the plot starts: a saved page's
        (a paged plot's widget gets the panels around the page shown, as they are shown)."""
        spec, buffers = self._scene()
        if self._page_tables and self._window is not None:  # load="pages", paged
            if self._full_scene_cache is None:
                self._full_scene_cache, self._full_entries = self._chunked_scene()
            return self._full_scene_cache
        if self._window is None:  # it does not page: the spec has every panel's data
            return spec, buffers  # (load="pages": every row was read)
        if self._full_scene_cache is None:
            out = Buffers()
            layers = [
                spec["layers"][i] if entry[2] is None else self._layer_spec(d, entry, out)
                for i, (d, entry) in enumerate(zip(self._drawn, self._start, strict=True))
            ]
            self._full_scene_cache = ({**spec, "layers": layers}, out)
        return self._full_scene_cache

    def _chunked_scene(
        self,
    ) -> tuple[tuple[dict[str, Any], Buffers], list[tuple[Layer, _Sent]] | None]:
        """``load="pages"``: a saved page's spec and buffers, every panel's rows read a chunk
        of panels at a time (about ``CHUNK_ROWS`` rows), each chunk's layers built as a page
        turn builds them. Of a chunk, what its layers send is kept (lines thinned, dense
        points as cells) and the rows that refers to: Python holds a chunk's rows, not the
        table's. The database's summaries are every panel's already. Also returns each
        spec layer's user layer and entry as built (None: no panels)."""
        assert self._data is not None
        scene = self._scene()
        npanels = len(scene[0]["panels"])
        if not npanels:  # nothing to read
            return scene, None
        per = round(CHUNK_ROWS * npanels / max(self._data.count(), 1))
        per = max(1, min(CHUNK_PANELS, per))
        maker = self._alone()
        pieces: dict[int, list[_Sent]] = {}
        # dense points' cells, each chunk's: before shading, and the most points in a unit
        # of area (the plot's: the most of any chunk's)
        unshaded: dict[int, list[tuple[np.ndarray, np.ndarray, np.ndarray] | None]] = {}
        most: dict[int, float] = {}
        spec: dict[str, Any] = {}
        for start in range(0, npanels, per):
            maker._chunk = frozenset(range(start, min(start + per, npanels)))
            if start == 0:  # the spec (and rules' layers) as the plot starts
                spec, _ = maker._build()
            else:
                maker._build(turning=True)
            for i, (d, entry) in enumerate(zip(maker._drawn, maker._full, strict=True)):
                if entry[2] is not None and id(d.user) in maker._page_tables:
                    pieces.setdefault(i, []).append(_rows_used(entry))
            for i, detail in maker._details:
                if isinstance(detail, PointDetail):  # its cells: the layer after it
                    unshaded.setdefault(i + 1, []).append(detail.unshaded)
                    if detail.ref is not None:
                        most[i + 1] = max(most.get(i + 1, 0.0), detail.ref)
        for i, ref in most.items():
            for cells, colors in zip(pieces[i], unshaded[i], strict=True):
                if colors is not None and cells[2] is not None:
                    cells[2].rgba = shaded(*colors, ref)
        entries = list(maker._full)  # the rest (summaries, rules): every panel's
        for i, kept in pieces.items():
            entries[i] = _joined(kept)
        if maker._link:  # the keys of the rows kept, as _build finds them
            marks = [(e[0], e[1]) for e in entries if e[2] is not None]
            keys = link_keys([table for _, table in marks], maker._link)
            maker._keys = {id(lr): k for (lr, _), k in zip(marks, keys, strict=True)}
        out = Buffers()
        layers = [
            spec["layers"][i] if entry[2] is None else maker._layer_spec(d, entry, out)
            for i, (d, entry) in enumerate(zip(maker._drawn, entries, strict=True))
        ]
        users = [d.user for d in maker._drawn]
        return ({**spec, "layers": layers}, out), list(zip(users, entries, strict=True))

    def _alone(self) -> Trellis:
        """A copy of this plot with a state of its own, to build in without changing what
        the plot shows (its widget's page, its scene): no widget or link, its page, sort and
        filters as shown, its scene built again."""
        out = copy.copy(self)
        out._paging = self.paging  # (the widget's, while it is shown)
        out._widget = None
        if self._link_group is not None:  # its rows' keys still read
            out._reads_on = self._link_group.on
        out._link_group = None
        out._read = None
        out._made = {}
        out._queried = dict(self._queried)
        out._linked_counts = {}
        out._scene_cache = None
        out._full_scene_cache = None
        out._full_entries = None
        return out

    def _saved_entries(self, on: tuple[str, ...] = ()) -> list[Saved]:
        """Each layer of the saved page's spec (``_full_scene``) and what its marks' rows
        are: a paged ``load="pages"`` plot's as read a chunk of panels at a time (the rows
        its layers draw, with the link's ``on`` columns); a summary's from the database,
        the ``on`` values of its rows, found by the database (``saved_members``); in memory,
        the layers' own tables and a summary's members."""
        self._full_scene()
        if self._full_entries is not None:
            chunked = True
            pairs = self._full_entries
        else:
            chunked = False
            sent = self._sent
            if self._window is not None:  # as _full_scene: the start's layers with data
                sent = [s if s[2] is not None else c
                        for s, c in zip(self._start, self._sent, strict=True)]  # fmt: skip
            pairs = [(d.user, e) for d, e in zip(self._drawn, sent, strict=True)]
        out: list[Saved] = []
        found: dict[int, tuple[Table, Members] | None] = {}
        for user, (_, table, geom, part) in pairs:
            if part is not None and part.where is not None and self._on_page(user):
                key = id(part)
                if key not in found:
                    found[key] = self._saved_members(part, on)
                got = found[key]
                out.append(Saved(user, part, geom, None if got is None else got[0],
                                 None if got is None else got[1]))  # fmt: skip
                continue
            source = table if chunked and part is None else self._table(user)
            out.append(Saved(user, part, geom, source, None if part is None else part.members))
        return out

    def _saved_members(self, part: Part, on: tuple[str, ...]) -> tuple[Table, Members] | None:
        """A database summary's members as a saved link keys them (``saved_members``), or
        None: not linked (no ``on``, or the backend can't find them)."""
        whole = self._data
        if not on or whole is None or not all(name in whole for name in on):
            return None
        share = part.layer.stat == "hist" and part.layer.mark in ("bars", "rect")
        got = saved_members(part, whole, self._grid, on, rows=share)
        if got is None:
            warnings.warn(
                f"{part.layer.name}: the database can't find the rows of its summary's marks, "
                "so the saved page doesn't light them up when the linked plots select",
                stacklevel=4,
            )
        return got

    def _highlight_entries(self) -> list[tuple[Layer, Any, Any]]:
        """Each spec layer's user layer, summary part and geometry, as sent."""
        self._scene()
        return [(d.user, part, geom)
                for d, (_, _, geom, part) in zip(self._drawn, self._sent, strict=True)]  # fmt: skip

    def _tooltip(self, layer_index: int, instance: int, of: str | None = None) -> list[list[str]]:
        """The tooltip columns of one instance: ``[[name, value], ...]``; ``of``: the
        layer's coords as the browser showed it."""
        self._scene()
        entry = self._history.get((layer_index, of)) if of else None
        layer, table, geom, _ = entry or self._sent[layer_index]
        names = _tooltip_columns(layer, table)
        if geom is None or not names:
            return []
        row = int(geom.rows[instance])
        formats = _tip_formats(layer, table)
        return [[self._shown_label(name), _tip_text(table.raw(name)[row], formats.get(name))]
                for name in names]  # fmt: skip


# ---- helpers ------------------------------------------------------------------------------


def page_html(body: str, title: str) -> str:
    """A standalone HTML page of plots (``_embed_html``): the bundle and its CSS once."""
    script, css = bundle()
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{html.escape(title)}</title>"
        "<style>body{margin:16px;font-family:system-ui,sans-serif;background:#fff}"
        "@media (prefers-color-scheme: dark){body{background:#12171d}}"
        f"{css}</style>"
        f"</head><body>{body}"
        f"<script>{script}</script></body></html>"
    )


TABLE_ROWS = 500
"""The rows a table view lists at most (more: only the panels' statistics)."""

VIEW_KEYS = ("page", "sort", "descending", "name", "where", "pinned", "open", "compare", "zoom")
"""What a view (``save_view``) keeps: the paging, the opened and compared panels, the zoom
(``{"x": [[group, [lo, hi]], ...], "y": ...}`` in the spec's units; None: as it starts)."""

FROM_ZERO = ("bars", "area", "hist", "density", "barstat", "ecdf")
"""Marks drawn from zero up, which a log y axis has no place for; on a sqrt or symlog
one their heights are stacked or counted as values, then transformed (``_transformed``)."""


def _scale(value: str | Sequence[str]) -> tuple[str, bool]:
    """A scale given (``"log"``, ``"reverse"``, ``("sqrt", "reverse")``): its name, and
    whether it runs from high to low."""
    words = [value] if isinstance(value, str) else list(value)
    reverse = "reverse" in words
    named = [w for w in words if w != "reverse"]
    if (
        len(named) > 1
        or any(w not in SCALES for w in named)
        or not all(isinstance(w, str) for w in words)
    ):
        raise ValueError(f'a scale is one of {SCALES}, "reverse", or one of them with '
                         f'"reverse"; got {value!r}')  # fmt: skip
    return (named[0] if named else "linear"), reverse


def _check_log(layer: Layer, scales: Mapping[str, str]) -> None:
    """A layer drawn from zero has no log y axis (nor does an ECDF, from 0 to 1)."""
    if scales.get("y") == "log" and layer.mark in FROM_ZERO:
        called = "bars" if layer.mark == "barstat" else layer.mark
        raise ValueError(
            f"{called}() draws from zero, which a log y axis has no place for; use "
            "points or lines, or a linear, sqrt or symlog y"
        )


def _value_axis(layer: Layer, table: Table) -> str | None:
    """The axis a mark drawn from zero measures on: y, or x for bars along y (a category
    y); None for other marks."""
    if layer.mark not in FROM_ZERO:
        return None
    if layer.mark == "bars" and layer.y is not None and layer.y in table and \
            table.kind(layer.y) == "category":  # fmt: skip
        return "x"
    if layer.mark == "barstat" and _summed_along_x(layer, table):
        return "x"
    return "y"


def _summed_along_x(layer: Layer, table: Table) -> bool:
    """Summarising bars along y (horizontal): counted at each y, or of x's values at each
    category of y."""
    if layer.stat_args.get("stat") == "count":
        return layer.x is None
    return (
        layer.y is not None
        and layer.y in table
        and table.kind(layer.y) == "category"
        and layer.x is not None
        and layer.x in table
        and table.kind(layer.x) != "category"
    )


def _transformed(geom: Geometry, axis: str, scale: str) -> Geometry:
    """A mark drawn from zero, stacked or counted in values: its ends on ``axis`` (and an
    area's base) in a sqrt or symlog axis's units."""
    from dataclasses import replace as changed

    if axis == "x":
        return changed(geom, x0=forward(scale, geom.x0), x1=forward(scale, geom.x1))
    return changed(
        geom, y0=forward(scale, geom.y0), y1=forward(scale, geom.y1),
        base0=None if geom.base0 is None else forward(scale, geom.base0),
        base1=None if geom.base1 is None else forward(scale, geom.base1),
    )  # fmt: skip


def _drawn_by(layer: Layer, table: Table, scales: Mapping[str, str]) -> list[tuple[str, str]]:
    """The columns whose values place a layer's rows, each with its axis's scale ("": any
    number has a place): a row without one of them isn't drawn (``left_out``)."""
    value = _value_axis(layer, table)  # drawn from zero: summed first, then on the scale
    out = [(n, "" if axis == value else scales.get(axis, ""))
           for axis, names in (("x", (layer.x, layer.x2)), ("y", (layer.y, layer.y2)))
           for n in names if n is not None]  # fmt: skip
    z = layer.stat_args.get("z")
    return [*out, *((n, "") for n in (z, layer.size_by) if n is not None)]


def _stat_columns(layer: Layer) -> list[str]:
    """The columns a summary reads besides its channels': intervals given, a contour's z."""
    args = layer.stat_args
    z = args.get("z")
    return [*args.get("x_columns", ()), *args.get("y_columns", ()), *([] if z is None else [z])]


def _inked(layer: Layer) -> bool:
    """A layer drawn in the theme's text colour unless given one: contour lines of values,
    which read over a heat map as a map's do."""
    return valued(layer) and layer.color is None and layer.facet != "exclude"


def _line_labels(layer: Layer, table: Table, geom: Geometry,
                 buffers: Buffers) -> dict[str, Any] | None:  # fmt: skip
    """Contour lines with their values written on them: each level's text, and each
    segment's level. The segments are in order along their lines."""
    label = layer.stat_args.get("label")
    if not label or layer.facet == "exclude" or not geom.count:
        return None
    write = number_format(label if isinstance(label, str) else "")
    levels, at = np.unique(table.column(layer.stat_args["z"]).values[geom.rows],
                           return_inverse=True)  # fmt: skip
    return {"names": [write(v) for v in levels.tolist()],
            "series": buffers.add(at.ravel().astype(np.uint16), "uint16")}  # fmt: skip


def _layer_columns(layer: Layer) -> list[str | None]:
    """The columns a layer draws."""
    ends = _stat_columns(layer)
    return [layer.x, layer.y, layer.x2, layer.y2, layer.color, layer.text, layer.shape,
            layer.size_by, layer.dash_by, layer.opacity_by, layer.width_by, *layer.group,
            *layer.tooltip, *ends]  # fmt: skip


def _scaled(layer: Layer, table: Table, scales: Mapping[str, str]) -> Table:
    """A layer's table with its columns on transformed axes in their units (``scales``:
    ``{"y": "sqrt"}``); a mark drawn from zero keeps its values, transformed once stacked
    (``_transformed``)."""
    _check_log(layer, scales)
    value = _value_axis(layer, table)
    names: dict[str, str] = {}
    for axis in ("x", "y"):
        scale = scales.get(axis)
        if scale is None or axis == value:
            continue
        ends = (layer.x, layer.x2) if axis == "x" else (layer.y, layer.y2)
        for n in [*ends, *layer.stat_args.get(f"{axis}_columns", ())]:
            if n is not None:
                names[n] = scale
    return table.scaled(names) if names else table


def _input_scales(layer: Layer, scales: Mapping[str, str], table: Table) -> dict[str, str]:
    """The scales a summary's input is transformed by: not a histogram's or a density's
    y (a summarising bar's values), whose counts are transformed once counted."""
    value = _value_axis(layer, table)
    return {axis: s for axis, s in scales.items() if axis != value or s == "log"}


@dataclass(frozen=True)
class _Read:
    """``load="pages"``: rows read, of some panels."""

    names: tuple[str, ...]
    """The columns read."""
    keys: list[tuple[str, ...]]
    """Each panel's levels, as the panels were numbered when the rows were read."""
    panels: frozenset[int]
    rows: Table
    panel_of: np.ndarray
    """Each row's panel."""
    moved: tuple[Table, np.ndarray] | None = None
    """The rows read before (of panels still read), and each one's row now (-1: dropped):
    the first rows now, the new after them."""


@dataclass
class _Drawn:
    """A layer as drawn: a plain layer as given, or one part of a summary (``user``)."""

    user: Layer
    layer: Layer
    table: Table
    part: Part | None
    cells: bool = False
    """The cells of a points layer's dense panels (``detail``)."""


_Sent = tuple[Layer, Table, "Geometry | None", "Part | None"]


class Saved(NamedTuple):
    """A layer of a saved page's spec, as its link keys it (``Trellis._saved_entries``)."""

    user: Layer
    part: Part | None
    geom: Geometry | None
    table: Table | None
    """The rows its geometry's rows (a summary: its members' rows) are of; None: not
    linked."""
    members: Members | None
    """A summary's: the rows of ``table`` each of its rows stands for."""


"""What a spec layer sends: its layer, table, geometry and summary part."""

CHUNK_ROWS = 2_000_000
"""``load="pages"``: a saved page reads its panels' rows about so many at a time."""
CHUNK_PANELS = 2000
"""... and at most so many panels at a time (the panels' keys are in the query)."""


def _rows_used(entry: _Sent) -> _Sent:
    """A layer's entry with only the rows of its table its geometry refers to (a saved
    page's chunk of panels: the rest let go)."""
    layer, table, geom, part = entry
    assert geom is not None
    ends = geom.rows_end
    used = np.unique(geom.rows if ends is None else np.concatenate([geom.rows, ends]))
    if len(used) == table.n:
        return entry
    small = Table(table.take(used))
    small.categories = table.categories
    geom = replace(geom, rows=np.searchsorted(used, geom.rows),
                   rows_end=None if ends is None else np.searchsorted(used, ends))  # fmt: skip
    return layer, small, geom, None if part is None else replace(part, table=small)


def _joined(kept: list[_Sent]) -> _Sent:
    """One layer's entries of chunks of panels, in their order, as one: their tables one
    after another, the geometry's rows numbered into that."""
    some = [e for e in kept if e[2] is not None and e[2].count] or kept[:1]
    layer, _, _, part = some[0]
    tables = [e[1] for e in some]
    at = np.cumsum([0] + [t.n for t in tables[:-1]])
    geoms = [e[2] for e in some]
    joined: dict[str, Any] = {}
    for f in fields(Geometry):
        values = [getattr(g, f.name) for g in geoms]
        if all(v is None for v in values):
            joined[f.name] = None
        elif f.name in ("rows", "rows_end"):
            joined[f.name] = np.concatenate([v + k for v, k in zip(values, at, strict=True)])
        else:
            joined[f.name] = np.concatenate(values)
    table = stacked(tables)
    return layer, table, Geometry(**joined), None if part is None else replace(part, table=table)


TIP_HISTORY = 32
"""Layers sent in detail before that a tooltip can still be asked for."""


DIRECTION_LABELS = {
    "lt": "Rows left to right, top first",
    "rt": "Rows right to left, top first",
    "lb": "Rows left to right, bottom first",
    "rb": "Rows right to left, bottom first",
    "tl": "Columns top to bottom, left first",
    "tr": "Columns top to bottom, right first",
    "bl": "Columns bottom to top, left first",
    "br": "Columns bottom to top, right first",
}
"""The settings panel's fill directions (``facets.DIRECTIONS``)."""


def _direction_given(direction: str) -> str:
    """A fill direction as ``Trellis(direction=...)`` is best written: ``"h"``, ``"v"``, or
    its two letters."""
    return {v: k for k, v in DIRECTION_NAMES.items()}.get(direction, direction)


def _less(layer: Layer, minus: Difference | None) -> Layer:
    """A summary layer that takes differences (``stats.py``: ``minus``)."""
    return layer if minus is None else \
        replace(layer, stat_args={**layer.stat_args, "minus": minus})  # fmt: skip


def _summary_less(minus: Difference, layer: Layer, made: list[Part]) -> bool:
    """Note what a summary's differences are of; False: another axis than the others'."""
    drawn = made[-1].layer
    table = made[-1].table
    assert drawn.x is not None
    assert drawn.y is not None
    along = layer.mark != "smooth" and layer.mark != "hist" and \
        table.kind(drawn.y) == "category" and table.kind(drawn.x) != "category"  # fmt: skip
    axis = "x" if along else "y"
    if layer.mark == "barstat" and layer.stat_args["stat"] == "count":
        axis = "x" if drawn.x == COUNT else "y"
    if minus.axis not in (None, axis):
        minus.left.append((layer.name, "its values are on another axis"))
        return False
    minus.axis = axis
    minus.names.add(drawn.x if axis == "x" else drawn.y)
    return True


def _plain_indices(drawn: list[_Drawn]) -> dict[int, int]:
    """Per drawn layer (by id), the layers drawn in a default colour before it (a summary's
    parts: one). A rug takes the colour of the layer before it (the marks it sits under),
    and uses none up."""
    out: dict[int, int] = {}
    plain = 0
    last: Layer | None = None
    for d in drawn:
        if last is not None and d.user is not last:
            plain += last.mark not in ("text", "rug") and last.color is None and \
                last.facet != "exclude" and not _inked(last)  # fmt: skip
        last = d.user if d.layer.mark != "rule" else last
        index = max(plain - 1, 0) if d.user.mark == "rug" else plain
        out.setdefault(id(d.layer), index)
        out.setdefault(id(d.user), index)
    return out


def _cells_layer(layer: Layer, table: Table) -> Layer:
    """The cells of a points layer's dense panels: rects of its colour, telling their
    points (and their colour)."""
    tips = [n for n in table.names if n != "points"]
    return Layer(mark="rect", name=layer.name, color=layer.color, facet=layer.facet,
                 opacity=layer.opacity, tooltip=["points", *tips])  # fmt: skip


def _no_geometry() -> Geometry:
    empty = np.zeros(0)
    return Geometry(np.zeros(0, dtype=np.int64), empty, empty, empty, empty,
                    np.zeros(0, dtype=np.int64))  # fmt: skip


def _no_build(*_: Any) -> Geometry:
    raise AssertionError("cells are built by their detail")


def _buffer_ids(spec_layer: dict[str, Any]) -> list[str]:
    """The buffers a spec layer refers to."""
    refs = [spec_layer.get(k) for k in ("coords", "starts", "base", "link", "groups",
                                         "tip_rows", "labels", "offsets", "colors",
                                         "widths")]  # fmt: skip
    color = spec_layer.get("color")
    if isinstance(color, dict):
        refs += [color.get("rgba"), color.get("codes"), color.get("values"), color.get("alphas")]
    for channel, names in (("marker", ("shapes", "sizes")), ("dash", ("codes",)),
                           ("end_labels", ("series",)),
                           ("line_labels", ("series",))):  # fmt: skip
        given = spec_layer.get(channel)
        if isinstance(given, dict):
            refs += [given.get(n) for n in names]
    return [b["id"] for r in refs if isinstance(r, dict) and "id" in r for b in refs_of(r)]


def _strip_text(text: str | None, panel: Panel, paged: int) -> str:
    """A panel's strip with ``strip_label``: its text, or (none) its levels, less the
    first ``paged`` (the page's, which the pager names)."""
    if text is not None:
        return text
    return " · ".join(panel.keys[paged:] or panel.keys)


def _panel_name(panel: dict[str, Any], index: int) -> str:
    """As the browser names it (layout.ts: panelName)."""
    return " · ".join(panel["keys"]) or panel["label"] or f"panel {index + 1}"


def _period_domains(grid: Grid, periods: Periods, extent: Extent,
                    usual: list[tuple[float, float]]) -> list[tuple[float, float]]:  # fmt: skip
    """Each panel's range of time when it is a stretch of it: the whole stretch, all as long
    and from its start, so the same day of each month is in the same place. With room for what
    reaches past it (a bar around the first day)."""
    at = grid.columns.index(periods.name)
    spans = [periods.span(p.keys[at]) for p in grid.panels]
    low = high = periods.length * PAD
    for i, span in enumerate(spans):
        if span is not None and np.isfinite(extent.lo[i]):
            low = max(low, span[0] - float(extent.lo[i]))
            high = max(high, float(extent.hi[i]) - span[1])
    return [(usual[i] if s is None else (s[0] - low, s[1] + high)) for i, s in enumerate(spans)]


def _check_cut(table: Table, cut: Cut | Period) -> None:
    """Raise unless ``cut()``'s column holds numbers, and ``period()``'s times."""
    name = cut.column
    kind = table.named_kind(name)
    if isinstance(cut, Period):
        if kind != "time":
            what = "numbers" if kind == "number" else "categories"
            raise ValueError(f"period({name!r}): the column holds {what}; period() splits dates "
                             "and times")  # fmt: skip
        return
    if kind != "number" and not table.categorical(name):
        what = "times" if kind == "time" else "categories"
        instead = f". For times: period({name!r})" if kind == "time" else ""
        raise ValueError(f"cut({name!r}): the column holds {what}; cut() splits numbers{instead}")


def _names(value: str | Sequence[str] | None) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(value)


def _axis(
    marks: list[Layer], table_of: Any, axis: str, given: dict[str, tuple[str, ...]]
) -> tuple[AxisKind, list[str] | None]:
    """The kind of an axis from the layers' columns (all must agree), and its categories."""
    kinds: dict[str, list[str]] = {}
    levels: dict[str, None] = {}
    for layer in marks:
        name = getattr(layer, axis)
        if name is None:  # a rug of the other axis's values
            continue
        column = table_of(layer).column(name)
        kinds.setdefault(column.kind, []).append(f"{layer.name}.{axis}={name!r}")
        if column.kind == "category":
            levels.update(dict.fromkeys(reorder(list(column.levels), given.get(name))))
    if len(kinds) > 1:
        detail = "; ".join(f"{k}: {', '.join(v)}" for k, v in kinds.items())
        raise ValueError(f"the layers' {axis} columns are of different kinds ({detail})")
    kind = next(iter(kinds), "number")
    if kind == "category":
        return "band", list(levels)
    return kind, None  # ty: ignore[invalid-return-type]


def _scalar(value: Any, kind: AxisKind, levels: list[str] | None) -> float:
    """A value (a rule's position, a selection's end) in axis units."""
    if kind in TRANSFORMS:
        return scalar(kind, value)
    if kind == "band":
        lookup = {v: i for i, v in enumerate(levels or [])}
        if str(value) not in lookup:
            raise ValueError(f"rule at {value!r}: not a category of the axis ({levels})")
        return float(lookup[str(value)])
    if kind == "time" and not isinstance(value, int | float):
        return float(np.datetime64(value, "ms").astype(np.int64))
    return float(value)


def _limited(doms: list[tuple[float, float]], limits: tuple[Any, Any] | None, kind: AxisKind,
             levels: list[str] | None, axis: str,
             min_span: float | None = None,
             midpoint: float | None = None) -> list[tuple[float, float]]:  # fmt: skip
    """Each panel's range with the ends ``axis(limits=)`` gives in place of the data's; with
    one given, the other mirrors it about the ``midpoint``, or moves to keep ``min_span``."""
    if limits is None:
        return doms
    if kind == "band":
        raise ValueError(f"axis({axis!r}, limits=...): the {axis} axis holds categories; "
                         "choose them with order() or by filtering the data")  # fmt: skip
    lo, hi = (None if v is None else _scalar(v, kind, levels) for v in limits)
    if lo is not None and hi is not None and not lo < hi:
        raise ValueError(f"axis({axis!r}, limits={limits!r}): low must be under high")
    if midpoint is not None and (lo is None) != (hi is None):
        half = midpoint - lo if lo is not None else (hi or 0.0) - midpoint
        if not half > 0:
            side = "low must be under" if lo is not None else "high must be over"
            raise ValueError(f"axis({axis!r}, limits={limits!r}): {side} the midpoint, which is "
                             "in the middle of the range")  # fmt: skip
        return [(midpoint - half, midpoint + half)] * len(doms)
    out = []
    for d0, d1 in doms:
        a = d0 if lo is None else lo
        b = d1 if hi is None else hi
        if not a < b:  # the data all past the given end: a unit's room from it
            a, b = (a, a + 1.0) if lo is not None else (b - 1.0, b)
        if min_span is not None and b - a < min_span:
            if hi is None:
                b = a + min_span
            elif lo is None:
                a = b - min_span
        out.append((a, b))
    return out


def _named_colors(palette: Any) -> dict[str, str] | None:
    """``palette={category: colour}``: the categories' colours (each checked); else None."""
    if not isinstance(palette, Mapping):
        return None
    out = {}
    for level, color in palette.items():
        if not isinstance(color, str):
            raise TypeError(f"palette: {level!r} needs a colour string, got {color!r}")
        rgba(color)
        out[MISSING_LABEL if level is None else str(level)] = color
    return out


def _number_format_error(spec: str) -> bool:
    try:
        number_format(spec)
    except ValueError:
        return True
    return False


def _time_format_error(spec: str) -> bool:
    try:
        time_format(spec)
    except ValueError:
        return True
    return False


def _origin(doms: list[tuple[float, float]], kind: AxisKind) -> float:
    """The value subtracted from an axis's numbers, so they travel small (times!)."""
    if kind != "time" or not doms:
        return 0.0
    return float(np.floor(min(d[0] for d in doms)))


def _labels(labels: Mapping[str, str] | None) -> dict[str, str]:
    """``labels=``: column names to the names shown, each a string."""
    if labels is None:
        return {}
    if not isinstance(labels, Mapping):
        raise TypeError(
            f"labels must be a dict of column names to labels, got {type(labels).__name__}"
        )
    out = {}
    for name, label in labels.items():
        if not isinstance(name, str) or not isinstance(label, str):
            raise TypeError(f"labels: column names and labels are strings, got {name!r}: {label!r}")
        out[name] = label
    return out


def _axis_spec(
    kind: AxisKind, levels: list[str] | None, origin: float, share: Share, title: str,
    reverse: bool = False,
) -> dict[str, Any]:  # fmt: skip
    return {"kind": kind, "levels": levels, "origin": origin, "share": share, "title": title,
            "reverse": reverse}  # fmt: skip


def _color_limits(value: Any) -> tuple[float | None, float | None] | None:
    """``colormap(limits=)``: ``(low, high)``, either end None; ``"auto"`` or ``(None,
    None)``: the data's range (None)."""
    if isinstance(value, str) and value == "auto":
        return None
    if isinstance(value, str) or not isinstance(value, Sequence) or len(value) != 2:
        raise ValueError(f"colormap(limits=...) is (low, high), either end None; got {value!r}")
    for v in value:
        number = isinstance(v, int | float | np.number) and not isinstance(v, bool)
        if v is not None and not (number and np.isfinite(v)):
            raise ValueError(f"colormap(limits=...): each end is a number or None, got {value!r}")
    lo, hi = (None if v is None else float(v) for v in value)
    if lo is None and hi is None:
        return None
    if lo is not None and hi is not None and not lo < hi:
        raise ValueError(f"colormap(limits=...): low must be under high, got {value!r}")
    return lo, hi


class Own(NamedTuple):
    """A plot's own colour columns: each one's categories, or its lowest and highest value
    (before ``colormap(limits=)``)."""

    levels: dict[str, tuple[str, ...]]
    ranges: dict[str, tuple[float, float]]


class _ColorScales:
    """The colour scales of the layers' colour columns, shared by column name."""

    def __init__(
        self,
        marks: list[Layer],
        table_of: Any,
        palette: list[str],
        given: dict[str, tuple[str, ...]],
        named: dict[str, str] | None = None,
        numbers: NumberScale | None = None,
        joined: dict[str, ColorJoin] | None = None,
    ) -> None:
        self.palette = palette
        self.named = named or {}
        """Colours given to categories (``palette={...}``), in every column that has them."""
        self.numbers = numbers or NumberScale()
        self.channels: Channels | None = None
        """The shape, dash and size columns' scales."""
        self.kinds: dict[str, str] = {}
        """Each colour column's kind (``Column.kind``)."""
        self.unread: set[str] = set()
        """Number columns whose values are not all read (``load="pages"``)."""
        self.values: dict[str, list[np.ndarray]] = {}
        """Each number column's finite values, a layer each (a quantile scale's)."""
        values = self.values
        self.levels: dict[str, list[str]] = {}
        self.ranges: dict[str, tuple[float, float]] = {}
        self.order: list[str] = []
        self.fixed: dict[str, dict[str, str]] = {}
        """Colours of a column's levels given by its layers (a horizon's bands)."""
        for layer in marks:
            table = table_of(layer)
            name = layer.color
            if name is None or name not in table:
                continue
            column = table.named(name)
            if name not in self.order:
                self.order.append(name)
            self.kinds[name] = column.kind
            if column.kind == "category":
                if layer.colors:
                    self.fixed.setdefault(name, {}).update(
                        zip(column.levels, layer.colors, strict=True)
                    )
                seen = self.levels.setdefault(name, [])
                seen.extend(
                    v for v in reorder(list(column.levels), given.get(name)) if v not in seen
                )
            elif self.numbers.limits is not None and column.kind != "number":
                raise ValueError(f"colormap(limits=...) is for a column of numbers; {name!r} "
                                 "holds times")  # fmt: skip
            elif (whole := table.span(name)) is not None:  # load="pages": of every row
                if self.numbers.scale == "quantile":
                    raise ValueError("colormap(scale='quantile') needs every row's value; with "
                                     "load='pages' use scale='binned'")  # fmt: skip
                self.unread.add(name)
                lo, hi = self.ranges.get(name, (np.inf, -np.inf))
                self.ranges[name] = (min(lo, whole[0]), max(hi, whole[1]))
            else:
                finite = column.values[np.isfinite(column.values)]
                if len(finite):
                    lo, hi = self.ranges.get(name, (np.inf, -np.inf))
                    self.ranges[name] = (min(lo, finite.min()), max(hi, finite.max()))
                    values.setdefault(name, []).append(finite)
        for name, levels in self.levels.items():
            missing_last(levels, given.get(name))
        # a legend each: numbers with no values have none
        self.order = [n for n in self.order if n in self.levels or n in self.ranges]
        self.colored = bool(self.order)
        self.own = Own({n: tuple(v) for n, v in self.levels.items()}, dict(self.ranges))
        """Its columns' categories and ranges, before a figure's."""
        if self.numbers.limits is not None:
            if len(self.ranges) > 1:
                raise ValueError(
                    "colormap(limits=...) is one range, for one number colour column; this "
                    f"plot has {', '.join(map(repr, self.ranges))}. Draw them in a plot each "
                    "(concat), or take the limits away: colormap(limits='auto')"
                )
            self.ranges = {n: self.numbers.span(*map(float, r)) for n, r in self.ranges.items()}
        self.breaks: dict[str, list[float] | None] = {
            name: self.numbers.breaks(lo, hi, np.concatenate(values[name]) if name in values
                                      else None)
            for name, (lo, hi) in self.ranges.items()
        }  # fmt: skip
        self.joined = {n: j for n, j in (joined or {}).items() if self.kinds.get(n) == j.kind}
        """The scales a figure shares among its plots, in place of its own."""
        for name, join in self.joined.items():
            if name in self.levels:
                own = self.levels[name]  # (changed since: any the figure hasn't yet, last)
                new = [v for v in own if v not in join.levels]
                at = len(join.levels) - (join.levels[-1:] == (MISSING_LABEL,))
                self.levels[name] = [*join.levels[:at], *new, *join.levels[at:]]
            elif name in self.ranges:
                self.ranges[name] = join.range
                self.breaks[name] = None if join.breaks is None else list(join.breaks)

    def scale_of(self, name: str) -> NumberScale:
        """How a number column takes its colours: the figure's way, or the plot's."""
        join = self.joined.get(name)
        return self.numbers if join is None else join.numbers

    def paint(self, name: str, values: np.ndarray) -> np.ndarray:
        """A number column's values as RGBA bytes on its colour scale."""
        lo, hi = self.ranges.get(name, (0.0, 1.0))
        return self.scale_of(name).rgba(values, lo, hi, self.breaks.get(name))

    def key(self) -> tuple[Any, ...]:
        """What the colours are made from: the same key, the same colours."""
        return (tuple(self.palette), tuple((k, tuple(v)) for k, v in self.levels.items()),
                tuple(self.ranges.items()), tuple(self.order),
                tuple((k, tuple(v.items())) for k, v in self.fixed.items()),
                tuple(self.named.items()), self.numbers,
                tuple((k, tuple(v or ())) for k, v in self.breaks.items()),
                tuple(self.joined.items()),
                None if self.channels is None else self.channels.key())  # fmt: skip

    def colors(self, name: str) -> list[str]:
        """A category column's colours, a level each: a layer's own (a horizon's bands),
        the one ``palette={...}`` gives it, grey for ``(missing)``, or the palette's next,
        cycling (without the colours given to categories). Shared in a figure: the figure's
        palettes."""
        levels = self.levels[name]
        fixed = self.fixed.get(name, {})
        named = self._given(name)
        palette = self._cycle(name)
        out, k = [], 0
        for level in levels:
            if level in fixed:
                out.append(fixed[level])
            elif level in named:
                out.append(named[level])
            elif level == MISSING_LABEL:
                out.append(MISSING_COLOR)
            else:
                out.append(palette[k % len(palette)])
                k += 1
        return out

    def _given(self, name: str) -> dict[str, str]:
        """The colours given to categories by name."""
        join = self.joined.get(name)
        return self.named if join is None else dict(join.named)

    def _cycle(self, name: str) -> list[str]:
        """The colours the other categories take, in turn."""
        join = self.joined.get(name)
        whole = self.palette if join is None else list(join.palette)
        named = self._given(name)
        if MISSING_LABEL in self.levels[name] and MISSING_LABEL not in named:
            whole = beside_missing(whole)
        given = set(named.values())
        return [c for c in whole if c not in given] or whole

    def repeated(self, name: str) -> tuple[int, int] | None:
        """(categories, colours) when a column has more categories than a built-in palette
        has colours; None: a colour each, or colours of the user's own, repeated as given."""
        join = self.joined.get(name)
        if name not in self.levels or not built_in(self.palette if join is None else join.palette):
            return None
        own = {*self.fixed.get(name, {}), *self._given(name), MISSING_LABEL}
        n, colors = len([v for v in self.levels[name] if v not in own]), len(self._cycle(name))
        return (n, colors) if n > colors else None

    def legends(self, format_of: Callable[[str], str | None]) -> list[dict[str, Any]]:
        """A legend per colour column; ``format_of``: how a column's stepped scale writes its
        ranges (``legend(format=)``)."""
        out: list[dict[str, Any]] = []
        for name in self.order:
            if name in self.levels:
                out.append({"title": name, "kind": "category", "labels": self.levels[name],
                            "colors": self.colors(name)})  # fmt: skip
            elif name in self.ranges:
                lo, hi = self.ranges[name]
                spec = format_of(name)
                fmt = number_format(spec) if spec else None
                look = self.scale_of(name).legend(lo, hi, self.breaks.get(name), fmt)
                out.append({"title": name, **look, "lo": float(lo), "hi": float(hi)})
        return out

    def default(self, layer: Layer, index: int) -> str:
        if layer.facet == "exclude":
            return CONTEXT_COLOR
        return "#4a5260" if self.colored else self.palette[index % len(self.palette)]


def _geometry(
    layer: Layer,
    table: Table,
    grid: Grid,
    x_levels: list[str] | None,
    y_levels: list[str] | None,
    colors: _ColorScales,
    steps: dict[str, float],
    cell_colors: Any = None,
    cells: bool = False,
    panel_of: np.ndarray | None = None,
    kept: _Kept | None = None,
) -> tuple[Geometry, Detail | None]:
    """A plain layer's geometry, and its level of detail: a line of many points thinned,
    points drawn as cells where dense (the geometry: what Python selects, all of it).
    ``cells``: points with a layer of cells after them, even with no dense panel (a page's
    rows: the layers stay the same from page to page). ``panel_of``: each row's panel, if
    known. ``kept``: a page turned: the geometry of the panels still read, kept, and only
    that of the rows read now made."""
    if panel_of is None:
        panel_of = grid.assign(table)
    if layer.mark == "line":
        assert layer.x is not None
        assert layer.y is not None
        rows, panel = expand(panel_of, table.n, len(grid.panels), layer.facet, grid.also_of(table))
        if len(panel) and np.bincount(panel).max() > THIN:
            x = axis_values(table.column(layer.x), x_levels)
            y = axis_values(table.column(layer.y), y_levels)
            series = _series(layer, table, panel_of, len(grid.panels))
            xs, ys, ss = x[rows], y[rows], series[rows]
            order = np.lexsort((xs, ss, panel))
            detail = LineDetail(rows[order], panel[order], xs[order], ys[order], ss[order],
                                len(grid.panels), layer.step,
                                lambda g: _paint(layer, table, g, colors))  # fmt: skip
            if detail.thin.any():
                return detail.points, detail
    if kept is not None and panel_of is not None and layer.facet in ("auto", "include"):
        geom = _merged(layer, table, grid, x_levels, y_levels, colors, steps, panel_of, kept)
    else:
        geom = _marks(layer, table, grid, x_levels, y_levels, colors, steps, panel_of)
    dense = cells or (len(geom.panel) > DENSE and np.bincount(geom.panel).max() > DENSE)
    numbers = x_levels is None and y_levels is None
    if layer.mark == "points" and numbers and cell_colors is not None and dense:
        values = None
        color_col = table.named(layer.color) if layer.color is not None and \
            layer.color in table else None  # fmt: skip
        if color_col is not None and color_col.kind == "number":
            values = color_col.values[geom.rows]
        levels = colors.levels.get(color_col.name) if color_col is not None else None
        name = None if color_col is None else color_col.name
        return geom, PointDetail(geom, len(grid.panels), values, cell_colors, name, levels)
    return geom, None


@dataclass
class _Kept:
    """``load="pages"``, a page turned: the geometry of the rows read before, and how they
    are kept in the rows read now (the kept first, in their order, then the new)."""

    geometry: Geometry
    rows: np.ndarray
    """Each row read before: its row now, or -1 (its panel no longer read)."""
    fresh: int
    """The first row read now (the rows after it: of the panels that came near)."""


def _merged(layer: Layer, table: Table, grid: Grid, x_levels: list[str] | None,
            y_levels: list[str] | None, colors: _ColorScales, steps: dict[str, float],
            panel_of: np.ndarray, kept: _Kept) -> Geometry:  # fmt: skip
    """The geometry of the panels still read, kept (their rows renumbered), and of the rows
    read now, made: each panel's instances depend on its rows alone."""
    import narwhals as nw

    old = kept.geometry
    stay = kept.rows[old.rows] >= 0
    if old.rows_end is not None:
        stay &= kept.rows[old.rows_end] >= 0
    before = old.take(np.flatnonzero(stay))
    end = None if before.rows_end is None else kept.rows[before.rows_end]
    before = replace(before, rows=kept.rows[before.rows], rows_end=end)
    fresh = Table(nw.to_native(table._frame[kept.fresh :]))
    fresh.whole = table.whole
    made = _marks(layer, fresh, grid, x_levels, y_levels, colors, steps, panel_of[kept.fresh :])
    end = None if made.rows_end is None else made.rows_end + kept.fresh
    made = replace(made, rows=made.rows + kept.fresh, rows_end=end)
    both = _concat_geometry(before, made)
    if both is None:
        return _marks(layer, table, grid, x_levels, y_levels, colors, steps, panel_of)
    return both.take(np.argsort(both.panel, kind="stable"))


def _concat_geometry(a: Geometry, b: Geometry) -> Geometry | None:
    """Two geometries' instances, one after the other (None: one has an array the other
    hasn't)."""
    out: list[np.ndarray | None] = []
    for f in fields(Geometry):
        u, v = getattr(a, f.name), getattr(b, f.name)
        if u is None and v is None:
            out.append(None)
        elif u is None or v is None:
            if (a.count if u is None else b.count) > 0:
                return None
            out.append(u if v is None else v)
        else:
            out.append(np.concatenate([u, v]))
    return Geometry(*out)  # ty: ignore[invalid-argument-type]


EQUAL_OFFERED = (0.2, 5.0)
"""The panel shapes for which the settings panel lists equal units."""

BANK_LIMITS = (0.02, 5.0)
"""The flattest and the tallest panels banking gives (height as a multiple of width)."""


def bank_slopes(panel_of: np.ndarray, series: np.ndarray, x: np.ndarray, y: np.ndarray,
                xd: np.ndarray, yd: np.ndarray) -> np.ndarray:  # fmt: skip
    """The absolute slope of each segment of each series in its own panel, in units of its
    panel's ranges (``xd``, ``yd``: each panel's domain): a segment across the whole width
    and up the whole height has slope 1. Segments without a rise or fall are left out."""
    keep = (panel_of >= 0) & np.isfinite(x) & np.isfinite(y)
    p, s, x, y = panel_of[keep], series[keep], x[keep], y[keep]
    order = np.lexsort((x, s, p))
    p, s, x, y = p[order], s[order], x[order], y[order]
    same = (p[1:] == p[:-1]) & (s[1:] == s[:-1])
    dx, dy, at = np.diff(x)[same], np.diff(y)[same], p[:-1][same]
    width = xd[at, 1] - xd[at, 0]
    height = yd[at, 1] - yd[at, 0]
    ok = (dx != 0) & (dy != 0) & (width > 0) & (height > 0)
    return (np.abs(dy[ok]) / height[ok]) / (np.abs(dx[ok]) / width[ok])


def banked_aspect(slopes: np.ndarray) -> float:
    """The height as a multiple of the width that shows the median slope at 45 degrees
    (Cleveland's median absolute slope banking), within ``BANK_LIMITS``."""
    if not len(slopes):
        return 0.62
    return float(np.clip(1.0 / np.median(slopes), *BANK_LIMITS))


def _series(layer: Layer, table: Table, panel_of: np.ndarray | None, npanels: int) -> np.ndarray:
    """Each row's series: its groups' and colour's levels, and its own panel, so that rows
    drawn in other panels too (a margin's, ``facet="all"`` or ``"exclude"``) stay in their
    own panel's line there, not joined to another panel's."""
    codes = series_codes(table, _series_names(layer, table))
    if panel_of is None:  # data without the facet columns: in every panel alike
        return codes
    return codes * (npanels + 1) + (panel_of + 1)


def _split_along(layer: Layer, table: Table) -> Table:
    """A summary's table. One split (coloured) by the boolean column it is drawn along reads
    it as categories in both: a bar for ``False`` and one for ``True``, in their colours."""
    name = layer.color
    if name is not None and name in (layer.x, layer.y) and name in table and \
            table.kind(name) == "number" and table.named_kind(name) == "category":  # fmt: skip
        return table.categorized(name)
    return table


def _warn_user(message: str) -> None:
    """A warning at the line of the user's code that led to it."""
    warnings.warn(message, skip_file_prefixes=(str(Path(__file__).parent),), stacklevel=2)


def _series_names(layer: Layer, table: Table) -> list[str]:
    """The columns splitting a line, area or band into series: its groups, and its colour
    and dash when they hold categories (a number colours a line along its length)."""
    extra = list(layer.group)
    if layer.color is not None and layer.color in table and \
            table.named(layer.color).kind == "category":  # fmt: skip
        extra.append(layer.color)
    if layer.dash_by is not None and layer.dash_by in table and layer.dash_by not in extra \
            and table.named(layer.dash_by).kind == "category":  # fmt: skip
        extra.append(layer.dash_by)
    return extra


def _horizontal(x_levels: list[str] | None, y_levels: list[str] | None) -> bool:
    """Bars along y: categories on y and not on x."""
    return y_levels is not None and x_levels is None


def _ends(layer: Layer, axis: str) -> tuple[str, ...]:
    """A segment's other end's column on the axis (none: its start's)."""
    end = getattr(layer, f"{axis}2", None) if layer.mark == "segment" else None
    return () if end is None else (end,)


def _rug(layer: Layer, table: Table, grid: Grid, x_levels: list[str] | None,
         y_levels: list[str] | None, colors: _ColorScales,
         panel_of: np.ndarray | None) -> Geometry:  # fmt: skip
    """A rug's ticks: each row's value on its axis, and on the other from the panel's edge
    to ``length`` pixels in (``layers.pinned``)."""
    on_x = layer.x is not None
    name = layer.x if on_x else layer.y
    assert name is not None
    values = axis_values(table.column(name), x_levels if on_x else y_levels)
    rows, panel = expand(panel_of, table.n, len(grid.panels), layer.facet, grid.also_of(table))
    v = values[rows]
    keep = np.isfinite(v)
    order = np.argsort(panel[keep], kind="stable")
    rows, panel, v = rows[keep][order], panel[keep][order], v[keep][order]
    edge, tip = np.zeros(len(v)), np.full(len(v), float(layer.size))
    geom = Geometry(panel, v, edge, v.copy(), tip, rows) if on_x else \
        Geometry(panel, edge, v, tip, v.copy(), rows)  # fmt: skip
    geom.rows_end = rows.copy()
    _paint(layer, table, geom, colors)
    return geom


def _marks(layer: Layer, table: Table, grid: Grid, x_levels: list[str] | None,
           y_levels: list[str] | None, colors: _ColorScales, steps: dict[str, float],
           panel_of: np.ndarray | None) -> Geometry:  # fmt: skip
    """A plain layer's instances of these rows, coloured."""
    if layer.mark == "rug":
        return _rug(layer, table, grid, x_levels, y_levels, colors, panel_of)
    assert layer.x is not None
    assert layer.y is not None
    x = axis_values(table.column(layer.x), x_levels)
    y = axis_values(table.column(layer.y), y_levels)
    rows, panel = expand(panel_of, table.n, len(grid.panels), layer.facet, grid.also_of(table))
    if layer.mark == "line":
        geom = line_geometry(rows, panel, x, y, _series(layer, table, panel_of, len(grid.panels)),
                             layer.step)  # fmt: skip
    elif layer.mark == "area":
        geom = area_geometry(rows, panel, x, y, _series(layer, table, panel_of, len(grid.panels)),
                             stack=layer.position in STACKED,
                             fill=layer.position == "fill")  # fmt: skip
    elif layer.mark == "band":
        assert layer.y2 is not None
        upper = axis_values(table.column(layer.y2), y_levels)
        geom = band_geometry(rows, panel, x, y, upper,
                             _series(layer, table, panel_of, len(grid.panels)))  # fmt: skip
    elif layer.mark in ("points", "text"):
        dodged = _dodge_slot(layer, colors)
        slot = 1.0
        if dodged is not None:  # each colour in its slot of the band
            name, slot = dodged
            code = axis_values(table.named(name), colors.levels[name])
            shift = np.where(np.isfinite(code), (code + 0.5) * slot - DODGE_WIDTH / 2, 0.0)
            if x_levels is not None:
                x = x + shift
            else:
                y = y + shift
        if layer.jitter:  # within the bands of a category axis (a dodged colour's slot)
            if x_levels is not None:
                x = jittered(x, np.arange(len(x)), layer.jitter * slot, 1)
            if y_levels is not None:
                y = jittered(y, np.arange(len(y)), layer.jitter * slot, 2)
        geom = point_geometry(rows, panel, x, y)
    elif layer.mark == "segment":
        x2 = axis_values(table.column(layer.x2), x_levels) if layer.x2 else x
        y2 = axis_values(table.column(layer.y2), y_levels) if layer.y2 else y
        geom = segment_geometry(rows, panel, x, y, x2, y2)
    elif layer.mark == "rect":
        x2 = axis_values(table.column(layer.x2), x_levels) if layer.x2 else None
        y2 = axis_values(table.column(layer.y2), y_levels) if layer.y2 else None
        geom = rect_geometry(rows, panel, x, y, x2, y2, x_step=steps["rect_x"],
                             y_step=steps["rect_y"], width=layer.bar_width,
                             height=layer.rect_height)  # fmt: skip
    else:
        codes: np.ndarray | None = None
        ncodes = 0
        color_col = table.named(layer.color) if layer.color is not None and \
            layer.color in table else None  # fmt: skip
        if color_col is not None and color_col.kind == "category":
            levels = colors.levels[color_col.name]
            codes = axis_values(color_col, levels).astype(np.int64)
            ncodes = len(levels)
        horizontal = _horizontal(x_levels, y_levels)
        step = 1.0 if x_levels is not None or horizontal else steps["bars"]
        geom = bar_geometry(rows, panel, x, y, step=step, width=layer.bar_width, codes=codes,
                            ncodes=ncodes, position=layer.position,
                            horizontal=horizontal)  # fmt: skip
        stacked = layer.position == "fill" or (codes is not None and layer.position == "stack")
        if not stacked and layer.position != "identity":
            owner = panel_of[geom.rows] if panel_of is not None and \
                layer.facet in ("all", "exclude") else None  # fmt: skip
            hidden = hidden_bars(geom, owner, horizontal)
            if hidden:
                raise ValueError(_hidden_text(layer, table, grid, geom, hidden, horizontal))
    _paint(layer, table, geom, colors)
    if geom.sizes is not None:  # the largest points first, so they hide no smaller one
        geom = geom.take(np.lexsort((-geom.sizes, geom.panel)))
    return geom


def _hidden_text(layer: Layer, table: Table, grid: Grid, geom: Geometry,
                 hidden: list[np.ndarray], horizontal: bool) -> str:  # fmt: skip
    """Why bars that hide others aren't drawn (``hidden_bars``), and what to do."""
    assert layer.x is not None
    assert layer.y is not None
    place, value = (layer.y, layer.x) if horizontal else (layer.x, layer.y)
    first = min(hidden, key=lambda g: int(geom.rows[g].min()))
    values = table.raw(value)
    shown = ", ".join(_text(values[r]) for r in np.sort(geom.rows[first])[:4])
    where = f"{place}={_text(table.raw(place)[geom.rows[first[0]]])}"
    if len(grid.panels) > 1:
        k = int(geom.panel[first[0]])
        p = grid.panels[k]
        where += f" in panel {_panel_name({'keys': p.keys, 'label': p.label}, k)!r}"
    places = "one place has" if len(hidden) == 1 else f"{len(hidden):,} places have"
    more = ", ..." if len(first) > 4 else ""
    stack = ", or color= a category to stack them"
    if layer.color is not None and layer.color in table:
        kind = table.named(layer.color).kind
        name = layer.color
        stack = "" if kind == "category" else \
            f", or make the colour a category: as_category({name!r})"  # fmt: skip
    return (f"{layer.name}: {places} several rows, and the longest bar would hide the others "
            f"({where}: {value} {shown}{more}). Give stat=\"sum\", \"mean\" or \"median\" for "
            f"one bar of them{stack}. To draw them over each other on purpose: "
            'position="identity"')  # fmt: skip


DODGE_WIDTH = 0.8
"""Dodged points (``points(position="dodge")``): the share of a band their colours' slots
fill, as dodged boxes' and bars' default ``width``."""


def _dodge_slot(layer: Layer, colors: _ColorScales) -> tuple[str, float] | None:
    """A dodged points layer's colour column and each colour's slot (a share of the band);
    None: not dodged (or coloured by the band's own column: one colour a band)."""
    if layer.mark != "points" or layer.position != "dodge" or layer.stat is not None:
        return None  # a summary's points (dodged boxes' outliers) are placed by it
    name = layer.color
    if name is None or name not in colors.levels or name in (layer.x, layer.y):
        return None
    return name, DODGE_WIDTH / max(len(colors.levels[name]), 1)


def _paint(layer: Layer, table: Table, geom: Geometry, colors: _ColorScales) -> None:
    """Each instance's colour from the layer's colour column (none: one colour), and its
    shape, size or dash from theirs."""
    if colors.channels is not None:
        colors.channels.paint(layer, table, geom)
    if layer.color is None or layer.color not in table:
        return
    column = table.named(layer.color)
    if column.kind == "category":
        codes = axis_values(column, colors.levels[column.name]).astype(np.int64)
        palette = np.array([rgba(c) for c in colors.colors(column.name)],
                           dtype=np.uint8).reshape(-1, 4)  # fmt: skip
        geom.codes = codes[geom.rows]
        geom.rgba = palette[geom.codes]
    else:
        values = column.values[geom.rows].astype(np.float64)
        geom.rgba = colors.paint(column.name, values)
        geom.values = values


def _layer_spec(
    layer: Layer,
    geom: Geometry,
    npanels: int,
    buffers: Buffers,
    colors: _ColorScales,
    x_origin: float,
    y_origin: float,
    index: int,
) -> dict[str, Any]:
    """A layer in the spec; ``index`` counts the layers drawn in a default colour before it."""
    pin = pinned(layer)  # a rug's pixels from the edge: not from the axis's origin
    if pin == "x":
        x_origin = 0.0
    elif pin == "y":
        y_origin = 0.0
    coords = np.stack(
        [geom.x0 - x_origin, geom.y0 - y_origin, geom.x1 - x_origin, geom.y1 - y_origin], axis=1
    )
    color: dict[str, Any] = {"rgba": None, "solid": None, "codes": None, "legend": None}
    if geom.rgba is not None:
        color["rgba"] = buffers.add(geom.rgba, "uint8", components=4)
        if layer.color in colors.order:
            color["legend"] = colors.order.index(layer.color)
        if geom.codes is not None:
            color["codes"] = buffers.add(geom.codes, "uint16")
        if geom.values is not None and color["legend"] is not None:  # a range of it selects
            values = slim(geom.values, colors.breaks.get(str(layer.color)) or ())
            color["values"] = buffers.add(values, str(values.dtype))
    elif not _inked(layer):  # (no colour: the theme's text colour)
        solid = layer.color if layer.color is not None else colors.default(layer, index)
        color["solid"] = list(rgba(solid))
    if geom.alphas is not None:  # an opacity column: each mark's, times its colour's alpha
        color["alphas"] = buffers.add(geom.alphas, "uint8")
    widths = None  # a width column: each segment's, a share of the layer's width
    if geom.widths is not None:
        widths = buffers.add(geom.widths, "float32")
    base = None
    if geom.base0 is not None and geom.base1 is not None:
        base = buffers.add(
            np.stack([geom.base0 - y_origin, geom.base1 - y_origin], axis=1), "float64",
            components=2,
        )  # fmt: skip
    return {
        "type": "line" if layer.mark in ("segment", "rug") else layer.mark,
        "pin": pin,
        "name": layer.name,
        "count": geom.count,
        "base": base,
        "coords": buffers.add_tiles(coords)
        if layer.mark == "rect"
        else buffers.add(coords, "float64", components=4),
        "starts": buffers.add(geom.starts(npanels), "uint32"),
        "color": color,
        "width": layer.width,
        "widths": widths,
        "arrow": layer.arrow,
        "swarm": layer.swarm,
        "slot": dodged[1] if (dodged := _dodge_slot(layer, colors)) else None,
        "size": layer.size,
        "opacity": layer.opacity,
        "tooltip": bool(layer.tooltip),
        "context": layer.facet == "exclude",
        "compared": how_compared(layer, geom.rgba is not None),
        "step": layer.step if layer.mark == "line" else None,
        "marker": _marker_spec(layer, geom, buffers),
        "dash": _dash_spec(layer, geom, buffers),
    }


def _marker_spec(layer: Layer, geom: Geometry, buffers: Buffers) -> dict[str, Any] | None:
    """Points of other shapes than a circle, or of a size column: each one's shape code and
    diameter (a share of the layer's ``size``). None: circles of one size."""
    if layer.mark != "points":
        return None
    shape = 0
    if layer.shape is not None and geom.shapes is None and not layer.second:
        shape = shape_code(layer.shape)
    if not shape and geom.shapes is None and geom.sizes is None:
        return None
    return {
        "shape": shape,
        "shapes": None if geom.shapes is None else buffers.add(geom.shapes, "uint8"),
        "sizes": None if geom.sizes is None else buffers.add(geom.sizes, "float32"),
    }


def _dash_spec(layer: Layer, geom: Geometry, buffers: Buffers) -> dict[str, Any] | None:
    """A dashed line's patterns (dash and gap lengths in line widths) and each segment's
    (none: the first). None: solid."""
    if layer.mark != "line":
        return None
    if geom.dashes is not None:
        return {"patterns": [list(p) for p in DASHES.values()],
                "codes": buffers.add(geom.dashes, "uint8")}  # fmt: skip
    if layer.dash:
        return {"patterns": [list(layer.dash)], "codes": None}
    return None


TIP_CELLS = 50_000
"""A layer's tooltip columns go in the spec (no round trip to Python; saved pages show
them) when the rows it draws have at most this many cells of them; more: the widget asks
Python on hover, and a saved page shows only the marks' own values and a number colour's
(``_color_tip``)."""


def _inline_tips(layer: Layer, table: Table, geom: Geometry, buffers: Buffers,
                 label: Callable[[str], str] = str) -> dict[str, Any]:  # fmt: skip
    """A layer's tooltip text, a list per row it draws, and each instance's place in it
    (the columns named by ``label``); none past ``TIP_CELLS``. A format the column can't
    take is refused here, as the layer is drawn."""
    names = _tooltip_columns(layer, table)
    formats = _tip_formats(layer, table)
    if not names:
        return {}
    # the rows in the order the marks first draw them (however the table's are ordered)
    rows_of = geom.rows.reshape(-1)
    used, first, at = np.unique(rows_of, return_index=True, return_inverse=True)
    if len(used) * len(names) > TIP_CELLS:
        return {}
    order = np.argsort(first, kind="stable")
    used = used[order]
    at = np.argsort(order)[at.reshape(-1)]
    columns = [table.raw(name)[used] for name in names]
    fmts = [formats.get(name) for name in names]
    values = [[_tip_text(col[r], f) for col, f in zip(columns, fmts, strict=True)]
              for r in range(len(used))]  # fmt: skip
    rows = buffers.add(at.astype(np.uint32), "uint32")
    return {"tips": {"names": [label(n) for n in names], "values": values}, "tip_rows": rows}


def _width(width: float | str, span: tuple[float, float]) -> dict[str, Any]:
    """A line's ``width=``: one for every segment, or a number column's (each segment's from
    the thinnest of ``span`` to the thickest, px)."""
    lo, hi = (float(v) for v in span)
    if not 0 < lo <= hi:
        raise ValueError(f"width_range: the thinnest and thickest (px), 0 < thinnest <= "
                         f"thickest; got {span!r}")  # fmt: skip
    if isinstance(width, str):
        return {"width": hi, "width_by": width, "width_range": (lo, hi)}
    if not width > 0:
        raise ValueError(f"width is a line's width in px (more than 0), or a number column; "
                         f"got {width!r}")  # fmt: skip
    return {"width": float(width)}


def _opacity(opacity: float | str, span: tuple[float, float]) -> dict[str, Any]:
    """A mark's ``opacity=``: one for every mark, or a number column's (each mark's from
    the faintest of ``span`` to the most opaque)."""
    lo, hi = (float(v) for v in span)
    if not 0 <= lo <= hi <= 1:
        raise ValueError(f"opacity_range: the faintest and most opaque, 0 <= faintest <= "
                         f"most <= 1; got {span!r}")  # fmt: skip
    if isinstance(opacity, str):
        return {"opacity": 1.0, "opacity_by": opacity, "opacity_range": (lo, hi)}
    if not 0 <= opacity <= 1:
        raise ValueError(f"opacity is 0 to 1, or a number column; got {opacity!r}")
    return {"opacity": float(opacity)}


def _tips(tooltip: Sequence[str] | Mapping[str, str | None]) -> dict[str, Any]:
    """A mark's ``tooltip=`` as its layer holds it: the columns, in order, and the formats
    given (a dict: column to a d3-format or strftime string, or None for as it is)."""
    if isinstance(tooltip, str):
        raise TypeError(f"tooltip= is a list of columns or a dict of column to format, got "
                        f"{tooltip!r}; for one column: tooltip=[{tooltip!r}]")  # fmt: skip
    if isinstance(tooltip, Mapping):
        formats: dict[str, str] = {}
        for name, spec in tooltip.items():
            if spec is None:
                continue
            if not isinstance(spec, str):
                raise TypeError(f"tooltip={{{name!r}: ...}}: a format is a string (a "
                                f"d3-format or strftime string) or None, got {spec!r}")  # fmt: skip
            if _number_format_error(spec) and ("%" not in spec or _time_format_error(spec)):
                raise ValueError(f"tooltip={{{name!r}: {spec!r}}}: neither a d3-format "
                                 "string (',.0f', '.2s', '$.2f') nor a strftime one "
                                 "('%b %Y')")  # fmt: skip
            formats[name] = spec
        return {"tooltip": list(tooltip), "tooltip_formats": formats}
    return {"tooltip": list(tooltip)}


def _tip_formats(layer: Layer, table: Table) -> dict[str, Callable[[float], str]]:
    """A layer's tooltip formats, by column, checked against what each column holds."""
    out: dict[str, Callable[[float], str]] = {}
    for name, spec in layer.tooltip_formats.items():
        if name not in table:
            continue
        kind = table.column(name).kind
        if kind == "time":
            if "%" not in spec or _time_format_error(spec):
                raise ValueError(f"tooltip={{{name!r}: {spec!r}}}: {name!r} holds times; give a "
                                 "strftime string such as '%b %Y'")  # fmt: skip
            out[name] = time_format(spec)
        elif kind == "number":
            if _number_format_error(spec):
                raise ValueError(f"tooltip={{{name!r}: {spec!r}}}: {name!r} holds numbers; give "
                                 "a d3-format string such as ',.0f'")  # fmt: skip
            out[name] = number_format(spec)
        else:
            raise ValueError(f"tooltip={{{name!r}: {spec!r}}}: {name!r} holds categories, which "
                             f"are written as they are; give None")  # fmt: skip
    return out


def _color_tip(layer: Layer, table: Table, label: Callable[[str], str]) -> dict[str, Any] | None:
    """How a saved page writes the colour's value in the tooltip of a layer with too many rows
    for ``_inline_tips``, from the values it has: under which name, in which format, and
    whether they are whole numbers (written in full)."""
    name = layer.color
    if name is None or name not in _tooltip_columns(layer, table):
        return None
    if table.column(name).kind != "number":
        return None
    first = next((v for v in table.raw(name)[:1000] if v is not None), None)
    whole = isinstance(first, int | np.integer) and not isinstance(first, bool)
    return {"name": label(name), "format": layer.tooltip_formats.get(name), "whole": whole}


def _tip_text(value: Any, fmt: Callable[[float], str] | None) -> str:
    """A tooltip's value: as its format writes it (a number, or a time as ms since 1970), a
    missing one blank; without a format, as ``_text`` writes it."""
    if fmt is None:
        return _text(value)
    if value is None:
        return ""
    if isinstance(value, np.datetime64):
        return (
            "" if np.isnat(value) else fmt(float(value.astype("datetime64[ms]").astype(np.int64)))
        )
    if isinstance(value, bool | np.bool_):
        return _text(value)
    if isinstance(value, int | float | np.integer | np.floating):
        return "" if math.isnan(float(value)) else fmt(float(value))
    return _text(value)


def _tooltip_columns(layer: Layer, table: Table) -> list[str]:
    """A layer's tooltip columns: those asked for, and a number colour column."""
    names = list(layer.tooltip)
    if layer.mark == "band" and layer.stat is None:
        names = [n for n in (layer.y, layer.y2) if n is not None] + names
    color = layer.color
    if color is not None and color in table and color not in names:
        names += [color] if table.named(color).kind == "number" else []
    for name in (
        layer.shape,
        layer.dash_by,
        layer.size_by,
        layer.opacity_by,
        layer.width_by,
    ):  # what a colour doesn't say
        if name is not None and name in table and name not in names and name != color:
            names.append(name)
    return names


def _text_spec(
    layer: Layer,
    table: Table,
    geom: Geometry,
    npanels: int,
    buffers: Buffers,
    x_origin: float,
    y_origin: float,
) -> dict[str, Any]:
    """A text layer: points, and their labels as UTF-8 with offsets."""
    assert layer.text is not None
    raw = table.raw(layer.text)
    labels = [_text(raw[r]).encode("utf-8") for r in geom.rows]
    offsets = np.zeros(len(labels) + 1, dtype=np.uint32)
    np.cumsum([len(b) for b in labels], out=offsets[1:])
    data = np.frombuffer(b"".join(labels), dtype=np.uint8) if labels else np.zeros(0, np.uint8)
    coords = np.stack([geom.x0 - x_origin, geom.y0 - y_origin], axis=1)
    return {
        "type": "text",
        "name": layer.name,
        "count": geom.count,
        "coords": buffers.add(coords, "float64", components=2),
        "starts": buffers.add(geom.starts(npanels), "uint32"),
        "labels": buffers.add(data, "uint8"),
        "offsets": buffers.add(offsets, "uint32"),
        "colors": None if geom.rgba is None else buffers.add(geom.rgba, "uint8", components=4),
        "color": None if layer.color is None or layer.color in table else list(rgba(layer.color)),
        "size": layer.size,
        "align": layer.align,
        "dx": layer.dx,
        "dy": layer.dy,
        "opacity": layer.opacity,
        "context": layer.facet == "exclude",
        "repel": layer.repel,
    }


def _rules_of(layer: Layer, table: Table, grid: Grid, kind: AxisKind, levels: list[str] | None,
              extent: Extent) -> tuple[list[float], list[int]]:  # fmt: skip
    """A rule from data: each row's position, in its panel (and a margin's), or −1 (every
    panel: the table has no facet columns); added to the axis's extent there."""
    name = layer.x if layer.axis == "x" else layer.y
    assert name is not None
    column = table.column(name)
    if (column.kind == "category") != (kind == "band"):
        what = "categories" if kind == "band" else "numbers or times"
        raise ValueError(f"rule(data, {layer.axis}={name!r}): the {layer.axis} axis holds "
                         f"{what}, the column {column.kind}s")  # fmt: skip
    if kind == "time" and column.kind != "time":
        raise ValueError(f"rule(data, {layer.axis}={name!r}): the {layer.axis} axis holds "
                         "times; give a column of dates or datetimes")  # fmt: skip
    values = axis_values(column, levels)
    panel_of = grid.assign(table)
    if panel_of is None:
        finite = values[np.isfinite(values)]
        extent.add_everywhere(finite.tolist())
        return finite.tolist(), [-1] * len(finite)
    rows, panel = expand(panel_of, table.n, len(grid.panels), "auto", grid.also_of(table))
    v = values[rows]
    keep = np.isfinite(v)
    v, panel = v[keep], panel[keep]
    extent.add(panel, v)
    return v.tolist(), panel.astype(int).tolist()


def _rule_spec(layer: Layer, values: list[float], panels: list[int] | None,
               origin: float) -> dict[str, Any]:  # fmt: skip
    """A rule layer: its lines' positions, and (from data) each one's panel (−1: every
    panel; none given: each line in every panel)."""
    return {
        "type": "rule",
        "name": layer.name,
        "axis": layer.axis,
        "values": [v - origin for v in values],
        "panels": panels,
        "color": list(rgba(layer.color or MISSING_COLOR)),
        "width": layer.width,
        "dash": layer.dash,
    }


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float | np.floating):
        return f"{float(value):.6g}"
    if isinstance(value, np.datetime64):
        return str(value).replace("T", " ")
    return str(value)


def _cell(value: Any) -> str:
    """A value in the table view: as a tooltip shows it, a missing number blank."""
    if isinstance(value, float | np.floating) and np.isnan(value):
        return ""
    if isinstance(value, np.datetime64) and np.isnat(value):
        return ""
    return _text(value)


def _span(extent: Extent, scale: str | None) -> tuple[float, float] | None:
    """The data's range on an axis, over every panel, in its values (a scale undone)."""
    lo = float(np.nanmin(extent.lo, initial=np.inf))
    hi = float(np.nanmax(extent.hi, initial=-np.inf))
    if not (np.isfinite(lo) and np.isfinite(hi)):
        return None
    if scale is not None:
        lo, hi = (float(v) for v in inverse(scale, np.array([lo, hi])))
    return lo, hi


def _aspect_of(aspect: Any) -> float | str | None:
    """An aspect checked: positive, ``"bank"``, ``"equal"`` or None."""
    number = isinstance(aspect, int | float) and not isinstance(aspect, bool)
    if aspect not in (None, "bank", "equal") and not (number and aspect > 0):
        raise ValueError(f"aspect must be positive, 'bank' or 'equal', got {aspect!r}")
    return aspect


MOVED_ARGS = {"share_x": ("x", "share"), "share_y": ("y", "share"), "x_scale": ("x", "scale"),
              "y_scale": ("y", "scale"), "x_title": ("x", "title"),
              "y_title": ("y", "title")}  # fmt: skip
"""The constructor's arguments (and the properties) that went into ``axis()``: the axis and
the argument each became."""

MOVED_METHODS = ("share", "scale", "limits", "format")
"""The methods that went into ``axis()``."""


def _moved_message(name: str, value: Any = ...) -> str:
    """Where an axis's setting went, for code written before ``axis()``: the call to make."""
    if name in MOVED_ARGS:
        axis, arg = MOVED_ARGS[name]
        shown = "..." if value is ... else literal(value)
        return f'{name} is now set with axis(): t.axis("{axis}", {arg}={shown})'
    legend = "; a colour legend's: t.legend(format=...)" if name == "format" else ""
    return (f'{name}() is now axis(), one axis a call: t.axis("x", {name}=...), '
            f'"y" or "both"{legend}')  # fmt: skip


def _share_given(share: Share) -> bool | str:
    """A share mode as ``axis(share=...)`` takes it."""
    return True if share == "all" else False if share == "none" else share


def _scale_given(scale: str, reverse: bool) -> str | tuple[str, str]:
    """A scale as ``axis(scale=...)`` takes it."""
    if not reverse:
        return scale
    return "reverse" if scale == "linear" else (scale, "reverse")


def _given_only(function: Callable[..., Any], kwargs: Mapping[str, Any]) -> dict[str, Any]:
    """The arguments that differ from ``function``'s defaults (``code()``: what was
    given)."""
    import inspect

    params = inspect.signature(function).parameters
    out = {}
    for name, value in kwargs.items():
        default = params[name].default if name in params else inspect.Parameter.empty
        try:
            if default is not inspect.Parameter.empty and type(value) is type(default) \
                    and value == default:  # fmt: skip
                continue
        except (TypeError, ValueError):  # values that don't compare plainly (arrays)
            pass
        out[name] = value
    return out


SHAPES: dict[float, str] = {0.5: "Wide (2:1)", 0.75: "4:3", 1: "Square", 1.5: "Tall (2:3)"}
"""The settings panel's panel shapes: height over width, and as width:height."""


def _shape_label(aspect: float) -> str:
    """A panel shape (height over width) as width:height, ``5:4``, when it is one of small
    numbers, else as the multiple."""
    ratio = Fraction(1 / aspect).limit_denominator(16)
    if math.isclose(float(ratio), 1 / aspect, rel_tol=1e-9):
        return f"{ratio.numerator}:{ratio.denominator}"
    return f"Height {aspect:g} × width"


COLOR_LEVELS = 30
"""The settings panel's colour columns: a category column with at most this many levels."""


SHARE_NAMES: dict[Any, str] = {True: "Shared", False: "Free", "row": "Per row",
                               "col": "Per column", "page": "Per page",
                               "sliced": "Sliced (one width)"}  # fmt: skip
"""The settings panel's names for the ways a scale is shared."""


def _offered(value: Any, options: Iterable[tuple[Any, str]]) -> bool:
    """``value`` is one of ``options`` (1 and 1.0 alike, but 1 is not True)."""
    return any(o == value and isinstance(o, bool) == isinstance(value, bool)
               for o, _ in options)  # fmt: skip


def _pixels(name: str, value: Any) -> Any:
    """A height in pixels, checked: a positive number, or None."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, numbers.Real) or not value > 0:
        raise ValueError(f"{name} must be a positive number of pixels, or None; got {value!r}")
    return value
