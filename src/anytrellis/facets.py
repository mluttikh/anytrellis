"""Facets: which panel each row goes to, and where the panels sit.

A trellis is a grid (``row=`` and/or ``col=``: every combination of their levels gets a
cell, empty or not, so rows and columns read as aligned categories) or a wrap (``wrap=``:
the combinations present, wrapped into ``cols`` columns). Several columns may be given to
each; their combinations are the levels, in the order of the first column, then the next.

Page columns (``page=``) split either into pages, one per level: a grid's every cell on each
page (the same rows and columns on all; with ``keep_empty=False``, those with data on some
page), a wrap's combinations present on each page.

Margins: a grid's "(all)" row under its rows, each panel the rows of its column, and/or an
"(all)" column right of its columns, each panel the rows of its row (both: a corner with
every row), as ggplot2's ``facet_grid(margins=TRUE)``. A row goes to its own panel
(``assign``) and is drawn in its margin panels too (``also``).

A layer's own table may have some of the facet columns: its rows are drawn in every panel
that matches those it has, each row once a panel. ``assign`` gives the first of them, and
``also_of`` the others (and their margins).
"""

from __future__ import annotations

import math
import string
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

import numpy as np

from anytrellis.data import MISSING_LABEL, Column, Table, group_order, number_label

Summary = Literal["median", "mean", "min", "max", "sum", "count"]

ALL_LABEL = "(all)"
"""The level of a margin's row or column."""

DIRECTIONS = ("lt", "tl", "lb", "bl", "rt", "tr", "rb", "br")
"""How a wrap fills its cells, as ggplot2's ``facet_wrap(dir=)``: the first letter is the
side each run of panels starts at (``l``, ``r``: runs are rows; ``t``, ``b``: runs are
columns), the second the side the first run is at. ``"lt"``: rows from left to right,
the first at the top (as text reads); ``"tl"``: columns from top to bottom, the first at
the left."""
DIRECTION_NAMES = {"h": "lt", "v": "tl"}


def direction_of(direction: str) -> str:
    """A wrap's fill direction, as one of ``DIRECTIONS`` (``"h"``: ``"lt"``, ``"v"``:
    ``"tl"``)."""
    d = DIRECTION_NAMES.get(direction, direction)
    if d not in DIRECTIONS:
        raise ValueError(f"direction must be 'h', 'v' or one of {DIRECTIONS}, got {direction!r}")
    return d


def wrap_shape(n: int, cols: int, direction: str) -> tuple[int, int]:
    """The rows and columns of a wrap of ``n`` panels in about ``cols`` columns: as many
    rows as they need; filled by columns, as many columns as that many rows need."""
    cols = max(1, min(cols, n))
    rows = max(1, math.ceil(n / cols))
    if direction[0] in "tb":
        cols = max(1, math.ceil(n / rows))
    return rows, cols


def place(k: int, rows: int, cols: int, direction: str) -> tuple[int, int]:
    """The cell (row, column) of a wrap's ``k``-th panel (layout.ts: place)."""
    first, then = direction
    if first in "lr":  # rows
        run, at = divmod(k, cols)
        col = at if first == "l" else cols - 1 - at
        row = run if then == "t" else rows - 1 - run
    else:  # columns
        run, at = divmod(k, rows)
        row = at if first == "t" else rows - 1 - at
        col = run if then == "l" else cols - 1 - run
    return row, col


@dataclass(frozen=True)
class Order:
    """How a facet column's levels are ordered: given levels, or by a summary of a column."""

    levels: tuple[str, ...] | None = None
    by: Summary | None = None
    of: str | None = None
    descending: bool = False


@dataclass(frozen=True)
class Panel:
    index: int
    row: int
    col: int
    label: str
    """The strip of a wrap ("" in a grid, whose strips are its rows' and columns' labels)."""
    keys: tuple[str, ...] = ()
    """The panel's level of each facet column, in the order page, row, col (or wrap)
    columns."""


