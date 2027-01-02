"""Linked plots: a selection made in one plot shows in the others.

```python
import anytrellis as at

scatter = at.Trellis(cars).points(x="weight", y="mpg")
counts = at.Trellis(cars).hist(x="horsepower")
at.link(scatter, counts)       # brush cars in the scatter: their share of each bin fills
```

A brush drawn in one plot (or ``select()``) selects
rows of its data; the other plots highlight the same rows: the rows of the same table (the
same object passed as data), or with ``on=`` the rows sharing those columns' values, from
any table. Points, lines and boxes of those rows light up, the rest fade; a histogram's bars
fill to the share of their count that is selected. A brush in another plot of the link takes
over: the first plot's brush goes, and it shows the new selection in turn. With
``combine="all"`` each plot keeps its own, and the rows in all of them are highlighted: each
plot is sent what the *others* select (``_show_in``) and narrows that by its own brush itself,
so the plot brushed doesn't wait for Python.

A plot reading pages (``load="pages"``) links with ``on=``: its selection is a query, read
as the keys chosen; another's selection lights up the rows of its pages read, and its
summaries count the rows of the keys chosen in the database.

In a notebook, Python relays the selection. ``Link.save_html`` writes the plots to one page
that links them without Python: each mark carries the keys of its rows (a row's place in
its table, or with ``on=`` its values' code), and the page highlights the marks whose keys
the selection chooses, as Python would.
"""

from __future__ import annotations

import html
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import numpy as np

from anytrellis.codec import packed
from anytrellis.selection import brush_parts, link_keys

if TYPE_CHECKING:
    from anytrellis.data import Table
    from anytrellis.plot import Trellis

Masks = dict[int, "np.ndarray | dict[int, np.ndarray] | None"]
"""Per layer of a plot (``id`` of the layer as given): the rows of its data highlighted, or
None (its data is not linked: drawn as it is); a summary from the database (``load="pages"``):
per part (``id``), how many rows each of its rows stands for are highlighted."""

Chosen = list[tuple["Table", "np.ndarray"]]
"""The rows a plot's selection picks: of each table, a mask."""


