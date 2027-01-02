"""Column names given to a plot: a clear error for what isn't one.

``x=`` and the others take a column's name. A column itself (``x=df["dose"]``), an expression
(``x=pl.col("dose")``) or a list of values are what other packages take; without a check they
fail far from the call, in words about types.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import numpy as np

from anytrellis.data import is_column

ONE = frozenset({"x", "y", "x2", "y2", "z", "color", "shape", "size", "opacity", "text",
                 "strip_label"})  # fmt: skip
"""Arguments that take one column's name (some a value instead)."""
SEVERAL = frozenset({"group", "tooltip", "wrap", "row", "col", "page", "link", "repeat"})
"""Arguments that take a column's name or several."""
PLACES = frozenset({"x", "y", "x2", "y2"})
"""Those of ``ONE`` that are always a column: a list there is a list of values."""
VALUES = frozenset({"rule", "annotate", "axis", "legend"})
"""Methods whose ``x``, ``y`` and others are values, or not columns at all."""


def _is_expression(value: Any) -> bool:
    """A Polars, narwhals, Ibis or DuckDB expression."""
    return any(c.__name__ in ("Expr", "Expression") for c in type(value).__mro__)


def _name_of(value: Any) -> str | None:
    """The name of a column or a plain ``col("name")``, if it has one."""
    name = getattr(value, "name", None)
    if isinstance(name, str) and name:
        return name
    for name in _names_in(value):
        if str(value) in (f'col("{name}")', name, f'"{name}"'):
            return name
    return None


def _names_in(value: Any) -> list[str]:
    """The columns an expression reads, as far as it tells."""
    try:
        return [str(n) for n in value.meta.root_names()]
    except Exception:
        try:
            return [str(value.get_name())]
        except Exception:
            return []


def check_names(where: str, given: Mapping[str, Any]) -> None:
    """Raise ``TypeError`` for an argument of ``where`` (a method's name) that is a column,
    an expression or values in place of a column's name."""
    for key, value in given.items():
        if key not in ONE and key not in SEVERAL:
            continue
        found = value
        if key in SEVERAL:
            if isinstance(value, list | tuple):
                found = next((v for v in value if is_column(v) or _is_expression(v)), None)
            elif isinstance(getattr(value, "name", None), str):
                pass  # a column of names is still a column
            elif is_column(value) and all(isinstance(v, str) for v in value):
                continue  # names in an array or an index: df.columns[:3]
        call = f"{where}({key}=...)"
        if _is_expression(found):
            name = _name_of(found)
            how = f"{key}={name!r}" if name else (
                "add it to the table first, as with_columns() does, and give the new column's name"
            )  # fmt: skip
            raise TypeError(f"{call} takes a column's name, not an expression: {how}")
        if is_column(found) or (key in PLACES and isinstance(found, list | tuple)):
            name = None if isinstance(found, np.ndarray | list | tuple) else _name_of(found)
            how = f"{key}={name!r}" if name else (
                "put them in the plot's table, Trellis({'" + key + "': values, ...}), and give "
                f"{key}={key!r}"
            )  # fmt: skip
            raise TypeError(f"{call} takes a column's name, not its values: {how}")


def check_call(method: Callable[..., Any], kwargs: Mapping[str, Any]) -> None:
    """``check_names`` for a call of a plot's ``method``."""
    name = getattr(method, "__name__", "")
    if name not in VALUES:
        check_names(name, kwargs)
