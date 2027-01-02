"""The Python that makes a plot (``Trellis.code``, the settings panel's "Copy as Python"):
the calls that made it, as they were recorded, with what was changed since by hand (in
the settings panel, the page bar, on a panel) written in.

``recorded`` wraps the methods that build a plot: each call is kept with its arguments,
and the layer it added. A call made by another recorded call (``pairs`` adding its
layers) is not kept: running the outer one makes it again.
"""

from __future__ import annotations

import ast
import datetime as dt
import functools
import json
import math
import string
import sys
from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field, fields
from typing import Any

import numpy as np

from anytrellis.data import column_values, is_column, is_table
from anytrellis.names import check_call, check_names
from anytrellis.periods import Period
from anytrellis.ranges import RANGES, Cut
from anytrellis.theme import Theme


@dataclass
class Call:
    """A recorded call: the method's name, its arguments, and the layer it added."""

    name: str
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    layer: Any = None


def recorded[F: Callable[..., Any]](method: F) -> F:
    """Keep each call of ``method`` (on ``self._calls``), unless another recorded call
    made it."""

    name = getattr(method, "__name__", "")

    @functools.wraps(method)
    def call(self: Any, *args: Any, **kwargs: Any) -> Any:
        if self._recording:
            return method(self, *args, **kwargs)
        check_call(method, kwargs)
        self._recording = True
        before = len(self._layers)
        try:
            out = method(self, *args, **kwargs)
        finally:
            self._recording = False
        layer = self._layers[before] if len(self._layers) > before else None
        self._calls.append(Call(name, args, dict(kwargs), layer))
        self._sync_code()
        return out

    return call  # ty: ignore[invalid-return-type]


def recorded_init[F: Callable[..., Any]](init: F) -> F:
    """Keep the arguments a plot was made with (``self._given``); the calls ``__init__``
    makes are not kept."""

    @functools.wraps(init)
    def call(self: Any, *args: Any, **kwargs: Any) -> None:
        if getattr(self, "_recording", False):  # a subclass's __init__ calling this one
            init(self, *args, **kwargs)
            return
        check_names(type(self).__name__, kwargs)
        self._given = Call(type(self).__name__, args, dict(kwargs))
        self._calls = []
        self._named = []
        self._recording = True
        try:
            init(self, *args, **kwargs)
        finally:
            self._recording = False

    return call  # ty: ignore[invalid-return-type]


LISTED = 50
"""The most values of an array or a column that are written out."""


@dataclass
class Named:
    """A table's code as its plot's maker gave it (``Trellis.name_data``): text with blanks,
    and the blanks' values."""

    table: Any
    parts: list[tuple[str, str | None, bool]]
    """Each piece of text, the blank after it, and whether that is an operand there."""
    values: dict[str, Any]

    def text(self) -> str:
        out = ""
        for before, blank, operand in self.parts:
            out += before
            if blank is not None:
                value = literal(self.values[blank])
                out += f"({value})" if operand and not _closed(value) else value
        return out