class Link:
    """Plots linked by ``link()``: a selection in one shows in all."""

    def __init__(self, plots: Sequence[Trellis], on: str | Sequence[str] | None,
                 combine: Literal["all"] | None = None) -> None:  # fmt: skip
        from anytrellis.plot import Trellis

        plots = list(plots)
        if len(plots) < 2:
            raise ValueError("link() needs two plots or more")
        for p in plots:
            if not isinstance(p, Trellis):
                raise TypeError(f"link() takes Trellis plots, got {type(p).__name__}")
            if p._link_group is not None:
                raise ValueError(f"{p!r} is linked already: unlink() it first")
        if len({id(p) for p in plots}) != len(plots):
            raise ValueError("a plot is given twice")
        self.plots = plots
        self.on: tuple[str, ...] = (on,) if isinstance(on, str) else tuple(on or ())
        if not self.on and any(p._load == "pages" for p in plots):
            raise ValueError(
                "a plot reading pages (load='pages') links by the values of columns: give "
                "on= (its rows are in the database: not the same rows as another's)"
            )
        self._combine = combine_of(combine, "plot")
        self._chosen: dict[int, Chosen] = {}
        """Per plot (its place) with a selection of its own, the one made last at the end: the
        rows it selects, of its tables, and its queries' keys, read."""
        self._inside: int | None = None
        """Of several selections, how many rows or keys are in all (``_count``)."""
        self._busy = False
        self._keys: dict[tuple[int, ...], tuple[list[Table], list[np.ndarray | None]]] = {}
        for p in plots:
            p._link_group = self
            p._read_link_columns()
        # selections made already: all of them, or the first plot's
        made = [p for p in plots if p._current_selection() is not None]
        for p in made if self._combine else made[:1]:
            self._changed(p)
        self._tell()

    @property
    def combine(self) -> Literal["all"] | None:
        """What selections in several plots do: ``"all"`` (the rows in all of them) or None (a
        new one replaces the last). Set it to switch, as the button in the plots' headers does;
        from ``"all"`` to None, the selection made last stays."""
        return self._combine

    @combine.setter
    def combine(self, value: Literal["all"] | None) -> None:
        self._combine = combine_of(value, "plot")
        if self._combine is None and len(self._chosen) > 1:
            self._keep_only(list(self._chosen)[-1])
            self._relay()
        else:
            self._tell()

    def unlink(self) -> None:
        """Each plot on its own again (a plot's own brush stays; highlights go)."""
        self._chosen = {}
        for p in self.plots:
            p._link_group = None
            p._show_linked()
            p._linked_counts = {}
            self._unlight(p)

    def clear(self) -> None:
        """Nothing selected, in any plot of the link."""
        self._keep_only(None)
        self._relay()

    def _keep_only(self, place: int | None) -> None:
        """The other plots' selections go (None: every plot's)."""
        self._chosen = {k: v for k, v in self._chosen.items() if k == place}
        self._busy = True
        try:
            for i, p in enumerate(self.plots):
                if i != place and p._current_selection() is not None:
                    p._set_selection(None)
        finally:
            self._busy = False

    def _changed(self, plot: Trellis) -> None:
        """``plot``'s own selection changed (a brush in the browser, or ``select()``)."""
        if self._busy:
            return
        place = self._place(plot)
        had = self._chosen.pop(place, None)
        if plot._current_selection() is None:
            if had is None:
                return
        else:
            self._chosen[place] = self._rows_of(plot)  # the last now
            if self._combine is None:
                self._keep_only(place)
        self._relay(moved=plot)

    def _redrawn(self) -> None:
        """A plot of the link changed (a layer added, another column): the rows its selection
        picks, or the marks showing another's, may be others."""
        if self._chosen:
            self._chosen = {i: self._rows_of(self.plots[i]) for i in self._chosen}
            self._relay()

    def _relay(self, moved: Trellis | None = None) -> None:
        """Show in each plot what the others select: in all of them, and narrowed by its own
        brush where it has one. ``moved``: the plot whose selection changed, if only that: what
        the others select is as it was."""
        for p in self.plots:
            if p is not moved or self._combine is None:
                self._show_in(p)
        self._tell()

    def _show_in(self, plot: Trellis) -> None:
        """Highlight in ``plot`` what the other plots select (again: it reads other rows,
        ``load="pages"``)."""
        place = self._place(plot)
        others = [chosen for i, chosen in self._chosen.items() if i != place]
        if others:
            plot._set_highlight(self._masks_for(plot, others))
        else:
            self._unlight(plot)

    @staticmethod
    def _unlight(plot: Trellis) -> None:
        plot._linked_keys = None
        plot._set_highlight(None)

    def _place(self, plot: Trellis) -> int:
        return next(i for i, p in enumerate(self.plots) if p is plot)

    def _tell(self) -> None:
        """Each plot's header says what it is now."""
        self._inside = self._count() if len(self._chosen) > 1 else None
        for p in self.plots:
            p._show_linked()

    def _state(self, plot: Trellis) -> dict[str, Any]:
        """What ``plot``'s header says of the link: whether selections are combined, how many
        there are, how many of them are other plots', and, of several plots', what is in all."""
        made = {i: len(brush_parts(self.plots[i]._current_selection() or {}))
                for i in self._chosen}  # fmt: skip
        n = sum(made.values())
        state: dict[str, Any] = {"combine": self._combine, "selections": n, "noun": self._noun,
                                 "others": n - made.get(self._place(plot), 0)}  # fmt: skip
        if self._inside is not None:
            state["count"] = self._inside
        return state

    @property
    def _noun(self) -> str:
        """What a selection of the link is counted in: rows, or values of the ``on`` columns."""
        return values_of(self.on) if self.on else "rows"

    def _count(self) -> int:
        """How many rows, or with ``on=`` how many different keys, are in all selections."""
        groups = list(self._chosen.values())
        if self.on:
            picked, _ = self._picked(groups, [])
            return 0 if picked is None else int(picked.sum())
        total = 0
        for native in {id(t.native): t.native for g in groups for t, _ in g}.values():
            mask = _in_all(groups, native)
            total += 0 if mask is None else int(mask.sum())
        return total

    def _rows_of(self, plot: Trellis) -> Chosen:
        """The rows ``plot``'s own selection picks."""
        return plot._selected_masks() + self._queried(plot)

    def _queried(self, source: Trellis) -> list[tuple[Table, np.ndarray]]:
        """The keys of the rows a plot reading pages selects, read (distinct)."""
        import narwhals as nw

        from anytrellis.data import Table

        out = []
        for whole, query in source._selected_queries():
            if not all(name in whole for name in self.on):
                continue
            frame = nw.from_native(query)
            if isinstance(frame, nw.DataFrame):
                frame = frame.lazy()
            keys = Table(nw.to_native(frame.select(*self.on).unique().collect()))
            out.append((keys, np.ones(keys.n, dtype=bool)))
        return out

    def _picked(self, groups: list[Chosen], tables: list[Table]
                ) -> tuple[np.ndarray | None, list[np.ndarray | None]]:  # fmt: skip
        """``on=``: which keys every selection of ``groups`` has (None: none of their data has
        the columns), by the integers standing for them in ``tables``, given too."""
        keys = self._link_keys([t for g in groups for t, _ in g] + tables)
        size = max((int(k.max(initial=-1)) for k in keys if k is not None), default=-1) + 1
        every: np.ndarray | None = None
        at = 0
        for group in groups:
            picked = None
            for (_, mask), k in zip(group, keys[at : at + len(group)], strict=True):
                if k is not None:
                    picked = np.zeros(size, dtype=bool) if picked is None else picked
                    picked[k[mask]] = True
            at += len(group)
            if picked is not None:
                every = picked if every is None else every & picked
        return every, keys[at:]

    def _masks_for(self, plot: Trellis, groups: list[Chosen]) -> Masks:
        """The rows of ``plot``'s layers' data that every selection of ``groups`` picks."""
        layers = plot._mark_layers()
        if not self.on:  # the same rows of the same table
            return {id(lr): _in_all(groups, plot._table(lr).native) for lr in layers}
        from anytrellis.layers import SUMMARIES

        out: Masks = {}
        # a summary from the database (load="pages"): the rows of the keys chosen, counted
        counted = [lr for lr in layers if plot._on_page(lr) and lr.mark in SUMMARIES]
        layers = [lr for lr in layers if lr not in counted]
        if any(plot._on_page(lr) for lr in plot._mark_layers()):
            plot._scene()  # (the rows of the pages around the one shown, read)
            values = self._values(groups)
            plot._linked_keys = (self.on, values)
            for layer in counted:
                out[id(layer)] = plot._linked_summary(layer, self.on, values)
        picked, keys = self._picked(groups, [plot._table(lr) for lr in layers])
        for layer, k in zip(layers, keys, strict=True):
            out[id(layer)] = None if k is None or picked is None else picked[k]
        return out

    def _values(self, groups: list[Chosen]) -> list[tuple[Any, ...]]:
        """The keys every selection of ``groups`` has, as values of the ``on`` columns."""
        first = next((g for g in groups
                      if any(all(n in t for n in self.on) for t, _ in g)), None)  # fmt: skip
        if first is None:
            return []
        if len(groups) > 1:
            picked, keys = self._picked(groups, [t for t, _ in first])
            first = [(t, m if k is None or picked is None else m & picked[k])
                     for (t, m), k in zip(first, keys, strict=True)]  # fmt: skip
        return _chosen_keys(first, self.on)

    def _link_keys(self, tables: list[Table]) -> list[np.ndarray | None]:
        """``link_keys`` of these tables (the same integer for the same values), kept while
        the tables are the same: a brush dragged asks for them many times a second, for each
        plot of the link."""
        ids = tuple(id(t) for t in tables)
        kept = self._keys.pop(ids, None)
        if kept is None:
            kept = (list(tables), link_keys(tables, self.on))
        self._keys[ids] = kept  # (the last asked for at the end)
        while len(self._keys) > 2 * len(self.plots) + 2:
            del self._keys[next(iter(self._keys))]
        return kept[1]

    def embed_html(self, *, cols: int = 1) -> str:
        """The linked plots as an HTML ``<div>`` to put in a page of your own, on one line,
        as ``Trellis.embed_html``, linked in the browser. ``cols``: the plots side by side,
        as many in a row. The page loads the code ``save_bundle`` writes, once."""
        return self._embed_html(cols)

    def to_html(self, *, title: str | None = None, cols: int = 1) -> str:
        """The linked plots as one standalone HTML page, linked in the browser: a selection
        in one highlights its rows in the others, with no kernel. ``cols``: the plots side
        by side, as many in a row."""
        from anytrellis.plot import page_html

        name = title or next((p.title for p in self.plots if p.title), "anytrellis")
        return page_html(self._embed_html(cols), name)

    def save_html(self, path: str | Path, *, title: str | None = None, cols: int = 1) -> Path:
        """Write ``to_html`` to a file; returns its path.

        ```python
        both = at.link(scatter, counts)
        both.save_html("cars.html")            # one under the other
        both.save_html("cars.html", cols=2)    # side by side
        ```
        """
        out = Path(path)
        out.write_text(self.to_html(title=title, cols=cols), encoding="utf-8")
        return out

    def _embed_html(self, cols: int = 1) -> str:
        """The plots' ``<div class="anytrellis-embed">`` elements, in a grid of ``cols``
        columns, each with its marks' keys: a page that loads ``standalone.js`` once links
        them (the documentation's pages)."""
        if not (isinstance(cols, int) and cols >= 1):
            raise ValueError(f"cols must be a whole number from 1, got {cols!r}")
        links = saved_links(self)
        embeds = "".join(f"<div style='min-width:0'>{p._embed_html(link)}</div>"
                         for p, link in zip(self.plots, links, strict=True))  # fmt: skip
        style = f"display:grid;grid-template-columns:repeat({cols},minmax(0,1fr));gap:24px"
        return f"<div class='anytrellis-link' style='{html.escape(style)}'>{embeds}</div>"

    def __repr__(self) -> str:
        on = f", on={list(self.on)}" if self.on else ""
        combine = f", combine={self._combine!r}" if self._combine else ""
        return f"Link({len(self.plots)} plots{on}{combine})"


