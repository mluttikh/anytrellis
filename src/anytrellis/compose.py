"""Different plots in one figure: ``a | b`` side by side, ``a / b`` one under the other,
``concat(a, b, c, d, cols=2)`` a grid, nested as deep as you like; ``None`` in it is an empty
cell.

One layout everywhere, so the notebook, a saved page and an image agree: a grid of
``cols`` columns as wide as ``widths`` say (shares of the width left after the gaps),
``GAP`` px between plots, each row as high as its highest plot and each plot at its top.
In a notebook it is an ipywidgets ``GridBox`` of the plots' widgets (marimo: stacks of
them), in a page a CSS grid of their embeds (linked plots stay linked), in an image their
SVGs side by side (``figure.py``).

Its plots' panels line up (``align``, decision 0018): the panels' left and right edges in
a column, their tops in a row, and in a row the plots whose height is free (no
``height``, ``panel_height`` or ``aspect``) as high as the highest of them. Each plot is
laid out three times: as it is (where its panels would be), framed (its panels moved to
the column's and row's edges) and stretched (as high as the row's), each step from the
one before alone, so the browser's plots (align.ts) reach the same place as an image.

``legend="collect"`` shows the plots' legends once, under the figure (patchwork's
``guides="collect"``): each plot draws none of its own, and a legend several plots have is
shown once. In the browser a click on it chooses its entries in every plot that has it
(figurelegend.ts); in an image it is drawn under the plots (``figure.figure_legend``).

``share_x`` / ``share_y`` give plots one range on an axis (Altair's ``resolve_scale``):
``True`` every plot, ``"row"`` those in a row, ``"col"`` those in a column. The range covers
each plot's own over all its panels (``axis(limits=)`` included), and every panel of those
plots takes it, whatever their own ``axis(share=)``. Python works it out and sends it in each
plot's spec (``Shared``), so a notebook, a page and an image agree; a plot changed later
gives its peers the new range. The plots sharing an axis read it alike too: an ``axis()``
setting that changes how it reads (format, spacing, every, ticks, minor, labels and angle,
period) one plot gives, those that don't give their own take (the first in the figure's).

``share_color`` does the same for colours (``SharedColors``, decision 0041), column by column:
the plots coloured by a column of the same name have one scale for it.
"""

from __future__ import annotations

import html
import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, fields
from pathlib import Path
from typing import TYPE_CHECKING, Any, Union

import numpy as np

from anytrellis.data import MISSING_LABEL, natural_order
from anytrellis.styling import NumberScale

if TYPE_CHECKING:
    from anytrellis.figure import Frame
    from anytrellis.plot import Trellis
    from anytrellis.scales import Range

GAP = 24
"""Space between the plots (CSS px), across and down."""

TITLE_SPACE = 8
"""Space under a figure's title (CSS px)."""

Item = Union["Trellis", "Concat"]

SHARES = ("none", "all", "row", "col")
"""How a figure shares an axis's range among its plots (``share_mode``)."""


def share_mode(value: bool | str, axis: str) -> str:
    """``False``: each plot its own; ``True``: one for all; ``"row"``, ``"col"``."""
    if value is True or value is False:
        return "all" if value else "none"
    if value in SHARES:
        return str(value)
    raise ValueError(f"share_{axis} must be True, False, 'row' or 'col', got {value!r}")


class Shared:
    """Plots that share a range on an axis in a figure: each one's own range over all its
    panels (``Trellis._own``), joined, given to every panel of each (``Trellis._joined``).
    A plot belongs to the group its figure last gave it (``Trellis._sharing``)."""

    def __init__(self, axis: str, plots: list[Trellis], key: str) -> None:
        self.axis = axis
        self.plots = plots
        self.key = key
        """Its name in the browser, where its plots zoom together (figurezoom.ts): the
        figure's id, the axis and its place among the figure's groups."""
        self._busy = False

    def members(self) -> list[Trellis]:
        """Its plots that are still its: not given to another figure's group since."""
        return [p for p in self.plots if p._sharing.get(self.axis) is self]

    def range(self, plots: list[Trellis]) -> tuple[float, float] | None:
        """The range that holds each plot's own, or None: nothing to share (categories,
        the same in each)."""
        owns: list[Range] = []
        for plot in plots:
            plot._scene()  # its own range, as built
            own = plot._own.get(self.axis)
            if own is not None:
                owns.append(own)
        if not owns:
            return None
        axis = self.axis
        kinds = sorted({own.kind for own in owns})
        if len(kinds) > 1:
            raise ValueError(f"share_{axis}: the plots' {axis} axes are of different kinds "
                             f"({', '.join(kinds)}), which can't share a range; give them "
                             f"the same scale, or leave share_{axis} off")  # fmt: skip
        if kinds == ["band"]:
            if len({own.levels for own in owns}) > 1:
                raise ValueError(f"share_{axis}: the plots' {axis} axes hold different "
                                 "categories; give them the same ones (order(), or filter "
                                 f"the data), or leave share_{axis} off")  # fmt: skip
            return None
        return (min(own.lo for own in owns), max(own.hi for own in owns))

    def apply(self) -> None:
        """Give each plot the range and the axis's settings (``Trellis._axis_look``), built
        again where either changed."""
        if self._busy:  # a plot built again, telling the group: it has the range already
            return
        self._busy = True
        try:
            plots = self.members()
            target = self.range(plots) if len(plots) > 1 else None
            key = None if target is None else self.key
            for plot in plots:
                look = plot._axis_look(self.axis)
                same_look = plot._looked.get(self.axis, {}) == look
                if (same_look and plot._joined.get(self.axis) == target
                        and plot._join_keys.get(self.axis) == key):  # fmt: skip
                    continue
                plot._looked[self.axis] = look
                if target is None or key is None:
                    plot._joined.pop(self.axis, None)
                    plot._join_keys.pop(self.axis, None)
                else:
                    plot._joined[self.axis] = target
                    plot._join_keys[self.axis] = key
                plot._changed()
        finally:
            self._busy = False