def template(table: Any, code: str, values: Mapping[str, Any]) -> Named:
    """``name_data()``'s code, checked: one expression, each blank a whole value in it."""
    where = f"name_data(table, {code!r})"
    if not isinstance(code, str):
        raise TypeError(f"name_data(table, code): code is text, got {code!r}")
    try:
        pieces = list(string.Formatter().parse(code.strip()))
    except ValueError as e:
        raise ValueError(
            f"{where}: {e}; a brace that isn't a blank is doubled: {{{{ }}}}"
        ) from None
    texts: list[tuple[str, str | None]] = []
    for before, blank, spec, conversion in pieces:
        if blank is not None and (not blank.isidentifier() or spec or conversion):
            raise ValueError(f"{where}: a blank is a name in braces, as {{lines}}; a brace that "
                             "isn't a blank is doubled: {{ }}")  # fmt: skip
        if blank is not None and blank not in values:
            raise ValueError(f"{where}: no value for {{{blank}}}; give {blank}=...")
        texts.append((before, blank))
    used = {blank for _, blank in texts if blank is not None}
    if unused := [name for name in values if name not in used]:
        raise ValueError(f"{where}: no blank for {', '.join(f'{n}=' for n in unused)}")
    if any(value is table for value in values.values()):
        raise ValueError(
            f"{where}: the table can't be made from itself; give the one it was made from"
        )
    marks = [f"_blank_{i}_" for i in range(len(texts))]
    filled = "".join(
        t + (m if b is not None else "") for (t, b), m in zip(texts, marks, strict=True)
    )
    try:  # as an argument, where it will stand: a comment or a second expression shows
        call = ast.parse(f"_({filled}, 0)", mode="eval").body
    except SyntaxError:
        call = None
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and len(call.args) == 2
            and not isinstance(call.args[0], ast.Starred)):  # fmt: skip
        raise ValueError(f"{where}: give one Python expression, as 'prepare({{lines}})'")
    whole: dict[str, bool] = {}
    for parent in ast.walk(call):
        for child in ast.iter_child_nodes(parent):
            if isinstance(child, ast.Name) and child.id in marks:
                holds = isinstance(parent, ast.Call | ast.keyword | ast.List | ast.Tuple | ast.Dict)
                whole[child.id] = holds and child is not getattr(parent, "func", None)
    lost = [b for (_, b), m in zip(texts, marks, strict=True) if b is not None and m not in whole]
    if lost:
        raise ValueError(f"{where}: {{{lost[0]}}} is written as Python, text with its quotes; "
                         "a blank stands for a whole value, not inside quotes")  # fmt: skip
    parts = [(t, b, b is not None and not whole[m]) for (t, b), m in zip(texts, marks, strict=True)]
    return Named(table, parts, dict(values))


def _closed(text: str) -> bool:
    """Whether an expression can be followed by ``.method()`` or an operator as it is."""
    node = ast.parse(text, mode="eval").body
    return isinstance(node, ast.Name | ast.Call | ast.Attribute | ast.Subscript | ast.List)


@dataclass
class Names:
    """What tables are called while code is written: as ``name_data`` says, else by their
    name in the notebook, else by a stand-in, which ``notes`` tells of."""

    named: Sequence[Named] = ()
    standing: list[tuple[str, Any]] = field(default_factory=list)
    """The stand-ins, and what each stands for."""
    _writing: list[Named] = field(default_factory=list)

    def of(self, obj: Any) -> str | None:
        """The code for ``obj`` if it was named, or has a name in the notebook."""
        for n in self.named:
            if n.table is obj and not any(n is w for w in self._writing):
                self._writing.append(n)  # (two tables each made from the other: its name)
                try:
                    return n.text()
                finally:
                    self._writing.pop()
        return source_name(obj)

    def stand_in(self, obj: Any) -> str:
        """``data`` for a table without a name (``value`` for anything else), or ``data_2``,
        ...: one for each, and none that the notebook uses."""
        for name, other in self.standing:
            if other is obj:
                return name
        base = "data" if is_table(obj) else "value"
        taken = {name for name, _ in self.standing}.union(*_spaces())
        name, i = base, 2
        while name in taken:
            name, i = f"{base}_{i}", i + 1
        self.standing.append((name, obj))
        return name

    def notes(self) -> str:
        """A comment for each stand-in."""
        return "".join(
            f"# {name}: a table without a name here\n" if is_table(o)
            else f"# {name}: an argument without a name here ({type(o).__name__})\n"
            for name, o in self.standing
        )  # fmt: skip


_names: ContextVar[Names | None] = ContextVar("names", default=None)


def written(named: Sequence[Named], write: Callable[[], str]) -> str:
    """What ``write`` returns, its tables called as ``named`` says, and above it a comment
    for each that has no name."""
    names = Names(named)
    token = _names.set(names)
    try:
        text = write()
    finally:
        _names.reset(token)
    return names.notes() + text


