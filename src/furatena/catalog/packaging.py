"""Shared packaging policies for frozen and static publication targets."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from furatena.catalog.exceptions import ExportError
from furatena.catalog.lifecycle import check_lifecycle_sources

_ROOT_PATH_ATTRS = (
    "href",
    "src",
    "poster",
    "action",
    "content",
    "hx-get",
    "hx-post",
    "hx-push-url",
    "formaction",
    "data-fura-backlinks-src",
)
_ROOT_PATH_RE = re.compile(
    rf"""(?P<prefix>\s(?:{"|".join(_ROOT_PATH_ATTRS)})=(["']))(?P<url>/[^"']*)""",
    re.IGNORECASE,
)
# Look for a root-relative value first. Searching every quoted string for
# a possible key suffix also scans all the article bodies in large catalogs.
_JSON_URL_ENDINGS = ('"url', '"href', '"self', "_url", "_href")
_JSON_FIELD_BYTES = tuple(key.encode() for key in _JSON_URL_ENDINGS)
_INLINE_ATTR = re.compile(rb"\s(?:" + "|".join(_ROOT_PATH_ATTRS).encode() + rb")$", re.I)
_ATTR_WIDTH = max(map(len, _ROOT_PATH_ATTRS)) + 1
_JSON_URL_RE = re.compile(r'("\s*:\s*")(/[^"]*)(")')


# Keep the title outside the URL and reject footnotes or prose beginning
# with a bracketed number. Shared by Hugo import and Markdown downloads.
REFERENCE_PREFIX = (
    r"^ {0,3}\[(?!\^)[^\[\]\n]+\]:[ \t]*<?"
    r"""(?=[^\s<>()]+>?(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*\r?$)"""
)
_DEFINITION = re.compile(REFERENCE_PREFIX + r"(/(?!/)[^\s<>]+)")


READER_MANIFEST = "reader-manifest.json"


def require_public_tree(root: Path, *, descendants: bool = False) -> None:
    """Reject protected snapshots before treating them as public inputs or outputs."""
    root = root.resolve()
    if any((parent / READER_MANIFEST).exists() for parent in (root, *root.parents)) or (
        descendants and root.is_dir() and next(root.rglob(READER_MANIFEST), None) is not None
    ):
        raise ExportError(
            "A protected reader snapshot cannot be used for public delivery.", path=root
        )


class PackagingLifecycleError(ExportError):
    """Raised when a publication target would violate lifecycle safety."""

    def __init__(self, target: str, errors: list[str], warnings: list[str]) -> None:
        super().__init__(
            f"{target} blocked by lifecycle safety checks",
            operation=target,
        )
        self.target = target
        self.errors = errors
        self.warnings = warnings


def validate_packaging_lifecycle(
    catalog: Any,
    *,
    target: str,
    allow_errors: bool = False,
) -> tuple[list[str], list[str]]:
    """Apply the shared source-lifecycle gate for a publication target."""

    if allow_errors:
        return [], []
    errors, warnings = check_lifecycle_sources(catalog)
    if errors:
        raise PackagingLifecycleError(target, errors, warnings)
    return errors, warnings


def _artifact_files(root: Path) -> Iterator[os.DirEntry[str]]:
    """Walk files without following directory links or statting every entry."""
    if not root.is_dir():
        return
    pending = [str(root)]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
                elif entry.is_file():
                    yield entry


def prune_stale_files(
    root: Path,
    keep_paths: set[Path],
    *,
    suffixes: tuple[str, ...] | None = None,
    preserve: frozenset[Path] = frozenset(),
) -> int:
    """Remove files outside ``keep_paths`` under one packaging target root."""

    if not root.is_dir():
        return 0
    keep = {os.fspath(root / path) for path in keep_paths}
    keep.update(os.fspath(root / path) for path in preserve)
    if root == Path("."):
        keep = {os.path.join(".", path) for path in keep}
    removed = 0
    for entry in _artifact_files(root):
        if suffixes is not None and not entry.name.endswith(suffixes):
            continue
        if entry.path not in keep:
            os.unlink(entry.path)
            removed += 1
    return removed


def normalize_base_path(base_path: str) -> str:
    """Return a leading-slash path without trailing slash, or empty for site root."""

    raw = base_path.strip()
    if not raw or raw == "/":
        return ""
    return "/" + raw.strip("/").rstrip("/")


def _already_scoped(url: str, prefix: str, routes: frozenset[str] = frozenset()) -> bool:
    if routes and url.partition("#")[0].partition("?")[0] in routes:
        return False
    return url == prefix or url.startswith(("//", prefix + "/", prefix + "?", prefix + "#"))


_MANIFEST_URL_RE = re.compile(r'("(?:src|start_url|scope|url|action)"\s*:\s*")(/[^"]*)(")')


def prefix_manifest_urls(text: str, base_path: str) -> str:
    """Scope root-relative web app URLs without changing relative icon paths."""
    normalized = normalize_base_path(base_path)
    if not normalized:
        return text

    def replace_url(match: re.Match[str]) -> str:
        url = match.group(2)
        if _already_scoped(url, normalized):
            return match.group(0)
        return f"{match.group(1)}{normalized}{url}{match.group(3)}"

    return _MANIFEST_URL_RE.sub(replace_url, text)


def prefix_root_paths(text: str, base_path: str, *, routes: frozenset[str] = frozenset()) -> str:
    """Prefix root-relative URLs in HTML or JSON sidecars."""

    normalized = normalize_base_path(base_path)
    if not normalized:
        return text

    def html_repl(match: re.Match[str]) -> str:
        url = match.group("url")
        if _already_scoped(url, normalized, routes):
            return match.group(0)
        return f"{match.group('prefix')}{normalized}{url}"

    def json_repl(match: re.Match[str]) -> str:
        if not match.string.endswith(_JSON_URL_ENDINGS, 0, match.start()):
            return match[0]
        url = match.group(2)
        if _already_scoped(url, normalized, routes):
            return match.group(0)
        return f"{match.group(1)}{normalized}{url}{match.group(3)}"

    def srcset_repl(match: re.Match[str]) -> str:
        def scope_url(token: re.Match[str]) -> str:
            return token[0] if _already_scoped(token[0], normalized) else normalized + token[0]

        attrs, quote, value = match.groups()
        urls = re.sub(r"(?<!\S)/(?!/)[^\s,]+", scope_url, value)
        return attrs + quote + urls + quote

    if "srcset" in text:
        text = re.sub(r"""(\s(?:imagesrcset|srcset)\s*=\s*)(["'])([^"']+)\2""", srcset_repl, text)
    if '="/' in text or "='/" in text:
        text = _ROOT_PATH_RE.sub(html_repl, text)
    return _JSON_URL_RE.sub(json_repl, text)


def _prefix_compact_json(raw: bytes, base_path: str, routes: frozenset[str]) -> bytes:
    return b"".join(_compact_json_parts(raw, base_path, routes))


def _compact_json_parts(
    raw: bytes, base_path: str, routes: frozenset[str]
) -> Iterator[bytes | memoryview]:
    """Scope a local bulk JSON projection without widening all its Unicode text.

    Only the compact freeze encoder guarantees these literal separators.
    Embedded single-quoted HTML attributes are also part of the public contract.
    """
    prefix = normalize_base_path(base_path)
    if not prefix:
        yield raw
        return
    if b"srcset" in raw or b'="/' in raw:
        yield prefix_root_paths(raw.decode(), prefix, routes=routes).encode()
        return
    offsets = [
        match.end() - 1
        for match in re.finditer(b'":"/', raw)
        if raw.endswith(_JSON_FIELD_BYTES, 0, match.start())
    ]
    for match in re.finditer(b"='/", raw):
        end = match.start()
        if _INLINE_ATTR.search(raw, max(0, end - _ATTR_WIDTH), end):
            offsets.append(match.end() - 1)

    insert = prefix.encode()
    view = memoryview(raw)
    start = 0
    for offset in sorted(offsets):
        if raw.startswith(b"//", offset):
            continue
        if raw.startswith(insert, offset):
            end = raw.find(raw[offset - 1 : offset], offset)
            if end < 0 or _already_scoped(raw[offset:end].decode(), prefix, routes):
                continue
        yield view[start:offset]
        yield insert
        start = offset
    yield view[start:]


def prefix_markdown_links(
    text: str, base_path: str, *, routes: frozenset[str] = frozenset()
) -> str:
    """Prefix root-relative markdown links while preserving code spans and fences."""

    normalized = normalize_base_path(base_path)
    if not normalized:
        return text
    if "](/" not in text and "]:" not in text:
        return text
    return "".join(_scoped_markdown_lines(text.splitlines(keepends=True), normalized, routes))


def _scoped_markdown_lines(
    lines: Iterable[str], normalized: str, routes: frozenset[str]
) -> Iterator[str]:
    """Keep fence state across lines, including when streaming a frozen corpus."""
    from furatena.catalog.rewrites import get_rewrite_table

    rewrites = get_rewrite_table()

    def replace_link(match: re.Match[str]) -> str:
        url = match.group(1)
        if _already_scoped(url, normalized, routes):
            return match.group(0)
        # Markdown downloads retain source links, including legacy deploy paths.
        target = rewrites.rewrite(url)
        if target.startswith("/") and not _already_scoped(target, normalized, routes):
            target = normalized + target
        start, end = match.span(1)
        return match.string[match.start() : start] + target + match.string[end : match.end()]

    fence: str | None = None
    for line in lines:
        stripped = line.lstrip()
        if fence is not None:
            # A shorter example fence, an info string or the other delimiter
            # inside a code sample cannot close its surrounding block.
            if stripped.startswith(fence) and not stripped.lstrip(fence[0]).strip():
                fence = None
            yield line
        elif (
            stripped.startswith(("~~~", "```"))
            and (marker := re.match(r"(`{3,}|~{3,})", stripped))
            and (marker[0][0] == "~" or "`" not in stripped[marker.end() :])
        ):
            fence = marker[0]
            yield line
        elif "](" not in line and "]:" not in line:
            yield line
        else:
            if "]:" in line:
                line = _DEFINITION.sub(replace_link, line)
            parts = re.split(r"(`+[^`]*`+)", line)
            yield "".join(
                part if index % 2 else re.sub(r"\]\((/[^)]*)\)", replace_link, part)
                for index, part in enumerate(parts)
            )
