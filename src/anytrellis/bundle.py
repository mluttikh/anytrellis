"""The code that draws plots in a page without a kernel: ``standalone.js`` and its styles,
``widget.css``. A page of one plot has them inside (``to_html``); a site of many loads them
once (``save_bundle``) and holds each plot's data (``embed_html``)."""

from __future__ import annotations

import json
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

_STATIC = Path(__file__).parent / "static"


@lru_cache(maxsize=1)
def package_version() -> str:
    """This anytrellis's version (shown in the plot's help, ?)."""
    try:
        return version("anytrellis")
    except PackageNotFoundError:  # a source tree that is not installed
        return "0.0.0"


def bundle() -> tuple[str, str]:
    """The script and the styles, as text."""
    script, css = _STATIC / "standalone.js", _STATIC / "widget.css"
    if not script.exists():
        raise FileNotFoundError("the JavaScript bundle is not built: run `npm run build` in js/")
    return script.read_text(encoding="utf-8"), css.read_text(encoding="utf-8")


def save_bundle(folder: str | Path) -> tuple[Path, Path]:
    """Write the code that draws embedded plots, ``standalone.js`` and ``widget.css``, into
    ``folder`` (made if it isn't there); returns their paths. A page loads both once, for
    any number of plots from ``embed_html()``.

    ```python
    at.save_bundle("docs/assets/anytrellis")
    ```

    Run it each time the site is built, so the code is that of the anytrellis which made the
    plots. A file that is already the same is left alone, so a server watching the folder
    does not build again for it.
    """
    script, css = bundle()
    # its version, so a page can tell plots newer than its code (standalone.ts)
    script = f"window.anytrellisVersion={json.dumps(package_version())};\n{script}"
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    paths = out / "standalone.js", out / "widget.css"
    for path, text in zip(paths, (script, css), strict=True):
        data = text.encode("utf-8")
        if not path.is_file() or path.read_bytes() != data:
            path.write_bytes(data)
    return paths