@dataclass(frozen=True)
class Also:
    """The panels that draw each panel's rows too: those of panel ``i`` are
    ``panels[starts[i]:starts[i + 1]]``."""

    starts: np.ndarray
    panels: np.ndarray

    @staticmethod
    def of_pairs(own: np.ndarray, others: np.ndarray, npanels: int) -> Also:
        """From pairs of a panel and another that draws its rows; those given twice, or of
        a panel and itself, count once or not at all."""
        keep = (others >= 0) & (others != own)
        flat = np.unique(own[keep] * npanels + others[keep])
        counts = np.bincount(flat // npanels, minlength=npanels)
        return Also(np.r_[0, np.cumsum(counts)], flat % npanels)

    def extra(self, owner: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """For rows of the panels ``owner``: which row (its place in ``owner``), and the
        other panel drawing it, a pair for each."""
        counts = np.diff(self.starts)[owner]
        at = np.repeat(np.arange(len(owner), dtype=np.int64), counts)
        within = np.arange(len(at)) - np.repeat(np.cumsum(counts) - counts, counts)
        return at, self.panels[self.starts[owner][at] + within]


@dataclass
class Grid:
    kind: Literal["single", "grid", "wrap"]
    rows: int
    cols: int
    panels: list[Panel]
    row_labels: list[str] = field(default_factory=list)
    col_labels: list[str] = field(default_factory=list)
    row_keys: list[tuple[str, ...]] = field(default_factory=list)
    """A grid's rows: each one's level of each row column (nested strips)."""
    col_keys: list[tuple[str, ...]] = field(default_factory=list)
    """A grid's columns: each one's level of each col column."""
    strip_from: int = 0
    """A wrap's strips: the panels' keys from this one on (those before: the page's)."""
    row_title: str = ""
    col_title: str = ""
    columns: tuple[str, ...] = ()
    """The facet columns (page columns first)."""
    pages: list[str] = field(default_factory=list)
    """The levels of the page columns, in order (none: no page columns)."""
    page_of: np.ndarray | None = None
    """Each panel's page level (an index in ``pages``), or None: no page columns."""
    _levels: dict[str, list[str]] = field(default_factory=dict)
    _row_combos: np.ndarray | None = None
    _col_combos: np.ndarray | None = None
    _row_vars: tuple[str, ...] = ()
    _col_vars: tuple[str, ...] = ()
    _wrap_vars: tuple[str, ...] = ()
    _page_vars: tuple[str, ...] = ()
    _page_combos: np.ndarray | None = None
    _kept: np.ndarray | None = None
    """A grid without its empty cells: each cell's panel (−1: dropped), by row * cols + col."""
    also: Also | None = None
    """Margins: each panel's margin panels, which draw its rows too; None: no margins."""
    direction: str = "lt"
    """How a wrap fills its cells (``DIRECTIONS``): a paged wrap's pages too."""
    absent: dict[str, tuple[list[str], int]] = field(default_factory=dict)
    """The levels a facet column's type declares that have no row, and so no panel, with how
    many it declares (none with ``every``)."""
    placed: bool = False
    """A wrap's panels placed by a layout table: each in its cell on every page."""

    def assign(self, table: Table) -> np.ndarray | None:
        """The panel of each row of ``table`` (−1: a level not in the trellis), or None when
        ``table`` has none of the facet columns (its rows go to every panel). With some of
        them: the first panel that matches (the others: ``also_of``)."""
        if self.kind == "single":
            return np.zeros(table.n, dtype=np.int64)
        present = [c for c in self.columns if c in table]
        if not present:
            return None
        if len(present) < len(self.columns):
            return self._first_match(table, present)
        if self.kind == "wrap":
            return _combo_index(table, self._wrap_vars, self._levels, self._row_combos)
        r = _combo_index(table, self._row_vars, self._levels, self._row_combos)
        c = _combo_index(table, self._col_vars, self._levels, self._col_combos)
        g = _combo_index(table, self._page_vars, self._levels, self._page_combos)
        out = (g * self.rows + r) * self.cols + c
        out[(r < 0) | (c < 0) | (g < 0)] = -1
        if self._kept is not None:
            out = np.where(out >= 0, self._kept[np.maximum(out, 0)], -1)
        return out

    def levels_of(self, column: str) -> list[str]:
        """A facet column's levels, in order."""
        return self._levels[column]

    def whole(self, table: Table) -> bool:
        """Whether ``table`` has every facet column: each of its rows has one panel (and
        that panel's margins)."""
        return all(c in table for c in self.columns)

    def also_of(self, table: Table, margins: bool = True) -> Also | None:
        """The panels that draw each panel's rows of ``table`` too: its margins (unless
        ``margins`` is False) and, when the table has some of the facet columns only, the
        other panels that match (None: none)."""
        own = self.also if margins else None
        present = [c for c in self.columns if c in table]
        if self.kind == "single" or len(present) in (0, len(self.columns)):
            return own
        n = len(self.panels)
        panels, combos = self._panel_combos()
        kind = np.unique(combos[:, self._at(present)], axis=0, return_inverse=True)[1].ravel()
        order = np.argsort(kind, kind="stable")  # the panels of each kind together, in order
        starts = np.flatnonzero(np.diff(kind[order], prepend=-1))
        first = np.repeat(panels[order[starts]], np.diff(np.r_[starts, len(order)]))
        others = panels[order]
        if own is not None:  # a margin of several of them: once (of_pairs)
            at, more = own.extra(others)
            first, others = np.concatenate([first, first[at]]), np.concatenate([others, more])
        return Also.of_pairs(first, others, n)

    def _at(self, names: list[str]) -> list[int]:
        return [self.columns.index(c) for c in names]

    def _panel_combos(self) -> tuple[np.ndarray, np.ndarray]:
        """The panels of the data (not the margins), in order, and each one's level of each
        facet column (its index)."""
        assert self._row_combos is not None
        if self.kind == "wrap":
            return np.arange(len(self._row_combos), dtype=np.int64), self._row_combos
        assert self._col_combos is not None
        assert self._page_combos is not None
        parts = (self._page_combos, self._row_combos, self._col_combos)
        g, r, c = (i.ravel() for i in np.indices(tuple(len(p) for p in parts)))
        cell = (g * self.rows + r) * self.cols + c
        panels = cell if self._kept is None else self._kept[cell]
        combos = np.concatenate([p[i] for p, i in zip(parts, (g, r, c), strict=True)], axis=1)
        return panels[panels >= 0], combos[panels >= 0]

    def _first_match(self, table: Table, present: list[str]) -> np.ndarray:
        """Each row's first panel with its levels of the columns ``present`` (−1: none)."""
        panels, combos = self._panel_combos()
        uniq, first = np.unique(combos[:, self._at(present)], axis=0, return_index=True)
        found = _combo_index(table, tuple(present), self._levels, uniq)
        if not len(first):
            return found
        return np.where(found >= 0, panels[first[np.maximum(found, 0)]], -1)

    def spec(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "rows": self.rows,
            "cols": self.cols,
            "row_labels": self.row_labels,
            "col_labels": self.col_labels,
            "row_keys": [list(k) for k in self.row_keys],
            "col_keys": [list(k) for k in self.col_keys],
            "strip_from": self.strip_from,
            "row_title": self.row_title,
            "col_title": self.col_title,
            "dir": self.direction,
        }


def build_grid(
    tables: Sequence[Table],
    *,
    row: tuple[str, ...],
    col: tuple[str, ...],
    wrap: tuple[str, ...],
    cols: int | None,
    orders: dict[str, Order],
    keep_empty: bool = True,
    page: tuple[str, ...] = (),
    margins: tuple[bool, bool] = (False, False),
    direction: str = "lt",
    places: Mapping[tuple[str, ...], tuple[int, int]] | None = None,
    every: bool = False,
) -> Grid:
    """The grid of panels for the facet columns, from the tables that have them; with page
    columns, a grid or wrap per page level, their panels in turn. ``margins``: an "(all)"
    row, and an "(all)" column, of a grid. ``direction``: how a wrap fills its cells
    (``DIRECTIONS``). ``places``: a wrap's panels placed by hand, each combination of the
    wrap columns' levels at its (row, column), counted from 0 (a layout table).
    ``every``: a panel for each level too that a column's type declares or ``order()`` lists,
    and each combination of them, with rows or without."""
    if wrap and (row or col):
        raise ValueError("use wrap= alone, or row= and/or col= (a grid), not both")
    margin_row, margin_col = margins
    if (margin_row or margin_col) and not (row or col):
        raise ValueError("margins= adds an (all) row or column to a grid: give row= or col=")
    if margin_row and not row:
        raise ValueError("margins='row' adds an (all) row: give row=")
    if margin_col and not col:
        raise ValueError("margins='col' adds an (all) column: give col=")
    columns = (*page, *row, *col, *wrap)
    if not columns:
        return Grid("single", 1, 1, [Panel(0, 0, 0, "")])
    sources = [t for t in tables if all(c in t for c in columns)]
    if not sources:
        raise ValueError(f"no data has the facet columns {list(columns)}")
    levels = {name: _levels([t.named(name) for t in sources], orders.get(name), sources)
              for name in columns}  # fmt: skip
    absent: dict[str, tuple[list[str], int]] = {}
    for name in columns:
        declared = list(dict.fromkeys(v for t in sources for v in t.declared(name) or ()))
        if every:
            order = orders.get(name)
            levels[name] = _every_level(levels[name], declared, order)
        elif gone := [v for v in declared if v not in levels[name]]:
            absent[name] = (gone, len(declared))
    if not all(levels.values()):  # no rows at all: one panel, to say so in
        return Grid("single", 1, 1, [Panel(0, 0, 0, "")])
    grid = _filled_grid(sources, levels, row=row, col=col, wrap=wrap, cols=cols, page=page,
                        keep_empty=keep_empty, margins=margins, direction=direction,
                        places=places, every=every)  # fmt: skip
    grid.absent = absent
    return grid


def _every_level(levels: list[str], declared: list[str], order: Order | None) -> list[str]:
    """A facet column's levels with those without rows, in the order of its type (or of
    ``order()``, those it leaves out after)."""
    listed = list(order.levels or ()) if order is not None else []
    if listed:
        return list(dict.fromkeys([*listed, *declared, *levels]))
    if order is not None:  # ordered by a summary, or descending: those without rows last
        return list(dict.fromkeys([*levels, *declared]))
    return list(dict.fromkeys([*declared, *levels]))


def _filled_grid(
    sources: Sequence[Table],
    levels: dict[str, list[str]],
    *,
    row: tuple[str, ...],
    col: tuple[str, ...],
    wrap: tuple[str, ...],
    cols: int | None,
    page: tuple[str, ...],
    keep_empty: bool,
    margins: tuple[bool, bool],
    direction: str,
    places: Mapping[tuple[str, ...], tuple[int, int]] | None,
    every: bool,
) -> Grid:
    """``build_grid``'s panels, of the facet columns' ``levels``."""
    margin_row, margin_col = margins
    columns = (*page, *row, *col, *wrap)
    page_combos = _present(sources, page, levels, every) if page else None
    page_keys = [tuple(levels[v][k] for v, k in zip(page, c, strict=True))
                 for c in ([] if page_combos is None else page_combos)]  # fmt: skip
    page_labels = [" · ".join(keys) for keys in page_keys]
    if wrap or not (row or col):
        names = (*page, *wrap)
        combos = _present(sources, names, levels, every)
        n = len(combos)
        page_of = None
        if page_combos is not None:  # each combination's page level, by its page part
            dims = tuple(len(levels[v]) for v in page)
            flat = np.ravel_multi_index(tuple(combos[:, : len(page)].T), dims)
            known = np.ravel_multi_index(tuple(page_combos.T), dims)
            page_of = np.searchsorted(known, flat).astype(np.int64)
        most = n if page_of is None else int(np.bincount(page_of).max(initial=1))
        nrows, ncols = wrap_shape(most, cols or math.ceil(math.sqrt(most)), direction)
        if places is not None:  # the table's cells, those without data empty
            own_keys = [tuple(levels[v][k] for v, k in zip(wrap, c[len(page) :], strict=True))
                        for c in combos]  # fmt: skip
            missing = sorted({" · ".join(k) for k in own_keys if k not in places})
            if missing:
                more = f" and {len(missing) - 5} more" if len(missing) > 5 else ""
                raise ValueError(f"the layout table has no place for {missing[:5]}{more}: "
                                 "add a row for each panel")  # fmt: skip
            nrows = 1 + max(r for r, _ in places.values())
            ncols = 1 + max(c for _, c in places.values())
        panels = []
        at = 0
        for i, combo in enumerate(combos):
            keys = tuple(levels[v][k] for v, k in zip(names, combo, strict=True))
            if page_of is not None and i and page_of[i] != page_of[i - 1]:
                at = 0  # a page's first panel
            own = keys[len(page) :]  # the strip: the wrap's levels (the page's: above)
            label = " · ".join(own) if own else " · ".join(keys)
            cell = places[own] if places is not None else place(at, nrows, ncols, direction)
            panels.append(Panel(i, *cell, label, keys))
            at += 1
        return Grid("wrap", nrows, ncols, panels, columns=columns, pages=page_labels,
                    page_of=page_of, strip_from=len(page) if wrap else 0, _levels=levels,
                    _row_combos=combos, _wrap_vars=names, direction=direction,
                    placed=places is not None)  # fmt: skip
    row_combos = _present(sources, row, levels, every) if row else np.zeros((1, 0), dtype=np.int64)
    col_combos = _present(sources, col, levels, every) if col else np.zeros((1, 0), dtype=np.int64)
    row_keys = [tuple(levels[v][k] for v, k in zip(row, c, strict=True)) for c in row_combos]
    col_keys = [tuple(levels[v][k] for v, k in zip(col, c, strict=True)) for c in col_combos]
    data_rows, data_cols = len(row_keys), len(col_keys)
    if margin_row:
        row_keys.append((ALL_LABEL,) * len(row))
    if margin_col:
        col_keys.append((ALL_LABEL,) * len(col))
    row_labels = [" · ".join(k) for k in row_keys]
    col_labels = [" · ".join(k) for k in col_keys]
    nrows, ncols = len(row_keys), len(col_keys)
    panels = []
    pages = page_keys or [()]
    for g, keys_of_page in enumerate(pages):
        for r in range(nrows):
            for c in range(ncols):
                keys = keys_of_page + row_keys[r] + col_keys[c]
                panels.append(Panel((g * nrows + r) * ncols + c, r, c, "", keys))
    page_of = None if page_combos is None else \
        np.repeat(np.arange(len(pages), dtype=np.int64), nrows * ncols)  # fmt: skip
    grid = Grid(
        "grid", nrows, ncols, panels,
        row_labels=row_labels if row else [], col_labels=col_labels if col else [],
        row_keys=row_keys if row else [], col_keys=col_keys if col else [],
        row_title=" · ".join(row), col_title=" · ".join(col), columns=columns,
        pages=page_labels, page_of=page_of,
        _levels=levels, _row_combos=row_combos, _col_combos=col_combos,
        _row_vars=row, _col_vars=col, _page_vars=page,
        _page_combos=page_combos if page_combos is not None else np.zeros((1, 0), np.int64),
    )  # fmt: skip

    def margins_of(r: int, c: int) -> list[tuple[int, int]]:
        """The margin cells drawing the rows of cell (r, c) too."""
        if r >= data_rows or c >= data_cols:
            return []
        out = [(r, data_cols)] if margin_col else []
        if margin_row:
            out.append((data_rows, c))
        if margin_row and margin_col:
            out.append((data_rows, data_cols))
        return out

    if not keep_empty:  # the cells with data on some page, numbered in turn, on every page
        cells = nrows * ncols
        used = {i % cells for i in _used(grid, sources)}
        used |= {m * ncols + n for i in used for m, n in margins_of(*divmod(i, ncols))}
        kept = [p for p in grid.panels if p.index % cells in used]
        grid._kept = np.full(len(pages) * cells, -1, dtype=np.int64)
        grid._kept[[p.index for p in kept]] = np.arange(len(kept))
        if page_of is not None:
            grid.page_of = page_of[[p.index for p in kept]]
        grid.panels = [replace(p, index=i) for i, p in enumerate(kept)]
    if margin_row or margin_col:
        pairs = []
        for i, p in enumerate(grid.panels):
            g = 0 if grid.page_of is None else int(grid.page_of[i])
            for m, n in margins_of(p.row, p.col):
                cell = (g * nrows + m) * ncols + n
                pairs.append((i, cell if grid._kept is None else int(grid._kept[cell])))
        own, others = np.array(pairs, dtype=np.int64).reshape(-1, 2).T
        grid.also = Also.of_pairs(own, others, len(grid.panels))
    return grid


def strip_columns(label: str) -> list[str]:
    """The columns a ``strip_label=`` names: one column, or a template's fields
    (``"{site} · {year}"``), in order."""
    if "{" not in label and "}" not in label:
        return [label]
    try:
        parts = list(string.Formatter().parse(label))
    except ValueError as e:
        raise ValueError(f"strip_label={label!r}: {e} (a literal brace is written twice: "
                         "'{{' or '}}')") from None  # fmt: skip
    names: list[str] = []
    for _, name, spec, conversion in parts:
        if name is None:
            continue
        if not name:
            raise ValueError(f"strip_label={label!r}: each {{}} names a column, as "
                             "'{site} · {year}'")  # fmt: skip
        if spec or conversion:
            raise ValueError(f"strip_label={label!r}: a field is a column's name alone "
                             f"({{{name}}}): its values are written as the panels' "
                             "are")  # fmt: skip
        if name not in names:
            names.append(name)
    if not names:
        raise ValueError(f"strip_label={label!r}: a template names a column in braces, as "
                         "'{site} · {year}'")  # fmt: skip
    return names


def strip_texts(grid: Grid, tables: Sequence[Table], label: str,
                keyed: Mapping[str, str] | None = None) -> list[str | None]:  # fmt: skip
    """Each panel's strip text from ``strip_label=``: a column's value, or a template's
    fields filled with theirs (None: a column without a value there; the panel is named by
    its levels). A panel with two values of a column raises: a strip names one panel.
    ``keyed``: the columns of ranges, by the columns they split."""
    names = strip_columns(label)
    keyed = keyed or {}
    if names == [label]:
        return _strip_values(grid, tables, keyed.get(label, label), label)
    values = {name: _strip_values(grid, tables, keyed.get(name, name), label) for name in names}
    out: list[str | None] = []
    for i in range(len(grid.panels)):
        got = {name: values[name][i] for name in names}
        out.append(None if any(v is None for v in got.values()) else label.format(**got))
    return out


def _strip_values(grid: Grid, tables: Sequence[Table], name: str,
                  label: str) -> list[str | None]:  # fmt: skip
    """Each panel's one value of column ``name`` (None: no rows with a value)."""
    having = [t for t in tables if name in t and all(c in t for c in grid.columns)]
    if not having:
        where = f"{name!r}" if name == label else f"{{{name}}}: {name!r}"
        raise ValueError(f"strip_label={label!r}: {where} is not a column of the data (with "
                         f"the facet columns {list(grid.columns)})")  # fmt: skip
    found: list[str | None] = [None] * len(grid.panels)
    for t in having:
        at = grid.assign(t)
        assert at is not None
        labels, codes = _codes(t.named(name))
        ok = (at >= 0) & (codes >= 0)
        pairs = np.unique(np.stack([at[ok], codes[ok]]), axis=1)
        for panel, code in pairs.T.tolist():
            text = labels[code]
            if text == MISSING_LABEL:
                continue
            if found[panel] is None:
                found[panel] = text
            elif found[panel] != text:
                keys = " · ".join(grid.panels[panel].keys)
                raise ValueError(f"strip_label={label!r}: panel {keys!r} has several values "
                                 f"of {name!r} ({found[panel]!r}, {text!r}); give it "
                                 "one")  # fmt: skip
    return found


def _used(grid: Grid, tables: Sequence[Table]) -> set[int]:
    used: set[int] = set()
    for t in tables:
        p = grid.assign(t)
        if p is not None:
            used.update(int(v) for v in np.unique(p[p >= 0]))
    return used


def _format(v: float, kind: str) -> str:
    if v != v:
        return MISSING_LABEL
    if kind == "time":
        text = str(np.datetime64(int(v), "ms"))
        return text.removesuffix("T00:00:00.000").removesuffix(".000")
    return number_label(v)  # as a number column read as categories


def _levels(columns: list[Column], order: Order | None, tables: Sequence[Table]) -> list[str]:
    """The ordered levels of a facet column across the tables that have it."""
    first = columns[0]
    if first.kind == "category":
        seen: dict[str, None] = {}
        for c in columns:
            seen.update(dict.fromkeys(c.levels))
        levels = list(seen)
        ranges = next((r for t in tables if (r := t.ranges_of(first.name))), ())
        if ranges:  # (a table of its own may have ranges that the first hasn't)
            place = {v: i for i, v in enumerate(ranges)}
            levels.sort(key=lambda v: place.get(v, len(place)))
    else:
        values = np.unique(np.concatenate([c.values for c in columns]))
        levels = list(dict.fromkeys(_format(v, first.kind) for v in values))
    if order is None:
        return levels
    if order.levels is not None:
        return reorder(levels, order.levels)
    if order.by is not None:
        stat = _summaries(first.name, levels, order, tables)
        ranked = sorted(range(len(levels)), key=lambda i: (np.isnan(stat[i]), stat[i]))
        if order.descending:
            ranked = [i for i in ranked if not np.isnan(stat[i])][::-1] + [
                i for i in ranked if np.isnan(stat[i])
            ]
        return [levels[i] for i in ranked]
    return levels[::-1] if order.descending else levels


def reorder(levels: list[str], given: Sequence[str] | None) -> list[str]:
    """``levels`` with those in ``given`` first, in its order; the given that are none of
    them are left out (a domain's every level may be listed: twelve months, for a quarter)."""
    if not given:
        return levels
    present = set(levels)
    first = list(dict.fromkeys(v for v in given if v in present))
    chosen = set(first)
    return first + [v for v in levels if v not in chosen]


def missing_last(levels: list[str], given: Sequence[str] | None) -> None:
    """Move ``(missing)`` to the end of ``levels``, where several layers' were put together,
    unless ``order()`` places it."""
    if MISSING_LABEL in levels and MISSING_LABEL not in (given or ()):
        levels.remove(MISSING_LABEL)
        levels.append(MISSING_LABEL)


def order_doubt(name: str, given: Sequence[str], levels: Sequence[str]) -> str | None:
    """What is likely a mistake in the levels ``order()`` lists, as a warning (None:
    nothing): one that differs from a level in case only, or none of them a level."""
    present = set(levels)
    absent = [v for v in dict.fromkeys(given) if v not in present]
    if not absent or not levels:
        return None
    near = {v.casefold(): v for v in levels if v not in given}
    pairs = [(v, near[v.casefold()]) for v in absent if v.casefold() in near]
    if pairs:
        listed = ", ".join(f"{v!r} ({has!r} is)" for v, has in pairs[:5])
        more = f" and {len(pairs) - 5} more" if len(pairs) > 5 else ""
        return f"order({name!r}): not in the data, so ignored: {listed}{more}"
    if len(absent) == len(set(given)):
        some = lambda vs: ", ".join(map(repr, vs[:5])) + (", ..." if len(vs) > 5 else "")  # noqa: E731
        return (f"order({name!r}): none of the levels listed is in the data, so it orders "
                f"nothing. Listed: {some(absent)}; in the data: {some(list(levels))}")  # fmt: skip
    return None


def ordered_levels(name: str, order: Order, tables: Sequence[Table]) -> list[str]:
    """The levels of category column ``name`` in ``order`` (an axis or colour column)."""
    return _levels([t.named(name) for t in tables], order, tables)


def _summaries(name: str, levels: list[str], order: Order, tables: Sequence[Table]) -> np.ndarray:
    from anytrellis.query import level_summary

    table = tables[0] if tables[0].whole is None else tables[0].whole  # load="pages": all rows
    if order.by != "count":
        if order.of is None:
            raise ValueError(f"order(..., by={order.by!r}) needs of=<a number column>")
        if table.kind(order.of) == "category":
            raise ValueError(f"order: {order.of!r} is not a number or time column")
    found = level_summary(table, name, order.by or "count", order.of)
    if found is not None:  # a lazy table: each level's summary from the database
        out = np.full(len(levels), np.nan)
        level = _index(found, name, {name: levels})
        ok = level >= 0
        out[level[ok]] = found.column("v").values[ok]
        return out
    if order.by == "count":
        values = np.ones(table.n)
    else:
        assert order.of is not None
        values = table.column(order.of).values
    fn = {
        "median": np.median, "mean": np.mean, "min": np.min, "max": np.max,
        "sum": np.sum, "count": np.sum,
    }[order.by or "count"]  # fmt: skip
    level = _index(table, name, {name: levels})
    keep = (level >= 0) & ~np.isnan(values)
    level, values = level[keep], values[keep]
    rows = group_order(level, len(levels))
    starts = np.searchsorted(level[rows], np.arange(len(levels) + 1))
    out = np.full(len(levels), np.nan)
    for i in range(len(levels)):
        if starts[i] < starts[i + 1]:
            out[i] = fn(values[rows[starts[i] : starts[i + 1]]])
    return out


def _index(table: Table, name: str, levels: dict[str, list[str]]) -> np.ndarray:
    """Each row's level index in ``levels[name]`` (−1 when not a level)."""
    labels, codes = _codes(table.named(name))
    lookup = {v: i for i, v in enumerate(levels[name])}
    mapped = np.array([lookup.get(t, -1) for t in labels] + [-1], dtype=np.int64)
    return mapped[codes]  # a code of −1 picks the −1 at the end


def _codes(column: Column) -> tuple[list[str], np.ndarray]:
    """A column's distinct labels, and each row's index among them (−1: none of them).

    Each distinct value is labelled once, so rows are never turned into text one by one."""
    if column.kind == "category":
        return list(column.levels), column.level_codes()
    uniq, inverse = np.unique(column.values, return_inverse=True)  # NaNs: one, at the end
    return [_format(v, column.kind) for v in uniq], inverse.ravel()


def layout_places(layout: Any, wrap: Sequence[str]) -> dict[tuple[str, ...], tuple[int, int]]:
    """A layout table's places: each combination of the ``wrap`` columns' levels (as their
    panels name them) at its (row, column), counted from 0. ``layout``: a table with the
    wrap columns and ``row`` and ``col`` (counted from 1, as geofacet's grids are), or a
    mapping of a level (a tuple of levels, for several wrap columns) to its ``(row, col)``."""
    pairs: list[tuple[tuple[str, ...], Any, Any]] = []
    if isinstance(layout, Mapping):
        for key, at in layout.items():
            keys = tuple(str(k) for k in key) if isinstance(key, tuple) else (str(key),)
            if len(keys) != len(wrap) or not isinstance(at, Sequence) or len(at) != 2:
                raise ValueError(f"layout: {key!r}: give each panel's level(s) of {list(wrap)} "
                                 "and its (row, col)")  # fmt: skip
            pairs.append((keys, at[0], at[1]))
    else:
        table = Table(layout)
        need = [*wrap, "row", "col"]
        if any(c not in table for c in need):
            raise ValueError(f"a layout table needs the columns {need}, has {list(table.names)}")
        labels = []
        for name in wrap:
            lv, codes = _codes(table.named(name))
            labels.append([lv[c] if c >= 0 else MISSING_LABEL for c in codes])
        rows, cols = table.raw("row"), table.raw("col")
        pairs = [(tuple(lb[i] for lb in labels), rows[i], cols[i]) for i in range(table.n)]
    out: dict[tuple[str, ...], tuple[int, int]] = {}
    taken: dict[tuple[int, int], tuple[str, ...]] = {}
    for keys, r, c in pairs:
        if not all(isinstance(v, int | np.integer) and not isinstance(v, bool) and v >= 1
                   for v in (r, c)):  # fmt: skip
            raise ValueError(f"layout: {' · '.join(keys)}: row and col are counted from 1, "
                             f"got ({r!r}, {c!r})")  # fmt: skip
        at = (int(r) - 1, int(c) - 1)
        if at in taken and taken[at] != keys:
            raise ValueError(f"layout: {' · '.join(taken[at])} and {' · '.join(keys)} are both "
                             f"at row {r}, col {c}")  # fmt: skip
        if keys in out and out[keys] != at:
            raise ValueError(f"layout: {' · '.join(keys)} has two places")
        out[keys], taken[at] = at, keys
    if not out:
        raise ValueError("the layout table is empty")
    return out


def _present(
    tables: Sequence[Table],
    names: tuple[str, ...],
    levels: dict[str, list[str]],
    every: bool = False,
) -> np.ndarray:
    """The combinations of levels in the data (``every``: all there can be), as rows of
    level indices, in order."""
    found = []
    dims = tuple(len(levels[n]) for n in names)
    if every:
        return np.stack([i.ravel() for i in np.indices(dims)], axis=1).astype(np.int64)
    for t in tables:
        idx = [_index(t, n, levels) for n in names]
        ok = np.all([i >= 0 for i in idx], axis=0)
        flat = np.ravel_multi_index([i[ok] for i in idx], dims)
        found.append(np.unique(flat))
    flat = np.unique(np.concatenate(found))
    return np.stack(np.unravel_index(flat, dims), axis=1).astype(np.int64)


def _combo_index(
    table: Table, names: tuple[str, ...], levels: dict[str, list[str]], combos: np.ndarray | None
) -> np.ndarray:
    """Each row's combination index in ``combos`` (−1 when not one of them)."""
    if not names:
        return np.zeros(table.n, dtype=np.int64)
    assert combos is not None
    dims = tuple(len(levels[n]) for n in names)
    idx = [_index(table, n, levels) for n in names]
    ok = np.all([i >= 0 for i in idx], axis=0)
    flat = np.full(table.n, -1, dtype=np.int64)
    flat[ok] = np.ravel_multi_index([i[ok] for i in idx], dims)
    known = np.ravel_multi_index(tuple(combos.T), dims) if len(combos) else np.zeros(0, np.int64)
    pos = np.searchsorted(known, flat)
    pos = np.clip(pos, 0, max(0, len(known) - 1))
    hit = ok & (len(known) > 0)
    hit[hit] = known[pos[hit]] == flat[hit]
    return np.where(hit, pos, -1).astype(np.int64)
