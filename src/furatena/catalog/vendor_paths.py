"""Shipped vendor assets for the docs runtime (htmx, extensions)."""

from __future__ import annotations

import os
from importlib.resources import files

HTMX_PREVIEW_ENV = "FURA_HTMX_PREVIEW"
HTMX2_VERSION = "2.0.10"
HTMX4_PREVIEW_VERSION = "4.0.0-beta5"
HTMX4_STABLE_VERSION = "4.0.2"
_HTMX4_VERSIONS = (HTMX4_PREVIEW_VERSION, HTMX4_STABLE_VERSION)


def _htmx4_files(version: str) -> tuple[str, ...]:
    return tuple(
        f"{asset}-{version}.min.js" for asset in ("htmx", "htmx-2-compat", "hx-sse", "hx-preload")
    )


HTMX4_PREVIEW_FILES = _htmx4_files(HTMX4_PREVIEW_VERSION)


VENDOR_FILES = (
    "htmx.min.js",
    "htmx-ext-sse.js",
    "htmx-ext-preload.js",
    *HTMX4_PREVIEW_FILES,
    *_htmx4_files(HTMX4_STABLE_VERSION),
    "mermaid.min.js",
)


def vendor_dir() -> str:
    """Directory containing vendored JS shipped with ``furatena.catalog``."""
    return str(files("furatena.catalog") / "vendor")


def resolve_htmx_preview() -> str | None:
    """Resolve the explicitly pinned htmx preview, or keep the stable default."""
    configured = os.environ.get("FURA_HTMX_PREVIEW", "").strip()
    if not configured:
        return None
    if configured not in _HTMX4_VERSIONS:
        raise ValueError(
            f"{HTMX_PREVIEW_ENV} must be one of {_HTMX4_VERSIONS!r} when selecting the local htmx bundle."
        )
    return configured
