"""Route and title helpers shared by catalog search without an import cycle."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

_SEP_RE = re.compile(r"[-_\s]+")
_INSTALL_WORD_RE = re.compile(r"\binstallation\b")
_CONFIG_WORD_RE = re.compile(r"\b(?:configure|configuration)\b")
_GETTING_STARTED_RE = re.compile(r"\bgetting started\b")
_QUICK_START_RE = re.compile(r"\bquick start\b")
HTTP_METHOD_RE = re.compile(r"^(?:GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS|TRACE) /")
DOTTED_SYMBOL_RE = re.compile(r"\w+(?:\.\w+)+")


def page_terms(text: str) -> str:
    """Normalize route and query vocabulary shared with the static reader."""
    words = _SEP_RE.sub(" ", text).strip()
    words = _INSTALL_WORD_RE.sub("install", words)
    words = _CONFIG_WORD_RE.sub("config", words)
    words = _GETTING_STARTED_RE.sub("get started", words)
    return _QUICK_START_RE.sub("quickstart", words)


def page_leaf(url: str) -> str:
    """Return the normalized final route segment of a page URL."""
    return page_terms(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].lower())


def route_fields(url: str, title: str) -> tuple[str, bool, bool]:
    """Precompute the route leaf and title flags used by concurrent search."""
    leaf = page_leaf(url) if url else ""
    is_http = bool(HTTP_METHOD_RE.match(title))
    is_dotted = bool(DOTTED_SYMBOL_RE.fullmatch(title))
    return (leaf, is_http, is_dotted)