def _spaces() -> list[Mapping[str, Any]]:
    """The notebook's variables (and a script's)."""
    spaces: list[Mapping[str, Any]] = []
    try:
        from IPython import get_ipython

        shell = get_ipython()
        if shell is not None:
            spaces.append(shell.user_ns)
    except ImportError:
        pass
    main = sys.modules.get("__main__")
    if main is not None:
        spaces.append(vars(main))
    return spaces


def source_name(obj: Any) -> str | None:
    """The name a notebook gave ``obj`` (its first variable holding this very object)."""
    for space in _spaces():
        for name, value in list(space.items()):
            if value is obj and not name.startswith("_"):
                return name
    return None


def literal(value: Any) -> str:
    """``value`` as Python source: a table as its name (``Names``)."""
    if value is None or isinstance(value, bool):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, np.datetime64 | np.timedelta64) and np.datetime_data(value)[0] in (
        "ns", "ps", "fs", "as",
    ):  # fmt: skip
        value = value.astype(f"{value.dtype.kind}8[us]")  # (of ns, item() is a whole number)
    if hasattr(value, "item") and callable(value.item) and getattr(value, "shape", None) == ():
        value = value.item()  # a numpy scalar
    if value is None or isinstance(value, bool):
        return repr(value)
    if isinstance(value, int):
        return repr(value)
    if isinstance(value, float):
        return repr(value) if math.isfinite(value) else f'float("{value}")'
    if isinstance(value, tuple):
        inner = ", ".join(literal(v) for v in value)
        return f"({inner},)" if len(value) == 1 else f"({inner})"
    if isinstance(value, list):
        return "[" + ", ".join(literal(v) for v in value) + "]"
    names = _names.get() or Names()
    if isinstance(value, Mapping):
        columns = [v for v in value.values() if isinstance(v, list | tuple) or is_column(v)]
        if columns and len(columns) == len(value):  # a table of lists or arrays
            if name := names.of(value):
                return name
            if any(is_column(v) and len(v) > LISTED for v in columns):
                return names.stand_in(value)
        return "{" + ", ".join(f"{literal(k)}: {literal(v)}" for k, v in value.items()) + "}"
    if isinstance(value, Theme):
        return _theme(value)
    if isinstance(value, Period):
        return call_text("period", [value.column, *([value.step] if value.step else [])], {})
    if isinstance(value, Cut):
        if value.width is not None:
            return call_text("cut", [value.column], {"width": value.width})
        into = list(value.into) if isinstance(value.into, tuple) else value.into
        return call_text("cut", [value.column, *([] if into == RANGES else [into])], {})
    if isinstance(value, dt.datetime | dt.date | dt.timedelta):
        if hasattr(value, "to_pydatetime"):  # pandas' own
            value = value.to_pydatetime(warn=False)
        elif hasattr(value, "to_pytimedelta"):
            value = value.to_pytimedelta()
        return repr(value)
    if name := names.of(value):
        return name
    if is_column(value) and len(value) <= LISTED:
        return literal(column_values(value))
    return names.stand_in(value)


def _theme(theme: Theme) -> str:
    """A theme as its base and the settings it changes."""
    base = Theme(theme.base)
    changed = [f"{f.name}={literal(getattr(theme, f.name))}" for f in fields(Theme)
               if f.name != "base" and getattr(theme, f.name) != getattr(base, f.name)]  # fmt: skip
    return "Theme(" + ", ".join([literal(theme.base), *changed]) + ")"


def call_text(name: str, args: Sequence[Any], kwargs: Mapping[str, Any]) -> str:
    """``name(arg, key=value, ...)``."""
    parts = [literal(a) for a in args] + [f"{k}={literal(v)}" for k, v in kwargs.items()]
    return f"{name}({', '.join(parts)})"


def chained(head: str, calls: Sequence[str]) -> str:
    """The plot's expression: its first call, then each method on a line of its own."""
    if not calls:
        return head
    return "(\n    " + head + "".join(f"\n    .{c}" for c in calls) + "\n)"
