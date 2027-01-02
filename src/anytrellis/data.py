"""Reading columns from tables: Polars, PyArrow, pandas, DuckDB, Ibis (via narwhals) or a
dict of arrays. Every column is read as one of three kinds: numbers, times or categories.

A lazy table (a Polars ``LazyFrame``, a DuckDB relation, an Ibis table) is read once, with
only the columns the plot uses, when the first of them is needed; a column needed later
reads them all again, with it. Its rows must come back in the same order each time, as
they do from Polars, DuckDB and Ibis on DuckDB. Text columns are encoded by Arrow when
PyArrow is installed, rather than labelled row by row.

A plot that reads a lazy table a page at a time (``load="pages"``) reads some of its rows
into a table of their own, whose ``whole`` is the lazy table: its category columns have the
whole table's levels, so axes and colours stay the same from page to page."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import numpy as np

if TYPE_CHECKING:
    from anytrellis.periods import Periods
    from anytrellis.ranges import Ranges

Kind = Literal["number", "time", "category"]

MISSING_LABEL = "(missing)"
"""The category of rows without a value."""


class NotFoundError(KeyError):
    """A missing column: a ``KeyError`` whose message reads as written."""

    def __str__(self) -> str:
        return str(self.args[0]) if self.args else ""


@dataclass(frozen=True)
class Column:
    """A column read for plotting.

    ``values`` are float64 for numbers (NaN where missing), float64 milliseconds since
    1970 for times (wall-clock time in the column's zone; NaN where missing), and str for
    categories (``MISSING_LABEL`` where missing). ``levels`` is the order of a category
    column: declared (a Polars Enum, a pandas Categorical) or sorted.
    """

    name: str
    kind: Kind
    values: np.ndarray
    levels: tuple[str, ...] = ()
    codes: np.ndarray | None = None
    """A category column's index of each row's value in ``levels`` (computed if not given)."""
    scale: str = ""
    """A transformed axis's scale (``"log"``, ``"sqrt"``, ``"symlog"``): its numbers are
    in axis units (the data's own values: ``transforms.inverse``); "": as they are."""
    flag: bool = False
    """Booleans, as the numbers 0 and 1 (as categories, ``False`` and ``True``:
    ``Table.named``)."""

    def level_codes(self) -> np.ndarray:
        """Each row's index in ``levels`` (−1: not one of them)."""
        if self.codes is not None:
            return self.codes
        distinct, codes = _labels(self.values)
        position = {lv: i for i, lv in enumerate(self.levels)}
        level_of = np.array([position.get(t, -1) for t in distinct], dtype=np.int64)
        out = level_of[codes] if len(codes) else codes
        object.__setattr__(self, "codes", out)
        return out

    def __len__(self) -> int:
        return len(self.values)


class Table:
    """A table whose columns are read once each."""

    def __init__(self, data: Any) -> None:
        if isinstance(data, Table):
            data = data.native
        self.native = data
        frame = _frame(data)
        self._cache: dict[str, Column] = {}
        self._named: dict[str, Column] = {}
        """Boolean columns as categories (``named``)."""
        self._lazy: Any = None
        self._uncut: Any = None
        """A lazy table's query (narwhals ``LazyFrame``), or None: the rows are in memory."""
        self._wanted: dict[str, None] = {}
        """A lazy table's columns to read, in the order asked for."""
        self._read_names: set[str] = set()
        """The columns of the lazy table read into ``_frame``."""
        self._n: int | None = None
        self.whole: Table | None = None
        """The lazy table these rows were read from (``load="pages"``), or None."""
        self._categories: frozenset[str] = frozenset()
        """Number columns read as categories (``Trellis.as_category``)."""
        self._memo: dict[Any, Any] = {}
        self._replaced: dict[str, Column] = {}
        """Columns computed for a plot (``replaced``), not among the rows it gives back."""
        self._cuts: dict[str, Ranges | Periods] = {}
        """Number columns split into ranges, by the name of the column of ranges (``cut``)."""
        import narwhals as nw

        if isinstance(frame, nw.LazyFrame):
            self._lazy = self._uncut = frame
            self._schema = dict(frame.collect_schema())
            self._frame: Any = None
            self.names = list(self._schema)
        else:
            self._frame = frame
            self.names = _column_names(frame)
            self._n = _row_count(frame, self.names)

    @property
    def n(self) -> int:
        """The number of rows."""
        if self._n is None:
            if self._wanted:
                self._load()
            else:  # nothing to read yet: count them
                import narwhals as nw

                counted = self._lazy.select(nw.len().alias("n")).collect()
                self._n = int(counted["n"][0])
        assert self._n is not None
        return self._n

    def count(self) -> int:
        """The number of rows, without reading them (a lazy table: counted in the
        database, once)."""
        if self._n is not None or self._lazy is None:
            return self.n
        import narwhals as nw

        def counted() -> int:
            return int(self._lazy.select(nw.len().alias("n")).collect()["n"][0])

        return self.memo(("count",), counted)

    @property
    def lazy(self) -> Any:
        """The query of a lazy table (a narwhals ``LazyFrame``), or None."""
        return self._lazy

    def __contains__(self, name: object) -> bool:
        return name in self.names or name in self._cuts or name in self._replaced

    def cut(self, ranges: Sequence[Ranges | Periods]) -> None:
        """Have a column of the ranges (or periods) of each of these columns that the table has
        (and of no others). A lazy table's query computes them too. They are not among its
        ``names``, nor in the rows it gives back (``take``, ``given``)."""
        cuts = {r.name: r for r in ranges if r.source in self.names}
        if cuts == self._cuts:
            return
        for name in {*cuts, *self._cuts}:
            self._cache.pop(name, None)
        self._memo = {}
        self._cuts = cuts
        if self._lazy is not None:
            self._lazy = self._uncut
            self._schema = {n: self._schema[n] for n in self.names}
            if cuts:
                self._lazy = self._uncut.with_columns(*(r.expr(self) for r in cuts.values()))
                self._schema = dict(self._lazy.collect_schema())

    def ranges_of(self, name: str) -> tuple[str, ...]:
        """Every range of one of ``cut``'s columns, in order, with rows or not."""
        return self._cuts[name].labels if name in self._cuts else ()

    def given(self, rows: Any) -> Any:
        """A query of this lazy table's rows with the columns it was given (not ``cut``'s)."""
        return rows.select(*self.names) if self._cuts else rows

    def numbers(self, name: str) -> np.ndarray:
        """A number column's values as read, also where it is read as categories."""
        return self._read_column(name).values

    def _read_column(self, name: str) -> Column:
        if self._lazy is not None and name not in self._read_names:
            self._wanted[name] = None
            self._load()
        return _read(self._frame, name)

    def want(self, *names: str | None) -> None:
        """Columns to read with the others, in one query, when a lazy table is first read
        (names not in the table are ignored)."""
        if self._lazy is None:
            return
        for name in names:
            read = self._cuts[name].source if name in self._cuts else name
            if read is not None and read in self.names:
                self._wanted[read] = None

    def check(self, name: str) -> None:
        """Raise ``NotFoundError`` for a column the table doesn't have; a lazy table's
        column is read later, with the others."""
        if name not in self.names:
            raise NotFoundError(f"column {name!r} not found; available: {self.names}")
        if self._lazy is None:
            self.column(name)
        else:
            self.want(name)

    def dtype(self, name: str) -> Any:
        """A lazy table's column type (a narwhals dtype), from its schema."""
        return self._schema[name]

    def kind(self, name: str) -> Kind:
        """A column's kind, from a lazy table's schema without reading it."""
        if self._lazy is None or name in self._cache:
            return self.column(name).kind
        if name not in self:
            raise NotFoundError(f"column {name!r} not found; available: {self.names}")
        kind = _kind_of(self._schema[name])
        return "category" if kind == "number" and self.categorical(name) else kind

    @property
    def categories(self) -> frozenset[str]:
        """The number columns read as categories: their distinct values are the levels, in
        order (``Trellis.as_category``); those of the table these rows were read from too."""
        whole = self.whole.categories if self.whole is not None else frozenset()
        return self._categories | whole

    @categories.setter
    def categories(self, names: frozenset[str]) -> None:
        changed = names ^ self._categories
        if not changed:
            return
        for name in changed:  # read again, as numbers or categories
            self._cache.pop(name, None)
            self._named.pop(name, None)
        self._memo = {}  # (levels, spans: of numbers or of categories)
        self._categories = names

    def categorical(self, name: str) -> bool:
        """Whether number column ``name`` is read as categories."""
        return name in self.categories

    def replaced(self, columns: Mapping[str, Column]) -> Table:
        """This table with number columns computed from its rows, new or in place of its own
        (a difference from another panel). Its rows (``take``) are as they were."""
        import copy

        out = copy.copy(self)
        out._replaced = {**self._replaced, **columns}
        out._cache = {**self._cache, **columns}
        out._named = {k: c for k, c in self._named.items() if k not in columns}
        out._memo = {}
        return out

    def column(self, name: str) -> Column:
        if name not in self._cache and name in self._cuts:
            cut = self._cuts[name]
            self._cache[name] = cut.column(self._read_column(cut.source))
        if name not in self._cache:
            if name not in self.names:
                raise NotFoundError(f"column {name!r} not found; available: {self.names}")
            if self._lazy is not None and name not in self._read_names:
                self._wanted[name] = None
                self._load()
            column = _read(self._frame, name)
            if column.kind == "number" and self.categorical(name):
                column = number_categories(column)
            if self.whole is not None and column.kind == "category":
                column = _recoded(column, self.whole.levels(name))
            elif self._lazy is not None:
                column = self.in_order(column)
            self._cache[name] = column
        return self._cache[name]

    def named(self, name: str) -> Column:
        """A column as it names groups (a colour, a facet, a shape, a series): booleans as
        the categories ``False`` and ``True``; others as ``column`` reads them. Where a
        column is a quantity (a position, a size, a mean), ``column``: booleans as 0 and 1,
        so their mean is a share."""
        column = self.column(name)
        if not column.flag:
            return column
        if name not in self._named:
            out = number_categories(column)
            if self.whole is not None:
                out = _recoded(out, self.whole.levels(name))
            self._named[name] = out
        return self._named[name]

    def categorized(self, name: str) -> Table:
        """This table with number (or boolean) column ``name`` read as categories."""
        import copy

        out = copy.copy(self)
        out._cache = {k: c for k, c in self._cache.items() if k != name}
        out._named = {k: c for k, c in self._named.items() if k != name}
        out._memo = {}  # (levels, spans: of numbers)
        out._categories = self._categories | {name}
        return out

    def named_kind(self, name: str) -> Kind:
        """The kind of ``named(name)``, from a lazy table's schema without reading it."""
        if self._lazy is None or name in self._cache:
            return self.named(name).kind
        import narwhals as nw

        kind = self.kind(name)
        return "category" if self._schema[name] == nw.Boolean else kind

    def memo(self, key: Any, compute: Callable[[], Any]) -> Any:
        """A lazy table's answer to a query, computed once (its rows are taken not to
        change while it is plotted)."""
        if key not in self._memo:
            self._memo[key] = compute()
        return self._memo[key]

    def levels(self, name: str) -> tuple[str, ...]:
        """A category column's levels: of all its rows (a lazy table: from a query for its
        distinct values; not read)."""
        if self._lazy is None:
            return self.named(name).levels
        from anytrellis.query import distinct

        def read() -> tuple[str, ...]:
            found = distinct(self, [name])
            found.categories = self.categories & {name}
            return self.in_order(found.named(name)).levels

        return self.memo(("levels", name), read)

    def forget(self) -> None:
        """Make the columns again from the rows read, when next asked for."""
        self._cache.clear()
        self._named.clear()

    def in_order(self, column: Column) -> Column:
        """A category column read from this table's database, its levels in the order its type
        declares: the rows come without it."""
        declared = self.declared(column.name) if column.kind == "category" else None
        if declared is None:
            return column
        known = [v for v in declared if v in column.levels]
        return _recoded(column, (*known, *(v for v in column.levels if v not in known)))

    def declared(self, name: str) -> tuple[str, ...] | None:
        """The levels a category column's type declares, with rows or without (a Polars or
        DuckDB enum, a pandas categorical); None: its type declares none."""
        if self.whole is not None:
            return self.whole.declared(name)
        if name in self._cuts:
            return self._cuts[name].expected
        if name not in self.names or isinstance(self._frame, Mapping):
            return None
        import narwhals as nw

        dtype = self._schema[name] if self._lazy is not None else self._frame.schema[name]
        if isinstance(dtype, nw.Enum):
            return tuple(str(c) for c in dtype.categories)
        native = None if self._lazy is not None else nw.to_native(self._frame)
        if dtype == nw.Categorical and hasattr(native, "iloc"):
            return tuple(str(c) for c in native[name].cat.categories)
        return None

    def span(self, name: str) -> tuple[float, float] | None:
        """The finite range of a number or time column over the whole table these rows
        were read from (None: these rows are the whole table, or it has no such values)."""
        if self.whole is None:
            return None
        from anytrellis.query import span

        whole = self.whole
        return whole.memo(("span", name), lambda: span(whole, name))

    def values(self, name: str) -> list[Any]:
        """A column's values as Python objects (rows in memory)."""
        if isinstance(self._frame, Mapping):
            return np.asarray(self._frame[name]).ravel().tolist()
        if self._lazy is not None and name not in self._read_names:
            self.column(name)
        return self._frame[name].to_list()

    def _load(self) -> None:
        """Read a lazy table's wanted columns, all in one query (again, when one was added
        since: the columns read before are dropped, so all come from the same rows)."""
        names = list(self._wanted)
        self._frame = self._lazy.select(names).collect()
        self._read_names = set(names)
        self._cache = {}
        self._named = {}
        self._n = len(self._frame)

    def scaled(self, scales: Mapping[str, str]) -> Table:
        """This table with columns in axis units, ``{name: scale}``: on a log axis their
        log10s, values of 0 or less missing (``transforms``). Raw values (tooltips) and
        rows (``take``) are as they were."""
        import copy

        from anytrellis.transforms import forward

        out = copy.copy(self)
        out._cache = dict(self._cache)
        out._named = dict(self._named)
        for name, scale in sorted(scales.items()):
            col = self.column(name)
            if col.kind != "number":
                raise ValueError(f"a {scale} scale needs numbers; {name!r} holds {col.kind}s")
            if col.flag:
                out._named[name] = self.named(name)
            out._cache[name] = Column(name, "number", forward(scale, col.values), scale=scale,
                                      flag=col.flag)  # fmt: skip
        return out

    def take(self, rows: np.ndarray) -> Any:
        """These rows (indices), as the same kind of table as the data given (a lazy
        table's: every column, as the table it collects to)."""
        if isinstance(self._frame, Mapping):
            return {k: np.asarray(v)[rows] for k, v in self._frame.items()}
        import narwhals as nw

        if self._lazy is not None:
            return nw.to_native(self._uncut.collect()[rows])
        return nw.to_native(self._frame[rows])

    def raw(self, name: str) -> np.ndarray:
        """A column's values as they are (for tooltips)."""
        if name in self._replaced:
            return self._replaced[name].values
        if isinstance(self._frame, Mapping):
            return np.asarray(self._frame[name]).ravel()
        if self._lazy is not None and name not in self._read_names:
            self.column(name)
        return self._frame[name].to_numpy()


def stacked(tables: Sequence[Table]) -> Table:
    """Tables of the same columns one after another (in memory: rows read, not a lazy
    table's query), as one; their number columns read as categories, the first's."""
    first = tables[0]
    if len(tables) == 1:
        return first
    if isinstance(first._frame, Mapping):
        out = Table({k: np.concatenate([np.asarray(t._frame[k]) for t in tables])
                     for k in first._frame})  # fmt: skip
    else:
        import narwhals as nw

        frames = [nw.from_native(t.native, eager_only=True) for t in tables]
        out = Table(nw.to_native(nw.concat(frames, how="vertical")))
    out.categories = first.categories
    return out


MEASURE, VALUE = "measure", "value"
"""``Trellis(repeat=...)``'s columns: each melted row's column (the plot's rows) and its
value (the layers' ``y``)."""


def repeated(data: Any, columns: Sequence[str]) -> Any:
    """``data`` melted: a row per row and column of ``columns``, the column's name in
    ``measure`` and its value in ``value``, the other columns kept (a lazy table: a query,
    not read)."""
    table = Table(data)
    missing = [c for c in columns if c not in table]
    if missing:
        raise ValueError(f"repeat=: {missing} are not columns of the data")
    kinds = {table.kind(c) for c in columns}
    if "category" in kinds or len(kinds) > 1:
        raise ValueError("repeat= melts number columns (or time columns) into one: "
                         f"{list(columns)} are {sorted(kinds)}")  # fmt: skip
    clash = [n for n in (MEASURE, VALUE) if n in table and n not in columns]
    if clash:
        raise ValueError(f"repeat= makes the columns {MEASURE!r} and {VALUE!r}: the data has "
                         f"{clash} already; rename it")  # fmt: skip
    index = [n for n in table.names if n not in columns]
    frame = _frame(data)
    if isinstance(frame, Mapping):
        n = table.n
        out: dict[str, Any] = {name: np.tile(np.asarray(frame[name]), len(columns))
                               for name in index}  # fmt: skip
        out[MEASURE] = np.repeat(np.array(list(columns), dtype=object), n)
        out[VALUE] = np.concatenate([np.asarray(frame[c], dtype=float) for c in columns])
        return out
    import narwhals as nw

    melted = frame.unpivot(on=list(columns), index=index, variable_name=MEASURE,
                           value_name=VALUE)  # fmt: skip
    return nw.to_native(melted)


def is_table(value: Any) -> bool:
    """Whether ``value`` is a table, of any library (asked of its class: to list a lazy
    table's columns takes work)."""
    if isinstance(value, Mapping) or _has_columns(value):
        return True
    exports = hasattr(type(value), "__arrow_c_stream__") or hasattr(type(value), "__dataframe__")
    return exports and not is_column(value)


def _has_columns(value: Any) -> bool:
    return any(hasattr(type(value), name) for name in ("columns", "column_names"))


def is_column(value: Any) -> bool:
    """Whether ``value`` is an array or a column, of any library."""
    lists = any(hasattr(type(value), name) for name in ("to_list", "to_pylist"))
    return isinstance(value, np.ndarray) or (lists and not _has_columns(value))


def column_values(column: Any) -> list[Any]:
    """An array or a column as a list: Python's own values, but dates of NumPy's."""
    if isinstance(column, np.ndarray):
        return list(column) if column.dtype.kind in "mM" else column.tolist()
    return column.to_list() if hasattr(column, "to_list") else column.to_pylist()


def _frame(data: Any) -> Any:
    """The rows in memory (a narwhals ``DataFrame``, or a dict of arrays), or a lazy
    table's query (a narwhals ``LazyFrame``), not yet read."""
    if isinstance(data, Mapping):
        return data
    import narwhals as nw

    try:
        return nw.from_native(data)
    except TypeError:
        raise TypeError(
            f"unsupported data of type {type(data).__name__}; pass a Polars, PyArrow, pandas, "
            "DuckDB or Ibis table, or a dict of arrays"
        ) from None


def _kind_of(dtype: Any) -> Kind:
    """The kind a column of this narwhals dtype is read as."""
    import narwhals as nw

    if isinstance(dtype, nw.Datetime | nw.Date):
        return "time"
    if dtype.is_numeric() or dtype == nw.Boolean:
        return "number"
    return "category"


def _column_names(frame: Any) -> list[str]:
    if isinstance(frame, Mapping):
        return [str(k) for k in frame]
    return list(frame.columns)


def _row_count(frame: Any, names: list[str]) -> int:
    if isinstance(frame, Mapping):
        lengths = {len(np.asarray(frame[n]).ravel()) for n in names}
        if len(lengths) > 1:
            raise ValueError(f"the columns have different lengths: {sorted(lengths)}")
        return lengths.pop() if lengths else 0
    return len(frame)


def _read(frame: Any, name: str) -> Column:
    if isinstance(frame, Mapping):
        return _from_array(name, frame[name])
    import narwhals as nw

    series = frame[name]
    dtype = series.dtype
    if isinstance(dtype, nw.Datetime):
        if dtype.time_zone is not None:
            series = series.dt.replace_time_zone(None)  # wall-clock time in its zone
        ms = series.dt.timestamp("ms").cast(nw.Float64)
        missing = series.is_null().to_numpy()
        values = np.array(ms.to_numpy(), dtype=np.float64)  # a copy: it may be read-only
        values[np.asarray(missing, dtype=bool)] = np.nan
        return Column(name, "time", values)
    if isinstance(dtype, nw.Date):
        return _read(frame.with_columns(nw.col(name).cast(nw.Datetime("ms"))), name)
    if dtype.is_numeric() or dtype == nw.Boolean:
        values = series.cast(nw.Float64).to_numpy()
        return Column(name, "number", np.asarray(values, dtype=np.float64),
                      flag=dtype == nw.Boolean)  # fmt: skip
    levels: list[str] | None = None
    if isinstance(dtype, nw.Enum):
        levels = [str(c) for c in dtype.categories]
    elif dtype == nw.Categorical:
        native = nw.to_native(frame)
        if hasattr(native, "iloc"):  # pandas keeps its declared order
            levels = [str(c) for c in native[name].cat.categories]
    elif dtype == nw.String:
        encoded = _arrow_codes(series)
        if encoded is not None:
            return _coded(name, *encoded, None)
    return _categories(name, series.to_numpy(), levels)


def _arrow_codes(series: Any) -> tuple[np.ndarray, np.ndarray] | None:
    """A text column's distinct labels and each row's index among them, encoded by Arrow
    (tens of times faster than labelling the rows in Python); None without PyArrow."""
    try:
        import pyarrow as pa
    except ImportError:
        return None
    try:
        arr = series.to_arrow()
    except (ImportError, ModuleNotFoundError, NotImplementedError):
        return None
    if isinstance(arr, pa.ChunkedArray):
        arr = arr.combine_chunks()
    encoded = arr.dictionary_encode()
    labels = [_label(v) for v in encoded.dictionary.to_pylist()]
    missing = len(labels)
    labels.append(MISSING_LABEL)  # the code of rows without a value
    codes = encoded.indices.fill_null(missing).to_numpy(zero_copy_only=False)
    return np.array(labels, dtype=object), codes.astype(np.int64)


def _from_array(name: str, values: Any) -> Column:
    cat = getattr(values, "cat", None)
    declared = getattr(cat, "categories", None) if cat is not None else None
    if declared is None and hasattr(values, "categories") and hasattr(values, "codes"):
        declared = values.categories
    arr = np.asarray(values).ravel()
    if declared is not None:
        return _categories(name, arr, [str(c) for c in declared])
    if arr.dtype.kind == "M":
        ms = arr.astype("datetime64[ms]")
        out = ms.astype(np.int64).astype(np.float64)
        out[np.isnat(ms)] = np.nan
        return Column(name, "time", out)
    if arr.dtype.kind in "biuf":
        return Column(name, "number", arr.astype(np.float64), flag=arr.dtype.kind == "b")
    if arr.dtype.kind == "O":
        present = [v for v in arr if v is not None]
        import datetime as dt

        if present and all(isinstance(v, dt.datetime | dt.date) for v in present):
            return _from_array(name, np.array(arr, dtype="datetime64[ms]"))
        if present and all(isinstance(v, int | float | np.number | np.bool_) for v in present):
            return Column(name, "number", np.array(arr, dtype=np.float64),
                          flag=all(isinstance(v, bool | np.bool_) for v in present))  # fmt: skip
    return _categories(name, arr, None)


def number_label(v: float) -> str:
    """A number as a level: ``4``, not ``4.0``; ``2.5``; ``MISSING_LABEL`` for NaN."""
    if v != v:
        return MISSING_LABEL
    if float(v).is_integer() and abs(v) < 1e15:
        return str(int(v))
    return f"{v:.12g}"


def flag_label(v: float) -> str:
    """A boolean read as 0 or 1, as a level."""
    return MISSING_LABEL if v != v else str(bool(v))


def number_categories(column: Column) -> Column:
    """A number column as categories: its distinct values the levels, in order (−10, −2,
    3), labelled as numbers (booleans: ``False``, ``True``), without a value last."""
    uniq, inverse = np.unique(column.values, return_inverse=True)  # NaNs: one, at the end
    label = flag_label if column.flag else number_label
    labels = [label(v) for v in uniq]
    levels = tuple(dict.fromkeys(labels))
    position = {lv: i for i, lv in enumerate(levels)}
    level_of = np.array([position[lv] for lv in labels], dtype=np.int64)
    codes = level_of[inverse.ravel()] if len(uniq) else np.zeros(0, dtype=np.int64)
    values = np.array(labels, dtype=object)[inverse.ravel()] if len(uniq) \
        else np.zeros(0, dtype=object)  # fmt: skip
    return Column(column.name, "category", values, levels, codes)


def number_value(label: str) -> float:
    """The number a level of ``number_categories`` names (NaN: ``MISSING_LABEL``)."""
    return np.nan if label == MISSING_LABEL else float(label)


def _categories(name: str, values: np.ndarray, levels: list[str] | None) -> Column:
    return _coded(name, *_labels(values), levels)


def _coded(name: str, distinct: np.ndarray, codes: np.ndarray,
           levels: list[str] | None) -> Column:  # fmt: skip
    """A category column from its distinct labels (each once) and each row's index among
    them; ``levels``: a declared order (else natural, the missing label last)."""
    present_codes = np.flatnonzero(np.bincount(codes, minlength=len(distinct))) \
        if len(codes) else np.zeros(0, dtype=np.int64)  # fmt: skip
    seen = set(distinct[present_codes])
    if levels is None:
        present = sorted((t for t in seen if t != MISSING_LABEL), key=_natural)
    else:
        present = [lv for lv in levels if lv in seen]
    if MISSING_LABEL in seen:
        present.append(MISSING_LABEL)
    position = {lv: i for i, lv in enumerate(present)}
    level_of = np.array([position.get(t, -1) for t in distinct], dtype=np.int64)
    return Column(name, "category", distinct[codes], tuple(present), level_of[codes])


def _recoded(column: Column, levels: tuple[str, ...]) -> Column:
    """A category column with the given levels (a superset of its own), in their order."""
    if levels == column.levels:
        return column
    position = {lv: i for i, lv in enumerate(levels)}
    level_of = np.array([position.get(lv, -1) for lv in column.levels] + [-1], dtype=np.int64)
    codes = level_of[column.level_codes()]
    return Column(column.name, "category", column.values, levels, codes)


def _labels(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The distinct labels, and each value's index among them; each distinct value is
    labelled once, so a million rows of a few categories cost a lookup each."""
    arr = np.asarray(values).ravel()
    try:
        if arr.dtype.kind in "US":
            uniq, inverse = np.unique(arr, return_inverse=True)
            codes = inverse.ravel().astype(np.int64)
        else:
            index: dict[Any, int] = {}
            codes = np.fromiter((index.setdefault(v, len(index)) for v in arr),
                                dtype=np.int64, count=arr.size)  # fmt: skip
            uniq = list(index)
    except TypeError:  # unhashable values: one by one
        uniq, codes = [_label(v) for v in arr], np.arange(arr.size, dtype=np.int64)
    labels = [_label(u) for u in uniq]
    # values with one label (1 and "1", or NaN objects): one index
    first: dict[str, int] = {}
    remap = np.array([first.setdefault(t, len(first)) for t in labels], dtype=np.int64)
    distinct = np.array(list(first) or [""], dtype=object)
    return distinct, remap[codes] if len(remap) else codes


def _label(value: Any) -> str:
    if value is None or (isinstance(value, float) and value != value):
        return MISSING_LABEL
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, np.generic):
        value = value.item()
    return str(value)


def group_order(codes: np.ndarray, n: int, within: np.ndarray | None = None) -> np.ndarray:
    """The order of rows grouped by their code (0 … n−1), in row order within a group, or
    by ``within`` when given. Codes sort by radix, 16 bits at a time (one pass for under
    2¹⁶ groups, two for under 2³²): tens of times faster than sorting int64 codes, or a
    lexsort of codes and values."""
    order = np.argsort(within) if within is not None else None
    if n > 1 << 32:  # too many groups for two passes
        c = codes if order is None else codes[order]
        step = np.argsort(c, kind="stable")
        return step if order is None else order[step]
    for shift in (0,) if n <= 1 << 16 else (0, 16):  # low bits first; each pass is stable
        c = codes if order is None else codes[order]
        step = np.argsort(((c >> shift) & 0xFFFF).astype(np.uint16), kind="stable")
        order = step if order is None else order[step]
    assert order is not None
    return order


def natural_order(levels: Iterable[str]) -> list[str]:
    """Categories in the order a column has them by itself: numbers (``as_category``) by
    value, text with the numbers in it by value."""
    levels = list(levels)
    try:
        return sorted(levels, key=float)
    except ValueError:
        return sorted(levels, key=_natural)


def _natural(text: str) -> tuple[Any, ...]:
    """Sort key: numbers in text by value ("site 2" before "site 10")."""
    import re

    return tuple(int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", text))
