"""MyST-flavored markdown adapter."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from furatena.catalog.format_compat import (
    lower_myst_fences,
    markdown_markup,
    split_myst_role_target,
)
from furatena.catalog.models import ContentIR
from furatena.catalog.render import DocsRenderer
from furatena.catalog.sources.adapters.markdown import PatitasMarkdownAdapter
from furatena.catalog.sources.types import AdaptedContent, PageSource


def myst_to_markdown(source: str) -> str:
    """Lower MyST markup in prose and copy literal regions from the source verbatim."""
    source = lower_myst_fences(source)
    if "}`" not in source:
        return source
    parts: list[str] = []
    cursor = 0
    for match in markdown_markup(source):
        if match["role"]:
            parts.append(source[cursor : match.start()])
            parts.append(_replace_role(match))
            cursor = match.end()
    parts.append(source[cursor:])
    return "".join(parts)


def _replace_role(match: re.Match[str]) -> str:
    name = match.group("role").lower()
    label, target = split_myst_role_target(match.group("target").strip())
    if name == "ref":
        href = target if target.startswith(("#", "/", "http://", "https://")) else f"#{target}"
        return f"[{label}]({href})"
    if name == "doc":
        href = (
            target if target.startswith(("/", "http://", "https://")) else f"/{target.strip('/')}/"
        )
        return f"[{label}]({href})"
    return match.group(0)


class MystMarkdownAdapter:
    """Adapt MyST markdown by lowering known MyST constructs to Patitas markdown."""

    content_format = "myst-markdown"

    def __init__(self, renderer: DocsRenderer | None = None) -> None:
        self._markdown = PatitasMarkdownAdapter(renderer=renderer)

    def parse(self, body: str) -> tuple[object | None, ContentIR | None]:
        return self._markdown.parse(myst_to_markdown(body))

    def parse_incremental(
        self,
        body: str,
        previous: object | None,
        *,
        previous_body: str = "",
    ) -> tuple[object | None, ContentIR | None]:
        # A partial reparse can leave code offsets and link lines relative to
        # the edit fragment. Rebuild MyST pages with roles or directive fences
        # against the complete lowered source, including edits removing them.
        if any(marker in text for text in (body, previous_body) for marker in ("}`", "`{", "~{")):
            return self.parse(body)
        return self._markdown.parse_incremental(body, previous, previous_body=previous_body)

    def invalidation_regions(self, old: object | None, new: object | None) -> set[str]:
        return set(self._markdown.invalidation_regions(old, new))

    def invalidation_hints(self, old: object | None, new: object | None) -> tuple[str, ...]:
        return self._markdown.invalidation_hints(old, new)

    def adapt(
        self,
        source: PageSource,
        *,
        stubs,
        render_markdown: Callable[..., str],
        get_backlinks: Callable[[str], list[dict[str, str]]],
        content_root: Path,
        include_stack: set[str] | None = None,
        include_depth: int = 0,
        document: object | None = None,
        mount: str | None = None,
    ) -> AdaptedContent:
        lowered = myst_to_markdown(source.body)
        lowered_source = PageSource(
            path=source.path,
            content_format="patitas-markdown",
            meta=source.meta,
            body=lowered,
            source_path=source.source_path,
            url=source.url,
            slug=source.slug,
        )
        return self._markdown.adapt(
            lowered_source,
            stubs=stubs,
            render_markdown=render_markdown,
            get_backlinks=get_backlinks,
            content_root=content_root,
            include_stack=include_stack,
            include_depth=include_depth,
            document=document,
            mount=mount,
        )
