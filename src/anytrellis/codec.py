"""Binary encodings for arrays sent to the browser.

Arrays travel as raw little-endian typed buffers described by a small JSON descriptor, so
the browser can view them without parsing or copying. The descriptor's ``id`` is a hash of
the bytes and the dtype: identical data always has the same id and is sent once.
"""

from __future__ import annotations

import base64
import hashlib
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

DTYPES = {
    "float64": "<f8",
    "float32": "<f4",
    "int32": "<i4",
    "uint32": "<u4",
    "uint16": "<u2",
    "uint8": "u1",
}
"""The dtypes the browser reads, and their NumPy spelling."""


@dataclass(frozen=True)
class Encoded:
    """An encoded array: a JSON-able descriptor plus the raw bytes."""

    descriptor: dict[str, Any]
    data: bytes

    @property
    def id(self) -> str:
        return self.descriptor["id"]


def encode(values: Any, dtype: str, *, components: int = 1) -> Encoded:
    """Encode an array of shape ``(n,)`` or ``(n, components)`` as ``dtype``."""
    if dtype not in DTYPES:
        raise ValueError(f"unknown dtype {dtype!r}; known: {list(DTYPES)}")
    arr = np.asarray(values)
    if arr.ndim == 2 and arr.shape[1] != components:
        raise ValueError(f"expected {components} components, got shape {arr.shape}")
    if arr.ndim == 1 and components > 1:
        raise ValueError("pass a (n, components) array for interleaved data")
    data = np.ascontiguousarray(arr.astype(DTYPES[dtype], copy=False)).tobytes()
    count = int(arr.shape[0]) if arr.ndim else 1
    digest = hashlib.blake2b(data, digest_size=12).hexdigest()
    descriptor = {
        "id": f"{digest}-{dtype}-{components}",
        "dtype": dtype,
        "count": count,
        "components": components,
        "byteLength": len(data),
    }
    return Encoded(descriptor, data)


PACKED = "deflate,"
"""What comes before the base64 of compressed bytes in a page."""


def packed(data: bytes) -> str:
    """Bytes as text for a saved page: base64, of the bytes compressed (``PACKED`` in front)
    where that is smaller. Compressed first, as base64 hides what repeats in numbers from
    the compression a page gets on its way."""
    small = zlib.compress(data)
    if len(small) + len(PACKED) < len(data):
        return PACKED + base64.b64encode(small).decode("ascii")
    return base64.b64encode(data).decode("ascii")


class Buffers:
    """The buffers of a plot's spec, by id: what the browser may ask for."""

    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}

    def add(self, values: Any, dtype: str, *, components: int = 1) -> dict[str, Any]:
        """Encode ``values``, keep the bytes, and return the descriptor for the spec."""
        enc = encode(values, dtype, components=components)
        self.data[enc.id] = enc.data
        return enc.descriptor

    def add_tiles(self, coords: np.ndarray) -> dict[str, Any]:
        """The corners of rectangles, ``(n, 4)``: x0, y0, x1, y1. In a grid, each column's two
        sides once and each row's, and every tile's place among them (``x`` and ``y``: ``ends``
        and ``at``), to the last bit; where that is not much smaller, as ``add``. ``read``
        takes either."""
        n = len(coords)
        sides = [_ends(coords[:, [k, k + 2]]) for k in (0, 1)] if n >= FEW_TILES else []
        if len(sides) < 2 or any(s is None for s in sides):
            return self.add(coords, "float64", components=4)
        if sum(a.nbytes for s in sides if s is not None for a in s) > coords.nbytes * 0.6:
            return self.add(coords, "float64", components=4)
        refs = [{"ends": self.add(s[0], "float64", components=2),
                 "at": self.add(s[1], "uint8" if s[1].dtype == np.uint8 else "uint16")}
                for s in sides if s is not None]  # fmt: skip
        ids = "".join(r[k]["id"] for r in refs for k in ("ends", "at"))
        digest = hashlib.blake2b(ids.encode(), digest_size=12).hexdigest()
        return {"id": f"{digest}-tiles", "dtype": "float64", "count": n, "components": 4,
                "x": refs[0], "y": refs[1]}  # fmt: skip

    def read(self, ref: dict[str, Any]) -> np.ndarray:
        """The array a descriptor of ``add`` or ``add_tiles`` stands for."""
        if "x" in ref:
            x, y = (self.read(ref[k]["ends"])[self.read(ref[k]["at"])] for k in ("x", "y"))
            return np.stack([x[:, 0], y[:, 0], x[:, 1], y[:, 1]], axis=1)
        data = np.frombuffer(self.data[ref["id"]], dtype=DTYPES[ref["dtype"]])
        data = data[: ref["count"] * ref["components"]]
        return data.reshape(-1, ref["components"]) if ref["components"] > 1 else data


FEW_TILES = 256
"""Fewer rectangles than this are sent corner by corner."""


def refs_of(ref: dict[str, Any]) -> list[dict[str, Any]]:
    """The descriptors of the buffers ``ref`` needs: itself, or a grid of tiles' four."""
    return [ref[a][b] for a in ("x", "y") for b in ("ends", "at")] if "x" in ref else [ref]


def _ends(pairs: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """The distinct pairs of ``(n, 2)``, and each row's place among them; None: too many, or
    one low side with several high ones (tiles of different widths)."""
    bits = np.ascontiguousarray(pairs).view(np.uint64)
    some = bits[:: len(bits) // 4096 + 1, 0]
    if len(np.unique(some)) > 0.9 * len(some) > 1000:
        return None  # scattered, by a sample: the sort below is slow on many
    _, first, at = np.unique(bits[:, 0], return_index=True, return_inverse=True)
    if len(first) > 2**16 or not np.array_equal(bits[first, 1][at], bits[:, 1]):
        return None
    return pairs[first], at.astype(np.uint8 if len(first) <= 2**8 else np.uint16)


def slim(values: np.ndarray, edges: Sequence[float] = ()) -> np.ndarray:
    """A colour's values as 32-bit where nothing shown or chosen by them changes: within a
    millionth of their range, whole numbers exactly, and each on its side of the ``edges`` of
    a stepped scale. Else as they are."""
    finite = values[np.isfinite(values)]
    if not len(finite) or np.abs(finite).max() > np.finfo(np.float32).max:
        return values
    small = finite.astype(np.float32)
    error = np.abs(small.astype(np.float64) - finite).max()
    if error > (finite.max() - finite.min()) * 1e-6:
        return values
    if error and (finite == np.floor(finite)).all():
        return values
    steps = np.asarray(edges, dtype=np.float64)
    if len(steps) and not np.array_equal(
        np.searchsorted(steps, finite, side="right"),
        np.searchsorted(steps.astype(np.float32), small, side="right"),
    ):
        return values
    return values.astype(np.float32)