def combine_of(value: Any, where: str) -> Literal["all"] | None:
    """``combine=`` as given, of the selections of each ``where`` (plot, panel)."""
    if value is not None and value != "all":
        raise ValueError(
            f'combine= is "all" (what is in every {where}\'s selection) or None (a new selection '
            f"replaces the last), got {value!r}"
        )
    return value


def values_of(names: Sequence[str]) -> str:
    """What selections joined by these columns are counted in."""
    return f"values of {' and '.join(names)}"


def _in_all(groups: list[Chosen], native: Any) -> np.ndarray | None:
    """The rows of a table that every selection drawn from it picks (None: none is)."""
    every: np.ndarray | None = None
    for group in groups:
        masks = [m for t, m in group if t.native is native]
        if masks:
            picked = np.logical_or.reduce(masks)
            every = picked if every is None else every & picked
    return every


def saved_links(link: Link) -> list[dict[str, Any]]:
    """Each plot's ``link`` payload for a saved page: the group, how many keys there are,
    and per spec layer the keys of its marks' rows (uint32, ``packed``): a plain mark's row's
    (``keys``, and a line's end's, ``ends``), a summary's rows' (``starts`` per mark into
    ``members``; ``share``: a histogram's bar fills to the share selected); None: a layer
    not linked (a rule, text, data without the link's columns). The rows are those the
    saved page draws (``Trellis._saved_entries``): a ``load="pages"`` plot's read a chunk of
    panels at a time, never every row at once."""
    plans = [p._saved_entries(link.on) for p in link.plots]
    tables: dict[int, Table] = {}
    for entries in plans:
        for e in entries:
            if e.geom is not None and e.table is not None:
                tables.setdefault(id(e.table), e.table)
    keys: dict[int, np.ndarray | None] = {}
    if link.on:
        found = link_keys(list(tables.values()), link.on)
        keys = dict(zip(tables, found, strict=True))
    else:  # the same table (the same object): a row's place in it
        offsets: dict[int, int] = {}
        at = 0
        for k, table in tables.items():
            native = id(table.native)
            if native not in offsets:
                offsets[native] = at
                at += table.n
            keys[k] = offsets[native] + np.arange(table.n, dtype=np.int64)
    size = max((int(k.max(initial=-1)) + 1 for k in keys.values() if k is not None), default=0)
    group = uuid.uuid4().hex[:12]
    out = []
    for entries in plans:
        layers: list[dict[str, Any] | None] = []
        for e in entries:
            geom, part = e.geom, e.part
            k = None if geom is None or e.table is None or e.user.mark == "text" \
                else keys.get(id(e.table))  # fmt: skip
            if k is None or geom is None:
                layers.append(None)
            elif part is None or e.members is None:
                ends = None if geom.rows_end is None else _keys(k[geom.rows_end])
                layers.append({"keys": _keys(k[geom.rows]), "ends": ends})
            else:
                # each mark's summary row's source rows, one after another
                starts = e.members.starts
                first, length = starts[geom.rows], np.diff(starts)[geom.rows]
                bounds = np.r_[0, np.cumsum(length)]
                place = np.repeat(first - bounds[:-1], length) + np.arange(bounds[-1])
                share = part.layer.stat == "hist" and part.layer.mark in ("bars", "rect")
                members = k[e.members.rows[place]]
                layers.append({"starts": _keys(bounds), "members": _keys(members),
                               "share": bool(share)})  # fmt: skip
        out.append({"group": group, "size": size, "layers": layers, "combine": link.combine,
                    "noun": link._noun})  # fmt: skip
    return out


