"""Shipped vendor assets for the docs runtime (htmx 4.0.2 and mermaid)."""

from __future__ import annotations

from importlib.resources import files

HTMX_VERSION = "4.0.2"

# The htmx 4 core, then the extensions every docs shell loads with it.
HTMX_FILES = (
    f"htmx-{HTMX_VERSION}.min.js",
    f"hx-sse-{HTMX_VERSION}.min.js",
    f"hx-preload-{HTMX_VERSION}.min.js",
)
MERMAID_FILE = "mermaid.min.js"

VENDOR_FILES = (*HTMX_FILES, MERMAID_FILE)


def vendor_dir() -> str:
    """Directory containing vendored JS shipped with ``furatena.catalog``."""
    return str(files("furatena.catalog") / "vendor")
