"""Discover documentation source files on disk."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from furatena.catalog.access import is_public_meta
from furatena.catalog.sources.parse import parse_source_text
from furatena.catalog.sources.types import MountSourceConfig, PageSource

_LOG = logging.getLogger(__name__)

# Characters that end or alter a bare Markdown link destination. Preserve
# existing percent escapes and URL delimiters.
_WIKILINK_DESTINATION_ESCAPES = {
    **{code: f"%{code:02X}" for code in (*range(33), 127)},
    ord("("): "%28",
    ord(")"): "%29",
    ord("<"): "%3C",
    ord(">"): "%3E",
}


def _wikilink_destination(destination: str) -> str:
    return destination.translate(_WIKILINK_DESTINATION_ESCAPES)


def apply_url_prefix(url: str, prefix: str) -> str:
    if not prefix:
        return url
    if url == "/":
        return prefix
    return prefix.rstrip("/") + url


def file_to_url(
    content_root: Path,
    path: Path,
    *,
    url_prefix: str = "",
    index_files: frozenset[str] | None = None,
) -> tuple[str, str]:
    """Map a content file to ``(url, slug)`` under the content root."""
    index_names = index_files or frozenset({"_index.md"})
    rel = path.relative_to(content_root)
    parts = list(rel.parts)
    filename = parts[-1]
    if filename in index_names:
        parts = parts[:-1]
        slug = "/".join(parts)
        url = f"/{slug}/" if slug else "/"
    else:
        parts[-1] = Path(parts[-1]).stem
        slug = "/".join(parts)
        url = f"/{slug}/" if slug else "/"
    return apply_url_prefix(url, url_prefix), slug


class FilesystemScanner:
    """Scan a content root for configured source extensions."""

    def __init__(self, config: MountSourceConfig) -> None:
        self._config = config

    @property
    def config(self) -> MountSourceConfig:
        return self._config

    def scan(
        self,
        content_root: Path,
        *,
        url_prefix: str = "",
        include_private: bool = False,
    ) -> list[PageSource]:
        content_root = content_root.resolve()
        extensions = self._config.tracked_extensions()
        files: list[Path] = []
        for ext in extensions:
            files.extend(content_root.rglob(f"*{ext}"))
        files = sorted({path.resolve() for path in files}, key=str)

        pages: list[PageSource] = []
        for path in files:
            rel_path = path.relative_to(content_root)
            source = path.read_text(encoding="utf-8")
            content_format = self._config.content_format_for(path)
            try:
                meta, body = parse_source_text(
                    source,
                    content_format=content_format,
                    path=str(path),
                )
            except Exception:
                _LOG.warning(
                    "Skipping catalog source because parsing failed for %s.",
                    path,
                    exc_info=True,
                )
                continue
            if not include_private and not is_public_meta(meta):
                continue
            url, slug = file_to_url(
                content_root,
                path,
                url_prefix=url_prefix,
                index_files=self._config.index_files,
            )
            pages.append(
                PageSource(
                    path=path,
                    content_format=self._config.content_format_for(path),
                    meta=dict(meta),
                    body=body,
                    source_path=str(rel_path),
                    url=url,
                    slug=slug,
                )
            )
        return pages

    def scan_file(
        self,
        content_root: Path,
        path: Path,
        *,
        url_prefix: str = "",
        include_private: bool = False,
    ) -> PageSource | None:
        """Parse a single source file under content_root without walking the tree."""
        content_root = content_root.resolve()
        resolved = path.resolve()
        if not resolved.is_file() or not resolved.is_relative_to(content_root):
            return None
        if resolved.suffix.lower() not in self._config.tracked_extensions():
            return None
        rel_path = resolved.relative_to(content_root)
        try:
            source = resolved.read_text(encoding="utf-8")
            content_format = self._config.content_format_for(resolved)
            meta, body = parse_source_text(
                source,
                content_format=content_format,
                path=str(resolved),
            )
        except Exception:
            _LOG.warning(
                "Skipping catalog source because parsing failed for %s.",
                resolved,
                exc_info=True,
            )
            return None
        if not include_private and not is_public_meta(meta):
            return None
        url, slug = file_to_url(
            content_root,
            resolved,
            url_prefix=url_prefix,
            index_files=self._config.index_files,
        )
        return PageSource(
            path=resolved,
            content_format=content_format,
            meta=dict(meta),
            body=body,
            source_path=str(rel_path),
            url=url,
            slug=slug,
        )

    def select_route_sources(self, pages: list[PageSource]) -> list[PageSource]:
        """Assign one source to each route before building stubs, links or ASTs."""
        from furatena.catalog.exceptions import ContentParseError

        owners: dict[str, PageSource] = {}
        conflicts: set[str] = set()
        for page in pages:
            previous = owners.get(page.slug)
            if previous is None:
                owners[page.slug] = page
                continue
            section, leaf = (
                (page, previous) if page.path.name in self._config.index_files else (previous, page)
            )
            # Only an explicit section landing page can supersede its sibling
            # leaf. Locale overlays and unrelated format conflicts must fail.
            if (
                page.slug in conflicts
                or section.path.name not in self._config.index_files
                or section.meta.get("section_root") is not True
                or leaf.path.name in self._config.index_files
                or leaf.path.with_suffix("") != section.path.parent
                or leaf.url != section.url
            ):
                raise ContentParseError(
                    f"Conflicting sources {previous.source_path!r} and {page.source_path!r} "
                    f"for {page.url}. Rename one source before publishing.",
                    operation="resolve_source_route",
                )
            conflicts.add(page.slug)
            owners[page.slug] = section
            _LOG.warning(
                "Using explicit section %s for %s. Ignoring duplicate source %s.",
                section.source_path,
                section.url,
                leaf.source_path,
            )
        if not conflicts:
            return pages
        return [page for page in pages if owners[page.slug] is page]

    def resolve_wikilinks(
        self,
        pages: list[PageSource],
        slug_to_url: dict[str, str],
        *,
        federated_slug_urls: dict[str, str] | None = None,
    ) -> list[PageSource]:
        """Resolve markdown wikilinks, including mount-qualified targets."""
        import re

        from furatena.catalog.format_compat import markdown_wikilinks

        federated = federated_slug_urls or {}
        public_local = {page.slug for page in pages if is_public_meta(page.meta)}

        def replace(body: str, url_map: dict[str, str]) -> str:
            def sub(match: re.Match[str]) -> str:
                mount = match["mount"]
                target = match["target"]
                raw_path = re.split(r"[?#]", target, maxsplit=1)[0]
                suffix = target[len(raw_path) :]
                raw_path = raw_path.strip("/")
                label = match["label"]
                if not mount and not raw_path and suffix:
                    return f"[{label or suffix[1:]}]({_wikilink_destination(suffix)})"
                slug = raw_path if raw_path.startswith("docs/") else f"docs/{raw_path}"

                def lookup(candidate: str) -> str | None:
                    if mount:
                        return federated.get(f"{mount}:{candidate}")
                    return url_map.get(candidate) or federated.get(candidate)

                candidates = [raw_path, slug] if mount else [slug]
                if not mount and raw_path and raw_path in public_local:
                    candidates.append(raw_path)
                # A literal route wins. Only alias an index when the section exists.
                if raw_path.rsplit("/", 1)[-1] in {"_index", "_index.md"}:
                    candidates += [name.rpartition("/")[0] for name in candidates]
                for candidate in candidates:
                    href = lookup(candidate)
                    if href:
                        raw_path = candidate
                        break
                else:
                    fallback = raw_path if mount else slug
                    href = f"/{fallback}/" if fallback else "/"
                text = label or raw_path.rsplit("/", 1)[-1].replace("-", " ").title()
                return f"[{text}]({_wikilink_destination(href + suffix)})"

            parts: list[str] = []
            cursor = 0
            for match in markdown_wikilinks(body):
                parts.extend((body[cursor : match.start()], sub(match)))
                cursor = match.end()
            if not parts:
                return body
            parts.append(body[cursor:])
            return "".join(parts)

        resolved: list[PageSource] = []
        for page in pages:
            body = page.body
            if page.content_format in {"patitas-markdown", "mdx", "myst-markdown"}:
                body = replace(body, slug_to_url)
            resolved.append(
                PageSource(
                    path=page.path,
                    content_format=page.content_format,
                    meta=page.meta,
                    body=body,
                    source_path=page.source_path,
                    url=page.url,
                    slug=page.slug,
                )
            )
        return resolved

    def build_slug_to_url(self, pages: list[PageSource]) -> dict[str, str]:
        return {page.slug: page.url for page in pages}

    def page_dicts(self, pages: list[PageSource]) -> list[dict[str, Any]]:
        """Convert scanned pages to the loader's internal page dict shape."""
        return [
            {
                "path": page.path,
                "url": page.url,
                "slug": page.slug,
                "meta": page.meta,
                "body": page.body,
                "source_path": page.source_path,
                "content_format": page.content_format,
            }
            for page in pages
        ]
