"""Front matter splitting through Patitas' parser."""

from __future__ import annotations

from typing import Any

from patitas.frontmatter import parse_frontmatter


def split_frontmatter(source: str) -> tuple[dict[str, Any], str]:
    """Split YAML frontmatter using Patitas' parser."""
    meta, body = parse_frontmatter(source)
    return meta or {}, body