@dataclass(frozen=True)
class ColorJoin:
    """A colour column's scale as the plots of a figure share it: a category column's
    levels and palettes, or a number column's way, range and steps; its legend's title and
    format, for the plots that give none."""

    kind: str
    title: str
    format: str | None = None
    levels: tuple[str, ...] = ()
    palette: tuple[str, ...] = ()
    named: tuple[tuple[str, str], ...] = ()
    numbers: NumberScale = NumberScale()  # noqa: RUF009 - frozen
    range: tuple[float, float] = (0.0, 1.0)
    breaks: tuple[float, ...] | None = None


class SharedColors:
    """Plots that share their colours in a figure: each colour column that two or more of
    them have (by its name) on one scale over all their data (``Trellis._joined_colors``).
    A plot belongs to the group its figure last gave it, as with an axis (``Shared``)."""

    def __init__(self, plots: list[Trellis]) -> None:
        self.plots = plots
        self._busy = False

    def members(self) -> list[Trellis]:
        """Its plots that are still its: not given to another figure's group since."""
        return [p for p in self.plots if p._sharing.get("color") is self]

    def joins(self) -> dict[str, tuple[ColorJoin, list[Trellis]]]:
        """Each shared column's scale, and the plots that have it."""
        having: dict[str, list[Trellis]] = {}
        for plot in self.members():
            plot._scene()  # its own columns, as built
            for name in plot._colors.order:
                # (a horizon's bands have their own; differences are not the values)
                if name not in plot._colors.fixed and name not in plot._minus_names():
                    having.setdefault(name, []).append(plot)
        return {n: (_color_join(n, ps), ps) for n, ps in having.items() if len(ps) > 1}

    def apply(self) -> bool:
        """Give each plot its columns' shared scales, built again where they changed;
        whether any column is shared."""
        if self._busy:  # a plot built again, telling the group: it has the scales already
            return True
        self._busy = True
        try:
            joins = self.joins()
            for plot in self.members():
                target = {n: join for n, (join, plots) in joins.items()
                          if any(p is plot for p in plots)}  # fmt: skip
                if target != plot._joined_colors:
                    plot._joined_colors = target
                    plot._changed()
            return bool(joins)
        finally:
            self._busy = False


def _color_join(name: str, plots: list[Trellis]) -> ColorJoin:
    """The scale of colour column ``name`` over the data of ``plots``, which all have it."""
    scales = [p._colors for p in plots]
    kinds = sorted({s.kinds[name] for s in scales})
    if len(kinds) > 1:
        raise ValueError(f"share_color: column {name!r} holds different kinds in the plots "
                         f"({', '.join(kinds)}); make them the same (as_category() reads "
                         "numbers as categories), or leave share_color off")  # fmt: skip
    titles = [p._own_legend_title(s.order.index(name), name)
              for p, s in zip(plots, scales, strict=True)]  # fmt: skip
    title = next((t for t in titles if t != name), name)
    if kinds == ["category"]:
        given = {tuple(p._palette()) for p in plots if p.palette is not None}
        if len(given) > 1:
            raise ValueError(f"share_color: the plots give {name!r} different palettes; give "
                             "palette= to one of them, or the same to each")  # fmt: skip
        levels = _joined_levels([s.own.levels[name] for s in scales])
        named: dict[str, str] = {}
        for plot in plots:
            for level, color in plot._named_colors.items():
                if level in levels and named.setdefault(level, color) != color:
                    raise ValueError(f"share_color: the plots' palettes give {level!r} "
                                     f"different colours ({named[level]}, {color})")  # fmt: skip
        palette = given.pop() if given else tuple(plots[0]._palette())
        return ColorJoin("category", title, levels=levels, palette=palette,
                         named=tuple(named.items()))  # fmt: skip
    numbers = _joined_numbers(name, plots)
    ranges = [s.own.ranges[name] for s in scales]
    lo, hi = numbers.span(float(min(r[0] for r in ranges)), float(max(r[1] for r in ranges)))
    values = None
    if numbers.scale == "quantile":
        if any(name in s.unread for s in scales):
            raise ValueError("share_color: a quantile scale needs every row's value; with "
                             "load='pages' use scale='binned'")  # fmt: skip
        values = np.concatenate([v for s in scales for v in s.values[name]])
    breaks = numbers.breaks(lo, hi, values)
    return ColorJoin(
        kinds[0],
        title,
        format=next((p._formats["color"] for p in plots if "color" in p._formats), None),
        numbers=numbers,
        range=(lo, hi),
        breaks=None if breaks is None else tuple(breaks),
    )


