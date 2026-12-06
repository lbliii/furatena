"""Shipped vendor assets for the docs runtime (htmx, extensions)."""

from __future__ import annotations

import os
from importlib.resources import files

HTMX_PREVIEW_ENV = "FURA_HTMX_PREVIEW"
HTMX2_VERSION = "2.0.10"
HTMX4_PREVIEW_VERSION = "4.0.0-beta5"
HTMX4_STABLE_VERSION = "4.0.2"
_HTMX4_VERSIONS = (HTMX4_PREVIEW_VERSION, HTMX4_STABLE_VERSION)
_SELECTABLE_VERSIONS = (HTMX2_VERSION, *_HTMX4_VERSIONS)


def _htmx4_files(version: str) -> tuple[str, ...]:
    return tuple(
        f"{asset}-{version}.min.js" for asset in ("htmx", "htmx-2-compat", "hx-sse", "hx-preload")
    )


HTMX4_PREVIEW_FILES = _htmx4_files(HTMX4_PREVIEW_VERSION)
HTMX2_FILES = ("htmx.min.js", "htmx-ext-sse.js", "htmx-ext-preload.js")


VENDOR_FILES = (
    *HTMX2_FILES,
    *HTMX4_PREVIEW_FILES,
    *_htmx4_files(HTMX4_STABLE_VERSION),
    "mermaid.min.js",
)


def vendor_dir() -> str:
    """Directory containing vendored JS shipped with ``furatena.catalog``."""
    return str(files("furatena.catalog") / "vendor")


def resolve_htmx_preview() -> str | None:
    """Return the htmx 4 bundle pin, or None for the 2.0.10 rollback.

    An empty ``FURA_HTMX_PREVIEW`` selects self-hosted htmx 4.0.2, including
    ``hx-preload``. Set the variable to ``2.0.10`` to serve the legacy core,
    SSE, and preload extensions for this release. ``4.0.0-beta5`` remains
    available for the historical evaluation.
    """
    configured = os.environ.get("FURA_HTMX_PREVIEW", "").strip()
    if not configured or configured == HTMX4_STABLE_VERSION:
        return HTMX4_STABLE_VERSION
    if configured == HTMX2_VERSION:
        return None
    if configured == HTMX4_PREVIEW_VERSION:
        return configured
    raise ValueError(
        f"{HTMX_PREVIEW_ENV} must be one of {_SELECTABLE_VERSIONS!r} "
        "when selecting the local htmx bundle."
    )


def selected_htmx_files(pin: str | None = None) -> tuple[str, ...]:
    """Filenames for the selected runtime. None means the 2.0.10 rollback."""
    if pin is None:
        return HTMX2_FILES
    return _htmx4_files(pin)