def _keys(values: np.ndarray) -> str:
    return packed(np.asarray(values, dtype="<u4").tobytes())


def _chosen_keys(chosen: list[tuple[Table, np.ndarray]],
                 on: tuple[str, ...]) -> list[tuple[Any, ...]]:  # fmt: skip
    """The distinct values of the ``on`` columns of the rows chosen (Python values)."""
    out: dict[tuple[Any, ...], None] = {}
    for table, mask in chosen:
        if not all(name in table for name in on) or not mask.any():
            continue
        rows = np.flatnonzero(mask)
        values = [np.asarray(table.values(name), dtype=object)[rows] for name in on]
        out.update(dict.fromkeys(zip(*values, strict=True)))
    return list(out)


def link(*plots: Trellis, on: str | Sequence[str] | None = None,
         combine: Literal["all"] | None = None) -> Link:  # fmt: skip
    """Link plots: a selection made in one shows in all of them.

    ```python
    at.link(scatter, counts)                 # the same table: the same rows
    at.link(by_year, by_country, on="iso")   # any tables: rows with the same "iso"
    at.link(scatter, counts, combine="all")  # select in both: the rows in both selections
    ```

    Args:
        plots: Two plots or more, each in one link at most.
        on: Column(s) whose values identify a thing across the plots' tables: selecting
            rows selects every row sharing their values. Default: the plots draw the same
            table (the same object), and a selection is its rows.
        combine: What a selection does while another plot has one. None: it replaces that.
            ``"all"``: each plot keeps its own, and the rows in all of them are highlighted
            (with ``on=``, those whose key is in all of them). The reader can switch in the
            header of a plot with a selection, and ``Link.combine`` in Python.

    Returns:
        The link: ``unlink()`` it to set the plots apart again.
    """
    return Link(plots, on, combine)