def _joined_numbers(name: str, plots: list[Trellis]) -> NumberScale:
    """The ``colormap()`` settings of ``plots`` as one: each setting from the plots that
    give it, which must agree."""
    out: dict[str, Any] = {}
    for field in fields(NumberScale):
        for plot in plots:
            value = getattr(plot._number_scale, field.name)
            if value != field.default and out.setdefault(field.name, value) != value:
                raise ValueError(
                    f"share_color: the plots colour {name!r} by different settings: "
                    f"colormap({field.name}=...) is {out[field.name]!r} in one and {value!r} "
                    "in another; give it to one of them, or the same to each"
                )
    return NumberScale(**out)


def _joined_levels(lists: list[tuple[str, ...]]) -> tuple[str, ...]:
    """Every plot's categories, each once: in their natural order when each plot's are, else
    in the order of the first plot that has another (``order()``, an Enum's), the others'
    before the category they come before; missing last."""
    bare = [[v for v in levels if v != MISSING_LABEL] for levels in lists]
    given = [levels for levels in bare if levels != natural_order(levels)]
    if not given:
        out = natural_order({v for levels in bare for v in levels})
    else:
        out = list(given[0])
        for levels in [*given[1:], *(b for b in bare if b not in given)]:
            waiting: list[str] = []
            for v in levels:
                if v not in out:
                    waiting.append(v)
                    continue
                at = out.index(v)
                out[at:at] = waiting
                waiting = []
            out += waiting
    missing = [MISSING_LABEL] if any(MISSING_LABEL in levels for levels in lists) else []
    return (*out, *missing)


