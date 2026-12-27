"""Configurable URL prefix rewrites (legacy deploy paths, etc.)."""

from __future__ import annotations

import re
from contextvars import ContextVar, Token
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

# Only exact local documentation paths can be claimed by a page. Underscore
# namespaces (including _author), extensions and traversal are never routes.
_DOC_PATH = re.compile(r"/docs/(?:[a-zA-Z0-9][a-zA-Z0-9_-]*/)+")


def is_doc_path(path: str) -> bool:
    return len(path) <= 512 and bool(_DOC_PATH.fullmatch(path))


def redirect_paths(node: Any) -> tuple[str, ...]:
    paths = node.meta.get("redirect_from")
    if not isinstance(paths, (list, tuple)) or not is_doc_path(node.url):
        return ()
    return tuple(
        dict.fromkeys(
            path
            for path in paths
            if isinstance(path, str) and is_doc_path(path) and path != node.url
        )
    )


_DEFAULT_PREFIXES: tuple[tuple[str, str], ...] = (
    ("/chirp/docs/", "/docs/"),
    ("/chirp/", "/"),
)


@dataclass(frozen=True, slots=True)
class RewriteTable:
    """Longest-prefix rewrite rules for internal hrefs."""

    rules: tuple[tuple[str, str], ...] = _DEFAULT_PREFIXES

    def rewrite(self, href: str) -> str:
        href = href.strip()
        if not href.startswith("/"):
            return href
        best_from = ""
        best_to = ""
        for from_prefix, to_prefix in self.rules:
            if href.startswith(from_prefix) and len(from_prefix) > len(best_from):
                best_from = from_prefix
                best_to = to_prefix
        if not best_from:
            return href
        suffix = href[len(best_from) :]
        if not best_to.endswith("/") and suffix and not suffix.startswith("/"):
            return f"{best_to.rstrip('/')}/{suffix}"
        return best_to + suffix


def load_rewrite_table(path: Path | None) -> RewriteTable:
    """Load prefix rewrites from YAML or return legacy defaults."""
    if path is None or not path.is_file():
        return RewriteTable()
    import yaml

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return load_rewrite_table_from_dict(raw)


_DEFAULT_TABLE = RewriteTable()
_ACTIVE = ContextVar("furatena_rewrite_table", default=_DEFAULT_TABLE)


def get_rewrite_table() -> RewriteTable:
    return _ACTIVE.get()


def set_rewrite_table(table: RewriteTable) -> Token[RewriteTable]:
    """Bind the table for directive callbacks during one render."""
    return _ACTIVE.set(table)


def load_rewrite_table_from_dict(raw: dict[str, Any] | None) -> RewriteTable:
    if not raw:
        return RewriteTable()
    rules: list[tuple[str, str]] = []
    for item in raw.get("prefixes") or []:
        if not isinstance(item, dict):
            continue
        from_prefix = str(item.get("from") or "").strip()
        to_prefix = str(item.get("to") or "").strip()
        if from_prefix:
            rules.append((from_prefix, to_prefix))
    if not rules:
        return RewriteTable()
    rules.sort(key=lambda pair: len(pair[0]), reverse=True)
    return RewriteTable(rules=tuple(rules))


def resolve_page_href(href: str, source_url: str) -> str:
    """Resolve a path against its page, leaving external URLs and fragments intact."""
    if not source_url or href.startswith(("/", "#", "?")) or ":" in href.split("/", 1)[0]:
        return href
    return urljoin(source_url.rstrip("/") + "/", href)


def normalize_internal_url(href: str, rewrite_table: RewriteTable | None = None) -> str | None:
    """Normalize an internal docs href, or return None when external/invalid."""
    if not href or not href.startswith("/") or href.startswith("//"):
        return None
    cleaned = (rewrite_table or get_rewrite_table()).rewrite(
        unescape(href.split("#", 1)[0].split("?", 1)[0].strip())
    )
    if not cleaned:
        return None
    return cleaned if cleaned.endswith("/") or cleaned == "/" else f"{cleaned}/"