def highlight_message(
    entries: list[Any], masks: Masks | None
) -> tuple[dict[str, Any], list[bytes]]:
    """The ``highlight`` message for a plot's drawn layers (``(user layer, part, geometry)``
    per spec layer): per layer a mask of its instances (bits, the first in the lowest bit of
    the first byte), a histogram bar's selected
    share (float32), or None (drawn as it is)."""
    if masks is None:
        return {"type": "highlight", "layers": None}, []
    layers: list[dict[str, Any] | None] = []
    buffers: list[bytes] = []
    selected = total = 0
    for user, part, geom in entries:
        rows = masks.get(id(user)) if geom is not None else None
        if rows is None or geom is None:
            layers.append(None)
            continue
        if part is None:
            assert isinstance(rows, np.ndarray)
            hit = rows[geom.rows]
            if geom.rows_end is not None:
                hit = hit | rows[geom.rows_end]
            value, kind = hit, "mask"
        else:
            if isinstance(rows, dict):  # a summary from the database: its rows' counts
                found = rows.get(id(part))
                if found is None:
                    layers.append(None)
                    continue
                count, sizes = found, _sizes(part, len(found))
            else:  # a summary's row: the share of the rows it stands for that are selected
                starts = part.members.starts
                sizes = np.diff(starts)
                inside = np.r_[0, np.cumsum(rows[part.members.rows], dtype=np.int64)]
                count = inside[starts[1:]] - inside[starts[:-1]]
            share = np.divide(count, sizes, out=np.zeros(len(sizes)), where=sizes > 0)
            if part.layer.stat == "hist" and part.layer.mark in ("bars", "rect"):
                value, kind = share[geom.rows].astype(np.float32), "fraction"
            else:
                value, kind = count[geom.rows] > 0, "mask"
        layers.append({kind: len(buffers), "count": len(value)})
        packed = np.packbits(value, bitorder="little") if kind == "mask" else value
        buffers.append(packed.tobytes())
        selected += int(np.count_nonzero(value))
        total += len(value)
    message = {"type": "highlight", "layers": layers, "selected": selected, "total": total}
    return message, buffers


def _sizes(part: Any, n: int) -> np.ndarray:
    """How many rows each of a summary's rows stands for: a histogram's counts (others: 1,
    only a histogram shows a share)."""
    if "count" in part.table:
        return np.asarray(part.table.column("count").values, dtype=np.float64)
    return np.ones(n)