class Concat:
    """Plots in one figure, side by side and one under another: made by ``a | b``,
    ``a / b`` or ``concat()``. Shown in a notebook, saved as one page (``save_html``) or
    one image (``save_svg``, ``save_png``)."""

    def __init__(
        self,
        items: Sequence[Item | None],
        *,
        cols: int | None = None,
        widths: Sequence[float] | None = None,
        title: str | None = None,
        align: bool = True,
        legend: str = "keep",
        share_x: bool | str = False,
        share_y: bool | str = False,
        share_color: bool | str = False,
    ) -> None:
        from anytrellis.plot import Trellis

        items = list(items)
        if all(item is None for item in items):
            raise ValueError("concat() needs a plot or more")
        for item in items:
            if item is not None and not isinstance(item, Trellis | Concat):
                raise TypeError(
                    "concat() takes Trellis plots, concat()s and None (an empty cell), "
                    f"got {type(item).__name__}"
                )
        cols = len(items) if cols is None else cols
        if not (isinstance(cols, int) and cols >= 1):
            raise ValueError(f"cols must be a whole number from 1, got {cols!r}")
        cols = min(cols, len(items))
        if widths is None:
            widths = [1.0] * cols
        widths = [float(w) for w in widths]
        if len(widths) != cols or not all(w > 0 for w in widths):
            raise ValueError(
                f"widths must be {cols} numbers above 0 (one per column), got {widths}"
            )
        if title is not None and not isinstance(title, str):
            raise TypeError(f"title must be a string, got {type(title).__name__}")
        if not isinstance(align, bool):
            raise TypeError(f"align must be True or False, got {align!r}")
        if legend not in ("keep", "collect"):
            raise ValueError(f'legend must be "keep" or "collect", got {legend!r}')
        self.items: list[Item | None] = items
        """The plots (and figures) in it, row by row; None: an empty cell."""
        self.cols = cols
        """How many columns."""
        self.widths = widths
        """Each column's share of the width."""
        self.title = title
        """The figure's title, over its plots (None: none)."""
        self.align = align
        """Line its plots' panels up (False: each plot as it is alone)."""
        self.legend = legend
        """``"collect"``: its plots' legends shown once, under it; ``"keep"``: each plot's
        own."""
        self.share_x = share_mode(share_x, "x")
        """How its plots share an x range: ``"none"``, ``"all"``, ``"row"``, ``"col"``."""
        self.share_y = share_mode(share_y, "y")
        """How its plots share a y range (as ``share_x``)."""
        self.share_color = share_mode(share_color, "color")
        """How its plots share their colours (as ``share_x``)."""
        self._group = uuid.uuid4().hex
        self._widget: Any = None

    def share(self, x: bool | str | None = None, y: bool | str | None = None,
              color: bool | str | None = None) -> Concat:  # fmt: skip
        """One range on an axis, or one colour scale, for its plots: ``True`` every plot,
        ``"row"`` the plots in each row, ``"col"`` those in each column, ``False`` each its
        own (the default).

        ```python
        (cars | trucks).share(y=True)       # both plots' y from the lowest to the highest
        concat(a, b, c, d, cols=2).share(x="col", y="row")
        (measured | modeled).share(color=True)  # a value, the same colour in both
        ```

        The range holds each plot's own over all its panels (``axis(limits=)`` included),
        and every panel of the plots takes it, whatever their own ``axis(share=)``. Colours
        are shared column by column (``concat(share_color=)``). Returns the figure.
        """
        if x is not None:
            self.share_x = share_mode(x, "x")
        if y is not None:
            self.share_y = share_mode(y, "y")
        if color is not None:
            self.share_color = share_mode(color, "color")
        return self

    # ---- making figures ----------------------------------------------------------------

    def __or__(self, other: Item) -> Concat:
        return beside(self, other)

    def __ror__(self, other: Item) -> Concat:
        return beside(other, self)

    def __truediv__(self, other: Item) -> Concat:
        return under(self, other)

    def __rtruediv__(self, other: Item) -> Concat:
        return under(other, self)

    @property
    def plots(self) -> list[Trellis]:
        """Every plot in it, nested figures' too, row by row."""
        out: list[Trellis] = []
        for item in self._filled():
            out += item.plots if isinstance(item, Concat) else [item]
        return out

    def _filled(self) -> list[Item]:
        """Its items without the empty cells."""
        return [item for item in self.items if item is not None]

    def _rows(self) -> list[list[Item | None]]:
        return [self.items[i : i + self.cols] for i in range(0, len(self.items), self.cols)]

    def _bare(self) -> bool:
        """A plain row or column to add to: no title, its columns alike, aligned, each
        plot's legend its own."""
        return (self.title is None and len(set(self.widths)) <= 1 and self.align
                and self.legend == "keep"
                and self.share_x == self.share_y == self.share_color == "none")  # fmt: skip

    def _cell(self, index: int) -> dict[str, Any] | None:
        """What the browser needs to line item ``index`` up with the others (a plot's), or
        None: not aligned."""
        if not self.align or isinstance(self.items[index], Concat):
            return None
        return {"group": self._group, "row": index // self.cols, "col": index % self.cols}

    def _collects(self, collected: bool) -> bool:
        """It shows its plots' legends (not a figure around it, ``collected``)."""
        return self.legend == "collect" and not collected

    def _places(self) -> dict[int, dict[str, Any] | None]:
        """Each plot's place, nested figures' too, by ``id``: its cell to line up in
        (``_cell``: its own figure's), and the figure that collects its legend
        (``legend``: the outermost that does) with its place among that figure's plots
        (``order``); None: neither."""
        out: dict[int, dict[str, Any] | None] = {}

        def walk(fig: Concat, collect: str | None) -> None:
            collect = collect or (fig._group if fig.legend == "collect" else None)
            for i, item in enumerate(fig.items):
                if isinstance(item, Concat):
                    walk(item, collect)
                    continue
                if item is None:
                    continue
                place = dict(fig._cell(i) or {})
                if collect:
                    place["legend"] = collect
                out[id(item)] = place or None

        walk(self, None)
        for k, plot in enumerate(self.plots):
            place = out.get(id(plot))
            if place and "legend" in place:
                place["order"] = k
        return out

    def _share_groups(self, axis: str) -> list[list[Trellis]]:
        """The groups of plots that share a range on ``axis`` (or, ``"color"``, their
        colours), by its figures' (nested ones' too) ``share_x`` and the like: groups with a
        plot in common are one."""
        lines: list[list[Trellis]] = []

        def plots_of(items: Sequence[Item | None]) -> list[Trellis]:
            return [p for it in items if it is not None
                    for p in (it.plots if isinstance(it, Concat) else [it])]  # fmt: skip

        def walk(fig: Concat) -> None:
            mode = getattr(fig, f"share_{axis}")
            if mode == "all":
                lines.append(fig.plots)
            elif mode == "row":
                lines.extend(plots_of(row) for row in fig._rows())
            elif mode == "col":
                lines.extend(plots_of(fig.items[c :: fig.cols]) for c in range(fig.cols))
            for item in fig.items:
                if isinstance(item, Concat):
                    walk(item)

        walk(self)
        # join the lines that meet in a plot
        groups: list[list[Trellis]] = []
        for line in lines:
            ids = {id(p) for p in line}
            met = [g for g in groups if any(id(p) in ids for p in g)]
            merged = [p for g in met for p in g] + line
            groups = [g for g in groups if not any(g is m for m in met)]
            groups.append(list({id(p): p for p in merged}.values()))
        return [g for g in groups if len(g) > 1]

    def _share_scales(self) -> None:
        """Give its plots their shared ranges (``Shared``) and colours; a plot it doesn't
        share an axis (or the colours) of has its own again."""
        self._share_colors()
        for axis in ("x", "y"):
            groups = [Shared(axis, plots, f"{self._group}-{axis}{i}")
                      for i, plots in enumerate(self._share_groups(axis))]  # fmt: skip
            group_of = {id(p): g for g in groups for p in g.plots}
            for plot in self.plots:
                group = group_of.get(id(plot))
                if group is not None:
                    plot._sharing[axis] = group
                elif plot._sharing.pop(axis, None) is not None:  # its own again
                    borrowed = plot._looked.pop(axis, None) not in (None, plot._axis_look(axis))
                    if axis in plot._joined or borrowed:
                        plot._joined.pop(axis, None)
                        plot._join_keys.pop(axis, None)
                        plot._changed()
            for group in groups:
                group.apply()

    def _share_colors(self) -> None:
        """Give its plots their shared colours (``SharedColors``), or their own again."""
        groups = [SharedColors(plots) for plots in self._share_groups("color")]
        group_of = {id(p): g for g in groups for p in g.plots}
        for plot in self.plots:
            group = group_of.get(id(plot))
            if group is not None:
                plot._sharing["color"] = group
            elif plot._sharing.pop("color", None) is not None and plot._joined_colors:
                plot._joined_colors = {}
                plot._changed()
        shared = [group.apply() for group in groups]
        if groups and not any(shared):
            columns = sorted({n for g in groups for p in g.plots for n in p._colors.order})
            raise ValueError("share_color: no two of the plots are coloured by a column of the "
                             f"same name (their colour columns: {columns or 'none'}); rename "
                             "one, or leave share_color off")  # fmt: skip

    # ---- in a notebook -------------------------------------------------------------------

    @property
    def widget(self) -> Any:
        """The figure in Jupyter: an ipywidgets ``GridBox`` of the plots' widgets."""
        if self._widget is None:
            self._share_scales()  # before the plots' widgets are made: each built once
            self._widget = self._box(False)
        self._place_widgets()
        return self._widget

    def _box(self, collected: bool) -> Any:
        """Its ipywidgets: a ``GridBox`` of its plots' widgets (and of nested figures'),
        under its title and over its legend (``collected``: a figure around it shows it)."""
        import ipywidgets as widgets

        from anytrellis.widget import FigureLegendWidget

        collects = self._collects(collected)
        children = [item._box(collected or collects) if isinstance(item, Concat)
                    else widgets.Box() if item is None else item.widget
                    for item in self.items]  # fmt: skip
        grid = widgets.GridBox(children, layout=widgets.Layout(
            grid_template_columns=_columns(self.widths), grid_gap=f"{GAP}px",
            align_items="flex-start", width="100%"))  # fmt: skip
        parts: list[Any] = []
        if self.title is not None:
            parts.append(widgets.HTML(_title_html(self.title)))
        parts.append(grid)
        if collects:
            parts.append(FigureLegendWidget(_legend_hub=self._group))
        if len(parts) == 1:
            return grid
        return widgets.VBox(parts, layout=widgets.Layout(width="100%"))

    def _place_widgets(self) -> None:
        """Tell each plot's widget its place (``_places``), nested figures' too, and give
        the plots their shared ranges."""
        self._share_scales()
        places = self._places()
        for plot in self.plots:
            plot.widget._figure = places.get(id(plot))  # ty: ignore[invalid-assignment]  # allow_none

    def _repr_mimebundle_(self, **kwargs: Any) -> Any:
        return self.widget._repr_mimebundle_(**kwargs)

    def _display_(self) -> Any:
        """What marimo shows: stacks of the plots' widgets."""
        self._place_widgets()
        return self._stacks(False)

    def _stacks(self, collected: bool) -> Any:
        """marimo's stacks of its plots (``collected``: a figure around it shows its
        legend)."""
        import marimo as mo

        from anytrellis.widget import FigureLegendWidget

        collects = self._collects(collected)
        rows = []
        for row in self._rows():
            shown = [item._stacks(collected or collects) if isinstance(item, Concat)
                     else mo.md("") if item is None else item._display_()
                     for item in row]  # fmt: skip
            shown += [mo.md("") for _ in range(self.cols - len(row))]  # a short last row
            rows.append(mo.hstack(shown, widths=list(self.widths), gap=GAP / 16, align="start"))
        body = rows[0] if len(rows) == 1 else mo.vstack(rows, gap=GAP / 16)
        parts = [mo.Html(_title_html(self.title))] if self.title is not None else []
        parts.append(body)
        if collects:
            parts.append(mo.ui.anywidget(FigureLegendWidget(_legend_hub=self._group)))
        return body if len(parts) == 1 else mo.vstack(parts, gap=0)

    # ---- a page --------------------------------------------------------------------------

    def _embed_html(self, links: dict[int, list[dict[str, Any]]] | None = None,
                    places: dict[int, dict[str, Any] | None] | None = None,
                    collected: bool = False) -> str:  # fmt: skip
        """The figure's ``<div>``: a CSS grid of its plots' embeds (each with its marks'
        keys when it is linked, ``links``: a link's payloads, made once per link; and its
        place, ``places``), and its legend under them when it collects them."""
        from anytrellis.linking import saved_links

        if links is None:
            links = {}
        if places is None:  # the whole figure (not one inside another): its ranges first
            self._share_scales()
            places = self._places()
        collects = self._collects(collected)
        cells = []
        for item in self.items:
            if item is None:
                cells.append("<div></div>")
                continue
            if isinstance(item, Concat):
                inner = item._embed_html(links, places, collected or collects)
            else:
                group = item._link_group
                payload = None
                if group is not None:
                    if id(group) not in links:
                        links[id(group)] = saved_links(group)
                    payload = links[id(group)][group.plots.index(item)]
                inner = item._embed_html(payload, figure=places.get(id(item)))
            cells.append(f"<div style='min-width:0'>{inner}</div>")
        style = (f"display:grid;grid-template-columns:{_columns(self.widths)};"
                 f"gap:{GAP}px;align-items:start")  # fmt: skip
        grid = f"<div style='{html.escape(style)}'>{''.join(cells)}</div>"
        # its plots start together, a link's selection shown in each (standalone.ts)
        linked = any(p._link_group is not None for p in self.plots)
        kind = "anytrellis-concat anytrellis-link" if linked else "anytrellis-concat"
        title = _title_html(self.title) if self.title is not None else ""
        legend = (f"<div class='anytrellis-figure-legend' data-legend='{self._group}'></div>"
                  if collects else "")  # fmt: skip
        return f"<div class='{kind}'>{title}{grid}{legend}</div>"

    def embed_html(self) -> str:
        """The figure as an HTML ``<div>`` to put in a page of your own, on one line, as
        ``Trellis.embed_html``; linked plots stay linked. The page loads the code
        ``save_bundle`` writes, once."""
        return self._embed_html().replace("\n", " ")  # (a title's; the data has none)

    def to_html(self, *, title: str | None = None) -> str:
        """The figure as one standalone HTML page: data and code inside, no kernel needed;
        linked plots stay linked."""
        from anytrellis.plot import page_html

        name = title or self.title or next((p.title for p in self.plots if p.title), None)
        return page_html(self._embed_html(), name or "anytrellis")

    def save_html(self, path: str | Path, *, title: str | None = None) -> Path:
        """Write ``to_html`` to a file; returns its path.

        ```python
        (scatter | counts).save_html("cars.html")
        ```
        """
        out = Path(path)
        out.write_text(self.to_html(title=title), encoding="utf-8")
        return out

    # ---- an image ----------------------------------------------------------------------

    def _width(self) -> float:
        """The width it was last shown at (its plots', laid out), else ``DEFAULT_WIDTH`` a
        column (at least ``DEFAULT_WIDTH``)."""
        from anytrellis.figure import DEFAULT_WIDTH

        shown = {i: self._shown_width(item) for i, item in enumerate(self.items)
                 if item is not None}  # fmt: skip
        known = {i: w for i, w in shown.items() if w is not None}
        if len(known) == len(shown):
            # a column of a share `s` of the width less the gaps: the whole, from each plot
            total = max(w * sum(self.widths) / self.widths[i % self.cols] for i, w in known.items())
            return total + GAP * (self.cols - 1)
        return max(DEFAULT_WIDTH, DEFAULT_WIDTH / 2 * self.cols + GAP * (self.cols - 1))

    @staticmethod
    def _shown_width(item: Item) -> float | None:
        if isinstance(item, Concat):
            known = [Concat._shown_width(i) for i in item._filled()]
            return item._width() if all(w is not None for w in known) else None
        view = getattr(item, "_view", None) or {}
        width = view.get("width")
        return float(width) if width else None

    def _aligned(self, col_w: list[float],
                 legends: bool = True) -> dict[int, tuple[Frame, float | None]]:  # fmt: skip
        """Each plot's frame and height (None: its own) in an image, its column ``col_w``
        wide, lining its panels up with the others' (align.ts: the browser's); ``legends``:
        False, the plots drawn without theirs."""
        from anytrellis.figure import Frame, figure_box
        from anytrellis.plot import Trellis

        if not self.align:
            return {}
        # a plot with a panel opened: as it is alone (the browser's too)
        plots = {i: item for i, item in enumerate(self.items)
                 if isinstance(item, Trellis) and item.focused is None}  # fmt: skip
        cols = self.cols
        width = {i: col_w[i % cols] for i in plots}
        natural = {i: figure_box(p, width[i], legends=legends) for i, p in plots.items()}
        frames = {}
        for i in plots:
            col = [b for j, b in natural.items() if j % cols == i % cols]
            row = [b for j, b in natural.items() if j // cols == i // cols]
            frames[i] = Frame(max(b.left for b in col), max(b.top for b in row),
                              max(b.right for b in col))  # fmt: skip
        framed = {i: figure_box(p, width[i], frame=frames[i], legends=legends)
                  for i, p in plots.items()}  # fmt: skip
        out: dict[int, tuple[Frame, float | None]] = {}
        for i, p in plots.items():
            box = framed[i]
            peers = [b.height for j, b in framed.items() if j // cols == i // cols and b.free]
            target = max(peers) if box.free else box.height
            height = None
            if target > box.height:
                # as much higher as the panels must be, and again for what rounding lost
                height = box.total + target - box.height
                got = figure_box(p, width[i], height, frames[i], legends).height
                if got != target:
                    height += target - got
            out[i] = (frames[i], height)
        return out

    def _columns_px(self, width: float) -> list[float]:
        """Its columns' widths in ``width`` px."""
        room = width - GAP * (self.cols - 1)
        return [room * w / sum(self.widths) for w in self.widths]

    def _fitting(self, width: float, collected: bool = False) -> float:
        """``width``, or as much more as gives each plot the width its panels need, the
        columns' shares kept."""
        from anytrellis.figure import figure_box

        legends = not (collected or self._collects(collected))
        for _ in range(5):  # (a wider figure may line up a little differently)
            col_w = self._columns_px(width)
            aligned = self._aligned(col_w, legends)
            more = 1.0
            for i, item in enumerate(self.items):
                if item is None:
                    continue
                w = col_w[i % self.cols]
                if isinstance(item, Concat):
                    need = item._fitting(w, not legends)
                else:
                    frame, height = aligned.get(i, (None, None))
                    need = figure_box(item, w, height, frame, legends).width
                more = max(more, need / w)
            if more <= 1:
                break
            gaps = GAP * (self.cols - 1)
            width = math.ceil((width - gaps) * more + gaps)
        return width

    def _svg_parts(self, width: float, theme: str, ids: str,
                   collected: bool = False) -> tuple[list[str], float]:  # fmt: skip
        """Its plots' SVGs, placed (``<svg x y>`` elements), and the height they take, with
        its legend under them when it collects them (``collected``: a figure around it
        does, its plots drawn without theirs)."""
        from anytrellis.figure import (
            FONT_SIZE,
            HEADER,
            THEMES,
            TITLE,
            _n,
            figure_legend,
            figure_svg,
            fit,
        )

        th = THEMES[theme]
        col_w = self._columns_px(width)
        col_x = [sum(col_w[:c]) + GAP * c for c in range(self.cols)]
        collects = self._collects(collected)
        legends = not (collected or collects)
        aligned = self._aligned(col_w, legends)
        out: list[str] = []
        y = 0.0
        if self.title is not None:
            size = FONT_SIZE * TITLE
            text = html.escape(fit(self.title, width - 16, size, bold=True))
            out.append(f'<text x="8" y="{_n(1 + HEADER / 2 + 0.35 * size)}" '
                       f'font-size="{_n(size)}" font-weight="600" fill="{th["text"]}">'
                       f"{text}</text>")  # fmt: skip
            y = HEADER + TITLE_SPACE
        n = 0
        for r, row in enumerate(self._rows()):
            tallest = 0.0
            for c, item in enumerate(row):
                key = f"{ids}p{n}-"
                n += 1
                if item is None:
                    continue
                w = col_w[c]
                if isinstance(item, Concat):
                    parts, h = item._svg_parts(w, theme, key, not legends)
                    body = "".join(parts)
                    out.append(f'<svg x="{_n(col_x[c])}" y="{_n(y)}" width="{_n(w)}" '
                               f'height="{_n(h)}" overflow="visible">{body}</svg>')  # fmt: skip
                else:
                    frame, height = aligned.get(n - 1, (None, None))
                    svg = figure_svg(item, width=w, height=height, theme=theme, ids=key,
                                     frame=frame, legends=legends)  # fmt: skip
                    h = float(svg.split('height="', 1)[1].split('"', 1)[0])
                    head = '<svg xmlns="http://www.w3.org/2000/svg" '
                    out.append(svg.replace(head, f'<svg x="{_n(col_x[c])}" y="{_n(y)}" ', 1))
                tallest = max(tallest, h)
            y += tallest + (GAP if r < len(self._rows()) - 1 else 0)
        if collects:  # under the plots, as the page's (figurelegend.ts)
            legend, h = figure_legend(self.plots, width, theme, f"{ids}l-")
            if legend:
                head = '<svg xmlns="http://www.w3.org/2000/svg" '
                out.append(legend.replace(head, f'<svg x="0" y="{_n(y)}" ', 1))
                y += h
        return out, y

    def _svg(self, width: float | None, theme: str) -> str:
        from anytrellis.figure import FONT, FONT_SIZE, THEMES, _n

        if theme not in THEMES:
            raise ValueError(f"theme must be one of {list(THEMES)}, got {theme!r}")
        width = float(width or self._width())
        least = 100 * self.cols + GAP * (self.cols - 1)
        if width < least:
            raise ValueError(
                f"width must be at least {least} px for {self.cols} columns, got {width}"
            )
        self._share_scales()
        width = self._fitting(width)
        parts, height = self._svg_parts(width, theme, "")
        names = [p.title for p in self.plots if p.title]
        label = self.title or "; ".join(names) or f"{len(self.plots)} plots"
        w, h = _n(width), _n(height)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
                f'viewBox="0 0 {w} {h}" font-family="{FONT}" font-size="{_n(FONT_SIZE)}" '
                f'role="img"><title>{html.escape(label)}</title>'
                f'<rect width="100%" height="100%" fill="{THEMES[theme]["bg"]}"/>'
                f"{''.join(parts)}</svg>")  # fmt: skip

    def _image_svg(self, width: float | str | None, theme: str) -> tuple[str, str | None]:
        """The figure's SVG at a width in CSS pixels or a length (``"180mm"``), and the
        unit for print it was given in (None: pixels)."""
        from anytrellis.figure import length, note_widened

        w, unit = length(width, "width")
        svg = self._svg(w, theme)
        note_widened(svg, w)
        return svg, unit

    def save_svg(self, path: str | Path, *, width: float | str | None = None,
                 theme: str = "light") -> Path:  # fmt: skip
        """Write the figure as one SVG image, drawn in Python as each plot's ``save_svg``
        draws it, the plots where the notebook and the page put them; returns its path.

        Args:
            path: The file to write.
            width: The image's width in CSS pixels (default: as it was last shown, else
                400 a column, at least 800), or a length for print (``"180mm"``, as
                ``Trellis.save_svg``); each row is as high as its plots.
            theme: ``"light"`` or ``"dark"``.
        """
        from anytrellis.figure import print_size

        svg, unit = self._image_svg(width, theme)
        out = Path(path)
        out.write_text(print_size(svg, unit), encoding="utf-8")
        return out

    def save_png(self, path: str | Path, *, width: float | str | None = None,
                 theme: str = "light", scale: float | None = None,
                 dpi: float | None = None) -> Path:  # fmt: skip
        """Write the figure as a PNG image, as ``save_svg`` draws it, with ``scale`` pixels
        per CSS pixel (default 2) or ``dpi`` pixels per inch, recorded in the PNG; returns
        its path. Needs ``resvg-py``: ``pip install "anytrellis[png]"``."""
        from anytrellis.figure import THEMES, png_scale, svg_to_png

        zoom = png_scale(scale, dpi)
        svg, _ = self._image_svg(width, theme)
        out = Path(path)
        out.write_bytes(svg_to_png(svg, zoom, THEMES[theme]["bg"]))
        return out

    def save_pdf(self, path: str | Path, *, width: float | str | None = None,
                 theme: str = "light") -> Path:  # fmt: skip
        """Write the figure as one vector PDF, as ``save_svg`` draws it (``Trellis.save_pdf``);
        returns its path. Needs ``vl-convert-python``: ``pip install "anytrellis[pdf]"``."""
        from anytrellis.figure import svg_to_pdf

        svg, _ = self._image_svg(width, theme)
        out = Path(path)
        out.write_bytes(svg_to_pdf(svg))
        return out

    def __repr__(self) -> str:
        shape = f"{self.cols} column{'s' if self.cols != 1 else ''}"
        title = f", title={self.title!r}" if self.title else ""
        blank = len(self.items) - len(self._filled())
        empty = f", {blank} empty" if blank else ""
        return f"Concat({len(self.items)} items in {shape}{empty}{title})"


def concat(*plots: Item | None, cols: int | None = None, widths: Sequence[float] | None = None,
           title: str | None = None, align: bool = True, legend: str = "keep",
           share_x: bool | str = False, share_y: bool | str = False,
           share_color: bool | str = False) -> Concat:  # fmt: skip
    """Plots (or figures) in one figure: a row of them, or a grid of ``cols`` columns,
    filled row by row.

    ```python
    from anytrellis import concat

    concat(scatter, counts)                       # side by side, as scatter | counts
    concat(a, b, c, d, cols=2)                    # a grid: two rows of two
    concat(a, None, b, c, cols=2)                 # its top right cell empty
    concat(scatter, counts, widths=[2, 1], title="Cars")  # the first twice as wide
    concat(measured, modeled, share_color=True, legend="collect")  # one scale, one legend
    ```

    Args:
        plots: The plots, and figures made by ``concat``, ``|`` or ``/``. ``None`` leaves
            a cell empty; it counts for ``cols`` and ``widths`` as a plot does.
        cols: How many columns (default: every plot in one row; 1: one under another).
        widths: Each column's share of the width (default: equal).
        title: The figure's title, over its plots.
        align: Line the plots' panels up: their left and right edges in a column, their
            tops in a row, and in a row those whose height is free (no ``height``,
            ``panel_height`` or ``aspect``) as high as the highest of them. False: each
            plot as it is alone.
        legend: ``"collect"``: the plots' legends shown once, under the figure (a legend
            several plots have, once); a click on an entry chooses it in every plot that
            has it. ``"keep"``: each plot shows its own.
        share_x: One x range for the plots: ``True`` every plot, ``"row"`` those in each
            row, ``"col"`` those in each column; ``False`` (the default) each its own. The
            range holds each plot's own over all its panels, and every panel takes it.
        share_y: One y range for the plots, as ``share_x``.
        share_color: One colour scale for the plots (``True``, ``"row"``, ``"col"``, as
            ``share_x``), for each colour column that two or more of them have, by its name:
            a number column's range, and its steps, over all their data; a category the same
            colour in each. ``colormap()``, ``palette=``, the legend's title and format given
            to one plot hold for those that give none; ``colormap()`` settings and palettes
            that differ are an error. The legends stay each plot's: ``legend="collect"``
            shows the one they share once.
    """
    return Concat(plots, cols=cols, widths=widths, title=title, align=align, legend=legend,
                  share_x=share_x, share_y=share_y, share_color=share_color)  # fmt: skip


def _sides(a: Item, b: Item, sign: str) -> tuple[Item, Item]:
    """Both sides of ``a | b`` or ``a / b``, neither of them None: there it is a function
    that forgot to return its plot, rather than an empty cell."""
    if a is None or b is None:
        raise TypeError(f"a side of {sign} is None, not a plot; for an empty cell use "
                        "concat(plot, None)")  # fmt: skip
    return a, b


def beside(left: Item, right: Item) -> Concat:
    """``left | right``: a row; a plain row on either side is added to, not nested."""
    items: list[Item | None] = []
    for side in _sides(left, right, "|"):
        row = isinstance(side, Concat) and side._bare() and len(side._rows()) == 1
        items += side.items if row else [side]  # type: ignore[union-attr]
    return Concat(items)


def under(top: Item, bottom: Item) -> Concat:
    """``top / bottom``: a column; a plain column on either side is added to, not nested."""
    items: list[Item | None] = []
    for side in _sides(top, bottom, "/"):
        column = isinstance(side, Concat) and side._bare() and side.cols == 1
        items += side.items if column else [side]  # type: ignore[union-attr]
    return Concat(items, cols=1)


def _columns(widths: Sequence[float]) -> str:
    """CSS grid columns: shares of the width less the gaps, none wider than its share."""
    return " ".join(f"minmax(0,{w:g}fr)" for w in widths)


def _title_html(title: str) -> str:
    """A figure's title, as a plot's own (widget.css .atr-title)."""
    from anytrellis.figure import FONT_SIZE, HEADER, TITLE

    style = (f"font-weight:600;font-size:{FONT_SIZE * TITLE:g}px;line-height:{HEADER}px;"
             f"padding:0 8px;margin-bottom:{TITLE_SPACE}px")  # fmt: skip
    return f"<div class='anytrellis-concat-title' style='{style}'>{html.escape(title)}</div>"
