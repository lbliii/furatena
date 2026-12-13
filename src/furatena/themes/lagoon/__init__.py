"""Lagoon — default Furatena docs skin (teal lagoon brand + docs chrome)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from furatena.catalog.theme_pack import ThemePack

PACK = ThemePack(
    name="lagoon",
    root=Path(__file__).resolve().parent,
    packaged_id="furatena",
)


def stylesheet_hrefs() -> tuple[str, ...]:
    """Load the Gilded cascade in order without relying on cached CSS imports."""
    paths = (PACK.styles, "skin/product.css", "skin/stories.css")
    return tuple(
        f"/docs-theme/local/{path}?v={hashlib.sha256(PACK.file(path).read_bytes()).hexdigest()[:12]}"
        for path in paths
    )
